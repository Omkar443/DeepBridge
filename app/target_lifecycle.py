"""Bounded infrastructure repair before target dispatch; never a request replay."""

import asyncio
from time import monotonic
from uuid import uuid4

from playwright.async_api import Error as BrowserError
from playwright.async_api import async_playwright

from app.browser.launch import launch_options
from app.errors import GatewayError
from app.target_policy import scoped_url


class TargetLifecycle:
    async def _prepare_target_browser(self, sid, session):
        for attempt in range(2):
            await self._ensure_target_page(sid, session)
            if session.require_resume and session.manual:
                raise GatewayError(
                    "login_required",
                    "The target browser is available. Finish login and Resume before "
                    "authenticated testing. Anonymous HTTP reads remain available.",
                    409,
                )
            try:
                session.manual = False
                await self._ensure_research(session)
                return
            except BrowserError:
                if attempt:
                    raise
                await self._close_research(session)
                # Infrastructure disappeared before any target dispatch. One
                # repair is safe; this is not a retry of a target request.

    async def _launch_target(self, sid):
        async with self._launch_lock:
            if self._playwright is None:
                self._playwright = await async_playwright().start()
            profile = self.profile_root / sid
            profile.mkdir(parents=True, exist_ok=True, mode=0o700)
            context = await self._playwright.chromium.launch_persistent_context(
                str(profile.resolve()),
                headless=self.headless,
                viewport={"width": 1365, "height": 900},
                service_workers="block",
                accept_downloads=False,
                **({"channel": "chromium"} if self.headless else {}),
                **launch_options(self._playwright),
            )
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                return context, page
            except BaseException:
                await context.close()
                raise

    @staticmethod
    def _watch_target_page(session, page):
        def crashed(_page):
            if session.page is page:
                session.page_crashed = True

        page.on("crash", crashed)

        def navigation_failed(request):
            if (
                session.page is page
                and request.is_navigation_request()
                and request.frame == page.main_frame
                and request.failure != "net::ERR_ABORTED"
            ):
                session.human_navigation_failed = True

        def navigation_finished(request):
            if (
                session.page is page
                and request.is_navigation_request()
                and request.frame == page.main_frame
            ):
                session.human_navigation_failed = False

        page.on("requestfailed", navigation_failed)
        page.on("requestfinished", navigation_finished)

    async def _install_target_controls(self, session):
        context = session.context

        def closed(_context):
            if session.context is context:
                session.context_closed = True

        context.on("close", closed)
        self._watch_target_page(session, session.page)

        async def remember_auth(request):
            if session.context is context:
                self._learn_application_dependency(session, request)
            if session.context is context and self._on_target(session, request.url):
                try:
                    headers = await request.all_headers()
                except BrowserError:
                    return
                if session.context is context:
                    session.auth_headers.update(
                        {k: v for k, v in headers.items() if k in self.local_auth_headers}
                    )

        context.on("request", remember_auth)

        async def websocket(socket):
            # Human-owned context; testing uses a separate guarded context.
            socket.connect_to_server()

        await context.route_web_socket("**/*", websocket)
        try:
            session.user_agent = await session.page.evaluate("navigator.userAgent")
        except BrowserError:
            pass

    async def _ensure_target_page(self, sid, session):
        """Called under the session lock, exclusively before target dispatch."""
        if not session.context_closed and not session.page_crashed and not session.page.is_closed():
            if session.human_navigation_failed and monotonic() >= session.document_repair_after:
                session.document_repair_after = monotonic() + 15
                session.recovery_attempts += 1
                await self._restore_login_page(session)
                session.last_recovery = (
                    "human_navigation_still_unavailable"
                    if session.human_navigation_failed
                    else "restored_human_document"
                )
            return
        if monotonic() < session.recovery_after:
            raise GatewayError(
                "browser_recovery_failed",
                "Target browser repair is cooling down after a failed launch. "
                "Anonymous HTTP reads remain available; preserve pending work.",
                503,
            )
        session.recovery_attempts += 1
        replacement = None
        try:
            if not session.context_closed:
                try:
                    old = session.page
                    candidates = [
                        page
                        for page in session.context.pages
                        if page is not old
                        and not page.is_closed()
                        and (session.manual or self._on_target(session, page.url))
                    ]
                    session.page = candidates[0] if candidates else await session.context.new_page()
                    session.page_crashed = False
                    session.human_navigation_failed = False
                    self._watch_target_page(session, session.page)
                    session.last_recovery = "adopted_tab" if candidates else "reopened_tab"
                    if not candidates or session.page.url == "about:blank":
                        await self._restore_login_page(session)
                    if not old.is_closed():
                        await old.close()
                    return
                except BrowserError:
                    # A dead context cannot create a page. Repair its persistent
                    # profile below, retaining the same target, scope and session.
                    pass
            try:
                await self._close_research(session)
                async with asyncio.timeout(5):
                    await session.context.close()
            except BrowserError:
                pass  # The old browser/driver may already be disconnected.
            for proposal in session.proposals.values():
                proposal["task"].cancel()
            session.proposals.clear()
            if session.login_task and not session.login_task.done():
                session.login_task.cancel()
            session.login_event.set()
            session.login_task = None
            session.login_event = asyncio.Event()
            session.login_id = uuid4().hex
            session.login_state = "recovery_required"
            session.manual, session.armed, session.require_resume = True, False, True
            # Keep old values for redaction, but never send stale captured auth
            # headers from a destroyed login context to the rebuilt profile.
            await self._sanitize(session, "", browser_optional=True)
            session.auth_headers.clear()
            session.origin_auth_headers.clear()
            session.context, session.page = await self._launch_target(sid)
            replacement = session.context
            session.context_closed = session.page_crashed = False
            await self._install_target_controls(session)
            session.last_recovery = "reopened_profile"
            await self._restore_login_page(session)
        except asyncio.CancelledError:
            if replacement is not None:
                async with asyncio.timeout(5):
                    await replacement.close()
            raise
        except Exception as exc:
            if replacement is not None:
                session.context_closed = True
                try:
                    async with asyncio.timeout(5):
                        await replacement.close()
                except Exception:
                    pass
            session.recovery_after = monotonic() + 15
            session.last_recovery = "repair_failed"
            raise GatewayError(
                "browser_recovery_failed",
                "Automatic target browser repair did not complete. "
                "No target action was replayed. Anonymous HTTP reads remain available; "
                "a later browser operation can retry after the repair cooldown.",
                503,
            ) from exc

    @staticmethod
    async def _restore_login_page(session):
        for attempt in range(2):
            try:
                await session.page.goto(
                    scoped_url(session.origin, session.login_path),
                    wait_until="domcontentloaded",
                    timeout=15000,
                )
                session.human_navigation_failed = False
                await session.page.bring_to_front()
                return
            except BrowserError as exc:
                # Chromium may still be committing its own chrome-error document
                # after goto rejects. Retry only that proven local transition;
                # never retry a model request or ordinary target/network failure.
                if attempt or "interrupted by another navigation" not in str(exc):
                    return
                await asyncio.sleep(0.15)
