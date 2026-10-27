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

from playwright.async_api import BrowserContext, Page, Playwright
from playwright.async_api import Error as BrowserError

from app.errors import GatewayError
from app.shared_budget_transport import SharedBudgetTransport
from app.shared_budgets import SharedBudgets
from app.target_application import TargetApplication, application_url
from app.target_approval import review_action, review_login
from app.target_audit import AuditStore, digest, fail
from app.target_cleanup import TargetCleanup
from app.target_evidence import PREVIEW_CHARS, cookie_metadata, response_headers
from app.target_http import MAX_CAPTURE, MAX_CAPTURE_ALLOWED, bounded_fetch
from app.target_identity import identity_key, remember_identity
from app.target_lifecycle import TargetLifecycle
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
from app.target_research import TargetResearch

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
    context_closed: bool = False
    page_crashed: bool = False
    human_navigation_failed: bool = False
    document_repair_after: float = 0
    login_path: str = "/"
    recovery_attempts: int = 0
    recovery_after: float = 0
    last_recovery: str | None = None
    dispatch_started: bool = False
    research_context: BrowserContext | None = field(default=None, repr=False)
    research_page: Page | None = field(default=None, repr=False)
    research_crashed: bool = False
    research_rendering: bool = False
    research_source_hash: str | None = field(default=None, repr=False)
    research_bootstrap: str | None = None
    native_request: dict | None = field(default=None, repr=False)
    research_auth_headers: dict = field(default_factory=dict, repr=False)
    application_access: bool = False
    asset_origins: set = field(default_factory=set)
    application_origins: set = field(default_factory=set)
    application_responses: list = field(default_factory=list, repr=False)
    application_response_slots: int = 0
    application_cookie_sources: dict = field(default_factory=dict, repr=False)
    render_document: dict | None = field(default=None, repr=False)
    origin_auth_headers: dict = field(default_factory=dict, repr=False)
    closing: bool = False
    account_label: str = "default"
    role_label: str = ""
    account_confirmation_required: bool = False
    budget_leases: dict = field(default_factory=dict, repr=False)
    budget_error: GatewayError | None = field(default=None, repr=False)
    budget_dispatches: int = 0


