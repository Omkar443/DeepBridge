import httpx

from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from tests.fakes import fake_lifespan
from tests.unit.test_web_audit_runner import Browser

SID = "a" * 16


class Target(Browser):
    def session(self, sid):
        if sid != SID:
            raise GatewayError("invalid_request_error", "Unknown target", 404)
        return self.target


async def test_authenticated_api_resumes_and_uses_one_search_lane(tmp_path, monkeypatch):
    target = Target(tmp_path)
    settings = Settings(_env_file=None, local_api_key="FAKE-KEY")
    app = create_app(settings, fake_lifespan(settings))
    calls = []

    async def search(body, request):
        calls.append((body.query, request.headers.get("x-deepbridge-session")))
        return {
            "provider": "synthetic-local",
            "content": "No target request.",
            "sources": [{"url": "https://outside.test/"}],
        }

    monkeypatch.setattr("app.api.search.website_search", search)
    try:
        async with app.router.lifespan_context(app):
            app.state.target_browser = target
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://test"
            ) as client:
                path = "/internal/target-browser/workflow"
                body = {"session_id": SID, "command": "start"}
                assert (await client.post(path, json=body)).status_code == 401
                assert target.audit.read(SID, "web_run", "current") is None
                client.headers["Authorization"] = "Bearer FAKE-KEY"
                first = (await client.post(path, json=body)).json()["run"]["value"]["run_id"]
                assert (await client.post(path, json=body)).json()["run"]["value"][
                    "run_id"
                ] == first
                for _ in range(8):
                    result = await client.post(path, json={**body, "command": "run", "limit": 5})
                    assert result.status_code == 200, result.text
                assert len(calls) == 5 and len({lane for _, lane in calls}) == 1
                assert all(lane == "web-audit:" + first for _, lane in calls)
                assert not any("outside.test" in route for _, route in target.calls)
                assert (
                    await client.post(path, json={**body, "command": "run", "limit": 6})
                ).status_code == 400
                report = (await client.post(path, json={**body, "command": "report"})).json()
                assert not report["complete"] and report["total_gaps"] > 0
                plan = (await client.post(path, json={**body, "command": "plan"})).json()
                assert len(plan["required_task_ids"]) <= 30
                assert plan["required_checks"] >= len(plan["required_task_ids"])
    finally:
        target.audit.close()


async def test_uncertain_transport_failure_is_not_turned_into_retryable_block(tmp_path):
    from app.web_audit.runner import AuditRunner

    target = Target(tmp_path)
    runner = AuditRunner(target, SID)
    runner.queue.start()

    async def lost(sid, operation, path, **kwargs):
        target.audit.begin_action(sid, kwargs["action_id"], "synthetic")
        target.audit.finish_action(sid, kwargs["action_id"], "uncertain", {})
        raise GatewayError("target_unavailable", "Connection lost", 503)

    target.action = lost
    try:
        result = await runner.step()
        assert result["results"][0]["value"]["state"] == "uncertain"
        assert runner.queue.next() is None
    finally:
        target.audit.close()
