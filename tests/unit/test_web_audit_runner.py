import asyncio

import pytest

from app.target_audit import AuditStore
from app.web_audit.runner import AuditRunner
from tests.unit.test_web_audit_queue import session


class Browser:
    def __init__(self, root):
        self.audit = AuditStore(root)
        self.target = session()
        self.target.secret_values = []
        self.calls = []

    def session(self, sid):
        assert sid == "a"
        return self.target

    async def _sanitize(self, target, text, **kwargs):
        return text

    async def action(self, sid, op, path, **options):
        self.calls.append((op, path))
        eid = self.audit.capture(
            sid,
            {
                "operation": "get",
                "method": "GET",
                "path": path,
                "identity": "anonymous",
                "response": {
                    "status": 200,
                    "complete": True,
                    "body": '<a href="/api/item?id=1">item</a>' if path == "/" else "{}",
                },
            },
        )
        return {"evidence_id": eid}


async def test_bounded_dispatch_and_search_failure_leave_resumable_work(tmp_path):
    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start()
        result = await runner.step(1)
        assert len(browser.calls) == 1
        assert result["progress"]["counts"]["reviewed"] == 1
        while runner.queue.next() and runner.queue.next()["value"]["kind"] != "search":
            await runner.step(1)
        await runner.step(1)
        assert runner.queue.status()["counts"]["blocked"] >= 1
        assert runner.queue.next() is not None
    finally:
        browser.audit.close()


async def test_cancellation_preserves_claim_and_never_replays(tmp_path):
    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    runner.queue.start()

    async def cancelled(*args, **kwargs):
        raise asyncio.CancelledError()

    browser.action = cancelled
    try:
        with pytest.raises(asyncio.CancelledError):
            await runner.step()
        assert runner.queue.status()["counts"] == {"uncertain": 1}
        assert (await runner.step())["results"] == []
    finally:
        browser.audit.close()
