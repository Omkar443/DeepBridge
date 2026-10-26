import pytest

from app.errors import GatewayError
from app.web_audit.procedures import run_recipe
from app.web_audit.verification import assess, verify_object
from tests.unit.test_web_audit_identities import Accounts, prepare


async def test_finding_requires_independent_actor_recheck_and_negative_control(tmp_path):
    browser = Accounts(tmp_path)
    browser.vulnerable = True
    try:
        runner, task = await prepare(browser)
        result = await run_recipe(runner, runner.queue.claim(task["id"]))
        assert len(result["candidate_ids"]) == 2
        candidate = result["candidate_ids"][0]
        verification = next(
            t
            for t in runner.queue.tasks()
            if t["value"]["kind"] == "verify-object"
            and t["value"]["details"]["candidate_id"] == candidate
        )
        checked = await verify_object(runner, runner.queue.claim(verification["id"]))
        assert checked["verified"]
        finding = browser.audit.read("a", "finding", checked["finding_id"])["value"]
        assert finding["status"] == "verified" and finding["counterevidence_ids"]
        recheck = browser.audit.evidence("a", finding["evidence_ids"][-1])
        assert recheck["recheck_of"] == finding["evidence_ids"][0]
    finally:
        browser.audit.close()


async def test_manual_assessment_cannot_bypass_builtin_or_uncertain_checks(tmp_path):
    browser = Accounts(tmp_path)
    try:
        runner, task = await prepare(browser)
        with pytest.raises(GatewayError):
            assess(runner.queue, {"task_id": task["id"], "status": "reviewed"})
    finally:
        browser.audit.close()
