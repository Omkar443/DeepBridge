import json

import pytest

from app.browser.states import SubmissionState, WorkerState
from app.conversations.hybrid import HybridConversations, new_messages
from app.errors import GatewayError
from app.protocol.schemas import Message
from tests.unit.test_hybrid import continuation, request, run
from tests.unit.test_sticky_chat import sticky


def recover_worker(service, worker):
    worker.state = WorkerState.READY
    service.scheduler.pool.available.put_nowait(worker)


@pytest.mark.parametrize("confirmed", [False, True])
@pytest.mark.parametrize(
    "kind", ["first_content_timeout", "generation_idle_timeout", "client_disconnected"]
)
async def test_timeout_then_continue_never_reinjects_large_confirmed_history(confirmed, kind):
    service, worker = sticky(worker_acquire_timeout_seconds=1)
    marker = "ALREADY_DELIVERED_ORIGINAL_EVIDENCE_"
    first = request([Message(role="user", content=marker * 2500)])
    await run(service, first)
    url = worker.page.url
    failed = request(continuation(first))
    failed.messages[-1].content = "NEW_PENDING_TOOL_EVIDENCE"
    original = worker.generate

    async def fail(prompt, **kwargs):
        if kwargs.get("before_submit"):
            await kwargs["before_submit"]()
        worker.prompts.append(prompt)
        worker.submission = SubmissionState.SUBMITTED
        worker.timings["observer_at_failure"] = {"anchor_established": confirmed}
        raise GatewayError(kind, "The previous response is uncertain", 504)
        yield

    worker.generate = fail
    with pytest.raises(GatewayError):
        await run(service, failed)
    record = service.hybrid.data["agent-a"]
    assert record.history and record.interrupted
    assert failed._harness_response is None
    recover_worker(service, worker)
    worker.generate = original
    resumed = request([*failed.messages, Message(role="user", content="Continue now")])
    await run(service, resumed)
    text = worker.prompts[-1]
    assert marker not in text
    assert "Continue now" in text
    assert ("NEW_PENDING_TOOL_EVIDENCE" in text) is not confirmed
    assert "preceding browser attempt ended without a validated response" in text
    assert len(text) < 4000 and "multipart" not in text
    assert worker.page.url == url and worker.prepared[-1] == (None, True)
    assert service.metrics.samples[-1]["hybrid_reason"] == "resume_delivered_delta"


async def test_closed_process_checkpoint_keeps_chat_and_does_not_repeat_history(tmp_path):
    service, worker = sticky()
    path = tmp_path / "continuity.json"
    service.hybrid = HybridConversations(service.settings, path)
    job = request([Message(role="user", content="PRIVATE_ORIGINAL_EVIDENCE" * 1500)])
    await run(service, job)
    url = worker.page.url
    service.hybrid.begin("agent-a")
    restarted = HybridConversations(service.settings, path)
    assert restarted.data["agent-a"].interrupted
    assert restarted.data["agent-a"].signature is None
    assert "PRIVATE_ORIGINAL_EVIDENCE" not in path.read_text()
    assert "Inspecting evidence" not in path.read_text()
    assert "signature" not in path.read_text() and "receipt" not in path.read_text()
    service.hybrid = restarted

    async def verify(expected):
        return "legacy_visible"

    worker.adapter.verify_checkpoint = verify
    await run(service, request(continuation(job)))
    assert worker.page.url == url
    assert "PRIVATE_ORIGINAL_EVIDENCE" not in worker.prompts[-1]
    assert worker.prepared[-1] == (None, True)
    assert not service.hybrid.data["agent-a"].interrupted


async def test_lost_receipt_does_not_trigger_full_history_or_new_chat():
    service, worker = sticky()

    async def unavailable(expected=None):
        return "original-receipt" if expected is None else None

    worker.adapter.conversation_receipt = unavailable
    first = request([Message(role="user", content="ORIGINAL_ALREADY_DELIVERED" * 500)])
    await run(service, first)
    url = worker.page.url
    service.hybrid.data["agent-a"].signature = None
    await run(service, request(continuation(first)))
    assert worker.page.url == url
    assert "ORIGINAL_ALREADY_DELIVERED" not in worker.prompts[-1]
    assert "Exact source evidence" in worker.prompts[-1]


async def test_changed_context_without_latest_anchor_sends_complete_ordered_revision():
    service, worker = sticky()
    first = request([Message(role="user", content="ORIGINAL_ALREADY_DELIVERED")])
    await run(service, first)
    second = request(continuation(first))
    await run(service, second)
    third = request(
        [
            first.messages[0],
            Message(role="system", content="NEW_CHECKPOINT_SUMMARY"),
            Message(role="user", content="Continue the current research"),
        ],
        epoch="compacted",
    )
    await run(service, third)
    assert "authoritative context revision" in worker.prompts[-1]
    assert "ORIGINAL_ALREADY_DELIVERED" in worker.prompts[-1]
    assert "NEW_CHECKPOINT_SUMMARY" in worker.prompts[-1]
    assert "Continue the current research" in worker.prompts[-1]
    assert worker.prepared[-1] == (None, True)


