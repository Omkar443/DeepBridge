import asyncio
import json
from time import perf_counter

import httpx
import pytest

from app.browser.states import SubmissionState
from app.cli.harness import write_harness_config
from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.protocol.events import ReasoningDelta, RetryNotice
from app.protocol.harness import parse_response
from app.protocol.schemas import ChatRequest
from tests.fakes import fake_lifespan
from tests.unit.test_harness import BODY, VALID


@pytest.mark.parametrize("deadline", [900, 1500])
def test_generated_harness_timeout_covers_buffered_answers_without_double_retry(tmp_path, deadline):
    settings = Settings(_env_file=None, request_timeout_seconds=deadline)
    output = tmp_path / "provider.yml"
    write_harness_config(settings, output)
    provider = json.loads(output.read_text())[0]["config"]["providers"]["seekbridge"]
    assert provider["timeoutMs"] > deadline * 1000
    assert provider["streamIdleTimeoutMs"] >= provider["timeoutMs"]
    assert provider["retryPolicy"] == {"mode": "normal", "maxRetries": 0}


@pytest.mark.parametrize("header", ["```JSON\r\n", "```json \n", "```\n"])
def test_complete_json_formatting_wrappers_are_safe_to_normalize(header):
    result = parse_response(header + json.dumps(VALID) + "\n```", ChatRequest.model_validate(BODY))
    assert result["tool_calls"][0]["function"]["name"] == "echo"


def test_malformed_or_multiple_fenced_envelopes_are_never_repaired():
    body = ChatRequest.model_validate(BODY)
    for text in [
        '```\n{"content": "broken"\n```',
        "```json\n" + json.dumps(VALID) + "\n```\nExtra commentary",
        "```json\n" + json.dumps(VALID) + "\n```\n```json\n{}\n```",
    ]:
        with pytest.raises(GatewayError):
            parse_response(text, body)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("thinking", [False, True])
async def test_completed_invalid_envelope_retries_once_without_exposing_invalid_content(
    stream, thinking
):
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        deadlines = []

        async def generate(prompt, *, deadline, **_kwargs):
            worker.prompts.append(prompt)
            deadlines.append(deadline)
            worker.submission = SubmissionState.STREAMING
            if thinking:
                yield ReasoningDelta(f"Public thought {len(worker.prompts)}.")
            if len(worker.prompts) == 1:
                yield '{"content":"UNVALIDATED", "tool_calls": [broken]}'
            else:
                yield json.dumps(VALID)
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": stream})
        assert response.status_code == 200
        assert "UNVALIDATED" not in response.text
        assert worker.prompts[0] == worker.prompts[1]
        assert deadlines[0] == deadlines[1]
        assert worker.prepared == [(None, False), (None, False)]
        if stream:
            assert ": seekbridge retry attempt=2" in response.text
            assert response.text.endswith("data: [DONE]\n\n")
            calls = [
                json.loads(line[6:])["choices"][0]["delta"]["tool_calls"]
                for line in response.text.splitlines()
                if line.startswith("data: {") and '"function"' in line
            ]
            assert len(calls) == 1 and len(calls[0]) == 1
        else:
            assert len(response.json()["choices"][0]["message"]["tool_calls"]) == 1
        sample = app.state.metrics.samples[-1]
        assert sample["attempts"] == 2 and sample["retry_count"] == 1
        assert app.state.metrics.successful == 1 and app.state.metrics.failed == 0
        assert not app.state.service.tasks and app.state.scheduler.outstanding == 0


@pytest.mark.parametrize(
    "options,body,completed,expected_attempts",
    [
        ({}, {}, True, 3),
        ({"harness_response_retries": 0}, {}, True, 1),
        ({"harness_stream_final_content": True}, {}, True, 1),
        ({}, {"conversation_id": "project"}, True, 1),
        ({}, {}, False, 1),
        ({"request_timeout_seconds": 0.2}, {}, True, 1),
    ],
)
async def test_invalid_envelope_retry_is_bounded_and_requires_safe_conditions(
    options, body, completed, expected_attempts
):
    settings = Settings(_env_file=None, **options)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            worker.submission = SubmissionState.STREAMING
            yield '{"content":null,"tool_calls":[broken]}'
            if completed:
                worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/v1/chat/completions", json={**BODY, **body, "stream": True}
            )
        assert response.status_code == 502
        assert "[DONE]" not in response.text
        assert len(worker.prompts) == expected_attempts
        assert app.state.metrics.failed == 1
        assert not app.state.service.tasks and app.state.scheduler.outstanding == 0


