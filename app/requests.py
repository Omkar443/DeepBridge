"""Owned request tasks drain before their browser/storage dependencies close."""

import asyncio
import logging

from app.errors import GatewayError


async def drain_tasks(tasks, drained, budget):
    try:
        await asyncio.wait_for(drained.wait(), budget)
        return
    except TimeoutError:
        pass
    pending = {task for task in tasks if not task.done() and task is not asyncio.current_task()}
    for task in pending:
        if not task.cancelling():
            task.cancel()
    if pending:
        # Observer teardown and generation abort each have a shutdown budget.
        _, pending = await asyncio.wait(pending, timeout=2 * budget + 2)
    if pending:
        logging.getLogger("gateway").error(
            "shutdown_cleanup_incomplete", extra={"fields": {"pending_tasks": len(pending)}}
        )
        raise RuntimeError("Request cleanup did not settle; dependencies remain owned.")


class RequestLifecycle:
    def __init__(self):
        self.accepting = True
        self.tasks = set()
        self.drained = asyncio.Event()
        self.drained.set()

    async def run(self, factory):
        if not self.accepting:
            raise GatewayError("server_stopping", "Gateway is shutting down.", 503)
        task = asyncio.current_task()
        self.tasks.add(task)
        self.drained.clear()
        try:
            return await factory()
        finally:
            self.tasks.discard(task)
            if not self.tasks:
                self.drained.set()

    async def shutdown(self, budget):
        self.accepting = False
        await drain_tasks(self.tasks, self.drained, budget)
