import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.protocol.events import ReasoningDelta
from app.protocol.message_adapter import serialize_messages
from app.protocol.schemas import ChatRequest
from tests.fakes import fake_lifespan

BODY = {"model": "deepseek-ui-harness", "messages": [{"role": "user", "content": "test"}]}


@pytest.mark.parametrize("stream", [False, True])
async def test_reasoning_channel_and_replay(stream):
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            yield ReasoningDelta("Check ")
            yield ReasoningDelta("the result.")
            yield "PONG"

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": stream})
            assert response.status_code == 200
            if stream:
                chunks = [
                    json.loads(line[6:])
                    for line in response.text.splitlines()
                    if line.startswith("data: {")
                ]
                deltas = [chunk["choices"][0]["delta"] for chunk in chunks]
                assert (
                    "".join(d.get("reasoning_content", "") for d in deltas) == "Check the result."
                )
                assert "".join(d.get("content", "") for d in deltas) == "PONG"
                assert response.text.endswith("data: [DONE]\n\n")
            else:
                message = response.json()["choices"][0]["message"]
                assert message["content"] == "PONG"
                assert message["reasoning_content"] == "Check the result."
            replay = {
                **BODY,
                "messages": BODY["messages"]
                + [
                    {"role": "assistant", "content": "PONG", "reasoning_content": "PRIVATE-THINK"},
                    {"role": "user", "content": "continue"},
                ],
            }
            response = await client.post("/v1/chat/completions", json=replay)
            assert response.status_code == 200
            assert "PRIVATE-THINK" not in worker.prompts[-1]
            assert "PONG" in worker.prompts[-1] and "continue" in worker.prompts[-1]
        assert not app.state.service.tasks
        assert app.state.scheduler.outstanding == 0


async def test_reasoning_does_not_enter_tool_envelope_parser():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):

        async def generate(_prompt, **_kwargs):
            yield ReasoningDelta('Considering {"invalid": not JSON}')
            yield '{"content":"PONG","tool_calls":[]}'

        app.state.pool.workers[0].generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    **BODY,
                    "stream": True,
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": "read",
                                "parameters": {"type": "object"},
                            },
                        }
                    ],
                },
            )
        assert response.status_code == 200
        assert '"reasoning_content":' in response.text and '"content":"PONG"' in response.text
        assert '"finish_reason":"stop"' in response.text
        assert "[DONE]" in response.text


async def test_reasoning_failure_is_not_success():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):

        async def generate(_prompt, **_kwargs):
            yield ReasoningDelta("Considering the task")
            raise GatewayError("generation_idle_timeout", "Stalled generation.", 504)

        worker = app.state.pool.workers[0]
        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert "generation_idle_timeout" in response.text
        assert "[DONE]" not in response.text and worker.aborted


async def test_reasoning_bound_applies_before_headers():
    settings = Settings(_env_file=None, max_reasoning_chars=5)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):

        async def generate(_prompt, **_kwargs):
            yield ReasoningDelta("123456")

        app.state.pool.workers[0].generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert response.status_code == 502 and "response_too_large" in response.text


def test_large_reasoning_replay_is_not_duplicated_in_ui_context():
    body = ChatRequest.model_validate(
        {
            **BODY,
            "messages": [
                {"role": "assistant", "content": "answer", "reasoning_content": "x" * 200000},
                {"role": "user", "content": "next"},
            ],
        }
    )
    assert serialize_messages(body.messages) == "[Assistant]\nanswer\n\n[User]\nnext"
    with pytest.raises(ValueError, match="Only assistant"):
        ChatRequest.model_validate(
            {
                **BODY,
                "messages": [
                    {"role": "user", "content": "next", "reasoning_content": "x"},
                ],
            }
        )


async def test_heartbeat_preserves_pending_generation_and_incremental_thinking():
    settings = Settings(_env_file=None, stream_heartbeat_seconds=0.01)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        resume = asyncio.Event()
        closed = asyncio.Event()

        async def generate(_prompt, **_kwargs):
            try:
                yield ReasoningDelta("Working")
                await resume.wait()
                yield "PONG"
            finally:
                closed.set()

        app.state.pool.workers[0].generate = generate
        receive = asyncio.Queue()
        await receive.put(
            {
                "type": "http.request",
                "more_body": False,
                "body": json.dumps({**BODY, "stream": True}).encode(),
            }
        )
        sent = []

        async def send(message):
            sent.append(message.get("body", b""))
            if b": keep-alive" in sent[-1]:
                assert not closed.is_set()
                assert any(b'"reasoning_content":"Working"' in b for b in sent)
                assert not any(b'"content":"PONG"' in b for b in sent)
                resume.set()

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/v1/chat/completions",
            "raw_path": b"/v1/chat/completions",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 1234),
            "server": ("127.0.0.1", 8000),
        }
        await asyncio.wait_for(app(scope, receive.get, send), 5)
        assert resume.is_set() and closed.is_set()
        assert b'"content":"PONG"' in b"".join(sent)
        assert b"data: [DONE]" in b"".join(sent)
        assert not app.state.service.tasks and app.state.scheduler.outstanding == 0
