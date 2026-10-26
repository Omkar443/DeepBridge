from app.web_audit.runner import AuditRunner
from tests.unit.test_web_audit_runner import Browser


async def test_http_fallback_cannot_close_a_rendered_browser_obligation(tmp_path):
    browser = Browser(tmp_path)
    runner = AuditRunner(browser, "a")
    try:
        runner.queue.start()
        run = runner.queue.run()
        runner.queue.save(
            "web_run",
            "current",
            run["revision"],
            {
                **run["value"],
                "identities": {**run["value"]["identities"], "account-a": {"session_id": "a"}},
            },
        )
        task = runner.queue.add("mapping", "render", "/", identity="account-a")

        async def fallback(sid, *args, **kwargs):
            eid = browser.audit.capture(
                sid,
                {
                    "operation": "page",
                    "method": "GET",
                    "path": "/",
                    "identity": "authenticated",
                    "response": {
                        "status": 200,
                        "body": "SPA shell",
                        "page_available": False,
                        "fallback": "http",
                        "complete": True,
                    },
                },
            )
            return {"evidence_id": eid}

        browser.action = fallback
        result = await runner.execute(runner.queue.claim(task["id"]))
        assert result["state"] == "blocked"
        assert result["reason"] == "rendering_fallback_requires_browser_validation"
        assert result["mapping"]
    finally:
        browser.audit.close()
