from app.web_audit.coverage import extend, report
from app.web_audit.recipes import compile_plan
from app.web_audit.runner import AuditRunner
from app.web_audit.surface import observe
from tests.unit.test_web_audit_runner import Browser


async def test_unobserved_assets_and_new_features_cannot_disappear_from_coverage(tmp_path):
    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start()
        await runner.step()
        first = report(runner.queue)
        assert not first["complete"] and first["total_gaps"] > 0
        assert any(g["state"] == "identity_prerequisite" for g in first["gaps"])
        assert any(g["state"] == "unmapped" for g in first["gaps"])
        before = set(compile_plan(runner.queue)["required_task_ids"])
        new = await browser.action("a", "get", "/graphql")
        observe(runner.queue, new["evidence_id"])
        after = set(compile_plan(runner.queue)["required_task_ids"])
        assert len(after) > len(before)
        used = runner.queue.run()["value"]["used"]["request_budget"]
        extend(runner.queue, {"request_budget": 10})
        assert runner.queue.run()["value"]["used"]["request_budget"] == used
    finally:
        browser.audit.close()


async def test_queue_capacity_preserves_a_reportable_gap(tmp_path, monkeypatch):
    from app.web_audit import queue as queue_module

    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start()
        response = await browser.action("a", "get", "/api/items?id=1")
        observe(runner.queue, response["evidence_id"])
        monkeypatch.setattr(queue_module, "MAX_TASKS", 2)
        result = report(runner.queue)
        assert not result["complete"]
        assert any(g["state"] == "capacity" for g in result["gaps"])
        assert result["required_checks"] >= 3
    finally:
        browser.audit.close()


async def test_existing_declared_checks_and_hypotheses_are_not_silently_ignored(tmp_path):
    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start()
        await runner.step()
        browser.audit.snapshot(
            "a", {"sources": {}, "files": [], "checks": [{"id": "prior-custom-check"}]}
        )
        browser.audit.finding(
            "a", "prior-hypothesis", 0, {"status": "hypothesis", "claim": "Unresolved observation"}
        )
        result = report(runner.queue)
        assert "prior-hypothesis" in result["unresolved_findings"]
        assert any(g.get("check_id") == "prior-custom-check" for g in result["gaps"])
        assert not result["complete"]
    finally:
        browser.audit.close()
