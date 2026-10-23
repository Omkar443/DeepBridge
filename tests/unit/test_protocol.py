import json

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.deepseek.delta import DeltaAccumulator
from app.errors import GatewayError
from app.protocol.message_adapter import serialize_messages
from app.protocol.openai import chunk, completion
from app.protocol.schemas import ChatRequest, Message
from app.protocol.sse import encode_sse


def test_transcript_preserves_whitespace():
    messages = [
        Message(role="system", content="Be exact."),
        Message(role="user", content="```py\nx = 1\n```\n"),
    ]
    assert (
        serialize_messages(messages)
        == "[System Instructions]\nBe exact.\n\n[User]\n```py\nx = 1\n```\n"
    )


def test_delta_duplicates_shrinks_and_code():
    acc = DeltaAccumulator()
    assert acc.update("```py\n") == "```py\n"
    assert acc.update("```py\n") == ""
    assert acc.update("") == ""
    assert acc.update("```py\nx=1\n```\n") == "x=1\n```\n"
    assert acc.update(acc.text, final=True) == ""


@pytest.mark.parametrize("current,final", [("Hallo", False), ("He", True)])
def test_delta_conflict_is_explicit(current, final):
    acc = DeltaAccumulator()
    acc.update("Hello")
    with pytest.raises(GatewayError, match="rewrote"):
        acc.update(current, final=final)


@pytest.mark.parametrize(
    "fields",
    [
        {"messages": []},
        {"messages": [{"role": "tool", "content": "x"}]},
        {"messages": [{"role": "user", "content": [{"type": "image_url"}]}]},
        {"messages": [{"role": "assistant", "content": "x"}]},
        {"messages": [{"role": "user", "content": "x"}], "tools": []},
        {"messages": [{"role": "user", "content": "x"}], "temperature": 0.5},
        {"messages": [{"role": "user", "content": "x"}], "n": 2},
        {"messages": [{"role": "user", "content": "x"}], "conversation_id": "a/b"},
    ],
)
def test_unsupported_fields(fields):
    with pytest.raises(ValidationError):
        ChatRequest.model_validate(fields)


def test_request_and_error_format():
    assert ChatRequest(messages=[Message(role="user", content="hello")]).model == "deepseek-ui"
    assert GatewayError("server_busy", "busy", 429).payload()["error"]["type"] == "server_busy"


def test_sse_unicode_and_no_usage():
    data = chunk("id", 1, {"content": "é\n```\n"})
    assert json.loads(encode_sse(data)[6:].strip()) == data
    assert encode_sse("[DONE]") == "data: [DONE]\n\n"
    assert "usage" not in completion("id", 1, "hello")


@pytest.mark.parametrize(
    "fields",
    [
        {"browser_workers": 0},
        {"browser_workers": 1, "min_ready_workers": 2},
        {"response_stable_ms": -1},
        {"max_pending_requests": -1},
        {"generation_timeout_seconds": 0},
        {"deepseek_url": "http://evil.test"},
        {"log_level": "invalid"},
    ],
)
def test_settings_validation(fields):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **fields)