class TargetBrowserManager(
    TargetLogin,
    TargetLifecycle,
    TargetResearch,
    TargetApplication,
    TargetCleanup,
    SharedBudgetTransport,
):
    local_auth_headers = LOCAL_AUTH_HEADERS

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
        self._launch_lock = asyncio.Lock()
        self.reviewer = reviewer
        self.login_reviewer = login_reviewer
        self.login_timeout = 1200
        self.audit = AuditStore(profile_root.parent / (profile_root.name + "-audit"))
        self.budgets = SharedBudgets(self.audit.db)
        self.tasks: set[asyncio.Task] = set()
        self.queue_timeout = 10
        self.action_timeout = 45
        self.close_timeout = 10
        self.opening = set()
        self.retiring = {}
        self.cleanup_owners = {}
        self.closing = False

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
            if session.closing:
                raise GatewayError("target_closed", "This target is closing.", 410)
            session.dispatch_started = False
            async with asyncio.timeout(self.action_timeout):
                yield
        except TimeoutError:
            error = GatewayError(
                "request_timeout", "Target action timed out; it was not replayed.", 504
            )
            error.target_request_dispatched = session.dispatch_started
            raise error from None
        except GatewayError as error:
            error.target_request_dispatched = session.dispatch_started
            raise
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
        *,
        account_label: str = "default",
        role_label: str | None = None,
    ) -> dict:
        origin = target_origin(url)
        scoped_url(origin, urlsplit(url).path or "/")
        reads = scope_paths(read_paths)
        writes = scope_paths(write_paths) if write_paths else ()
        methods = tuple(sorted(set(write_methods)))
        if any(m not in WRITE_METHODS for m in methods) or bool(writes) != bool(methods):
            fail("Write paths and supported methods must be set together.")
        account_label, session_id = identity_key(origin, account_label, role_label)
        async with self._guard:
            if self.closing:
                fail("Target service is shutting down.", 503)
            if session_id in self.opening or session_id in self.retiring:
                fail("This target profile is opening or closing; retry after cleanup.", 409)
            session = self.sessions.get(session_id)
            if session is None:
                if len(self.sessions) + len(self.opening) + len(self.retiring) >= 4:
                    fail("Close a target before opening another.", 429)
                self.opening.add(session_id)
        if session is not None:
            if role_label is not None and session.role_label != role_label:
                fail("Close this account profile before changing its role label.", 409)
            if not require_resume and (
                session.read_paths,
                session.write_paths,
                session.write_methods,
            ) != (reads, writes, methods):
                fail("Close the target before changing its scope.", 409)
            async with self._action_lock(session):
                await self._ensure_target_page(session_id, session)
                if not require_resume:
                    session.manual, session.armed = True, False
                    for proposal in session.proposals.values():
                        proposal["task"].cancel()
                    session.proposals.clear()
                await session.page.bring_to_front()
            return self._public_session(session_id, session)
        context = None
        launching = None
        try:
            selected_role = remember_identity(
                self.profile_root, session_id, origin, account_label, role_label
            )
            launching = asyncio.create_task(self._launch_target(session_id), name="target-launch")
            # A canceled caller cannot lose a browser that completes launch late.
            context, page = await asyncio.shield(launching)
            session = TargetSession(origin, context, page, asyncio.Lock(), reads, writes, methods)
            session.account_label, session.role_label = account_label, selected_role
            session.require_resume = require_resume
            self._load_application_policy(session)
            parts = urlsplit(url)
            session.login_path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
            if require_resume:
                session.login_id = uuid4().hex
            await self._install_target_controls(session)
            async with self._guard:
                if self.closing:
                    fail("Target service is shutting down.", 503)
                self.sessions[session_id] = session
                self._refresh_identity_confirmations()
        except BaseException as exc:

            async def dispose():
                if launching is None:
                    return
                try:
                    late_context, _ = await launching
                except Exception:
                    return  # Launch failed without transferring any context.
                await late_context.close()

            await self._retire(session_id, dispose)
            if isinstance(exc, (asyncio.CancelledError, GatewayError)):
                raise
            raise GatewayError(
                "browser_unavailable", "Target Chromium could not start.", 503
            ) from exc
        finally:
            self.opening.discard(session_id)
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass  # Keep manual login visible on a slow/challenged target.
        return self._public_session(session_id, session)

    async def _route(self, session, route):
        request = route.request
        document = session.render_document
        if (
            document
            and request.url == document["url"]
            and request.is_navigation_request()
            and request.frame == session.research_page.main_frame
        ):
            session.render_document = None
            return await route.fulfill(
                status=document["status"], headers=document["headers"], body=document["body"]
            )
        if (
            session.research_bootstrap == request.url
            and request.is_navigation_request()
            and request.frame == session.research_page.main_frame
        ):
            return await route.fulfill(
                body="<!doctype html><html><body></body></html>", content_type="text/html"
            )
        try:
            expected = session.native_request
            explicit = (
                expected is not None
                and request.url == expected["url"]
                and request.method == expected["method"]
                and request.post_data == expected["body"]
            )
            preflight = (
                expected is not None
                and request.url == expected["url"]
                and request.method == "OPTIONS"
                and request.headers.get("access-control-request-method", "").upper()
                == expected["method"]
            )
            origin = target_origin(public_url(request.url))
            approved_origin = (
                origin == session.origin
                or (session.application_access and origin in session.application_origins)
                or (
                    origin in session.asset_origins and request.method in {"GET", "HEAD", "OPTIONS"}
                )
            )
            allowed = (
                (explicit or preflight) and approved_origin
            ) or self._application_request_allowed(session, request, origin)
            if not allowed or (
                request.is_navigation_request() and request.frame.page != session.research_page
            ):
                self._network(session, request, blocked=True, reason="application_policy")
                return await route.abort()
            if request.redirected_from is not None and not session.research_rendering:
                self._network(session, request, blocked=True, reason="redirect_follow_blocked")
                return await route.abort()
            if session.application_access and origin in session.application_origins:
                await self._seed_application_cookies(session, request.url)
            observation = self._network(session, request, blocked=False)
            if request.resource_type in {"fetch", "xhr"}:
                payload = request.post_data
                observation["request_body"] = await self._sanitize(session, (payload or "")[:65536])
                observation["request_body_truncated"] = bool(payload and len(payload) > 65536)
            if (
                not explicit
                and not preflight
                and origin in {session.origin, *session.application_origins}
            ):
                headers = await request.all_headers()
                values = {key: value for key, value in headers.items() if key in LOCAL_AUTH_HEADERS}
                if origin == session.origin:
                    session.research_auth_headers.update(values)
                else:
                    session.origin_auth_headers.setdefault(origin, {}).update(values)
            ceiling = (
                0
                if request.method in {"HEAD", "OPTIONS"}
                else (expected.get("capture_bytes") if explicit else None)
            )
            token = self.budgets.reserve(session.origin, ceiling)
            if token is not None:
                session.budget_leases[request] = token
                session.budget_dispatches += 1
            await route.continue_()
        except GatewayError as exc:
            if exc.kind == "target_budget_exceeded":
                session.budget_error = exc
                session.dispatch_started = session.budget_dispatches > 0
            self._network(session, request, blocked=True, reason=exc.kind)
            await route.abort()
        except Exception:
            self._network(session, request, blocked=True, reason="transport_or_scope_failure")
            await route.abort()

    @staticmethod
    def _network(session, request, **details):
        session.network_count += 1
        observation = {
            "url": evidence_url(request.url, session.secret_values),
            "method": request.method,
            "resource_type": request.resource_type,
            **details,
        }
        session.network.append(observation)
        return observation

    def _refresh_identity_confirmations(self):
        for session in self.sessions.values():
            session.account_confirmation_required = (
                sum(other.origin == session.origin for other in self.sessions.values()) > 1
            )

    def _public_session(self, session_id: str, session: TargetSession) -> dict:
        budget = self.budgets.snapshot(session.origin)
        return {
            **({"shared_budget": budget} if budget["policy"]["enabled"] else {}),
            "session_id": session_id,
            "origin": session.origin,
            "account_label": session.account_label,
            "role_label": session.role_label,
            "role_label_verified": False,
            "account_confirmation_required": session.account_confirmation_required,
            "opened": not session.page.is_closed(),
            "read_paths": session.read_paths,
            "write_paths": session.write_paths,
            "write_methods": session.write_methods,
            "application_access": session.application_access,
            "asset_origins": sorted(session.asset_origins),
            "application_origins": sorted(session.application_origins),
            "manual_login": session.manual,
            "login_state": session.login_state,
            "login_id": session.login_id,
            "resume_required": session.require_resume and session.manual,
            "authentication_verified": None,
            "authentication_state": "unverified",
            "authentication_note": "Unknown until scoped account evidence is checked; "
            "this is not evidence of a logged-out account.",
            "browser_role": "human_login",
            "testing_context_open": session.research_page is not None
            and not session.research_page.is_closed(),
            "browser_recovery": {
                "attempts": session.recovery_attempts,
                "last": session.last_recovery,
            },
        }

    def session(self, session_id):
        session = self.sessions.get(session_id)
        if session is None:
            fail("Unknown target session; open it manually first.", 404)
        return session

    @staticmethod
    def _validate(session, operation, path, method, body):
        url = application_url(session, path)
        external = target_origin(public_url(url)) != session.origin
        if (
            external
            and method not in {"GET", "HEAD"}
            and target_origin(public_url(url)) not in session.application_origins
        ):
            fail("Asset dependencies allow reads only.", 403)
        if external and operation == "page":
            fail("Render the primary target page; inspect approved API origins with get/request.")
        if method not in {"GET", *WRITE_METHODS}:
            fail("Unsupported target request method.")
        if body is not None and (method == "GET" or len(body.encode()) > 8192):
            fail("Invalid or oversized request body.")
        if operation in {"page", "get", "compare"} or method == "GET":
            if not external and not within_scope(
                url.removeprefix(session.origin), session.read_paths
            ):
                fail("Path is outside the read scope.", 403)
        elif session.application_access and (
            external or within_scope(url.removeprefix(session.origin), session.read_paths)
        ):
            return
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
            budget = self.budgets.snapshot(self.session(session_id).origin)
            if budget["policy"]["enabled"]:
                result["shared_budget"] = budget
            result["browser_recovery"] = self._public_session(session_id, self.session(session_id))[
                "browser_recovery"
            ]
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
                {
                    "error": exc.payload()["error"],
                    "automatic_replay": False,
                    "target_request_dispatched": getattr(exc, "target_request_dispatched", None),
                },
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
            session.budget_error, session.budget_dispatches = None, 0
            if operation == "approval":
                proposal = session.proposals.get(approval_id)
                return {
                    "state": proposal["state"]
                    if proposal and proposal["expires"] > monotonic()
                    else "expired"
                }
            if operation == "status":
                await self._ensure_target_page(session_id, session)
                on_target = self._on_target(session, session.page.url)
                return {
                    **self._public_session(session_id, session),
                    "on_target": on_target,
                    "current_url": public_url(session.page.url) if on_target else None,
                }
            if operation not in {"get", "page", "request", "compare"}:
                fail("Unsupported target operation.")
            verb = method.upper() if operation == "request" else "GET"
            if not 65536 <= capture_bytes <= MAX_CAPTURE_ALLOWED:
                fail("Capture limit must be between 64 KiB and 16 MiB.")
            capture_bytes = self.budgets.capture_limit(session.origin, capture_bytes)
            self._validate(session, operation, path, verb, body)
            self.audit.capacity()  # Reject before network I/O if evidence cannot be retained.
            if identity not in {"authenticated", "anonymous"}:
                fail("Unsupported request identity.")
            anonymous_http = (
                identity == "anonymous" and verb == "GET" and operation in {"get", "request"}
            )

            def approved_action():
                if session.application_access:
                    return None  # Explicit human-owned per-target application authorization.
                if verb == "GET" and not approval_id and not consequential_get(path):
                    return None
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
                return proposal

            approved_action()  # Reject unapproved actions before browser repair.
            if not anonymous_http:
                await self._prepare_target_browser(session_id, session)
            # Rebuilding a profile revokes proposals. Recheck after preparation,
            # and consume only now, before a single actual dispatch.
            proposal = approved_action()
            if proposal is not None:
                proposal["state"] = "consumed"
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
                page = session.research_page
                try:
                    session.dispatch_started = True
                    captured = await self._native_fetch(
                        session,
                        scoped_url(session.origin, path),
                        "GET",
                        None,
                        {**session.auth_headers, **session.research_auth_headers},
                        capture_bytes,
                    )
                    session.navigation_capture = {
                        "response": await self._response_details(
                            session, captured, scoped_url(session.origin, path)
                        )
                    }
                    if captured.truncated or 300 <= captured.status < 400:
                        raise GatewayError(
                            "page_capture_incomplete", "Use the captured HTTP evidence.", 503
                        )
                    render_metadata = await self._render_application(
                        session, captured, scoped_url(session.origin, path)
                    )
                    actual = page.url.removeprefix(session.origin)
                    if not self._on_target(session, page.url) or not within_scope(
                        actual, session.read_paths
                    ):
                        fail("Page left the registered scope.", 403)
                    page_data = await page.evaluate(PAGE_SCRIPT)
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
                            "url": evidence_url(page.url, session.secret_values),
                            "rendering": "isolated_authenticated_document",
                            **render_metadata,
                            "network_responses": list(session.application_responses),
                            "network_response_limits": {
                                "maximum_responses": 64,
                                "maximum_body_bytes_each": 262144,
                                "captured_responses": len(session.application_responses),
                                "maximum_reached": session.application_response_slots >= 64,
                            },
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
                                "network_responses": list(session.application_responses),
                                "message": "Rendering failed; this is the already captured HTTP "
                                "response. No request was replayed.",
                            },
                        )
                    if isinstance(exc, GatewayError):
                        raise
                    raise GatewayError(
                        "browser_unavailable", "Scoped page read failed.", 503
                    ) from exc
                finally:
                    # A captured application's timers cannot keep generating
                    # target traffic while the model is thinking or idle.
                    session.research_rendering = False
            return await self._request(
                session_id, session, path, verb, body, identity, recheck_of, capture_bytes
            )

    async def _sanitize(self, session, text, *, browser_optional=False):
        try:
            cookies = await session.context.cookies()
        except BrowserError:
            if not browser_optional:
                raise
            cookies = []
        if session.research_context is not None:
            try:
                cookies += await session.research_context.cookies()
            except BrowserError:
                pass
        auth_values = list(session.auth_headers.values()) + list(
            session.research_auth_headers.values()
        )
        auth_values += [
            value for headers in session.origin_auth_headers.values() for value in headers.values()
        ]
        secrets = [c["value"] for c in cookies] + auth_values
        for value in auth_values:
            scheme, separator, credential = value.partition(" ")
            if separator and scheme.lower() in {"bearer", "basic"}:
                secrets.append(credential)
        session.secret_values = list(dict.fromkeys(session.secret_values + secrets))[-256:]
        return redact(text, session.secret_values)

    async def _page_details(self, session, data):
        await self._sanitize(session, "")
        secrets = tuple(session.secret_values)

        def clean(value, key=""):
            if isinstance(value, str):
                if key in {"href", "src", "action"} and value:
                    return evidence_url(value, secrets)
                return redact(value, secrets)
            if isinstance(value, list):
                return [clean(item) for item in value]
            if isinstance(value, dict):
                return {key: clean(item, key) for key, item in value.items()}
            return value

        return clean(data)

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
        safe = await self._sanitize(session, content, browser_optional=True)
        return {
            "status": response.status,
            "content_type": response.headers.get("content-type", ""),
            "body": safe,
            "truncated": response.truncated,
            "decode_lossy": lossy,
            "complete": not response.truncated
            and not lossy
            and not response.body_unavailable
            and response.headers_complete,
            "body_unavailable": response.body_unavailable,
            "headers_complete": response.headers_complete,
            "body_sha256": hashlib.sha256(raw).hexdigest(),
            "redacted_body_sha256": hashlib.sha256(safe.encode()).hexdigest(),
            "hash_scope": "unavailable_body"
            if response.body_unavailable
            else "captured_decoded_body_prefix"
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
            url = application_url(session, path)
            request_origin = target_origin(public_url(url))
            # Record current secret values before any response rotates cookies.
            await self._sanitize(session, "", browser_optional=identity == "anonymous")
            delivered_cookies = (
                await session.research_context.cookies([url]) if identity == "authenticated" else []
            )
            session.dispatch_started = True
            headers = {
                **(
                    session.auth_headers
                    if identity == "authenticated" and request_origin == session.origin
                    else {}
                ),
                **(
                    session.research_auth_headers
                    if identity == "authenticated" and request_origin == session.origin
                    else {}
                ),
                **(
                    session.origin_auth_headers.get(request_origin, {})
                    if identity == "authenticated"
                    else {}
                ),
                **({"Content-Type": "application/json"} if body is not None else {}),
            }
            response = (
                await self._native_fetch(
                    session,
                    url,
                    method,
                    body,
                    headers,
                    capture_bytes,
                )
                if identity == "authenticated"
                else await self._budgeted_fetch(
                    session,
                    bounded_fetch,
                    session.context,
                    url,
                    method,
                    body,
                    headers={
                        **({"User-Agent": session.user_agent} if session.user_agent else {}),
                        **({"Origin": session.origin} if method != "GET" else {}),
                        **headers,
                        **({"Content-Type": "application/json"} if body is not None else {}),
                    },
                    authenticated=identity == "authenticated",
                    capture_bytes=capture_bytes,
                )
            )
            result = await self._response_details(session, response, url)
            result["capture_limit_bytes"] = capture_bytes
            result["request_authentication"] = {
                "identity": identity,
                "account_label": session.account_label
                if identity == "authenticated"
                else "anonymous",
                "role_label": session.role_label if identity == "authenticated" else "",
                "role_label_verified": False,
                "authentication_verified": None,
                "verification_state": "unverified",
                "transport": "native_chromium"
                if identity == "authenticated"
                else "isolated_http_client",
                "cookie_names": [c["name"] for c in delivered_cookies],
                "header_names": sorted(headers) if identity == "authenticated" else [],
                "values_exported": False,
            }
            return self._capture(
                sid,
                "get" if method == "GET" else "request",
                await self._sanitize(session, path, browser_optional=True),
                method,
                await self._sanitize(session, body, browser_optional=True) if body else None,
                identity,
                result,
                recheck_of,
            )
        except GatewayError:
            raise
        except Exception as exc:
            raise GatewayError(
                "target_request_failed",
                "Target HTTP request or evidence capture failed. Inspect its receipt; "
                "the request was not automatically replayed.",
                503,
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
                "account_label": self.session(sid).account_label
                if identity == "authenticated"
                else "anonymous",
                "role_label": self.session(sid).role_label if identity == "authenticated" else "",
                "role_label_verified": False,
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
        for key in ("links", "forms", "scripts", "network", "network_responses", "headers"):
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
            existing = self.cleanup_owners.get(sid)
            session = self.sessions.get(sid)
        if existing is not None:
            settled = await self._retire(sid, existing)
            return {
                "closed": settled,
                "state": "closed" if settled else "closing",
                "session_id": sid,
            }
        if session is None:
            self.session(sid)  # Preserve the normal unknown-session error.
        try:
            async with asyncio.timeout(self.queue_timeout):
                await session.lock.acquire()
        except TimeoutError:
            raise GatewayError(
                "server_busy", "Target close queue deadline exceeded.", 429
            ) from None
        try:
            session.closing = True
            session.login_state = "closed"
            session.login_event.set()
            async with self._guard:
                if self.sessions.get(sid) is session:
                    del self.sessions[sid]
                    self._refresh_identity_confirmations()
        finally:
            session.lock.release()
        settled = await self._retire(sid, lambda: self._dispose_session(session))
        return {"closed": settled, "state": "closed" if settled else "closing", "session_id": sid}

    async def close(self):
        self.closing = True
        for task in self.tasks.copy():
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*self.tasks.copy(), return_exceptions=True)
        await asyncio.gather(
            *(self.close_target(sid) for sid in list(self.sessions)), return_exceptions=True
        )
        if self._playwright is not None:
            async with asyncio.timeout(self.close_timeout):
                await self._playwright.stop()
            self._playwright = None
        if self.retiring:
            _, pending = await asyncio.wait(set(self.retiring.values()), timeout=self.close_timeout)
            if pending:
                raise RuntimeError("Target cleanup is still owned; driver shutdown did not settle.")
        self.audit.close()
