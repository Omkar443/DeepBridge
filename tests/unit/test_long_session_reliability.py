import json

import pytest

from app.errors import GatewayError
from app.protocol.harness import parse_response
from app.protocol.schemas import ChatRequest
from tests.unit.test_harness import BODY, VALID
from tests.unit.test_hybrid import continuation, request, run, setup


@pytest.mark.parametrize(
    "text", ["Let me compose carefully.", "I'll inspect the files.", "I will run the tests."]
)
def test_short_promises_cannot_end_a_tool_turn(text):
    body = ChatRequest.model_validate(BODY)
    for response in [text, json.dumps({"content": text, "tool_calls": []})]:
        with pytest.raises(GatewayError) as error:
            parse_response(response, body)
        assert error.value.validation_issue == "nonterminal_content"


@pytest.mark.parametrize(
    "text",
    [
        "PONG",
        "Blocked: login is required.",
        "All checks passed.",
        "I will not access that account.",
    ],
)
def test_actual_answers_and_blockers_remain_terminal(text):
    assert parse_response(text, ChatRequest.model_validate(BODY))["content"] == text


@pytest.mark.parametrize("alias", ["input", "parameters"])
def test_explicit_argument_aliases_are_schema_checked(alias):
    value = {"content": None, "tool_calls": [{"name": "echo", alias: {"text": "PONG"}}]}
    response = parse_response(json.dumps(value), ChatRequest.model_validate(BODY))
    assert json.loads(response["tool_calls"][0]["function"]["arguments"]) == {"text": "PONG"}
    value["tool_calls"][0][alias]["text"] = 7
    with pytest.raises(GatewayError):
        parse_response(json.dumps(value), ChatRequest.model_validate(BODY))


async def test_last_correction_reconstructs_full_original_context_in_fresh_chat():
    service, worker = setup()
    worker.outputs = ["{broken", "{broken again", json.dumps(VALID).replace('"echo"', '"read"')]
    job = request()
    await run(service, job)
    assert worker.prepared == [(None, False), (None, True), (None, False)]
    assert "Audit the complete original source." in worker.prompts[-1]
    assert "Available functions:" in worker.prompts[-1]
    assert service.metrics.successful == 1


async def test_long_session_survives_repeated_format_and_false_stop_faults():
    service, worker = setup(submission_burst_size=0)
    messages = None
    for turn in range(120):
        if turn % 17 == 0:
            worker.outputs = ["Let me inspect the files."]
        elif turn % 19 == 0:
            worker.outputs = ["{bad", "{still bad"]
        job = request(messages)
        await run(service, job)
        messages = continuation(job)
        assert job._harness_response.get("tool_calls")
        assert not service.tasks and service.drained.is_set()
        assert service.scheduler.outstanding == 0
    assert service.metrics.successful == 120
    assert service.metrics.failed == 0
    assert len(service.hybrid.data) == 1
