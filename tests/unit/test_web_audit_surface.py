from app.web_audit.runner import AuditRunner
from app.web_audit.surface import inventory, observe, observed_json
from tests.unit.test_web_audit_runner import Browser


async def test_map_uses_real_observations_without_assuming_ownership(tmp_path):
    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start()
        eid = browser.audit.capture(
            "a",
            {
                "operation": "get",
                "method": "GET",
                "path": "/api/orders/123?id=123",
                "identity": "anonymous",
                "response": {
                    "status": 200,
                    "body": '{"id":123,"session_token":"PRIVATE","tenant_id":7}',
                    "content_type": "application/json",
                    "complete": True,
                },
            },
        )
        observe(runner.queue, eid)
        assert observe(runner.queue, eid)["already_ingested"]
        row = inventory(runner.queue)["surfaces"][0]["value"]
        assert row["route"] == "/api/orders/{id}"
        assert row["parameters"] == ["id"] and "objects" in row["features"]
        assert not row["observations"][0]["ownership_verified"]
        assert "PRIVATE" not in str(row)
        assert "session_token" not in observed_json('{"session_token":"PRIVATE"}')[0]
    finally:
        browser.audit.close()
