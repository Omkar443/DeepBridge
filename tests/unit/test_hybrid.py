import asyncio
from time import perf_counter
from types import SimpleNamespace

import httpx
import pytest

from app.browser.pool import WorkerPool
from app.browser.states import SubmissionState
from app.config import Settings
from app.conversations.hybrid import HybridConversations
from app.conversations.store import ConversationStore
from app.errors import GatewayError
from app.main import create_app
from app.observability.metrics import Metrics
from app.protocol.schemas import ChatRequest, Message
from app.scheduler.scheduler import EmbeddedScheduler
from app.service import ChatService
from tests.fakes import FakeWorker, fake_lifespan

TOOLS = [{"type": "function", "function": {"name": "read", "parameters": {"type": "object"}}}]
OUTPUT = (
    '```json\n{"content":"Inspecting evidence.","tool_calls":[{"name":"read","arguments":{}}]}\n```'
)


class HybridWorker(FakeWorker):
    def __init__(self):
        super().__init__("fixture")
        self.transcript = []
        self.stored_pages = {}
        self.changed = False
        self.outputs = []
        self.adapter = SimpleNamespace(
            restore_chat=self.restore_chat,
            restore_conversation=self.restore,
            conversation_signature=self.signature,
        )

    async def signature(self, *, previous=False):
        text = self.transcript[:-2] if previous else self.transcript
        return str(text) if text else None

    async def restore(self, url, signature):
        if self.changed:
            return False
        self.transcript = self.stored_pages.get(url, self.transcript).copy()
        self.page.url = url
        return await self.signature() == signature

    async def restore_chat(self, url):
        if self.changed:
            return False
        self.transcript = self.stored_pages.get(url, self.transcript).copy()
        self.page.url = url
        return True

    async def prepare(self, conversation_id, reuse):
        await super().prepare(conversation_id, reuse)
        if not reuse:
            self.transcript = []
            self.page.url = f"https://chat.deepseek.com/a/chat-{len(self.prepared)}"

    async def generate(self, prompt, *, before_submit=None, **kwargs):
        if before_submit:
            prompt = await before_submit() or prompt
        self.prompts.append(prompt)
        self.transcript.append(prompt)
        self.submission = SubmissionState.STREAMING
        output = self.outputs.pop(0) if self.outputs else OUTPUT
        yield output
        self.transcript.append(output)
        self.stored_pages[self.page.url] = self.transcript.copy()
        self.submission = SubmissionState.COMPLETED


def setup(**fields):
    settings = Settings(
        _env_file=None,
        **{
            "submission_interval_seconds": 0,
            "hybrid_chat_reuse_until_failure": False,
            "ui_message_max_chars": 900000,
            "ui_message_max_bytes": 2000000,
            **fields,
        },
    )
    pool = WorkerPool()
    worker = HybridWorker()
    pool.add(worker)
    service = ChatService(
        settings, EmbeddedScheduler(pool, settings), ConversationStore(10), Metrics()
    )
    return service, worker


def request(messages=None, session="agent-a", epoch="0", **fields):
    job = ChatRequest(
        model="deepseek-ui-harness",
        messages=messages or [Message(role="user", content="Audit the complete original source.")],
        tools=fields.pop("tools", TOOLS),
        **fields,
    )
    job._hybrid_session = session
    job._hybrid_epoch = epoch
    return job


async def run(service, job):
    return [item async for item in service.stream(job, "fixture", {})]


def continuation(first):
    answer = Message.model_validate(first._harness_response)
    return [
        *first.messages,
        answer,
        Message(
            role="tool",
            tool_call_id=answer.tool_calls[0].id,
            content="Exact source evidence, including counterevidence.",
        ),
    ]


async def test_exact_prefix_reuses_and_binds_tool_ids_without_repeated_source():
    service, worker = setup()
    first = request()
    await run(service, first)
    second = request(continuation(first))
    await run(service, second)
    assert worker.prepared == [(None, False), (None, True)]
    assert "Audit the complete original source." not in worker.prompts[1]
    assert "Exact source evidence" in worker.prompts[1]
    assert first._harness_response["tool_calls"][0]["id"] in worker.prompts[1]
    assert "Available functions" not in worker.prompts[1]
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"


