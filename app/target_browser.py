"""Isolated target browsers, scoped requests and durable audit observations."""

import asyncio
import hashlib
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from app.browser.launch import launch_options
from app.errors import GatewayError
from app.target_approval import review_action, review_login
from app.target_audit import AuditStore, digest, fail
from app.target_evidence import PREVIEW_CHARS, cookie_metadata, response_headers
from app.target_http import MAX_CAPTURE, MAX_CAPTURE_ALLOWED, bounded_fetch
from app.target_login import TargetLogin
from app.target_policy import (
    consequential_get,
    evidence_url,
    public_url,
    redact,
    scope_paths,
    scoped_url,
    target_origin,
    within_scope,
)

MAX_TEXT = PREVIEW_CHARS
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
LOCAL_AUTH_HEADERS = {
    "authorization",
    "x-csrf-token",
    "x-xsrf-token",
    "x-api-key",
    "api-key",
    "x-auth-token",
    "x-access-token",
}
PAGE_SCRIPT = Path(__file__).with_name("target_page.js").read_text(encoding="utf-8")


@dataclass
class TargetSession:
    origin: str
    context: BrowserContext
    page: Page
    lock: asyncio.Lock
    read_paths: tuple[str, ...]
    write_paths: tuple[str, ...]
    write_methods: tuple[str, ...]
    manual: bool = True
    armed: bool = False
    proposals: dict = field(default_factory=dict)
    auth_headers: dict = field(default_factory=dict, repr=False)
    secret_values: list = field(default_factory=list, repr=False)
    user_agent: str = ""
    require_resume: bool = False
    login_id: str | None = None
    login_state: str = "manual"
    login_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    login_task: asyncio.Task | None = field(default=None, repr=False)
    network: deque = field(default_factory=lambda: deque(maxlen=100), repr=False)
    network_count: int = 0
    navigation_capture: dict | None = field(default=None, repr=False)
    page_capture_bytes: int = MAX_CAPTURE
    active_action_id: str | None = None


