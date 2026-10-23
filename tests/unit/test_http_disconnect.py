import asyncio
import json

import pytest

from app.config import Settings
from app.main import create_app
from tests.fakes import fake_lifespan


@pytest.mark.parametrize("stream", [False, True])
async def test_disconnect_before_first_content_aborts_worker(stream):
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        started = asyncio.Event()

        async def generate(_prompt, *, deadline=None, json_envelope=False, before_submit=None):
            if before_submit is not None:
                await before_submit()
            started.set()
            await asyncio.Event().wait()
            yield "unreachable"

        worker.generate = generate
        receive_queue = asyncio.Queue()
        await receive_queue.put(
            {
                "type": "http.request",
                "more_body": False,
                "body": json.dumps(
                    {
                        "model": "deepseek-ui",
                        "stream": stream,
                        "messages": [{"role": "user", "content": "x"}],
                    }
                ).encode(),
            }
        )
        sent = []

        async def send(message):
            sent.append(message)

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
        task = asyncio.create_task(app(scope, receive_queue.get, send))
        await asyncio.wait_for(started.wait(), 1)
        await receive_queue.put({"type": "http.disconnect"})
        await asyncio.wait_for(task, 1)
        assert worker.aborted
        assert app.state.scheduler.outstanding == 0
        assert not app.state.service.tasks


@pytest.mark.parametrize("during_heartbeat", [False, True])
async def test_disconnect_during_stream_aborts_worker(during_heartbeat):
    settings = Settings(_env_file=None, stream_heartbeat_seconds=0.01)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(_prompt, *, deadline=None, json_envelope=False, before_submit=None):
            if before_submit is not None:
                await before_submit()
            yield "PO"
            await asyncio.Event().wait()

        worker.generate = generate
        receive_queue = asyncio.Queue()
        await receive_queue.put(
            {
                "type": "http.request",
                "more_body": False,
                "body": json.dumps(
                    {
                        "model": "deepseek-ui",
                        "stream": True,
                        "messages": [{"role": "user", "content": "x"}],
                    }
                ).encode(),
            }
        )
        first_sent = asyncio.Event()

        async def send(message):
            trigger = b": keep-alive" if during_heartbeat else b'"content":"PO"'
            if trigger in message.get("body", b""):
                first_sent.set()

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
        task = asyncio.create_task(app(scope, receive_queue.get, send))
        await asyncio.wait_for(first_sent.wait(), 1)
        await receive_queue.put({"type": "http.disconnect"})
        await asyncio.wait_for(task, 1)
        assert worker.aborted
        assert app.state.pool.available.empty()
        assert app.state.scheduler.outstanding == 0
