import httpx

from app.config import Settings
from app.main import create_app
from app.protocol.prompt import serialized_prompt
from app.protocol.schemas import ChatRequest
from tests.fakes import fake_lifespan


async def test_context_budget_matches_submission_and_never_calls_browser():
    settings = Settings(_env_file=None, local_api_key="PRIVATE", max_prompt_chars=100000)
    app = create_app(settings, fake_lifespan(settings))
    body = {
        "model": "deepseek-ui-harness",
        "messages": [{"role": "user", "content": "Original evidence 🔍 漢字\n" * 6000}],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "read",
                    "description": "Exact original source",
                    "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
                },
            }
        ],
        "max_tokens": 32768,
    }
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            assert (await client.post("/internal/context-budget", json=body)).status_code == 401
            client.headers["Authorization"] = "Bearer PRIVATE"
            response = await client.post("/internal/context-budget", json=body)
            assert response.status_code == 200
            measured = response.json()
            assert measured["transport_timeout_ms"] == 930000
            assert measured["serialized_chars"] == len(serialized_prompt(ChatRequest(**body)))
            assert not measured["fits"]
            assert measured["handoff_chars"] == 100000
            assert measured["remaining_chars"] == 0
            # The same oversized payload is rejected before any browser submission.
            assert (await client.post("/v1/chat/completions", json=body)).status_code == 400


async def test_budget_body_admission_and_tool_pair_validation():
    settings = Settings(_env_file=None, local_api_key="PRIVATE", max_request_bytes=1024)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"Authorization": "Bearer PRIVATE"},
        ) as client:
            response = await client.post(
                "/internal/context-budget",
                json={
                    "model": "deepseek-ui-harness",
                    "messages": [{"role": "tool", "tool_call_id": "unknown", "content": "orphan"}],
                },
            )
            assert response.status_code == 400
            response = await client.post("/internal/context-budget", content="x" * 1025)
            assert response.status_code == 413


async def test_multibyte_context_is_rejected_before_send_without_shortening():
    settings = Settings(_env_file=None, local_api_key="PRIVATE", context_budget_bytes=1024)
    app = create_app(settings, fake_lifespan(settings))
    body = {"model": "deepseek-ui-harness", "messages": [{"role": "user", "content": "漢" * 400}]}
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"Authorization": "Bearer PRIVATE"},
        ) as client:
            measured = (await client.post("/internal/context-budget", json=body)).json()
            assert measured["serialized_chars"] < measured["limit_chars"]
            assert measured["serialized_bytes"] > measured["limit_bytes"]
            assert measured["fits"] is False
            response = await client.post("/v1/chat/completions", json=body)
            assert response.status_code == 400
            assert response.json()["error"]["code"] == "context_length_exceeded"
            assert not app.state.pool.workers[0].prompts