def test_ledger_preserves_a_genuinely_repeated_user_message():
    service, _ = sticky()
    job = request([Message(role="user", content="Continue")])
    service.hybrid.retain_locator(
        "agent-a", "0", job, "https://chat.deepseek.com/a/test", delivered=True
    )
    record = service.hybrid.data["agent-a"]
    messages = [*job.messages, Message(role="user", content="Continue")]
    assert new_messages(messages, record, ledger=True) == messages[-1:]
    assert new_messages(job.messages, record, ledger=True) == []


async def test_corrupt_checkpoint_fails_closed_without_loading_untrusted_locator(tmp_path):
    service, _ = sticky()
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"version": 1, "records": [{"url": "https://evil.test/"}]}))
    restarted = HybridConversations(service.settings, path)
    assert restarted.checkpoint_error and not restarted.data


async def test_unconfirmed_initial_submission_does_not_replay_full_context_on_continue():
    service, worker = sticky(worker_acquire_timeout_seconds=1)
    original = worker.generate

    async def unknown(prompt, **kwargs):
        worker.submission = SubmissionState.SUBMITTED
        raise GatewayError("first_content_timeout", "Uncertain initial submission", 504)
        yield

    worker.generate = unknown
    first = request()
    with pytest.raises(GatewayError):
        await run(service, first)
    recover_worker(service, worker)
    worker.generate = original
    resumed = request([*first.messages, Message(role="user", content="Continue")])
    with pytest.raises(GatewayError) as error:
        await run(service, resumed)
    assert error.value.kind == "continuity_unavailable"
    assert not worker.prompts
    assert len(worker.prepared) == 1


async def test_native_length_limit_still_replaces_chat_and_supplies_full_history():
    service, worker = sticky()
    first = request([Message(role="user", content="ORIGINAL_FULL_CONTEXT")])
    await run(service, first)
    original = worker.generate
    calls = 0

    async def full_once(prompt, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            worker.submission = SubmissionState.REJECTED
            raise GatewayError("chat_exhausted", "Native context is full")
        async for item in original(prompt, **kwargs):
            yield item

    worker.generate = full_once
    url = worker.page.url
    await run(service, request(continuation(first)))
    assert worker.page.url != url
    assert "ORIGINAL_FULL_CONTEXT" in worker.prompts[-1]


async def test_login_failure_before_prepare_does_not_mark_unsent_input_as_delivered():
    service, worker = sticky(worker_acquire_timeout_seconds=1)
    first = request()
    await run(service, first)
    before = service.hybrid.data["agent-a"].history
    restore = worker.adapter.restore_chat

    async def blocked(url):
        raise GatewayError("authentication_required", "Normal verification is required", 401)

    worker.adapter.restore_chat = blocked
    pending = request(continuation(first))
    pending.messages[-1].content = "UNSENT_TOOL_RESULT_42"
    with pytest.raises(GatewayError):
        await run(service, pending)
    assert service.hybrid.data["agent-a"].history == before
    assert len(worker.prompts) == 1
    worker.adapter.restore_chat = restore
    recover_worker(service, worker)
    await run(service, request([*pending.messages, Message(role="user", content="Continue")]))
    assert "UNSENT_TOOL_RESULT_42" in worker.prompts[-1]


def test_active_cache_is_bounded_but_durable_associations_survive_eviction(tmp_path):
    service, _ = sticky(hybrid_chat_cache_size=1)
    path = tmp_path / "continuity.json"
    cache = HybridConversations(service.settings, path)
    job = request([Message(role="user", content="PRIVATE_DOSSIER_CONTENT")])
    answer = Message(role="assistant", content="PRIVATE_ASSISTANT_CONTENT")
    for key in ("a", "b"):
        cache.commit(
            key, "0", job, answer, "https://chat.deepseek.com/a/test", "PRIVATE_DOM", 50, 1
        )
    data = json.loads(path.read_text())
    assert [record["key"] for record in data["records"]] == ["a", "b"]
    assert "PRIVATE_" not in path.read_text()
    restored = HybridConversations(service.settings, path)
    assert list(restored.data) == ["b"]
    assert restored.data["b"].history == cache.data["b"].history
    assert restored.get("a").url == "https://chat.deepseek.com/a/test"
    assert list(restored.data) == ["a"]


def test_checkpoint_disk_failure_preserves_in_memory_delivery_knowledge(tmp_path, monkeypatch):
    from app.conversations import checkpoints

    service, _ = sticky()
    cache = HybridConversations(service.settings, tmp_path / "continuity.json")

    def full_disk(*args, **kwargs):
        raise OSError("Synthetic disk exhaustion")

    monkeypatch.setattr(checkpoints, "write_text", full_disk)
    job = request()
    cache.commit(
        "agent-a",
        "0",
        job,
        Message(role="assistant", content="Done"),
        "https://chat.deepseek.com/a/test",
        None,
        50,
        1,
    )
    assert cache.checkpoint_error
    assert cache.data["agent-a"].history
