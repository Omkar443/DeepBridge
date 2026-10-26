from app.target_audit import AuditStore
from app.web_audit.queue import WorkQueue
from app.web_audit.recon import ingest, permitted, seed
from tests.unit.test_web_audit_queue import session


def test_recon_extracts_and_deduplicates_without_authorizing_discovered_hosts(tmp_path):
    store = AuditStore(tmp_path)
    target = session()
    target.secret_values = ["PRIVATE-TOKEN"]
    queue = WorkQueue(store, "a", target)
    try:
        queue.start()
        seed(queue)
        eid = store.capture(
            "a",
            {
                "operation": "page",
                "path": "/",
                "response": {
                    "html": '<a href="/api/items?id=1">x</a><script src="/app.js"></script>'
                    '<a href="https://other.test/">external</a><a href="/logout">exit</a>',
                    "complete": True,
                },
            },
        )
        assert ingest(queue, eid)["assets"] == 4
        ingest(queue, eid)
        assets = store.records("a", "web_asset")
        assert len(assets) == 4
        assert sum(a["value"]["in_scope"] for a in assets) == 2
        assert not permitted(target, "https://other.test/api")[0]
        assert not permitted(target, "https://example.test/reset")[0]
        assert not any(t["value"]["path"] == "https://other.test/" for t in queue.tasks())
    finally:
        store.close()