@pytest.mark.parametrize(
    "change", ["epoch", "system", "source", "tools", "thinking", "browser", "turns", "chars", "ttl"]
)
async def test_changed_context_or_policy_reconstructs_full_request(change):
    service, worker = setup()
    first = request()
    await run(service, first)
    second = request(continuation(first))
    record = service.hybrid.data["agent-a"]
    if change == "epoch":
        second._hybrid_epoch = "10"
    if change == "system":
        second.messages.insert(0, Message(role="system", content="New policy"))
    if change == "source":
        second.messages[0] = Message(role="user", content="Edited original source")
    if change == "tools":
        second.tools[0].function.description = "Changed function"
    if change == "thinking":
        service.settings.deepthink_enabled = not service.settings.deepthink_enabled
    if change == "browser":
        worker.changed = True
    if change == "turns":
        service.settings.hybrid_chat_max_turns = 24
        record.turns = service.settings.hybrid_chat_max_turns
    if change == "chars":
        record.chars = service.settings.hybrid_chat_max_chars
    if change == "ttl":
        service.settings.hybrid_chat_idle_seconds = 1800
        record.touched = perf_counter() - 2000
    await run(service, second)
    assert worker.prepared[-1] == (None, False)
    assert "Available functions" in worker.prompts[-1]
    assert service.metrics.samples[-1]["hybrid_mode"] == "fresh"


async def test_completed_invalid_response_is_corrected_in_same_chat_and_next_turn_reuses():
    service, worker = setup()
    first = request()
    await run(service, first)
    second = request(continuation(first))
    worker.outputs = ["{invalid", OUTPUT]
    await run(service, second)
    assert worker.prepared[-2:] == [(None, True), (None, True)]
    assert "Audit the complete original source." not in worker.prompts[-2]
    assert "response format correction" in worker.prompts[-1]
    assert "No tools from that response were executed" in worker.prompts[-1]
    assert service.hybrid.data["agent-a"].turns == 3
    assert service.hybrid.data["agent-a"].chars >= sum(map(len, worker.transcript))
    await run(service, request(continuation(second)))
    assert worker.prepared[-1] == (None, True)
    assert service.hybrid.data["agent-a"].turns == 4


async def test_long_session_and_idle_gap_keep_verified_chat_without_repeating_source():
    service, worker = setup(submission_burst_size=0)
    job = request()
    await run(service, job)
    url = worker.page.url
    for _ in range(30):
        service.hybrid.data["agent-a"].touched = perf_counter() - 7200
        job = request(continuation(job))
        await run(service, job)
        assert worker.page.url == url
        assert worker.prepared[-1] == (None, True)
        assert "Audit the complete original source." not in worker.prompts[-1]
    assert service.hybrid.data["agent-a"].turns == 31


async def test_large_realistic_history_exceeds_old_guard_without_rotating():
    service, worker = setup(submission_burst_size=0)
    first = request([Message(role="user", content="Original complete project evidence.\n" * 2200)])
    await run(service, first)
    job = first
    for i in range(20):
        messages = continuation(job)
        messages[-1].content = f"Independent evidence {i}:\n" + "Exact original source.\n" * 500
        job = request(messages)
        await run(service, job)
        assert worker.prepared[-1] == (None, True)
    record = service.hybrid.data["agent-a"]
    assert 300000 < record.bytes < service.settings.context_budget_bytes
    assert len(worker.prepared) == 21
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"


async def test_accumulated_utf8_budget_rotates_even_if_character_budget_fits():
    from app.conversations.hybrid import continuation_prompt
    from app.protocol.prompt import serialized_prompt

    service, worker = setup()
    first = request([Message(role="user", content="漢" * 500)])
    await run(service, first)
    record = service.hybrid.data["agent-a"]
    assert record.bytes == sum(len(text.encode("utf-8")) for text in worker.transcript)
    messages = continuation(first)
    messages[-1].content = "漢" * 600
    second = request(messages)
    service.settings.context_budget_bytes = len(serialized_prompt(second).encode("utf-8"))
    assert (
        record.bytes + len(continuation_prompt(messages, record).encode("utf-8"))
        > service.settings.context_budget_bytes
    )
    await run(service, second)
    assert worker.prepared[-1] == (None, False)
    assert service.metrics.samples[-1]["hybrid_reason"] == "byte_budget"