class TargetBrowserManager(TargetLogin):
    def __init__(
        self,
        profile_root: Path,
        *,
        headless: bool = False,
        reviewer=review_action,
        login_reviewer=review_login,
    ):
        self.profile_root = profile_root
        self.headless = headless
        self.sessions: dict[str, TargetSession] = {}
        self._playwright: Playwright | None = None
        self._guard = asyncio.Lock()
        self.reviewer = reviewer
        self.login_reviewer = login_reviewer
        self.login_timeout = 1200
        self.audit = AuditStore(profile_root.parent / (profile_root.name + "-audit"))
        self.tasks: set[asyncio.Task] = set()
        self.queue_timeout = 10
        self.action_timeout = 45

    @asynccontextmanager
    async def _action_lock(self, session):
        try:
            async with asyncio.timeout(self.queue_timeout):
                await session.lock.acquire()
        except TimeoutError:
            raise GatewayError(
                "server_busy", "Target action queue deadline exceeded.", 429
            ) from None
        try:
            async with asyncio.timeout(self.action_timeout):
                yield
        except TimeoutError:
            raise GatewayError(
                "request_timeout", "Target action timed out; it was not replayed.", 504
            ) from None
        finally:
            session.active_action_id = None
            session.lock.release()

    async def register(
        self,
        url: str,
        read_paths: tuple[str, ...] = ("/",),
        write_paths: tuple[str, ...] = (),
        write_methods: tuple[str, ...] = (),
        require_resume: bool = False,
    ) -> dict:
        origin = target_origin(url)
        scoped_url(origin, urlsplit(url).path or "/")
        reads = scope_paths(read_paths)
        writes = scope_paths(write_paths) if write_paths else ()
        methods = tuple(sorted(set(write_methods)))
        if any(m not in WRITE_METHODS for m in methods) or bool(writes) != bool(methods):
            fail("Write paths and supported methods must be set together.")
        session_id = hashlib.sha256(origin.encode()).hexdigest()[:16]
        async with self._guard:
            if session_id in self.sessions:
                session = self.sessions[session_id]
                if session.page.is_closed():
                    candidates = [page for page in session.context.pages if not page.is_closed()]
                    if candidates and (
                        session.manual or self._on_target(session, candidates[0].url)
                    ):
                        session.page = candidates[0]
                if require_resume and not session.page.is_closed():
                    async with session.lock:
                        await session.page.bring_to_front()
                        return self._public_session(session_id, session)
                if (session.read_paths, session.write_paths, session.write_methods) != (
                    reads,
                    writes,
                    methods,
                ):
                    fail("Close the target before changing its scope.", 409)
                if not session.page.is_closed():
                    async with session.lock:
                        session.manual = True
                        session.armed = False
                        for proposal in session.proposals.values():
                            proposal["task"].cancel()
                        session.proposals.clear()
                        await session.page.bring_to_front()
                    return self._public_session(session_id, session)
                await session.context.close()
                if session.login_task and not session.login_task.done():
                    session.login_task.cancel()
                for proposal in session.proposals.values():
                    proposal["task"].cancel()
                del self.sessions[session_id]
            if len(self.sessions) >= 4:
                fail("Close a target before opening another.", 429)
            if self._playwright is None:
                self._playwright = await async_playwright().start()
            profile = self.profile_root / session_id
            profile.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                context = await self._playwright.chromium.launch_persistent_context(
                    str(profile.resolve()),
                    headless=self.headless,
                    viewport={"width": 1365, "height": 900},
                    service_workers="block",
                    accept_downloads=False,
                    **({"channel": "chromium"} if self.headless else {}),
                    **launch_options(self._playwright),
                )
                page = context.pages[0] if context.pages else await context.new_page()
                session = TargetSession(
                    origin, context, page, asyncio.Lock(), reads, writes, methods
                )
                session.require_resume = require_resume
                if require_resume:
                    session.login_id = uuid4().hex
                try:
                    session.user_agent = await page.evaluate("navigator.userAgent")
                except Exception:
                    pass
                await context.route("**/*", lambda route: self._route(session, route))

                async def remember_auth(request):
                    if session.manual and self._on_target(session, request.url):
                        headers = await request.all_headers()
                        if session.manual:
                            session.auth_headers.update(
                                {k: v for k, v in headers.items() if k in LOCAL_AUTH_HEADERS}
                            )

                context.on("request", remember_auth)

                async def websocket(socket):
                    if session.manual:
                        socket.connect_to_server()
                    else:
                        await socket.close()

                await context.route_web_socket("**/*", websocket)
                self.sessions[session_id] = session
            except Exception as exc:
                if not self.sessions:
                    await self._playwright.stop()
                    self._playwright = None
                raise GatewayError(
                    "browser_unavailable", "Target Chromium could not start.", 503
                ) from exc
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass  # Keep manual login visible on a slow/challenged target.
        return self._public_session(session_id, session)

    async def _route(self, session, route):
        if session.manual:
            return await route.continue_()
        request = route.request
        try:
            allowed = (
                target_origin(public_url(request.url)) == session.origin
                and request.method in {"GET", "HEAD"}
                and within_scope(request.url.removeprefix(session.origin), session.read_paths)
                and not consequential_get(request.url)
            )
            if not allowed:
                self._network(session, request, blocked=True)
                return await route.abort()
            # Bound subresource downloads and prevent Chromium redirect bypasses.
            response = await bounded_fetch(
                session.context,
                request.url,
                request.method,
                headers=await request.all_headers(),
                capture_bytes=session.page_capture_bytes
                if request.is_navigation_request()
                else MAX_CAPTURE,
            )
            self._network(
                session,
                request,
                status=response.status,
                truncated=response.truncated,
                elapsed_ms=response.elapsed_ms,
            )
            if request.is_navigation_request() and request.frame == session.page.main_frame:
                session.navigation_capture = {
                    "response": await self._response_details(session, response, request.url)
                }
            if 300 <= response.status < 400 or response.truncated:
                return await route.abort()
            headers = {
                k: v
                for k, v in response.headers.items()
                if k
                not in {"content-encoding", "content-length", "transfer-encoding", "set-cookie"}
            }
            await route.fulfill(status=response.status, headers=headers, body=response.body)
        except Exception:
            self._network(session, request, blocked=True, reason="transport_or_scope_failure")
            await route.abort()

    @staticmethod
    def _network(session, request, **details):
        session.network_count += 1
        session.network.append(
            {
                "url": evidence_url(request.url, session.secret_values),
                "method": request.method,
                "resource_type": request.resource_type,
                **details,
            }
        )

    @staticmethod
    def _public_session(session_id: str, session: TargetSession) -> dict:
        return {
            "session_id": session_id,
            "origin": session.origin,
            "opened": not session.page.is_closed(),
            "read_paths": session.read_paths,
            "write_paths": session.write_paths,
            "write_methods": session.write_methods,
            "manual_login": session.manual,
            "login_state": session.login_state,
            "login_id": session.login_id,
            "resume_required": session.require_resume and session.manual,
        }

    def session(self, session_id):
        session = self.sessions.get(session_id)
        if session is None:
            fail("Unknown target session; open it manually first.", 404)
        return session

    @staticmethod
    def _validate(session, operation, path, method, body):
        scoped_url(session.origin, path)
        if method not in {"GET", *WRITE_METHODS}:
            fail("Unsupported target request method.")
        if body is not None and (method == "GET" or len(body.encode()) > 8192):
            fail("Invalid or oversized request body.")
        if operation in {"page", "get", "compare"} or method == "GET":
            if not within_scope(path, session.read_paths):
                fail("Path is outside the read scope.", 403)
        elif method not in session.write_methods or not within_scope(path, session.write_paths):
            fail("Method or path is outside the write scope.", 403)

    async def propose(self, session_id, path, method, body, identity="authenticated"):
        session = self.session(session_id)
        method = method.upper()
        self._validate(session, "request", path, method, body)
        if identity not in {"authenticated", "anonymous"}:
            fail("Unsupported request identity.")
        async with session.lock:
            now = monotonic()
            session.proposals = {k: p for k, p in session.proposals.items() if p["expires"] > now}
            if sum(p["state"] == "pending" for p in session.proposals.values()) >= 4:
                fail("Resolve existing desktop approval dialogs first.", 429)
            approval_id = uuid4().hex
            proposal = {"method": method, "path": path, "body": body, "identity": identity}
            entry = {"digest": digest(proposal), "state": "pending", "expires": now + 300}
            session.proposals[approval_id] = entry

            async def review():
                try:
                    approved = await self.reviewer({"target": session.origin, **proposal})
                    entry["state"] = "approved" if approved else "denied"
                except Exception:
                    entry["state"] = "denied"

            task = asyncio.create_task(review())
            entry["task"] = task
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        return {
            "approval_id": approval_id,
            "state": "pending",
            "message": "Review the exact action in the desktop dialog. Approval is single-use.",
        }

    async def action(
        self,
        session_id,
        operation,
        path="/",
        method="GET",
        body=None,
        approval_id=None,
        identity="authenticated",
        recheck_of=None,
        capture_bytes=MAX_CAPTURE,
        action_id=None,
    ):
        self.session(session_id)
        if operation in {"status", "approval"}:
            return await self._action(
                session_id,
                operation,
                path,
                method,
                body,
                approval_id,
                identity,
                recheck_of,
                capture_bytes,
            )
        action_id = action_id or uuid4().hex
        fingerprint = digest(
            {
                "operation": operation,
                "path": path,
                "method": method,
                "body": body,
                "identity": identity,
                "approval_id": approval_id,
                "recheck_of": recheck_of,
                "capture_bytes": capture_bytes,
            }
        )
        existing = self.audit.action_result(session_id, action_id)
        if existing:
            if existing["fingerprint"] != fingerprint:
                fail("Action ID is bound to a different request.", 409)
            return existing.get(
                "result", {key: value for key, value in existing.items() if key != "fingerprint"}
            )
        self.audit.begin_action(session_id, action_id, fingerprint)
        try:
            result = await self._action(
                session_id,
                operation,
                path,
                method,
                body,
                approval_id,
                identity,
                recheck_of,
                capture_bytes,
                action_id,
            )
            result["action_id"] = action_id
            self.audit.finish_action(session_id, action_id, "completed", {"result": result})
            return result
        except asyncio.CancelledError:
            self.audit.finish_action(
                session_id,
                action_id,
                "uncertain",
                {
                    "message": "The caller disconnected. Inspect evidence; "
                    "do not replay the request."
                },
            )
            raise
        except GatewayError as exc:
            self.audit.finish_action(
                session_id,
                action_id,
                "blocked",
                {"error": exc.payload()["error"], "automatic_replay": False},
            )
            raise
        except Exception:
            self.audit.finish_action(
                session_id,
                action_id,
                "uncertain",
                {"message": "Outcome could not be confirmed. No automatic replay is allowed."},
            )
            raise GatewayError(
                "target_unavailable",
                "Target action stopped; inspect its receipt before continuing.",
                503,
            ) from None

    async def _action(
        self,
        session_id: str,
        operation: str,
        path: str = "/",
        method: str = "GET",
        body: str | None = None,
        approval_id: str | None = None,
        identity: str = "authenticated",
        recheck_of: str | None = None,
        capture_bytes: int = MAX_CAPTURE,
        action_id: str | None = None,
    ) -> dict:
        session = self.session(session_id)
        async with self._action_lock(session):
            session.active_action_id = action_id
            if operation == "approval":
                proposal = session.proposals.get(approval_id)
                return {
                    "state": proposal["state"]
                    if proposal and proposal["expires"] > monotonic()
                    else "expired"
                }
            if operation == "status":
                on_target = self._on_target(session, session.page.url)
                return {
                    **self._public_session(session_id, session),
                    "on_target": on_target,
                    "current_url": public_url(session.page.url) if on_target else None,
                }
            if operation not in {"get", "page", "request", "compare"}:
                fail("Unsupported target operation.")
            if session.page.is_closed():
                raise GatewayError(
                    "browser_unavailable", "Reopen the target browser manually.", 503
                )
            verb = method.upper() if operation == "request" else "GET"
            if not 65536 <= capture_bytes <= MAX_CAPTURE_ALLOWED:
                fail("Capture limit must be between 64 KiB and 16 MiB.")
            self._validate(session, operation, path, verb, body)
            self.audit.capacity()  # Reject before network I/O if evidence cannot be retained.
            if identity not in {"authenticated", "anonymous"}:
                fail("Unsupported request identity.")
            anonymous_during_login = (
                session.manual
                and identity == "anonymous"
                and verb == "GET"
                and operation in {"get", "request"}
            )
            if session.require_resume and session.manual and not anonymous_during_login:
                raise GatewayError(
                    "login_required",
                    "Finish manual login and Resume before authenticated testing. "
                    "Anonymous GETs remain available.",
                    409,
                )
            if verb != "GET" or approval_id or consequential_get(path):
                if operation in {"page", "compare"}:
                    fail("Use an explicitly approved request for this consequential path.", 403)
                proposal = session.proposals.get(approval_id)
                if (
                    not proposal
                    or proposal["expires"] <= monotonic()
                    or proposal["state"] != "approved"
                    or proposal["digest"]
                    != digest({"method": verb, "path": path, "body": body, "identity": identity})
                ):
                    fail("This exact action requires a fresh desktop approval.", 403)
                proposal["state"] = "consumed"  # Never replay failed or uncertain writes.
            if not anonymous_during_login:
                session.manual = False
            if not session.armed and not anonymous_during_login:
                await session.page.goto("about:blank")
                for extra in session.context.pages:
                    if extra != session.page:
                        await extra.close()
                session.armed = True
            await self._sanitize(session, "")
            if operation == "compare":
                anonymous = await self._request(
                    session_id, session, path, "GET", None, "anonymous", capture_bytes=capture_bytes
                )
                authenticated = await self._request(
                    session_id,
                    session,
                    path,
                    "GET",
                    None,
                    "authenticated",
                    capture_bytes=capture_bytes,
                )
                return {
                    "anonymous": anonymous,
                    "authenticated": authenticated,
                    "different": anonymous["body_sha256"] != authenticated["body_sha256"]
                    or anonymous["status"] != authenticated["status"],
                    "comparison": {
                        "status_changed": anonymous["status"] != authenticated["status"],
                        "redacted_body_changed": anonymous["redacted_body_sha256"]
                        != authenticated["redacted_body_sha256"],
                        "both_complete": anonymous["complete"] and authenticated["complete"],
                        "note": "Differences include personalization and dynamic values; "
                        "they do not by themselves establish a vulnerability.",
                    },
                }
            if operation == "page":
                session.navigation_capture = None
                session.page_capture_bytes = capture_bytes
                session.network.clear()
                session.network_count = 0
                try:
                    await session.page.goto(
                        scoped_url(session.origin, path),
                        wait_until="domcontentloaded",
                        timeout=30000,
                    )
                    actual = session.page.url.removeprefix(session.origin)
                    if not self._on_target(session, session.page.url) or not within_scope(
                        actual, session.read_paths
                    ):
                        fail("Page left the registered scope.", 403)
                    page_data = await session.page.evaluate(PAGE_SCRIPT)
                    safe_data = await self._page_details(session, page_data)
                    response = {
                        **(session.navigation_capture or {}).get("response", {}),
                        **safe_data,
                    }
                    clipped = False
                    for key in ("visible_text", "html"):
                        value = response[key].encode("utf-8")
                        clipped |= len(value) > capture_bytes
                        response[key] = value[:capture_bytes].decode("utf-8", errors="ignore")
                    response.update(
                        {
                            "truncated": clipped or response.get("truncated", False),
                            "complete": not clipped and response.get("complete", True),
                            "url": evidence_url(session.page.url, session.secret_values),
                            "network": list(session.network),
                            "network_truncated": session.network_count > len(session.network),
                            "page_available": True,
                        }
                    )
                    return self._capture(
                        session_id, operation, path, "GET", None, "authenticated", response
                    )
                except Exception as exc:
                    if session.navigation_capture:
                        return self._capture(
                            session_id,
                            "page",
                            path,
                            "GET",
                            None,
                            "authenticated",
                            {
                                **session.navigation_capture["response"],
                                "page_available": False,
                                "fallback": "captured_navigation_response",
                                "network": list(session.network),
                                "message": "Rendering failed; this is the already captured HTTP "
                                "response. No request was replayed.",
                            },
                        )
                    if isinstance(exc, GatewayError):
                        raise
                    raise GatewayError(
                        "browser_unavailable", "Scoped page read failed.", 503
                    ) from exc
            return await self._request(
                session_id, session, path, verb, body, identity, recheck_of, capture_bytes
            )

    async def _sanitize(self, session, text):
        cookies = await session.context.cookies()
        secrets = [c["value"] for c in cookies] + list(session.auth_headers.values())
        for value in session.auth_headers.values():
            scheme, separator, credential = value.partition(" ")
            if separator and scheme.lower() in {"bearer", "basic"}:
                secrets.append(credential)
        session.secret_values = list(dict.fromkeys(session.secret_values + secrets))[-256:]
        return redact(text, session.secret_values)

    async def _page_details(self, session, data):
        async def clean(value, key=""):
            if isinstance(value, str):
                if key in {"href", "src", "action"} and value:
                    return evidence_url(value, session.secret_values)
                return await self._sanitize(session, value)
            if isinstance(value, list):
                return [await clean(item) for item in value]
            if isinstance(value, dict):
                return {key: await clean(item, key) for key, item in value.items()}
            return value

        return await clean(data)

    async def _response_details(self, session, response, url):
        from http.cookies import SimpleCookie

        # Include newly issued cookies even when Chromium rejected their scope.
        for line in response.headers.get_list("set-cookie"):
            try:
                jar = SimpleCookie()
                jar.load(line)
                session.secret_values.extend(c.value for c in jar.values() if c.value)
            except Exception:
                pass
        raw = response.body
        try:
            content = raw.decode(response.encoding, errors="strict")
            lossy = False
        except (UnicodeError, LookupError):
            content = raw.decode("utf-8", errors="replace")
            lossy = True
        safe = await self._sanitize(session, content)
        return {
            "status": response.status,
            "content_type": response.headers.get("content-type", ""),
            "body": safe,
            "truncated": response.truncated,
            "decode_lossy": lossy,
            "complete": not response.truncated and not lossy,
            "body_sha256": hashlib.sha256(raw).hexdigest(),
            "redacted_body_sha256": hashlib.sha256(safe.encode()).hexdigest(),
            "hash_scope": "captured_decoded_body_prefix"
            if response.truncated
            else "complete_decoded_body",
            "captured_bytes": len(raw),
            "body_chars": len(safe),
            "encoding": response.encoding,
            "redacted": safe != content,
            "redaction": "credential values only; content is not summarized",
            "headers": response_headers(response.headers, session.secret_values),
            "set_cookie_metadata": cookie_metadata(response.headers),
            "elapsed_ms": response.elapsed_ms,
            "cookie_sync_failed": response.cookie_sync_failed,
            "url": evidence_url(url, session.secret_values),
        }

    async def _request(
        self, sid, session, path, method, body, identity, recheck_of=None, capture_bytes=MAX_CAPTURE
    ):
        try:
            # Record current secret values before any response rotates cookies.
            await self._sanitize(session, "")
            delivered_cookies = (
                await session.context.cookies([scoped_url(session.origin, path)])
                if identity == "authenticated"
                else []
            )
            response = await bounded_fetch(
                session.context,
                scoped_url(session.origin, path),
                method,
                body,
                headers={
                    **({"User-Agent": session.user_agent} if session.user_agent else {}),
                    **({"Origin": session.origin} if method != "GET" else {}),
                    **(session.auth_headers if identity == "authenticated" else {}),
                    **({"Content-Type": "application/json"} if body is not None else {}),
                },
                authenticated=identity == "authenticated",
                capture_bytes=capture_bytes,
            )
            result = await self._response_details(
                session, response, scoped_url(session.origin, path)
            )
            result["capture_limit_bytes"] = capture_bytes
            result["request_authentication"] = {
                "identity": identity,
                "cookie_names": [c["name"] for c in delivered_cookies],
                "header_names": sorted(session.auth_headers) if identity == "authenticated" else [],
                "values_exported": False,
            }
            return self._capture(
                sid,
                "get" if method == "GET" else "request",
                await self._sanitize(session, path),
                method,
                await self._sanitize(session, body) if body else None,
                identity,
                result,
                recheck_of,
            )
        except GatewayError:
            raise
        except Exception as exc:
            raise GatewayError(
                "browser_unavailable", "Target request failed; writes are not retried.", 503
            ) from exc

    def _capture(self, sid, operation, path, method, body, identity, response, recheck_of=None):
        current = self.audit.read(sid, "current", "snapshot")
        evidence_id = self.audit.capture(
            sid,
            {
                "operation": operation,
                "action_id": self.session(sid).active_action_id,
                "origin": self.session(sid).origin,
                "path": redact(path),
                "method": method,
                "body": body,
                "request_headers": {
                    **({"Content-Type": "application/json"} if body else {}),
                    **(
                        {"User-Agent": self.session(sid).user_agent}
                        if self.session(sid).user_agent
                        else {}
                    ),
                    **({"Origin": self.session(sid).origin} if method != "GET" else {}),
                    **(
                        {key: "[REDACTED]" for key in self.session(sid).auth_headers}
                        if identity == "authenticated"
                        else {}
                    ),
                },
                "identity": identity,
                "response": response,
                "recheck_of": recheck_of,
                "snapshot_id": current["value"]["snapshot_id"] if current else None,
            },
        )
        result = {"session_id": sid, "evidence_id": evidence_id, **response}
        previews = {}
        for key in ("body", "visible_text", "html"):
            if key in result:
                result[key] = result[key][:MAX_TEXT]
                previews[key] = {
                    "total_chars": len(response[key]),
                    "returned_chars": len(result[key]),
                    "next_offset": MAX_TEXT if len(response[key]) > MAX_TEXT else None,
                }
        # Exact complete structures stay in the evidence record. Keep initial
        # multi-view results bounded, with explicit locators for the remainder.
        for key in ("links", "forms", "scripts", "network", "headers"):
            if key not in response:
                continue
            from json import dumps

            serialized = dumps(response[key], ensure_ascii=False, sort_keys=True)
            if len(serialized) > MAX_TEXT:
                if isinstance(response[key], list):
                    preview = []
                    for item in response[key]:
                        if len(dumps([*preview, item], ensure_ascii=False)) > MAX_TEXT:
                            break
                        preview.append(item)
                    result[key] = preview
                else:
                    result[key] = {"preview_text": serialized[:MAX_TEXT]}
                previews[key] = {
                    "total_chars": len(serialized),
                    "next_offset": 0,
                    "preview_truncated": True,
                }
        result["preview_truncated"] = any(v["next_offset"] is not None for v in previews.values())
        result["views"] = previews
        result["evidence_retrieval"] = {
            "operation": "evidence",
            "id": evidence_id,
            "limit": MAX_TEXT,
            "message": "Retrieve exact remaining views with view and offset; "
            "do not treat previews or truncated captures as complete review.",
        }
        return result

    async def recheck(self, sid, evidence_id, *, action_id=None, capture_bytes=MAX_CAPTURE):
        evidence = self.audit.evidence(sid, evidence_id)
        if evidence["method"] != "GET" or evidence["operation"] != "get":
            fail("Only captured GET requests can be automatically rechecked.")
        if "[REDACTED]" in evidence["path"]:
            fail("Supply a new scoped request for redacted request paths.")
        return await self.action(
            sid,
            "get",
            evidence["path"],
            identity=evidence["identity"],
            recheck_of=evidence_id,
            action_id=action_id,
            capture_bytes=max(
                capture_bytes, evidence["response"].get("capture_limit_bytes", MAX_CAPTURE)
            ),
        )

    @staticmethod
    def _on_target(session: TargetSession, url: str) -> bool:
        try:
            return target_origin(public_url(url)) == session.origin
        except GatewayError:
            return False

    async def close_target(self, sid):
        async with self._guard:
            session = self.session(sid)
            async with session.lock:
                for proposal in session.proposals.values():
                    proposal["task"].cancel()
                if session.login_task and not session.login_task.done():
                    session.login_task.cancel()
                session.login_state = "closed"
                session.login_event.set()
                await session.context.close()
                del self.sessions[sid]
        return {"closed": True, "session_id": sid}

    async def close(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        for sid in list(self.sessions):
            try:
                async with asyncio.timeout(10):
                    await self.close_target(sid)
            except Exception:
                pass
        self.sessions.clear()
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None
        self.audit.close()
