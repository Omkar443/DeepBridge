"""Owned target teardown: bounded callers, retained profile ownership until settled."""

import asyncio
import logging


class TargetCleanup:
    async def _retire(self, sid, dispose):
        task = self.retiring.get(sid)
        if task is None or task.done():
            self.cleanup_owners[sid] = dispose
            task = asyncio.create_task(dispose(), name="target-cleanup")
            self.retiring[sid] = task

            def finished(done):
                if self.retiring.get(sid) is not done:
                    return
                error = None if done.cancelled() else done.exception()
                if done.cancelled() or error is not None:
                    logging.getLogger("gateway").warning(
                        "target_cleanup_pending",
                        extra={"fields": {"error_type": type(error).__name__}},
                    )
                    return  # Keep this profile quarantined and its owner reachable.
                self.retiring.pop(sid, None)
                self.cleanup_owners.pop(sid, None)

            task.add_done_callback(finished)
        try:
            await asyncio.wait_for(asyncio.shield(task), self.close_timeout)
            return True
        except (TimeoutError, Exception):
            return False

    async def _dispose_session(self, session):
        tasks = [proposal["task"] for proposal in session.proposals.values()]
        if session.login_task is not None:
            tasks.append(session.login_task)
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        try:
            # Teardown owns this context even if the caller's wait expires.
            # The ordinary repair helper intentionally swallows close timeouts;
            # retirement must retain the resource instead of dropping it.
            research = session.research_context
            if research is not None:
                await research.close()
                session.research_context = None
            await self._close_research(session)
        finally:
            await session.context.close()
