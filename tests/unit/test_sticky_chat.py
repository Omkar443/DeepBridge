"""Native chat continuity, rebasing, and safe exhaustion recovery."""

from time import perf_counter

import pytest

from app.browser.states import SubmissionState, WorkerState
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
async def test_context_change_sends_only_new_updates_in_same_native_chat(change):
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
    assert "Audit the complete original source." not in worker.prompts[-1]
    assert "Current authoritative working-context updates" in worker.prompts[-1]
    assert ("Available functions" in worker.prompts[-1]) == (change in {"tools", "thinking"})
    if change == "system":
        assert "Current policy" in worker.prompts[-1]
    elif change == "source":
        assert "Current source" in worker.prompts[-1]
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"
    await run(service, request(continuation(second), epoch=second._hybrid_epoch))
    assert worker.page.url == url
    assert service.hybrid.data["agent-a"].turns == 3


async def test_missing_optional_signature_keeps_chat_and_sends_only_new_messages():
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
    assert "Available functions" not in worker.prompts[-1]
    assert "Audit the complete original source." not in worker.prompts[-1]
    assert service.hybrid.data["agent-a"].turns == 2


async def test_invalid_answer_with_unavailable_signature_gets_short_same_chat_correction():
    service, worker = sticky()

    async def unavailable(**kwargs):
        return None

    worker.adapter.conversation_signature = unavailable
    worker.outputs = ["{invalid", OUTPUT]
    job = request()
    await run(service, job)
    assert worker.prepared == [(None, False), (None, True)]
    assert "response format correction" in worker.prompts[-1]
    assert "Available functions" not in worker.prompts[-1]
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


@pytest.mark.parametrize("probe", ["normal", "missing", "unavailable"])
async def test_two_invalid_completed_answers_are_corrected_without_creating_another_chat(probe):
    service, worker = sticky()
    if probe != "normal":

        async def signature(**kwargs):
            if probe == "unavailable":
                raise TimeoutError
            return None

        worker.adapter.conversation_signature = signature
    worker.outputs = ["{invalid", "{invalid again", OUTPUT]
    job = request()
    await run(service, job)
    assert worker.prepared == [(None, False), (None, True), (None, True)]
    assert job._harness_response is not None
    assert all("response format correction" in text for text in worker.prompts[1:])
    assert all("Available functions" not in text for text in worker.prompts[1:])
    assert service.hybrid.data["agent-a"].turns == 3
    assert service.metrics.samples[-1]["response_repair_count"] == 2
    assert service.metrics.samples[-1]["hybrid_reason"] != "invalid_response"
    url = worker.page.url
    await run(service, request(continuation(job)))
    assert worker.page.url == url


@pytest.mark.parametrize("native_receipt", [False, True])
async def test_format_correction_exhaustion_is_bounded_and_retains_original_chat(native_receipt):
    service, worker = sticky(worker_acquire_timeout_seconds=1)
    if native_receipt:

        async def receipt(expected=None):
            return None

        worker.adapter.conversation_receipt = receipt
    worker.outputs = ["{bad", "{still bad", "{bad again"]
    original = worker.generate
    deadlines = []

    async def tracked(prompt, **kwargs):
        deadlines.append(kwargs["deadline"])
        async for item in original(prompt, **kwargs):
            yield item

    worker.generate = tracked
    job = request()
    with pytest.raises(GatewayError) as error:
        await run(service, job)
    assert error.value.kind == "invalid_tool_response"
    assert worker.prepared == [(None, False), (None, True), (None, True)]
    assert len(deadlines) == 3 and len(set(deadlines)) == 1
    assert job._harness_response is None
    url = worker.page.url
    record = service.hybrid.data["agent-a"]
    assert (
        record.url == url and record.signature is None and len(record.history) == len(job.messages)
    )
    assert record.interrupted
    # Input delivery survives failed answer validation; resuming does not replay
    # the same input or represent unvalidated tools as executed actions.
    worker.state = WorkerState.READY  # Model completion of normal worker recovery.
    service.scheduler.pool.available.put_nowait(worker)
    await run(service, request())
    assert worker.page.url == url and worker.prepared[-1] == (None, True)
    assert "Audit the complete original source." not in worker.prompts[-1]


@pytest.mark.parametrize(
    "changed_url", ["https://chat.deepseek.com/", "https://chat.deepseek.com/a/other"]
)
async def test_chat_changed_during_repair_probe_never_receives_correction(changed_url):
    service, worker = sticky()
    worker.outputs = ["{invalid", OUTPUT]

    async def changed(**kwargs):
        worker.page.url = changed_url
        return None

    worker.adapter.conversation_signature = changed
    job = request()
    with pytest.raises(GatewayError) as error:
        await run(service, job)
    assert error.value.kind == "browser_context_changed"
    assert len(worker.prompts) == 1 and len(worker.prepared) == 1
    assert job._harness_response is None
    assert service.hybrid.data["agent-a"].url == "https://chat.deepseek.com/a/chat-1"


