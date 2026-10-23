"""Native chat continuity, rebasing, and safe exhaustion recovery."""

from time import perf_counter

import pytest

from app.browser.states import SubmissionState
from app.config import Settings
from app.errors import GatewayError
from app.protocol.events import ReasoningDelta
from app.protocol.schemas import Message
from tests.unit.test_hybrid import OUTPUT, continuation, request, run, setup


def sticky(**fields):
    return setup(hybrid_chat_reuse_until_failure=True, submission_burst_size=0, **fields)


def test_reuse_until_failure_is_default():
    assert Settings(_env_file=None).hybrid_chat_reuse_until_failure


async def test_150_turns_ignore_proactive_rotation_and_keep_exact_chat():
    service, worker = sticky(hybrid_chat_max_turns=1, hybrid_chat_idle_seconds=1)
    job = request()
    await run(service, job)
    url = worker.page.url
    for _ in range(150):
        record = service.hybrid.data["agent-a"]
        record.touched = perf_counter() - 10000
        record.chars = service.settings.hybrid_chat_max_chars + 1
        record.bytes = service.settings.context_budget_bytes + 1
        job = request(continuation(job))
        await run(service, job)
        assert worker.page.url == url
        assert worker.prepared[-1] == (None, True)
        assert "Available functions" not in worker.prompts[-1]
    assert service.hybrid.data["agent-a"].turns == 151


@pytest.mark.parametrize("change", ["epoch", "system", "source", "tools", "thinking"])
async def test_context_change_rebases_full_request_in_same_native_chat(change):
    service, worker = sticky()
    first = request()
    await run(service, first)
    url = worker.page.url
    second = request(continuation(first))
    if change == "epoch":
        second._hybrid_epoch = "handoff-2"
    elif change == "system":
        second.messages.insert(0, Message(role="system", content="Current policy"))
    elif change == "source":
        second.messages[0] = Message(role="user", content="Current source")
    elif change == "tools":
        second.tools[0].function.description = "Current schema"
    else:
        service.settings.deepthink_enabled = not service.settings.deepthink_enabled
    await run(service, second)
    assert worker.page.url == url
    assert worker.prepared[-1] == (None, True)
    assert "Available functions" in worker.prompts[-1]
    assert "authoritative current transcript" in worker.prompts[-1]
    assert service.metrics.samples[-1]["hybrid_mode"] == "rebase"
    await run(service, request(continuation(second), epoch=second._hybrid_epoch))
    assert worker.page.url == url
    assert service.hybrid.data["agent-a"].turns == 3


async def test_missing_optional_signature_keeps_chat_and_rebases_instead_of_rotating():
    service, worker = sticky()
    original = worker.signature

    async def unavailable(**kwargs):
        return None

    worker.adapter.conversation_signature = unavailable
    first = request()
    await run(service, first)
    url = worker.page.url
    assert service.hybrid.data["agent-a"].signature is None
    worker.adapter.conversation_signature = original
    await run(service, request(continuation(first)))
    assert worker.page.url == url
    assert worker.prepared[-1] == (None, True)
    assert "Available functions" in worker.prompts[-1]
    assert service.hybrid.data["agent-a"].turns == 2


async def test_invalid_answer_with_unavailable_signature_first_rebases_same_chat():
    service, worker = sticky()

    async def unavailable(**kwargs):
        return None

    worker.adapter.conversation_signature = unavailable
    worker.outputs = ["{invalid", OUTPUT]
    job = request()
    await run(service, job)
    assert worker.prepared == [(None, False), (None, True)]
    assert "Available functions" in worker.prompts[-1]
    assert service.hybrid.data["agent-a"].turns == 2


async def test_interleaved_sessions_remain_isolated_in_sticky_mode():
    service, worker = sticky()
    first = request(session="a")
    await run(service, first)
    a_url = worker.page.url
    other = request(session="b")
    await run(service, other)
    b_url = worker.page.url
    await run(service, request(continuation(first), session="a", epoch="compacted"))
    assert worker.page.url == a_url and a_url != b_url


async def test_unavailable_native_chat_is_replaced():
    service, worker = sticky()
    first = request()
    await run(service, first)
    url = worker.page.url
    worker.changed = True
    await run(service, request(continuation(first)))
    assert worker.page.url != url
    assert service.metrics.samples[-1]["hybrid_reason"] == "chat_unavailable"


async def test_explicit_output_free_exhaustion_recovers_once_with_full_context():
    service, worker = sticky()
    first = request()
    await run(service, first)
    url = worker.page.url
    original = worker.generate
    calls = 0

    async def exhaust_once(prompt, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            worker.submission = SubmissionState.REJECTED
            raise GatewayError("chat_exhausted", "Native length limit")
        async for delta in original(prompt, **kwargs):
            yield delta

    worker.generate = exhaust_once
    job = request(continuation(first))
    await run(service, job)
    assert calls == 2
    assert worker.page.url != url
    assert "Audit the complete original source." in worker.prompts[-1]
    assert job._harness_response["tool_calls"][0]["function"]["name"] == "read"
    assert service.metrics.samples[-1]["chat_recovery_count"] == 1
    assert service.hybrid.data["agent-a"].turns == 1


@pytest.mark.parametrize(
    "kind,state,output",
    [
        ("chat_exhausted", SubmissionState.SUBMITTED, False),
        ("chat_exhausted", SubmissionState.REJECTED, True),
        ("authentication_required", SubmissionState.PRE_SUBMIT, False),
        ("rate_limited", SubmissionState.REJECTED, False),
        ("generation_timeout", SubmissionState.SUBMITTED, False),
    ],
)
async def test_uncertain_generation_and_account_controls_never_rotate_or_replay(
    kind, state, output
):
    service, worker = sticky()
    first = request()
    await run(service, first)
    url = worker.page.url
    calls = 0

    async def fail(*args, **kwargs):
        nonlocal calls
        calls += 1
        worker.submission = state
        if output:
            yield ReasoningDelta("A response already started")
        raise GatewayError(kind, "Observed control")

    worker.generate = fail
    with pytest.raises(GatewayError, match="Observed control"):
        await run(service, request(continuation(first)))
    assert calls == 1 and worker.page.url == url
    assert service.hybrid.data["agent-a"].signature is None
    # The user explicitly resuming supplies a new authoritative request. Keep
    # the same locator, but never trust the uncertain transcript incrementally.


async def test_repeated_exhaustion_is_bounded_and_original_deadline_is_preserved():
    service, worker = sticky()
    deadlines = []

    async def fail(*args, **kwargs):
        deadlines.append(kwargs["deadline"])
        worker.submission = SubmissionState.REJECTED
        raise GatewayError("chat_exhausted", "Native length limit")
        yield

    worker.generate = fail
    with pytest.raises(GatewayError):
        await run(service, request())
    assert len(deadlines) == 2 and deadlines[0] == deadlines[1]
    assert len(worker.prepared) == 2


async def test_repeated_invalid_completed_contract_is_a_real_failure_and_switches_once():
    service, worker = sticky()
    worker.outputs = ["{invalid", "{invalid again", OUTPUT]
    job = request()
    await run(service, job)
    assert worker.prepared == [(None, False), (None, True), (None, False)]
    assert job._harness_response is not None


async def test_single_prompt_capacity_remains_enforced_before_browser_send():
    service, worker = sticky(max_prompt_chars=1024)
    with pytest.raises(GatewayError) as error:
        await run(service, request([Message(role="user", content="X" * 2000)]))
    assert error.value.kind == "context_length_exceeded"
    assert not worker.prompts
