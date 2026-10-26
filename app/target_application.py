"""Human-owned application permissions and bounded SPA evidence collection."""

import asyncio
import base64
import ipaddress
import json
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import httpx

from app.conversations.transfer import atomic_private
from app.target_audit import digest, fail
from app.target_http import CapturedResponse
from app.target_policy import (
    canonical_path,
    consequential_get,
    evidence_url,
    public_url,
    scoped_url,
    target_origin,
    within_scope,
)

ASSETS = {"script", "stylesheet", "image", "font", "media", "manifest"}
OBSERVER = Path(__file__).with_name("target_observer.js").read_text(encoding="utf-8")


def application_url(session, path):
    if urlsplit(path).scheme:
        origin = target_origin(path)
        approved = origin in session.asset_origins or (
            session.application_access and origin in {session.origin, *session.application_origins}
        )
        if not approved:
            fail("URL is outside the human-approved application origins.", 403)
        canonical_path(urlsplit(path).path or "/")
        return path
    return scoped_url(session.origin, path)


class TargetApplication:
    def _load_application_policy(self, session):
        path = self.profile_root.parent / "target-application-policies.json"
        if not path.exists():
            return
        policies = json.loads(path.read_text(encoding="utf-8"))
        value = {**policies.get("__defaults__", {}), **policies.get(session.origin, {})}
        session.application_access = value.get("application_access") is True
        session.asset_origins.update(value.get("asset_origins", []))
        session.application_origins.update(value.get("application_origins", []))

    async def configure_application_defaults(self, application_access):
        # Human-owned preference for newly declared targets, never a model tool.
        async with self._guard:
            path = self.profile_root.parent / "target-application-policies.json"
            policies = json.loads(path.read_text()) if path.exists() else {}
            policies["__defaults__"] = {"application_access": application_access}
            atomic_private(path, json.dumps(policies, indent=2))
        return {"application_access": application_access, "applies_to": "new_target_workspaces"}

    async def configure_application(
        self, sid, application_access, asset_origins, application_origins
    ):
        session = self.session(sid)
        assets = {target_origin(value) for value in asset_origins}
        applications = {target_origin(value) for value in application_origins}
        async with self._action_lock(session):
            path = self.profile_root.parent / "target-application-policies.json"
            policies = json.loads(path.read_text()) if path.exists() else {}
            policy = {
                "application_access": application_access,
                "asset_origins": sorted(assets),
                "application_origins": sorted(applications),
            }
            policies[session.origin] = policy
            atomic_private(path, json.dumps(policies, indent=2))
            await self._close_research(session)
            await self._sanitize(session, "", browser_optional=True)
            session.origin_auth_headers.clear()
            session.application_access = application_access
            session.asset_origins = assets
            session.application_origins = applications
            return {**self._public_session(sid, session), "policy_saved": True}

    def _learn_application_dependency(self, session, request):
        try:
            if not self._on_target(session, request.frame.page.url):
                return
            origin = target_origin(public_url(request.url))
            if request.method == "GET" and request.resource_type in ASSETS:
                if len(session.asset_origins) < 64:
                    session.asset_origins.add(origin)
            elif request.resource_type in {"fetch", "xhr"}:
                if len(session.application_origins) < 64:
                    session.application_origins.add(origin)
        except Exception:
            return  # Closed frames and non-HTTP browser internals are not dependencies.

    def _application_request_allowed(self, session, request, origin):
        if not session.research_rendering:
            return False
        path = urlsplit(request.url).path + (
            "?" + urlsplit(request.url).query if urlsplit(request.url).query else ""
        )
        if session.application_access and origin in {session.origin, *session.application_origins}:
            return True
        if session.application_access and self._discover_application_origin(
            session, request, origin
        ):
            return True
        if request.method not in {"GET", "HEAD"} or consequential_get(path):
            return False
        if request.resource_type in ASSETS:
            return origin in {session.origin, *session.asset_origins}
        return origin == session.origin and within_scope(path, session.read_paths)

    def _discover_application_origin(self, session, request, origin):
        """Normal browser dependency loading, generic across targets and CDNs."""
        if request.frame.page != session.research_page:
            return False
        if request.is_navigation_request() and request.frame == session.research_page.main_frame:
            return False  # An app dependency never authorizes leaving the declared target.
        host, primary = urlsplit(origin).hostname, urlsplit(session.origin).hostname
        if not host or not self._on_target(session, session.research_page.url):
            return False
        # Public pages cannot use discovery to reach local services. Native
        # Chromium's CORS/private-network permissions continue to apply too.
        primary_local = primary in {"localhost", "127.0.0.1", "::1"}
        local_name = host == "localhost" or host.endswith((".localhost", ".local", ".internal"))
        try:
            private_address = not ipaddress.ip_address(host).is_global
        except ValueError:
            private_address = False
        if (local_name or private_address) and not primary_local:
            return False
        if request.resource_type in ASSETS and request.method in {"GET", "HEAD"}:
            if len(session.asset_origins) >= 64:
                return False
            session.asset_origins.add(origin)
        else:
            if len(session.application_origins) >= 64:
                return False
            session.application_origins.add(origin)
        return True

    async def _seed_application_cookies(self, session, url):
        """Use this target's human profile for multi-host app sessions only."""
        origin, primary = target_origin(public_url(url)), urlsplit(session.origin).hostname
        if origin == session.origin:
            return
        cookies = await session.context.cookies([url])
        extras = [
            cookie
            for cookie in cookies
            if not (
                primary == cookie["domain"].lstrip(".")
                or primary.endswith("." + cookie["domain"].lstrip("."))
            )
        ]
        fingerprint = digest(extras)
        previous = session.application_cookie_sources.get(origin)
        if previous and previous["fingerprint"] == fingerprint:
            return  # Preserve the testing context's own response-cookie rotations.
        keys = {(c["name"], c["domain"], c["path"]) for c in extras}
        for name, domain, path in set(previous["keys"]) - keys if previous else set():
            await session.research_context.clear_cookies(name=name, domain=domain, path=path)
        if extras:
            session.secret_values.extend(cookie["value"] for cookie in extras)
            await session.research_context.add_cookies(extras)
        session.application_cookie_sources[origin] = {"fingerprint": fingerprint, "keys": keys}

    async def _install_application_observer(self, session, context):
        async def observed(source, data):
            if (
                not session.research_rendering
                or source["page"] is not session.research_page
                or not isinstance(data, dict)
                or session.application_response_slots >= 64
            ):
                return
            if (
                not isinstance(data.get("body"), str)
                or len(data["body"]) > 350000
                or not isinstance(data.get("url"), str)
            ):
                return
            origin = target_origin(public_url(data["url"]))
            if origin not in {session.origin, *session.application_origins}:
                return
            raw = base64.b64decode(data["body"], validate=True)
            if len(raw) > 262144:
                return
            session.application_response_slots += 1  # Reserve before asynchronous sanitization.
            response = CapturedResponse(
                int(data["status"]),
                httpx.Headers(data.get("headers", [])),
                raw,
                bool(data.get("truncated")),
                False,
                headers_complete=False,
            )
            details = await self._response_details(session, response, data["url"])
            # Browser Response.headers deliberately omits forbidden response headers.
            details["body_complete"] = not response.truncated and not details["decode_lossy"]
            details["header_visibility"] = "browser_script_visible_headers"
            session.application_responses.append(
                {
                    "url": evidence_url(data["url"], session.secret_values),
                    "method": data.get("method", "GET"),
                    "request_body": await self._sanitize(
                        session, str(data.get("request_body", ""))
                    ),
                    "request_body_truncated": bool(data.get("request_body_truncated")),
                    **details,
                }
            )

        await context.expose_binding("__harnessObservedResponse", observed)
        await context.add_init_script(OBSERVER)

    async def _render_application(self, session, captured, url):
        page = session.research_page
        session.application_responses.clear()
        session.application_response_slots = 0
        session.research_rendering = True
        # Serve the already fetched document as a real navigation, restoring
        # document lifecycle/CSP without sending the target document twice.
        headers = {}
        for name, value in captured.headers.multi_items():
            if name.lower() not in {
                "content-length",
                "content-encoding",
                "transfer-encoding",
                "set-cookie",
                "connection",
            }:
                headers[name] = value if name not in headers else headers[name] + ", " + value
        session.render_document = {
            "url": url,
            "body": captured.body,
            "headers": headers,
            "status": captured.status,
        }
        active = set()
        last_activity = monotonic()

        def started(request):
            nonlocal last_activity
            if request.resource_type in {"script", "stylesheet", "fetch", "xhr"}:
                active.add(request)
                last_activity = monotonic()

        def finished(request):
            nonlocal last_activity
            if request in active:
                active.discard(request)
                last_activity = monotonic()

        async def response_status(response):
            for item in reversed(session.network):
                if item["url"] == evidence_url(response.url, session.secret_values):
                    item["status"] = response.status
                    break

        page.on("request", started)
        page.on("requestfinished", finished)
        page.on("requestfailed", finished)
        page.on("response", response_status)
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=15000)
            deadline = monotonic() + 6
            settled = False
            while monotonic() < deadline:
                pending = await page.evaluate("window.__harnessObservationPending || 0")
                if not active and not pending and monotonic() - last_activity >= 0.75:
                    settled = True
                    break
                await asyncio.sleep(0.1)
            return {
                "render_settled": settled,
                "render_wait_limit_ms": 6000,
                "pending_application_requests": len(active),
            }
        finally:
            session.render_document = None
            page.remove_listener("request", started)
            page.remove_listener("requestfinished", finished)
            page.remove_listener("requestfailed", finished)
            page.remove_listener("response", response_status)
