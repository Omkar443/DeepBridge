import json
from contextlib import asynccontextmanager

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

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "echo",
            "description": "Echo text",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        },
    }
]
BODY = {
    "model": "deepseek-ui-harness",
    "messages": [{"role": "user", "content": "Echo PONG"}],
    "tools": TOOLS,
    "max_tokens": 2048,
}
VALID = {"content": None, "tool_calls": [{"name": "echo", "arguments": {"text": "PONG"}}]}


@pytest.mark.parametrize("prefix", ["", "I will call a tool.\n", "```\n"])
def test_dsml_calls_never_become_a_successful_plain_text_answer(prefix):
    with pytest.raises(GatewayError, match="tool contract"):
        parse_response(
            prefix + '<｜｜DSML｜｜ calls><｜｜DSML｜｜ invoke name="echo">'
            '<｜｜DSML｜｜ parameter name="text" string="true">PONG'
            "</｜｜DSML｜｜ parameter></｜｜DSML｜｜ invoke></｜｜DSML｜｜ calls>",
            ChatRequest.model_validate(BODY),
        )


@pytest.mark.parametrize(
    "metadata", [{"id": "old"}, {"type": "function"}, {"id": "old", "type": "function"}, {}]
)
@pytest.mark.parametrize("string_arguments", [False, True])
def test_compact_calls_with_replayed_metadata_are_validated(metadata, string_arguments):
    arguments = {"text": "PONG"}
    call = {
        "name": "echo",
        "arguments": json.dumps(arguments) if string_arguments else arguments,
        **metadata,
    }
    result = parse_response(
        json.dumps({"content": None, "tool_calls": [call]}), ChatRequest.model_validate(BODY)
    )
    parsed = result["tool_calls"][0]
    assert parsed["id"] != "old"
    assert json.loads(parsed["function"]["arguments"]) == arguments


@pytest.mark.parametrize(
    "extra",
    [
        {"id": 5},
        {"id": ""},
        {"type": "bash"},
        {"unexpected": True},
        {"arguments": '{"text":"a","text":"b"}'},
        {"arguments": '{"text":7}'},
    ],
)
def test_compact_metadata_never_relaxes_argument_validation(extra):
    call = {"name": "echo", "arguments": {"text": "PONG"}, **extra}
    with pytest.raises(GatewayError):
        parse_response(
            json.dumps({"content": None, "tool_calls": [call]}), ChatRequest.model_validate(BODY)
        )


@pytest.mark.parametrize(
    "response",
    [
        {"content": None, "tool_calls": [{"name": "unknown", "arguments": {}}]},
        {"content": None, "tool_calls": [{"name": "echo", "arguments": {"text": 7}}]},
        {"content": None, "tool_calls": [{"name": "echo", "arguments": {"text": "x", "extra": 1}}]},
        {"content": None, "tool_calls": []},
    ],
)
def test_invalid_function_responses_fail_before_execution(response):
    with pytest.raises(GatewayError, match="tool contract"):
        parse_response(json.dumps(response), ChatRequest.model_validate(BODY))


def test_tool_choice_and_external_schema_references_are_checked():
    required = ChatRequest.model_validate({**BODY, "tool_choice": "required"})
    with pytest.raises(GatewayError):
        parse_response('{"content":"done","tool_calls":[]}', required)
    none = ChatRequest.model_validate({**BODY, "tool_choice": "none"})
    with pytest.raises(GatewayError):
        parse_response(json.dumps(VALID), none)
    with pytest.raises(ValidationError):
        ChatRequest.model_validate(
            {
                **BODY,
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "bad",
                            "parameters": {"$ref": "https://example.invalid/private"},
                        },
                    }
                ],
            }
        )


def test_native_openai_function_shape_is_normalized_with_strict_argument_validation():
    request = ChatRequest.model_validate(BODY)
    native = {
        "content": None,
        "tool_calls": [
            {
                "id": "model-call",
                "type": "function",
                "function": {"name": "echo", "arguments": '{"text":"PONG"}'},
            }
        ],
    }
    response = parse_response(json.dumps(native), request)
    assert json.loads(response["tool_calls"][0]["function"]["arguments"]) == {"text": "PONG"}
    native["tool_calls"][0]["function"]["arguments"] = '{"text":7}'
    with pytest.raises(GatewayError):
        parse_response(json.dumps(native), request)
    native["tool_calls"][0]["function"]["arguments"] = '{"text":"x","text":"y"}'
    with pytest.raises(GatewayError):
        parse_response(json.dumps(native), request)


