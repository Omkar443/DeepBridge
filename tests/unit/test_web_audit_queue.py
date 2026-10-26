from types import SimpleNamespace

import pytest

from app.errors import GatewayError
from app.target_audit import AuditStore
from app.web_audit.queue import WorkQueue


def session():
    return SimpleNamespace(
        origin="https://example.test",
        read_paths=("/",),
        application_origins=set(),
        asset_origins=set(),
        application_access=False,
        write_paths=(),
        write_methods=(),
    )


def test_restart_deduplication_claim_conflicts_and_uncertainty(tmp_path):
    store = AuditStore(tmp_path)
    queue = WorkQueue(store, "a", session(), clock=lambda: 10)
    queue.start()
    item = queue.next()
    assert queue.add("discovery", "document", "/", priority=100)["id"] == item["id"]
    claimed = queue.claim(item["id"])
    with pytest.raises(GatewayError):
        queue.claim(item["id"])
    store.close()
    store = AuditStore(tmp_path)
    try:
        queue = WorkQueue(store, "a", session(), clock=lambda: 1000)
        assert queue.start()["expired_leases"] == 1
        assert queue.next() is None  # Never replay expired work.
        queue.finish(item["id"], claimed["value"]["token"], "uncertain", reason="inspect receipt")
        assert not queue.status()["queue_settled"]
        with pytest.raises(GatewayError):
            WorkQueue(store, "other", session()).run()
    finally:
        store.close()


def test_budget_and_scope_changes_fail_closed(tmp_path):
    store = AuditStore(tmp_path)
    try:
        queue = WorkQueue(store, "a", session())
        queue.start({"request_budget": 1})
        queue.consume("request_budget")
        with pytest.raises(GatewayError, match="budget"):
            queue.consume("request_budget")
        queue.session.read_paths = ("/private",)
        with pytest.raises(GatewayError, match="policy changed"):
            queue.next()
    finally:
        store.close()


async def test_request_pacing_reservation_persists_between_runner_instances(tmp_path, monkeypatch):
    import asyncio

    delays = []

    async def sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    store = AuditStore(tmp_path)
    try:
        queue = WorkQueue(store, "a", session(), clock=lambda: 10)
        queue.start({"interval_ms": 200})
        await queue.pace()
        assert queue.run()["value"]["next_request_at"] == 10.2
        restored = WorkQueue(store, "a", session(), clock=lambda: 10)
        await restored.pace()
        assert delays == [pytest.approx(0.2)]
        assert restored.run()["value"]["next_request_at"] > 10.2
    finally:
        store.close()


def test_explicit_fresh_audit_preserves_history_and_cannot_hide_uncertain_work(tmp_path):
    store = AuditStore(tmp_path)
    queue = WorkQueue(store, "a", session())
    try:
        first = queue.start()["run"]["value"]["run_id"]
        task = queue.claim(queue.next()["id"])
        queue.finish(task["id"], task["value"]["token"], "uncertain")
        with pytest.raises(GatewayError):
            queue.new_run()
        # Explicit resolution of a fixture receipt; production uses reconcile/evidence.
        row = queue.audit.read("a", "web_task", task["id"])
        queue.save("web_task", task["id"], row["revision"], {**row["value"], "state": "reviewed"})
        queue.consume("request_budget")
        second = queue.new_run()["run"]["value"]
        assert second["run_id"] != first and second["used"]["request_budget"] == 0
        assert queue.history()["runs"][0]["value"]["run_id"] == first
        assert store.read("a", first + ":web_task", task["id"])
        assert len(queue.tasks()) == 1
    finally:
        store.close()