async def test_account_control_during_correction_probe_is_not_swallowed_or_replayed():
    service, worker = sticky()
    worker.outputs = ["{invalid", OUTPUT]

    async def blocked(**kwargs):
        raise GatewayError("authentication_required", "Manual login is required", 401)

    worker.adapter.conversation_signature = blocked
    with pytest.raises(GatewayError) as error:
        await run(service, request())
    assert error.value.kind == "authentication_required"
    assert len(worker.prompts) == 1 and len(worker.prepared) == 1


async def test_transcript_changed_before_correction_send_never_creates_replacement():
    service, worker = sticky()
    worker.outputs = ["{invalid", OUTPUT]
    original = worker.generate

    async def changed_before_send(prompt, **kwargs):
        if len(worker.prompts) == 1:
            worker.transcript.append("Manually changed transcript")
        async for item in original(prompt, **kwargs):
            yield item

    worker.generate = changed_before_send
    job = request()
    with pytest.raises(GatewayError) as error:
        await run(service, job)
    assert error.value.kind == "browser_context_changed"
    assert worker.prepared == [(None, False), (None, True)]
    assert len(worker.prompts) == 1
    assert job._harness_response is None


async def test_single_prompt_capacity_remains_enforced_before_browser_send():
    service, worker = sticky(max_prompt_chars=1024)
    with pytest.raises(GatewayError) as error:
        await run(service, request([Message(role="user", content="X" * 2000)]))
    assert error.value.kind == "context_length_exceeded"
    assert not worker.prompts


def completed_receipts(worker):
    receipts = {}

    async def receipt(expected=None):
        current = (worker.page.url, tuple(worker.transcript))
        if expected is not None:
            return expected if receipts.get(expected) == current else None
        identifier = f"completed-{len(receipts) + 1}"
        receipts[identifier] = current
        return identifier

    worker.adapter.conversation_receipt = receipt
    return receipt


@pytest.mark.parametrize("drift", ["changed", "unavailable"])
@pytest.mark.parametrize("invalid_answers", [1, 2])
async def test_repair_receipt_survives_full_transcript_probe_drift(drift, invalid_answers):
    service, worker = sticky()
    completed_receipts(worker)
    probes = 0

    async def signature(**kwargs):
        nonlocal probes
        probes += 1
        return None if drift == "unavailable" and probes > 1 else f"virtual-view-{probes}"

    worker.adapter.conversation_signature = signature
    worker.outputs = ["{invalid"] * invalid_answers + [OUTPUT]
    job = request()
    await run(service, job)
    assert len(worker.prompts) == invalid_answers + 1
    assert worker.prepared == [(None, False)] + [(None, True)] * invalid_answers
    assert all("response format correction" in prompt for prompt in worker.prompts[1:])
    assert job._harness_response["tool_calls"][0]["function"]["name"] == "read"
    assert probes == 0
    assert service.metrics.samples[-1]["response_repair_verification"] == "completed_turn_receipt"


@pytest.mark.parametrize("change", ["transcript", "missing", "wrong_receipt", "url_during_probe"])
async def test_repair_receipt_refuses_changed_or_unverifiable_completed_turn(change):
    service, worker = sticky()
    receipt = completed_receipts(worker)
    worker.outputs = ["{invalid", OUTPUT]
    original_generate = worker.generate

    async def probe(expected=None):
        if expected is not None:
            if change == "missing":
                return None
            if change == "wrong_receipt":
                return "another-turn"
            if change == "url_during_probe":
                worker.page.url = "https://chat.deepseek.com/a/unrelated"
                return expected
        return await receipt(expected)

    async def generate(prompt, **kwargs):
        if len(worker.prompts) == 1 and change == "transcript":
            worker.transcript[-1] = "Manually edited answer"
        async for item in original_generate(prompt, **kwargs):
            yield item

    worker.adapter.conversation_receipt = probe
    worker.generate = generate
    job = request()
    with pytest.raises(GatewayError) as error:
        await run(service, job)
    assert error.value.kind == "browser_context_changed"
    assert len(worker.prompts) == 1
    assert worker.prepared == [(None, False), (None, True)]
    assert job._harness_response is None


async def test_repair_receipt_account_control_is_propagated_without_another_send():
    service, worker = sticky()
    receipt = completed_receipts(worker)
    worker.outputs = ["{invalid", OUTPUT]

    async def controlled(expected=None):
        if expected is not None:
            raise GatewayError("rate_limited", "Provider control", 429)
        return await receipt()

    worker.adapter.conversation_receipt = controlled
    with pytest.raises(GatewayError) as error:
        await run(service, request())
    assert error.value.kind == "rate_limited"
    assert len(worker.prompts) == 1