async def test_native_dsml_is_corrected_in_same_chat_before_any_tool_is_exposed():
    service, worker = setup()
    worker.outputs = [
        '<｜｜DSML｜｜ calls><｜｜DSML｜｜ invoke name="read">'
        "bad</｜｜DSML｜｜ invoke></｜｜DSML｜｜ calls>",
        OUTPUT,
    ]
    job = request()
    await run(service, job)
    assert worker.prepared == [(None, False), (None, True)]
    assert "response format correction" in worker.prompts[-1]
    assert len(job._harness_response["tool_calls"]) == 1
    assert service.metrics.samples[-1]["response_repair"] == "same_chat"


async def test_short_followup_keeps_chat_even_when_wrapper_has_no_byte_savings():
    service, worker = setup()
    first = request([Message(role="user", content="Hi")], tools=None)
    worker.outputs = ["Hello", "Ready"]
    await run(service, first)
    second = request(
        [
            *first.messages,
            Message(role="assistant", content="Hello"),
            Message(role="user", content="Proceed"),
        ],
        tools=None,
    )
    await run(service, second)
    assert worker.prepared == [(None, False), (None, True)]
    assert (
        service.metrics.samples[-1]["hybrid_submitted_chars"]
        > service.metrics.samples[-1]["hybrid_full_chars"]
    )


async def test_invalid_response_without_repair_budget_reconstructs_full_request():
    service, worker = setup(hybrid_chat_max_chars=1024)
    first = request()
    worker.outputs = ["{" + "x" * 1100, OUTPUT]
    await run(service, first)
    assert worker.prepared == [(None, False), (None, False)]
    assert "Audit the complete original source." in worker.prompts[-1]


async def test_invalid_format_repair_is_bounded_and_never_exposes_invalid_calls():
    service, worker = setup()
    worker.outputs = ["{bad", "{still bad", "{also bad"]
    job = request()
    with pytest.raises(GatewayError):
        await run(service, job)
    assert len(worker.prompts) == 3
    assert job._harness_response is None
    assert "agent-a" not in service.hybrid.data


async def test_transient_post_generation_scan_is_rechecked_before_forgetting_lane():
    service, worker = setup()
    first = request()
    await run(service, first)
    original = worker.signature
    unsettled = False
    failed_once = False

    async def signature(*, previous=False):
        nonlocal unsettled, failed_once
        if len(worker.transcript) == 4:
            if not previous and not failed_once:
                unsettled = failed_once = True
                return None
            if previous and unsettled:
                return None
            unsettled = False
        return await original(previous=previous)

    worker.adapter.conversation_signature = signature
    second = request(continuation(first))
    await run(service, second)
    assert "agent-a" in service.hybrid.data
    assert service.metrics.samples[-1]["transcript_recheck"] == "matched"
    await run(service, request(continuation(second)))
    assert worker.prepared == [(None, False), (None, True), (None, True)]


async def test_delayed_virtual_row_settle_keeps_verified_chat():
    service, worker = setup()
    first = request()
    await run(service, first)
    original = worker.signature
    scans = 0

    async def signature(*, previous=False):
        nonlocal scans
        if len(worker.transcript) == 4:
            if not previous:
                scans += 1
            if scans < 3:
                return None
        return await original(previous=previous)

    worker.adapter.conversation_signature = signature
    second = request(continuation(first))
    await run(service, second)
    assert service.metrics.samples[-1]["transcript_recheck"] == "matched"
    assert "agent-a" in service.hybrid.data
    await run(service, request(continuation(second)))
    assert worker.prepared == [(None, False), (None, True), (None, True)]


async def test_partial_virtual_rows_remount_same_chat_before_reuse():
    service, worker = setup()
    first = request()
    await run(service, first)
    original = worker.signature
    remounted = False

    async def signature(*, previous=False):
        if len(worker.transcript) == 4 and previous and not remounted:
            return None
        return await original(previous=previous)

    async def metadata():
        return {"transcript_scan": {"virtual": True, "messages": 3, "valid": False}}

    async def refresh(url):
        nonlocal remounted
        assert url == worker.page.url
        remounted = True
        return True

    worker.adapter.conversation_signature = signature
    worker.adapter.conversation_metadata = metadata
    worker.adapter.refresh_conversation = refresh
    second = request(continuation(first))
    await run(service, second)
    assert remounted
    assert service.metrics.samples[-1]["transcript_recheck"] == "remounted"
    assert "agent-a" in service.hybrid.data
    await run(service, request(continuation(second)))
    assert worker.prepared == [(None, False), (None, True), (None, True)]


