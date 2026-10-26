import asyncio
from collections import Counter

from app.browser.states import WorkerState
from app.browser.worker import BrowserWorker


class WorkerPool:
    def __init__(self) -> None:
        self.workers: list[BrowserWorker] = []
        self.available: asyncio.Queue[BrowserWorker] = asyncio.Queue()
        self.recovery_needed = asyncio.Event()

    def add(self, worker: BrowserWorker) -> None:
        self.workers.append(worker)
        if worker.state == WorkerState.READY:
            self.available.put_nowait(worker)

    async def acquire(self) -> BrowserWorker:
        worker = await self.available.get()
        worker.lease_active = True
        worker.state = WorkerState.BUSY
        return worker

    def release(self, worker: BrowserWorker) -> None:
        worker.lease_active = False
        if worker.state == WorkerState.BUSY:
            worker.state = WorkerState.READY
            self.available.put_nowait(worker)
        elif worker.state in {WorkerState.RECOVERING, WorkerState.FAILED}:
            self.recovery_needed.set()

    def counts(self) -> dict[str, int]:
        counts = Counter(w.state.value for w in self.workers)
        return {state.value: counts[state.value] for state in WorkerState}

    def invalidate(self, worker: BrowserWorker) -> None:
        worker.state = WorkerState.FAILED
        idle = []
        while not self.available.empty():
            candidate = self.available.get_nowait()
            if candidate is not worker:
                idle.append(candidate)
        for candidate in idle:
            self.available.put_nowait(candidate)
        self.recovery_needed.set()
