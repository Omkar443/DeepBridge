import json

from app.web_audit.coverage import report
from app.web_audit.recon import extract
from app.web_audit.runner import AuditRunner
from app.web_audit.surface import observe, observed_json
from tests.unit.test_web_audit_runner import Browser


def test_large_and_deep_json_and_late_array_entries_keep_feature_fields():
    target = {"tenant_id": 7, "webhook_url": "synthetic"}
    deep = target
    for _ in range(6):
        deep = {"nested": deep}
    for body in (
        json.dumps({"padding": "x" * 1048576, **target}),
        json.dumps([{}] * 20 + [target]),
        json.dumps(deep),
    ):
        fields, _, metadata = observed_json(body, metadata=True)
        assert "tenant_id" in fields and "webhook_url" in fields
        assert metadata["complete"]
    items, limited = extract(
        {
            "path": "/app.js",
            "response": {
                "content_type": "application/javascript",
                "body": " " * 1048576 + '"/api/late"',
            },
        }
    )
    assert any(item["url"] == "/api/late" for item in items)
    assert not limited


def test_extraction_limit_is_a_durable_gap_even_when_task_queue_is_full(tmp_path, monkeypatch):
    from app.web_audit import queue as module

    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start({"mode": "anonymous"})
        monkeypatch.setattr(module, "MAX_TASKS", 1)
        body = json.dumps({"field_" + str(i): i for i in range(101)})
        eid = browser.audit.capture(
            "a",
            {
                "operation": "get",
                "path": "/opaque",
                "response": {"status": 200, "complete": True, "body": body},
            },
        )
        mapped = observe(runner.queue, eid)
        assert not mapped["mapping_complete"]
        gap = browser.audit.records("a", "web_gap")[0]["value"]
        assert gap["task_id"] is None and "json_field_limit" in gap["limits"]["limits"]
        output = report(runner.queue)
        assert not output["complete"]
        assert any(g["state"] == "extraction_incomplete" for g in output["gaps"])
        assert browser.audit.evidence("a", eid)["response"]["body"] == body
    finally:
        browser.audit.close()


def test_captured_spa_json_is_mapped_with_identity_provenance_without_replay(tmp_path):
    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start()
        eid = browser.audit.capture(
            "a",
            {
                "operation": "page",
                "path": "/",
                "identity": "authenticated",
                "response": {
                    "status": 200,
                    "complete": True,
                    "body": "<main>SPA</main>",
                    "network_responses": [
                        {
                            "url": "https://example.test/opaque",
                            "method": "POST",
                            "status": 200,
                            "complete": True,
                            "body_complete": True,
                            "body": '{"tenant_id":7,"webhook_url":"synthetic"}',
                        }
                    ],
                },
            },
        )
        mapped = observe(runner.queue, eid)
        assert mapped["network_responses_mapped"] == 1
        surface = next(
            r["value"]
            for r in browser.audit.records("a", "web_surface")
            if r["value"]["method"] == "POST"
        )
        assert "webhook" in surface["features"] and "sharing" in surface["features"]
        assert surface["observations"][0]["identity"] == "authenticated_unbound"
        child = browser.audit.evidence("a", surface["observations"][0]["evidence_id"])
        assert child["parent_evidence_id"] == eid and child["network_response_index"] == 0
        assert browser.calls == []
    finally:
        browser.audit.close()


async def test_full_search_answer_is_stored_before_bounded_views(tmp_path):
    browser = Browser(tmp_path)
    answer = "Original research. " * 5000 + "DECISIVE_TAIL"

    async def search(query):
        return {"content": answer, "sources": [{"url": "https://example.test/"}]}

    runner = AuditRunner(browser, "a", search=search)
    try:
        runner.queue.start()
        task = runner.queue.add("discovery", "search", "synthetic query")
        claimed = runner.queue.claim(task["id"])
        result = await runner.execute(claimed)
        stored = browser.audit.evidence("a", result["evidence_ids"][0])["response"]
        assert stored["body"] == answer and stored["complete"] and not stored["truncated"]
    finally:
        browser.audit.close()


async def test_object_matrix_continues_after_three_bindings_without_claiming_exhaustive_sample(
    tmp_path,
):
    from app.web_audit.procedures import object_matrix
    from app.web_audit.recipes import compile_plan
    from tests.unit.test_web_audit_identities import Accounts, prepare

    browser = Accounts(tmp_path)
    try:
        runner, _ = await prepare(browser)
        original = browser.audit.records("a", "web_object")[0]["value"]
        for name in ("second-binding", "third-binding", "fourth-binding"):
            runner.queue.save("web_object", name, 0, original)
        plan = compile_plan(runner.queue)
        task = next(
            browser.audit.read("a", "web_task", tid)
            for tid in plan["required_task_ids"]
            if browser.audit.read("a", "web_task", tid)["value"]["details"]["recipe_id"]
            == "object-isolation"
        )
        first = await object_matrix(runner, runner.queue.claim(task["id"]))
        assert len(first["tested_bindings"]) == 3 and first["remaining_bindings"] == 1
        assert not first["identity_matrix_complete"]
        continuation = runner.queue.claim(first["next_task_id"])
        last = await runner.execute(continuation)
        assert len(last["tested_bindings"]) == 1 and last["identity_matrix_complete"]
        assert set(first["tested_bindings"]).isdisjoint(last["tested_bindings"])
    finally:
        browser.audit.close()