def test_plain_final_answer_never_becomes_an_executable_tool_call():
    request = ChatRequest.model_validate(BODY)
    assert parse_response("PONG", request) == {"role": "assistant", "content": "PONG"}
    with pytest.raises(GatewayError):
        parse_response("PONG", ChatRequest.model_validate({**BODY, "tool_choice": "required"}))
    with pytest.raises(GatewayError):
        parse_response('{"content":"PONG", "tool_calls": INVALID}', request)


async def test_plain_final_answer_with_available_tools_is_returned_to_harness():
    async with harness_client([VALID]) as (client, app, worker):

        async def prose(_prompt, **_kwargs):
            worker.submission = SubmissionState.STREAMING
            yield "PONG"
            worker.submission = SubmissionState.COMPLETED

        worker.generate = prose
        response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert response.status_code == 200
        assert '"content":"PONG"' in response.text
        assert '"finish_reason":"stop"' in response.text
        assert response.text.endswith("data: [DONE]\n\n")
        assert app.state.metrics.successful == 1


def test_unmatched_tool_history_is_rejected():
    with pytest.raises(ValidationError):
        ChatRequest.model_validate(
            {
                **BODY,
                "messages": [
                    {
                        "role": "tool",
                        "tool_call_id": "unmatched",
                        "content": "private tool data",
                    }
                ],
            }
        )


@asynccontextmanager
async def harness_client(output, settings=None):
    settings = settings or Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            worker.submission = SubmissionState.STREAMING
            yield json.dumps(output[0])
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            yield client, app, worker


async def test_native_tool_round_trip_preserves_ids_and_reuses_conversation():
    output = [VALID]
    async with harness_client(output) as (client, app, worker):
        first = await client.post("/v1/chat/completions", json={**BODY, "conversation_id": "agent"})
        assert first.status_code == 200
        message = first.json()["choices"][0]["message"]
        call = message["tool_calls"][0]
        assert first.json()["choices"][0]["finish_reason"] == "tool_calls"
        assert json.loads(call["function"]["arguments"]) == {"text": "PONG"}
        assert first.headers["X-SeekBridge-Output-Limit"] == "prompt-advisory"
        output[0] = {"content": "PONG", "tool_calls": []}
        second = await client.post(
            "/v1/chat/completions",
            json={
                **BODY,
                "conversation_id": "agent",
                "stream": True,
                "messages": BODY["messages"]
                + [
                    message,
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": "PONG",
                    },
                ],
            },
        )
        assert second.status_code == 200
        assert '"content":"PONG"' in second.text
        assert second.text.endswith("data: [DONE]\n\n")
        assert worker.prepared == [("agent", False), ("agent", True)]
        assert "[Tool Result " + call["id"] + "]" in worker.prompts[-1]
        assert "[Requested tool calls]" not in worker.prompts[-1]
        assert app.state.metrics.successful == 2


async def test_invalid_tool_json_is_http_error_and_not_a_successful_generation():
    async with harness_client(
        [{"content": None, "tool_calls": [{"name": "private", "arguments": {}}]}]
    ) as (client, app, _):
        response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert response.status_code == 502
        assert "[DONE]" not in response.text and "private" not in response.text
        assert app.state.metrics.failed == 1 and app.state.metrics.successful == 0
        assert app.state.pool.available.empty()


async def test_native_tool_sse_contains_function_delta():
    async with harness_client([VALID]) as (client, _, _):
        response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        chunks = [
            json.loads(line[6:])
            for line in response.text.splitlines()
            if line.startswith("data: ") and line != "data: [DONE]"
        ]
        calls = [
            c["choices"][0]["delta"]["tool_calls"]
            for c in chunks
            if "tool_calls" in c["choices"][0]["delta"]
        ]
        assert calls[0][0]["function"]["name"] == "echo"
        assert calls[0][0]["index"] == 0
        assert chunks[-1]["choices"][0]["finish_reason"] == "tool_calls"


async def test_response_resource_limit_aborts_before_success():
    settings = Settings(_env_file=None, max_response_chars=2)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "messages": [{"role": "user", "content": "PONG"}],
                },
            )
            assert response.status_code == 502
            assert app.state.pool.workers[0].aborted