async def test_interleaved_agents_restore_separate_native_chats():
    service, worker = setup()
    first = request(session="a")
    await run(service, first)
    a_url = worker.page.url
    other = request(session="b")
    await run(service, other)
    b_url = worker.page.url
    await run(service, request(continuation(first), session="a"))
    assert worker.page.url == a_url and a_url != b_url
    assert worker.prepared[-1] == (None, True)


async def test_cancel_and_uncertain_failure_invalidate_lane_without_tool_replay():
    service, worker = setup()
    first = request()
    await run(service, first)

    async def failing(*args, **kwargs):
        worker.submission = SubmissionState.SUBMITTED
        raise GatewayError("generation_timeout", "Uncertain outcome", 504)
        yield

    worker.generate = failing
    with pytest.raises(GatewayError):
        await run(service, request(continuation(first)))
    assert not service.hybrid.data and worker.aborted


async def test_closed_browser_before_send_is_typed_and_never_replayed():
    service, worker = setup()
    closed_error = type("TargetClosedError", (Exception,), {})

    async def closed(*args, **kwargs):
        worker.submission = SubmissionState.PRE_SUBMIT
        raise closed_error("PRIVATE_PAGE_DATA")
        yield

    worker.generate = closed
    with pytest.raises(GatewayError) as caught:
        await run(service, request())
    assert caught.value.kind == "browser_unavailable"
    assert caught.value.status == 503
    assert "PRIVATE_PAGE_DATA" not in caught.value.message
    assert not worker.prompts and not service.hybrid.data


async def test_cancelled_stream_cannot_leave_reusable_record():
    service, worker = setup()
    first = request()
    await run(service, first)
    entered = asyncio.Event()

    async def hanging(*args, **kwargs):
        worker.submission = SubmissionState.SUBMITTED
        entered.set()
        await asyncio.Event().wait()
        yield

    worker.generate = hanging
    task = asyncio.create_task(run(service, request(continuation(first))))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not service.hybrid.data


async def test_clients_without_session_header_remain_stateless():
    service, worker = setup()
    first = request(session=None)
    await run(service, first)
    await run(service, request(continuation(first), session=None))
    assert worker.prepared == [(None, False), (None, False)]
    assert not service.hybrid.data


def test_cache_is_bounded_and_retains_only_hashes_not_evidence():
    settings = Settings(_env_file=None, hybrid_chat_cache_size=1)
    cache = HybridConversations(settings)
    job = request()
    answer = Message(role="assistant", content="Private finding")
    for key in ["a", "b"]:
        cache.commit(
            key, "0", job, answer, "https://chat.deepseek.com/a/fixture", "signature", 10, 1
        )
    assert list(cache.data) == ["b"]
    assert "Private finding" not in repr(cache.data)
    assert "Audit the complete original source" not in repr(cache.data)


async def test_optional_cache_probe_failure_does_not_discard_validated_answer():
    service, worker = setup()

    async def failed_probe(**kwargs):
        raise RuntimeError("DOM unavailable")

    worker.adapter.conversation_signature = failed_probe
    job = request()
    await run(service, job)
    assert job._harness_response["content"] == "Inspecting evidence."
    assert not service.hybrid.data
    assert service.metrics.samples[-1]["hybrid_reason"] == "cache_probe_unavailable"


async def test_http_hybrid_metadata_is_private_validated_and_does_not_change_json_contract():
    settings = Settings(_env_file=None, local_api_key="FIXTURE", submission_interval_seconds=0)
    app = create_app(settings, fake_lifespan(settings))
    body = {"model": "deepseek-ui-harness", "messages": [{"role": "user", "content": "test"}]}
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def signature():
            return "safe-fixture"

        worker.adapter = SimpleNamespace(conversation_signature=signature)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"Authorization": "Bearer FIXTURE"},
        ) as client:
            response = await client.post(
                "/v1/chat/completions",
                json=body,
                headers={"x-deepbridge-session": "agent-a", "x-deepbridge-epoch": "0"},
            )
            assert response.status_code == 200
            assert response.json()["choices"][0]["message"]["content"] == "PONG"
            assert "agent-a" not in repr(app.state.service.metrics.samples)
            assert len(app.state.service.hybrid.data) == 1
            assert (
                await client.post(
                    "/v1/chat/completions", json=body, headers={"x-deepbridge-session": "../bad"}
                )
            ).status_code == 400
