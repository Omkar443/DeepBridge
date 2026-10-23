import asyncio
from time import perf_counter

import httpx
import pytest

from app.browser.states import SubmissionState
from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.protocol.events import ReasoningDelta, RetryNotice
from app.protocol.schemas import ChatRequest
from app.scheduler.throttle import SubmissionThrottle
from tests.fakes import fake_lifespan


def settings(**overrides):
    values = dict(
        message_frequency_cooldown_seconds=0.01,
        message_frequency_max_cooldown_seconds=0.04,
        submission_interval_seconds=0,
        page_ready_timeout_seconds=0.01,
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize("failures", [1, 2, 3])
async def test_confirmed_rejection_resends_unchanged_prompt_with_bounded_account_cooldown(failures):
    config = settings()
    app = create_app(config, fake_lifespan(config))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        calls = []

        async def generate(prompt, *, deadline, resend_rejected=False, **kwargs):
            calls.append((prompt, deadline, resend_rejected, perf_counter()))
            worker.submission = SubmissionState.SUBMITTED
            if len(calls) <= failures:
                worker.submission = SubmissionState.REJECTED
                raise GatewayError("message_frequency_rejected", "Rejected", 429)
            yield "PONG"
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/v1/chat/completions",
                json={"messages": [{"role": "user", "content": "ORIGINAL_DATA"}]},
            )
        assert len(calls) == min(failures + 1, 3)
        assert len({call[0] for call in calls}) == len({call[1] for call in calls}) == 1
        assert [call[2] for call in calls] == [False] + [True] * (len(calls) - 1)
        for index in range(1, len(calls)):
            assert calls[index][3] - calls[index - 1][3] >= 0.01 * 2 ** (index - 1)
        assert len(worker.prepared) == 1 and not worker.aborted
        assert app.state.pool.available.qsize() == 1
        if failures == 3:
            assert response.status_code == 429 and response.headers["Retry-After"] == "1"
        else:
            assert response.status_code == 200
            assert response.json()["choices"][0]["message"]["content"] == "PONG"
        assert not app.state.service.tasks and app.state.scheduler.outstanding == 0


@pytest.mark.parametrize("unsafe", ["unconfirmed", "thinking", "stateful", "disabled", "generic"])
async def test_frequency_recovery_never_replays_uncertain_or_started_work(unsafe):
    config = settings(**({"message_frequency_retries": 0} if unsafe == "disabled" else {}))
    app = create_app(config, fake_lifespan(config))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        calls = []

        async def generate(prompt, **kwargs):
            calls.append(prompt)
            worker.submission = SubmissionState.SUBMITTED
            if unsafe == "thinking":
                yield ReasoningDelta("Already started.")
            if unsafe != "unconfirmed" and unsafe != "generic":
                worker.submission = SubmissionState.REJECTED
            kind = "rate_limited" if unsafe == "generic" else "message_frequency_rejected"
            raise GatewayError(kind, "Rejected", 429)

        worker.generate = generate
        body = {"messages": [{"role": "user", "content": "DATA"}], "stream": True}
        if unsafe == "stateful":
            body["conversation_id"] = "project"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json=body)
        assert len(calls) == 1
        assert "[DONE]" not in response.text
        assert app.state.metrics.failed == 1


async def test_cancellation_during_cooldown_never_clicks_resend():
    config = Settings(
        _env_file=None, message_frequency_cooldown_seconds=1, submission_interval_seconds=0
    )
    app = create_app(config, fake_lifespan(config))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        calls = []

        async def generate(prompt, **kwargs):
            calls.append(prompt)
            worker.submission = SubmissionState.REJECTED
            raise GatewayError("message_frequency_rejected", "Rejected", 429)
            yield

        worker.generate = generate
        source = app.state.service.stream(
            ChatRequest(messages=[{"role": "user", "content": "DATA"}]), "cancel", {}
        )
        assert await anext(source) == RetryNotice(2, "message_frequency_rejected")
        pending = asyncio.create_task(anext(source))
        await asyncio.sleep(0)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        await source.aclose()
        assert len(calls) == 1 and not worker.aborted
        assert app.state.pool.available.qsize() == 1


async def test_shared_cooldown_enforces_deadline_before_acquiring_or_submitting():
    config = settings()
    app = create_app(config, fake_lifespan(config))
    async with app.router.lifespan_context(app):
        app.state.service.throttle.not_before = perf_counter() + 20
        worker = app.state.pool.workers[0]
        source = app.state.service.stream(
            ChatRequest(messages=[{"role": "user", "content": "DATA"}]),
            "deadline",
            {},
            request_deadline=perf_counter() + 0.01,
        )
        with pytest.raises(GatewayError) as error:
            await anext(source)
        assert error.value.status == 429 and error.value.retry_after >= 19
        assert worker.prepared == [] and worker.prompts == []
        assert app.state.scheduler.outstanding == 0 and not app.state.service.tasks


async def test_submission_slots_are_shared_and_cancelled_waiters_do_not_reserve():
    config = Settings(_env_file=None, submission_interval_seconds=0.03)
    gate = SubmissionThrottle(config)
    times = []

    async def send():
        await gate.wait(perf_counter() + 1, reserve=True)
        times.append(perf_counter())

    await asyncio.gather(send(), send(), send())
    assert len(times) == 3 and all(b - a >= 0.03 for a, b in zip(times, times[1:], strict=False))
