import asyncio
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Protocol

from app.browser.pool import WorkerPool
from app.browser.states import SubmissionState, WorkerState
from app.browser.worker import BrowserWorker
from app.config import Settings
from app.conversations.locks import ConversationLocks
from app.errors import GatewayError


class Scheduler(Protocol):
    async def acquire(self) -> BrowserWorker: ...
    def release(self, worker: BrowserWorker) -> None: ...


class EmbeddedScheduler:
    def __init__(self, pool: WorkerPool, settings: Settings) -> None:
        self.pool, self.settings = pool, settings
        self.locks = ConversationLocks()
        self.outstanding = self.active = 0
        self.accepting = True

    @property
    def pending(self) -> int:
        return self.outstanding - self.active

    async def acquire(self) -> BrowserWorker:
        return await self.pool.acquire()

    def release(self, worker: BrowserWorker) -> None:
        self.pool.release(worker)

    @asynccontextmanager
    async def lease(
        self,
        conversation_id: str | None,
        timings: dict,
        *,
        deadline: float | None = None,
        before_release=None,
    ):
        # Admission check has no await: atomic within the single asyncio event loop.
        if not self.accepting:
            raise GatewayError("server_stopping", "Gateway is shutting down.")
        can_start = not self.pool.available.empty() and conversation_id not in self.locks.entries
        if not can_start and self.pending >= self.settings.max_pending_requests:
            raise GatewayError(
                "server_busy", "All workers are busy and the request queue is full.", 429
            )
        if self.outstanding >= self.settings.browser_workers + self.settings.max_pending_requests:
            raise GatewayError(
                "server_busy", "All workers are busy and the request queue is full.", 429
            )
        # No pending capacity means both an idle worker AND an uncontended conversation are needed.
        if self.settings.max_pending_requests == 0 and (
            self.pool.available.empty() or conversation_id in self.locks.entries
        ):
            raise GatewayError("server_busy", "No worker is immediately available.", 429)
        self.outstanding += 1
        started = perf_counter()
        worker = None
        try:
            budget = self.settings.worker_acquire_timeout_seconds
            if deadline is not None:
                budget = min(budget, max(0, deadline - perf_counter()))
            async with asyncio.timeout(budget):
                lock_context = self.locks.hold(conversation_id)
                await lock_context.__aenter__()
                try:
                    acquiring = perf_counter()
                    worker = await self.acquire()
                    timings["worker_acquisition_ms"] = (perf_counter() - acquiring) * 1000
                except BaseException:
                    await lock_context.__aexit__(None, None, None)
                    raise
            timings["queue_wait_ms"] = (perf_counter() - started) * 1000
            self.active += 1
            completed = False
            error = None
            try:
                yield worker
                completed = True
            except BaseException as exc:
                error = exc
                # Missing native citations is a post-generation validation
                # failure, not a crashed/incomplete browser submission.
                if (
                    isinstance(exc, GatewayError)
                    and exc.kind == "website_search_sources_missing"
                    and worker.submission == SubmissionState.COMPLETED
                ):
                    completed = True
                if isinstance(exc, GatewayError) and exc.kind == "browser_busy":
                    # A manually started generation is not a damaged worker;
                    # replacing its tab would interrupt the user's response.
                    completed = True
                raise
            finally:
                try:
                    if before_release is not None:
                        await before_release(worker, error)
                finally:
                    self.active -= 1
                    if not completed and worker.submission != SubmissionState.REJECTED:
                        worker.state = WorkerState.RECOVERING
                    self.release(worker)
                    await lock_context.__aexit__(None, None, None)
        except TimeoutError:
            raise GatewayError(
                "worker_acquire_timeout", "Timed out waiting for a browser worker.", 504
            ) from None
        finally:
            self.outstanding -= 1
