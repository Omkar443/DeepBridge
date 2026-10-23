import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from app.browser.states import SubmissionState
from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.protocol.harness import parse_response
from app.protocol.schemas import ChatRequest
from tests.fakes import fake_lifespan

BODY = {"model": "deepseek-ui", "messages": [{"role": "user", "content": "PONG"}]}
TOOL = {
    "type": "function",
    "function": {
        "name": "read",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
}


@asynccontextmanager
async def client_for(**options):
    settings = Settings(_env_file=None, **options)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            yield client, app


async def test_full_drive_rejects_before_browser_submission_and_recovers(monkeypatch):
    from app import storage

    async with client_for() as (client, app):
        worker = app.state.pool.workers[0]
        monkeypatch.setattr(storage.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
        response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert response.status_code == 507
        assert response.json()["error"]["code"] == "insufficient_storage"
        assert not worker.prompts and not worker.prepared
        assert app.state.metrics.total == 0
        ready = await client.get("/ready")
        assert ready.status_code == 503
        assert ready.json()["disk_free_mib"] == 0
        assert ready.json()["error"] == "insufficient_storage"
        monkeypatch.setattr(
            storage.shutil, "disk_usage", lambda _: SimpleNamespace(free=1024 * 1024 * 512)
        )
        assert (await client.get("/ready")).json()["ready"] is True
        assert (await client.post("/v1/chat/completions", json=BODY)).status_code == 200


async def test_unreadable_storage_fails_closed_before_browser_use(monkeypatch):
    from app import storage

    def unreadable(_path):
        raise OSError("I/O error")

    monkeypatch.setattr(storage.shutil, "disk_usage", unreadable)
    async with client_for() as (client, app):
        response = await client.post("/v1/chat/completions", json=BODY)
        assert response.status_code == 507
        assert not app.state.pool.workers[0].prompts
        assert (await client.get("/ready")).json()["disk_free_mib"] is None


@pytest.mark.parametrize("path", ["/chat/completions", "/v1/chat/completions"])
async def test_stateless_requests_never_import_previous_history(path):
    async with client_for() as (client, app):
        first = await client.post(
            path, json={**BODY, "messages": [{"role": "user", "content": "SECRET_A"}]}
        )
        second = await client.post(path, json=BODY)
        worker = app.state.pool.workers[0]
        assert first.status_code == second.status_code == 200
        assert second.headers["x-seekbridge-context"] == "stateless"
        assert "SECRET_A" not in worker.prompts[-1]
        assert worker.prepared == [(None, False), (None, False)]
        assert not app.state.service.store.data
        assert (await client.get("/models")).status_code == 200


async def test_chunked_and_declared_oversized_requests_fail_before_browser_admission():
    async with client_for(max_request_bytes=1024) as (client, app):
        response = await client.post("/chat/completions", content=b"x" * 2048)
        assert response.status_code == 413

        async def chunks():
            yield b"a" * 800
            yield b"b" * 800

        response = await client.post("/chat/completions", content=chunks())
        assert response.status_code == 413
        assert app.state.metrics.total == 0
        assert app.state.pool.available.qsize() == 1


async def test_tool_schema_prompt_limit_does_not_quarantine_healthy_worker():
    async with client_for(max_prompt_chars=100) as (client, app):
        response = await client.post(
            "/chat/completions", json={**BODY, "model": "deepseek-ui-harness", "tools": [TOOL]}
        )
        assert response.status_code == 400
        error = response.json()["error"]
        assert error["type"] == "invalid_request_error"
        assert error["code"] == "context_length_exceeded"
        assert "Prompt is too long" in error["message"]
        assert "100 characters" in error["message"]
        assert app.state.metrics.total == 0
        assert app.state.pool.available.qsize() == 1


@pytest.mark.parametrize("stream", [False, True])
async def test_oversized_history_reports_context_overflow_without_submission(stream):
    async with client_for(max_prompt_chars=100) as (client, app):
        response = await client.post(
            "/chat/completions",
            json={
                **BODY,
                "stream": stream,
                "messages": [
                    {"role": "user", "content": "PRIVATE_OLD_HISTORY" * 20},
                    {"role": "assistant", "content": "Earlier response"},
                    {"role": "user", "content": "test"},
                ],
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "context_length_exceeded"
        assert "PRIVATE_OLD_HISTORY" not in response.text
        assert "Compact the conversation" in response.text
        assert app.state.metrics.total == 0
        worker = app.state.pool.workers[0]
        assert not worker.prepared and not worker.prompts


async def test_http_admission_limit_preserves_health_and_releases_after_completion():
    async with client_for(max_http_requests=1) as (client, app):
        started, release = asyncio.Event(), asyncio.Event()
        worker = app.state.pool.workers[0]

        async def generate(_prompt, **_kwargs):
            started.set()
            await release.wait()
            yield "PONG"
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        first = asyncio.create_task(client.post("/chat/completions", json=BODY))
        try:
            await asyncio.wait_for(started.wait(), 2)
            second = await client.post("/chat/completions", json=BODY)
            assert second.status_code == 429
            assert (await client.get("/health")).status_code == 200
        finally:
            release.set()
            assert (await first).status_code == 200
        assert (await client.post("/chat/completions", json=BODY)).status_code == 200


async def test_unknown_field_names_and_values_are_not_reflected():
    async with client_for() as (client, _):
        response = await client.post(
            "/chat/completions", json={**BODY, "PRIVATE_UNKNOWN_KEY": "PRIVATE_VALUE"}
        )
        assert response.status_code == 400
        assert "PRIVATE" not in response.text
        assert response.headers["x-request-id"]


async def test_invalid_authentication_has_request_id_and_sanitized_error():
    async with client_for(local_api_key="LOCAL_SECRET") as (client, _):
        response = await client.post("/chat/completions", json=BODY)
        assert response.status_code == 401
        assert response.headers["x-request-id"]
        assert "LOCAL_SECRET" not in response.text


async def test_slow_incomplete_upload_times_out_before_admission():
    async with client_for(request_body_timeout_seconds=0.01) as (_, app):
        messages = asyncio.Queue()
        await messages.put({"type": "http.request", "body": b"{", "more_body": True})
        sent = []

        async def send(message):
            sent.append(message)

        await app(
            {
                "type": "http",
                "asgi": {"version": "3.0"},
                "method": "POST",
                "path": "/chat/completions",
                "headers": [],
                "query_string": b"",
                "scheme": "http",
                "server": ("localhost", 1),
                "client": ("localhost", 2),
            },
            messages.get,
            send,
        )
        assert sent[0]["status"] == 408
        assert app.state.metrics.total == 0


@pytest.mark.parametrize(
    "text",
    [
        '{"content":"a","content":"b","tool_calls":[]}',
        '{"content":null,"tool_calls":[{"name":"read","arguments":{"path":NaN}}]}',
        '{"content":null,"tool_calls":[{"name":"read","arguments":{"path":"a","path":"b"}}]}',
    ],
)
def test_ambiguous_or_nonfinite_tool_output_is_rejected(text):
    request = ChatRequest.model_validate({**BODY, "model": "deepseek-ui-harness", "tools": [TOOL]})
    with pytest.raises(GatewayError) as error:
        parse_response(text, request)
    assert error.value.kind == "invalid_tool_response"


def test_duplicate_tool_call_ids_are_rejected():
    call = {"id": "duplicate", "type": "function", "function": {"name": "read", "arguments": "{}"}}
    with pytest.raises(ValidationError, match="Duplicate tool call IDs"):
        ChatRequest.model_validate(
            {
                "model": "deepseek-ui-harness",
                "messages": [
                    {"role": "assistant", "content": None, "tool_calls": [call, call]},
                    {"role": "tool", "tool_call_id": "duplicate", "content": "result"},
                ],
            }
        )


def test_unresolvable_local_schema_reference_is_sanitized():
    request = ChatRequest.model_validate(
        {
            **BODY,
            "model": "deepseek-ui-harness",
            "tools": [
                {
                    "type": "function",
                    "function": {"name": "read", "parameters": {"$ref": "#/$defs/absent"}},
                }
            ],
        }
    )
    with pytest.raises(GatewayError) as error:
        parse_response(
            json.dumps({"content": None, "tool_calls": [{"name": "read", "arguments": {}}]}),
            request,
        )
    assert error.value.status == 502