async def test_third_completed_format_attempt_can_recover_without_executing_bad_calls():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            worker.submission = SubmissionState.STREAMING
            yield (
                '{"content":null,"tool_calls":[broken]}'
                if len(worker.prompts) < 3
                else json.dumps(VALID)
            )
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert response.status_code == 200
        assert response.text.endswith("data: [DONE]\n\n")
        assert len(worker.prompts) == 3
        assert app.state.metrics.successful == 1
        assert app.state.metrics.samples[-1]["retry_count"] == 2


@pytest.mark.parametrize("kind", ["service_challenge", "generation_timeout", "browser_unavailable"])
async def test_generation_failures_never_resubmit(kind):
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            worker.submission = SubmissionState.SUBMITTED
            raise GatewayError(kind, "Generation failed.", 503)
            yield  # establish an async generator

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert response.status_code == 503
        assert len(worker.prompts) == 1 and worker.aborted


async def test_thinking_stays_live_while_final_content_is_buffered():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        release = asyncio.Event()

        async def generate(_prompt, **_kwargs):
            worker.submission = SubmissionState.STREAMING
            yield ReasoningDelta("Working.")
            yield '{"content":"PO'
            await release.wait()
            yield 'NG","tool_calls":[]}'
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        body = ChatRequest.model_validate(BODY)
        source = app.state.service.stream(body, "buffer-check", {})
        assert await anext(source) == ReasoningDelta("Working.")
        pending = asyncio.create_task(anext(source))
        try:
            await asyncio.sleep(0.02)
            assert not pending.done()
        finally:
            release.set()
        with pytest.raises(StopAsyncIteration):
            await pending
        assert body._harness_response["content"] == "PONG"
        await source.aclose()


async def test_cancel_at_retry_notice_never_creates_another_chat():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            worker.submission = SubmissionState.STREAMING
            yield '{"content":null,"tool_calls":[broken]}'
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        source = app.state.service.stream(ChatRequest.model_validate(BODY), "cancel-check", {})
        assert await anext(source) == RetryNotice(2)
        pending = asyncio.create_task(anext(source))
        await asyncio.sleep(0)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        await source.aclose()
        assert len(worker.prepared) == len(worker.prompts) == 1
        assert not app.state.service.tasks and app.state.scheduler.outstanding == 0


async def test_retry_retains_original_request_deadline():
    settings = Settings(_env_file=None, page_ready_timeout_seconds=0.01)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            worker.submission = SubmissionState.STREAMING
            yield '{"content":null,"tool_calls":[broken]}'
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        source = app.state.service.stream(
            ChatRequest.model_validate(BODY),
            "deadline-check",
            {},
            request_deadline=perf_counter() + 0.1,
        )
        with pytest.raises(GatewayError, match="tool"):
            await anext(source)
        assert len(worker.prompts) == 1


async def test_exhausted_retry_after_live_thinking_never_emits_success_or_invalid_answer():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            worker.submission = SubmissionState.STREAMING
            yield ReasoningDelta("Actual public thought.")
            yield '{"content":"UNVALIDATED","tool_calls":[broken]}'
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert response.status_code == 200  # thinking already started SSE
        assert "invalid_tool_response" in response.text
        assert "UNVALIDATED" not in response.text and "[DONE]" not in response.text
        assert '"finish_reason":"stop"' not in response.text
        assert len(worker.prompts) == 3 and app.state.metrics.failed == 1


async def test_reasoning_bound_is_shared_across_attempts():
    settings = Settings(_env_file=None, max_reasoning_chars=5)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **_kwargs):
            worker.prompts.append(prompt)
            worker.submission = SubmissionState.STREAMING
            yield ReasoningDelta("1234")
            yield '{"content":null,"tool_calls":[broken]}'
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert "response_too_large" in response.text and "[DONE]" not in response.text
        assert len(worker.prompts) == 2 and worker.aborted
