import asyncio
import json

import pytest

from app.browser.states import SubmissionState
from app.config import Settings
from app.main import create_app
from app.protocol.content_stream import ContentStream
from tests.fakes import fake_lifespan


@pytest.mark.parametrize("fence", ["", "```json\n", "```\n"])
def test_content_decoder_handles_single_character_chunks_and_json_escapes(fence):
    text = 'Code: "x"\\path\n\t中😀'
    raw = fence + json.dumps({"content": text, "tool_calls": []}, ensure_ascii=True)
    decoder = ContentStream()
    parts = [decoder.feed(char) for char in raw]
    assert "".join(parts) == text == decoder.emitted
    assert decoder.finished
    assert decoder.feed("ignored trailing syntax") == ""


@pytest.mark.parametrize(
    "ending,success",
    [
        ('NG","tool_calls":[]}', True),
        ('NG","tool_calls":[{"name":"unknown","arguments":{}}]}', False),
    ],
)
async def test_harness_text_streams_before_finish_but_invalid_calls_never_execute(ending, success):
    settings = Settings(_env_file=None, harness_stream_final_content=True)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        release, arrived = asyncio.Event(), asyncio.Event()

        async def generate(_prompt, **_kwargs):
            worker.submission = SubmissionState.STREAMING
            yield '{"content":"PO'
            await release.wait()
            yield ending
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        messages = asyncio.Queue()
        await messages.put(
            {
                "type": "http.request",
                "more_body": False,
                "body": json.dumps(
                    {
                        "model": "deepseek-ui-harness",
                        "stream": True,
                        "messages": [{"role": "user", "content": "test"}],
                        "tools": [{"type": "function", "function": {"name": "read"}}],
                    }
                ).encode(),
            }
        )
        sent = []

        async def send(message):
            sent.append(message)
            if b'"content":"PO"' in message.get("body", b""):
                arrived.set()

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
        task = asyncio.create_task(app(scope, messages.get, send))
        try:
            await asyncio.wait_for(arrived.wait(), 2)
            assert not task.done() and worker.submission != SubmissionState.COMPLETED
            assert not any(b'"tool_calls"' in message.get("body", b"") for message in sent)
        finally:
            release.set()
            await asyncio.wait_for(task, 2)
        stream = b"".join(message.get("body", b"") for message in sent)
        assert (b"data: [DONE]" in stream) == success
        assert (b"invalid_tool_response" in stream) != success
        assert b"unknown" not in stream
        assert app.state.metrics.successful == int(success)
        assert app.state.metrics.failed == int(not success)
