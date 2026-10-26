import asyncio
import logging
from contextlib import suppress

from playwright.async_api import BrowserContext, Page, Playwright, Route, async_playwright

from app.browser.launch import launch_options
from app.browser.pool import WorkerPool
from app.browser.states import SubmissionState, WorkerState
from app.browser.worker import BrowserWorker
from app.config import Settings
from app.errors import CONTROL_BLOCKS, GatewayError
from app.observability.metrics import Metrics

PAGE_BLOCKS = CONTROL_BLOCKS | {"ui_not_ready"}


class BrowserManager:
    def __init__(self, settings: Settings, pool: WorkerPool, metrics: Metrics) -> None:
        self.settings, self.pool, self.metrics = settings, pool, metrics
        self.pw: Playwright | None = None
        self.context: BrowserContext | None = None
        self.bootstrap_page: Page | None = None
        self.alive = False
        self.error: str | None = None
        self.task: asyncio.Task | None = None
        self.stopping = asyncio.Event()

    async def start_context(self) -> None:
        s = self.settings
        s.browser_profile_path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.pw is None:
            self.pw = await async_playwright().start()
        self.context = await self.pw.chromium.launch_persistent_context(
            str(s.browser_profile_path.resolve()),
            headless=s.browser_headless and not s.debug_browser,
            chromium_sandbox=True,
            timeout=s.page_ready_timeout_seconds * 1000,
            **launch_options(self.pw, s.browser_channel),
        )

        def context_closed():
            self.alive = False
            self.pool.recovery_needed.set()

        self.context.on("close", context_closed)
        self.context.set_default_timeout(s.page_ready_timeout_seconds * 1000)
        blocked = {
            kind
            for kind, enabled in [
                ("image", s.block_images),
                ("media", s.block_media),
                ("font", s.block_fonts),
            ]
            if enabled
        }
        if blocked:

            async def route(request_route: Route) -> None:
                if request_route.request.resource_type in blocked:
                    await request_route.abort()
                else:
                    await request_route.continue_()

            await self.context.route("**/*", route)
        old_pages = list(self.context.pages)
        # Closing the last headed tab shuts down persistent Chromium on Windows.
        # Create the first worker tab before removing restored/profile startup tabs.
        self.bootstrap_page = await self.context.new_page()
        for page in old_pages:
            await page.close()
        self.alive = True

    async def start(self) -> None:
        try:
            await self.start_context()
            for i in range(self.settings.browser_workers):
                worker = await self.make_worker(f"worker-{i + 1}")
                self.pool.add(worker)
        except Exception as exc:
            self.error = exc.kind if isinstance(exc, GatewayError) else "browser_unavailable"
            logging.getLogger("gateway").warning(
                "browser_start_failed", extra={"fields": {"error_type": self.error}}
            )
        self.task = asyncio.create_task(self.watchdog(), name="browser-watchdog")

    async def make_worker(self, worker_id: str) -> BrowserWorker:
        assert self.context is not None
        page = self.bootstrap_page
        self.bootstrap_page = None
        if page is None or page.is_closed():
            page = await self.context.new_page()
        worker = BrowserWorker(
            worker_id,
            page,
            self.settings,
            on_failure=self.pool.invalidate,
            on_ready=self.pool.recovery_needed.set,
        )
        try:
            await worker.prewarm()
        except Exception as exc:
            worker.state = WorkerState.FAILED
            self.error = exc.kind if isinstance(exc, GatewayError) else "ui_not_ready"
            if self.error in PAGE_BLOCKS:
                worker.block_reason = self.error
        return worker

    async def watchdog(self) -> None:
        while not self.stopping.is_set():
            stopping = asyncio.create_task(self.stopping.wait())
            recovery = asyncio.create_task(self.pool.recovery_needed.wait())
            try:
                await asyncio.wait(
                    {stopping, recovery},
                    timeout=self.settings.watchdog_interval_seconds,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                stopping.cancel()
                recovery.cancel()
                await asyncio.gather(stopping, recovery, return_exceptions=True)
            if self.stopping.is_set():
                return
            self.pool.recovery_needed.clear()
            try:
                if not self.alive:
                    if any(
                        getattr(w, "block_reason", None) in CONTROL_BLOCKS
                        for w in self.pool.workers
                    ):
                        # Closing a blocked browser is not permission to retry its site.
                        continue
                    if any(
                        w.state == WorkerState.BUSY or getattr(w, "lease_active", False)
                        for w in self.pool.workers
                    ):
                        continue
                    if self.context:
                        with suppress(Exception):
                            await self.context.close()
                    while not self.pool.available.empty():
                        self.pool.available.get_nowait()
                    self.pool.workers.clear()
                    await self.start_context()
                while len(self.pool.workers) < self.settings.browser_workers:
                    self.pool.add(await self.make_worker(f"worker-{len(self.pool.workers) + 1}"))
                # Reserve idle pages so watchdog and requests never touch the same page.
                idle = []
                while not self.pool.available.empty():
                    worker = self.pool.available.get_nowait()
                    worker.state = WorkerState.RECOVERING
                    idle.append(worker)
                try:
                    for worker in idle:
                        try:
                            # A known rejected prompt stays on its page for normal
                            # Edit/Send recovery. Account cooldown is enforced by
                            # ChatService; a persistent rejection banner is not a
                            # reason to replace this healthy page.
                            if worker.submission != SubmissionState.REJECTED:
                                await worker.adapter.ensure_ready()
                            worker.state = WorkerState.READY
                        except Exception as exc:
                            worker.state = WorkerState.FAILED
                            if isinstance(exc, GatewayError):
                                self.error = exc.kind
                                if exc.kind in PAGE_BLOCKS:
                                    worker.block_reason = exc.kind
                finally:
                    for worker in idle:
                        if worker.state == WorkerState.READY:
                            self.pool.available.put_nowait(worker)
                for worker in list(self.pool.workers):
                    if getattr(worker, "lease_active", False):
                        continue  # Request cleanup still owns this page, even in recovery state.
                    if worker.state in {WorkerState.FAILED, WorkerState.RECOVERING}:
                        if getattr(worker, "block_reason", None) in PAGE_BLOCKS:
                            self.error = worker.block_reason
                            # Identified login/challenges get DOM inspection only.
                            # An unclassified missing composer may refresh once.
                            try:
                                await worker.adapter.ensure_ready()
                            except Exception as exc:
                                if isinstance(exc, GatewayError) and exc.kind in PAGE_BLOCKS:
                                    worker.block_reason = exc.kind
                                    self.error = exc.kind
                                if worker.block_reason == "ui_not_ready":
                                    # Only an idle, still-open chat with no identified
                                    # login/challenge may be refreshed. A submitted turn
                                    # is never replayed, and this is attempted once.
                                    if worker.page.is_closed():
                                        worker.block_reason = None
                                    elif not getattr(worker, "ui_reload_attempted", False):
                                        worker.ui_reload_attempted = True
                                        try:
                                            await worker.adapter.ensure_idle()
                                            await worker.page.reload(wait_until="domcontentloaded")
                                            await worker.adapter.ensure_ready()
                                        except Exception as refresh_error:
                                            if (
                                                isinstance(refresh_error, GatewayError)
                                                and refresh_error.kind in CONTROL_BLOCKS
                                            ):
                                                worker.block_reason = refresh_error.kind
                                                self.error = refresh_error.kind
                                            continue
                                        worker.block_reason = None
                                        worker.ui_reload_attempted = False
                                        worker.conversation_id = None
                                        worker.state = WorkerState.READY
                                        self.pool.available.put_nowait(worker)
                                continue
                            worker.block_reason = None
                            worker.ui_reload_attempted = False
                            worker.conversation_id = None
                            worker.state = WorkerState.READY
                            self.pool.available.put_nowait(worker)
                            continue
                        # Keep a tab alive during replacement, including single-worker pools.
                        replacement = await self.make_worker(worker.id)
                        with suppress(Exception):
                            await worker.page.close()
                        self.pool.workers[self.pool.workers.index(worker)] = replacement
                        self.metrics.restarts += 1
                        if replacement.state == WorkerState.READY:
                            self.pool.available.put_nowait(replacement)
                if self.pool.available.qsize() >= self.settings.min_ready_workers:
                    self.error = None
            except Exception:
                self.error = "browser_unavailable"

    async def close(self) -> None:
        self.stopping.set()
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
        try:
            if self.context:
                with suppress(Exception):
                    await self.context.close()
        finally:
            if self.pw:
                await self.pw.stop()
            self.alive = False
