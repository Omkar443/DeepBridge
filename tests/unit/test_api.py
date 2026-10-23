import asyncio
import socket
import threading

import httpx
import pytest
import uvicorn
from openai import AsyncOpenAI

from app.config import Settings
from app.main import create_app
from tests.fakes import fake_lifespan

BODY = {"model": "deepseek-ui", "messages": [{"role": "user", "content": "PONG"}]}


@pytest.fixture
async def client():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            yield client, app


async def test_nonstream_and_sse(client):
    client, app = client
    response = await client.post("/v1/chat/completions", json=BODY)
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "PONG"
    response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text.endswith("data: [DONE]\n\n")
    assert '"content":"PO"' in response.text
    assert app.state.scheduler.outstanding == 0
    assert app.state.metrics.successful == 2


async def test_health_ready_models_stats(client):
    client, _ = client
    assert (await client.get("/health")).json() == {"alive": True}
    assert (await client.get("/ready")).status_code == 200
    assert (await client.get("/v1/models")).json()["data"][0]["id"] == "deepseek-ui"
    assert (await client.get("/internal/stats")).json()["workers"]["ready"] == 1


async def test_validation_does_not_echo_input(client):
    client, _ = client
    response = await client.post("/v1/chat/completions", json={**BODY, "tools": ["private"]})
    assert response.status_code == 400
    assert "private" not in response.text


async def test_conversation_continuation_and_stateless_isolation(client):
    client, app = client
    await client.post("/v1/chat/completions", json={**BODY, "conversation_id": "coder"})
    await client.post("/v1/chat/completions", json={**BODY, "conversation_id": "coder"})
    worker = app.state.pool.workers[0]
    assert worker.prepared == [("coder", False), ("coder", True)]
    assert worker.prompts[-1] == "[User]\nPONG"
    await client.post("/v1/chat/completions", json=BODY)
    await client.post("/v1/chat/completions", json={**BODY, "conversation_id": "coder"})
    assert worker.prepared[-1] == ("coder", False)
    assert "[Assistant]\nPONG" in worker.prompts[-1]


@pytest.mark.parametrize("failure,status", [("early", 401), ("late", 200)])
async def test_stream_error_before_and_after_headers(failure, status):
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings, failure))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
    assert response.status_code == status
    assert "[DONE]" not in response.text
    assert app.state.pool.workers[0].aborted
    assert app.state.pool.available.empty()


async def test_local_key_protects_stats_and_api():
    settings = Settings(_env_file=None, local_api_key="private-local-key")
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            assert (await client.get("/health")).status_code == 200
            assert (await client.get("/internal/stats")).status_code == 401
            assert (await client.get("/internal/diagnostics")).status_code == 401
            diagnostic = await client.get(
                "/internal/diagnostics", headers={"Authorization": "Bearer private-local-key"}
            )
            assert diagnostic.status_code == 200
            assert diagnostic.json()["workers"][0]["state"] == "ready"
            assert "private-local-key" not in diagnostic.text
            response = await client.get(
                "/v1/models", headers={"Authorization": "Bearer private-local-key"}
            )
            assert response.status_code == 200


async def test_official_openai_client_over_real_local_socket():
    settings = Settings(_env_file=None, browser_workers=2)
    app = create_app(settings, fake_lifespan(settings))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    event = threading.Event()

    class Server(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            event.set()

    server = Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=lambda: asyncio.run(server.serve(sockets=[sock])), daemon=True)
    thread.start()
    assert await asyncio.to_thread(event.wait, 5)
    try:
        async with AsyncOpenAI(
            base_url=f"http://127.0.0.1:{port}/v1", api_key="local", max_retries=0
        ) as client:
            response = await client.chat.completions.create(**BODY)
            assert response.choices[0].message.content == "PONG"
            stream = await client.chat.completions.create(**BODY, stream=True)
            parts = [chunk.choices[0].delta.content or "" async for chunk in stream]
            assert "".join(parts) == "PONG"
            results = await asyncio.gather(
                *(
                    client.chat.completions.create(**BODY, extra_body={"conversation_id": name})
                    for name in ["coder", "reviewer"]
                )
            )
            assert all(r.choices[0].message.content == "PONG" for r in results)
    finally:
        server.should_exit = True
        await asyncio.to_thread(thread.join, 5)
        sock.close()
    assert not thread.is_alive()
