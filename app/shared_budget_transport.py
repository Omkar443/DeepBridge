"""Meter automated research traffic without taking over the human login browser."""

import asyncio

from app.errors import GatewayError


class SharedBudgetTransport:
    def _watch_budget_requests(self, session, context):
        def finished(request, failed=False):
            if self.closing or request not in session.budget_leases:
                return
            task = asyncio.create_task(self._settle_request_budget(session, request, failed))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

        context.on("requestfinished", finished)
        context.on("requestfailed", lambda request: finished(request, True))

    async def _settle_request_budget(self, session, request, failed):
        token = session.budget_leases.pop(request, None)
        if token is None:
            return
        downloaded = None
        try:
            if not failed:
                async with asyncio.timeout(2):
                    size = int((await request.sizes())["responseBodySize"])
                    downloaded = size if size >= 0 else None
        except Exception:
            pass
        finally:
            self.budgets.finish(token, downloaded)

    def _release_budget_leases(self, session):
        for token in session.budget_leases.values():
            self.budgets.finish(token)
        session.budget_leases.clear()

    async def _budgeted_fetch(self, session, fetch, *args, **kwargs):
        kwargs["capture_bytes"] = self.budgets.capture_limit(
            session.origin, kwargs["capture_bytes"]
        )
        try:
            token = self.budgets.reserve(session.origin, kwargs["capture_bytes"])
        except GatewayError:
            session.dispatch_started = session.budget_dispatches > 0
            raise
        response = None
        try:
            session.dispatch_started = True
            session.budget_dispatches += 1
            response = await fetch(*args, **kwargs)
            return response
        finally:
            downloaded = (
                getattr(response, "downloaded_bytes", None) if response is not None else None
            )
            if response is not None and downloaded is None:
                downloaded = len(response.body)
            self.budgets.finish(token, downloaded)
