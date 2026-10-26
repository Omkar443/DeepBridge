import json

import pytest

from app.errors import GatewayError
from app.web_audit.identities import bind_account, bind_object
from app.web_audit.procedures import run_recipe
from app.web_audit.recipes import compile_plan
from app.web_audit.runner import AuditRunner
from app.web_audit.surface import observe
from tests.unit.test_web_audit_runner import Browser


class Accounts(Browser):
    def session(self, sid):
        assert sid in {"a", "b"}
        return self.target

    async def action(self, sid, op, path, **options):
        actor = 1 if sid == "a" else 2
        identity = options.get("identity", "authenticated")
        data = (
            {"id": actor}
            if path == "/me"
            else {
                "id": 123,
                "owner_id": 1,
                "visibility": "private",
                "text": "PRIVATE_OWNED_MARKER_123",
            }
        )
        if "deepbridge-missing-" in path:
            data = {"error": "not found"}
        denied = (
            path != "/me"
            and not getattr(self, "vulnerable", False)
            and (sid == "b" or identity == "anonymous")
        )
        eid = self.audit.capture(
            sid,
            {
                "operation": "get",
                "method": "GET",
                "path": path,
                "identity": identity,
                "response": {
                    "status": 403 if denied else 200,
                    "complete": True,
                    "body": "denied" if denied else json.dumps(data),
                    "content_type": "application/json",
                },
            },
        )
        self.calls.append((sid, path, identity))
        return {"evidence_id": eid}


async def prepare(browser):
    runner = AuditRunner(browser, "a")
    queue = runner.queue
    queue.start()
    for sid, name in (("a", "account-a"), ("b", "account-b")):
        proof = await browser.action(sid, "get", "/me")
        bind_account(
            queue,
            browser,
            {
                "name": name,
                "source_session_id": sid,
                "evidence_id": proof["evidence_id"],
                "subject_pointer": "/id",
            },
        )
    owned = await browser.action("a", "get", "/api/items/123")
    bind_object(
        queue,
        {
            "name": "owned-item",
            "owner": "account-a",
            "evidence_id": owned["evidence_id"],
            "marker": "PRIVATE_OWNED_MARKER_123",
            "owner_pointer": "/owner_id",
            "privacy_pointer": "/visibility",
        },
    )
    observe(queue, owned["evidence_id"])
    plan = compile_plan(queue)
    task = next(
        queue.audit.read("a", "web_task", tid)
        for tid in plan["required_task_ids"]
        if queue.audit.read("a", "web_task", tid)["value"]["details"]["recipe_id"]
        == "object-isolation"
    )
    return runner, task


@pytest.mark.parametrize("vulnerable", [False, True])
async def test_real_identity_matrix_creates_candidates_only_for_private_marker_leak(
    tmp_path, vulnerable
):
    browser = Accounts(tmp_path)
    browser.vulnerable = vulnerable
    try:
        runner, task = await prepare(browser)
        claimed = runner.queue.claim(task["id"])
        result = await run_recipe(runner, claimed)
        assert result["identity_matrix_executed"]
        assert bool(result["candidate_ids"]) is vulnerable
        assert not result["finding_created"]
        assert all(
            r["value"]["state"] == "hypothesis" for r in browser.audit.records("a", "web_candidate")
        )
    finally:
        browser.audit.close()


async def test_same_account_cannot_be_used_as_second_identity(tmp_path):
    browser = Accounts(tmp_path)
    try:
        runner = AuditRunner(browser, "a")
        runner.queue.start()
        proof = await browser.action("a", "get", "/me")
        record = {
            "source_session_id": "a",
            "evidence_id": proof["evidence_id"],
            "subject_pointer": "/id",
        }
        bind_account(runner.queue, browser, {**record, "name": "account-a"})
        with pytest.raises(GatewayError, match="same account"):
            bind_account(runner.queue, browser, {**record, "name": "account-b"})
    finally:
        browser.audit.close()
