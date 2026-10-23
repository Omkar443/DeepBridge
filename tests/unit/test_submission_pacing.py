import asyncio

import pytest

from app.config import Settings
from app.errors import GatewayError
from app.scheduler.throttle import SubmissionThrottle


@pytest.fixture
def clock(monkeypatch):
    value = [1000.0]
    actual_sleep = asyncio.sleep

    async def sleep(seconds):
        value[0] += seconds
        await actual_sleep(0)

    monkeypatch.setattr("app.scheduler.throttle.perf_counter", lambda: value[0])
    monkeypatch.setattr("app.scheduler.throttle.asyncio.sleep", sleep)
    return value


async def test_six_submissions_then_pause_repeats_across_successful_turns(clock):
    gate = SubmissionThrottle(Settings(_env_file=None))
    sent = []
    for _ in range(13):
        await gate.wait(2000, reserve=True)
        sent.append(clock[0])
        gate.successful()
    assert sent == [1000, 1001, 1002, 1003, 1004, 1005, 1050, 1051, 1052, 1053, 1054, 1055, 1100]


async def test_parallel_agents_share_burst_and_cooldown(clock):
    gate = SubmissionThrottle(Settings(_env_file=None))
    sent = []

    async def send():
        await gate.wait(2000, reserve=True)
        sent.append(clock[0])

    await asyncio.gather(*(send() for _ in range(12)))
    assert sent[6] - sent[5] >= 45
    assert all(b - a >= 1 for a, b in zip(sent, sent[1:], strict=False))


async def test_success_after_rejection_does_not_resume_fast_or_reset_backoff(clock):
    gate = SubmissionThrottle(Settings(_env_file=None))
    await gate.wait(2000, reserve=True)
    assert gate.rejected() == 15
    await gate.wait(2000, reserve=True)
    gate.successful()
    first = clock[0]
    await gate.wait(2000, reserve=True)
    assert clock[0] - first == 10
    assert gate.rejected() == 30
    assert gate.snapshot()["rejections"] == 2
    clock[0] = gate.recovery_until + 1
    gate.successful()
    assert gate.snapshot()["rejections"] == 0


async def test_account_pause_does_not_outlive_original_request_deadline(clock):
    gate = SubmissionThrottle(Settings(_env_file=None))
    for _ in range(6):
        await gate.wait(2000, reserve=True)
    with pytest.raises(GatewayError) as error:
        await gate.wait(clock[0] + 20, reserve=True)
    assert error.value.kind == "rate_limited"
    assert error.value.retry_after == 45
    assert gate.burst_count == 6


async def test_idle_generation_uses_elapsed_rest_without_extra_pause(clock):
    gate = SubmissionThrottle(Settings(_env_file=None))
    for _ in range(6):
        await gate.wait(2000, reserve=True)
    clock[0] += 60
    before = clock[0]
    await gate.wait(2000, reserve=True)
    assert clock[0] == before
    assert gate.burst_count == 1
