import asyncio
import json
import re
from contextlib import aclosing
from time import perf_counter

import pytest

from app.browser.states import SubmissionState
from app.conversations.transfer import TransferStore, sha, split_exact
from app.errors import GatewayError
from app.protocol.events import ReasoningDelta, RetryNotice
from app.protocol.prompt import serialized_prompt
from app.protocol.schemas import Message
from tests.unit.test_hybrid import OUTPUT, HybridWorker, continuation, request, run, setup


class TransferWorker(HybridWorker):
    def __init__(self):
        super().__init__()
        self.adapter.transfer_receipt = self.receipt
        self.ack_bad = False
        self.ack_bad_once = False
        self.lose_ack = False
        self.activation_failure = False
        self.native_limit = None
        self.reject_part = False

    async def signature(self, *, previous=False):
        return sha(str(self.transcript[:-2] if previous else self.transcript))

    async def receipt(self, prompt, ack):
        return self.transcript[-2:] == [prompt, ack]

    async def generate(self, prompt, *, before_submit=None, **kwargs):
        self.submission = SubmissionState.PRE_SUBMIT
        if self.native_limit and len(prompt) > self.native_limit:
            error = GatewayError("prompt_message_too_large", "Editor prefix only.", 413)
            error.accepted_chars = self.native_limit
            error.accepted_bytes = self.native_limit
            raise error
        if before_submit is not None:
            replacement = await before_submit()
            if replacement:
                prompt = replacement
        self.prompts.append(prompt)
        if self.reject_part and prompt.startswith("[SeekBridge multipart"):
            self.reject_part = False
            self.submission = SubmissionState.REJECTED
            raise GatewayError("chat_exhausted", "Explicit native length rejection.", 503)
        self.submission = SubmissionState.SUBMITTED
        if prompt.startswith("[SeekBridge multipart"):
            ack = re.search(r"^SEEKBRIDGE_ACK .+$", prompt, re.M).group()
            answer = "Wrong receipt" if self.ack_bad or self.ack_bad_once else ack
            self.ack_bad_once = False
            self.transcript += [prompt, answer]
            self.stored_pages[self.page.url] = self.transcript.copy()
            self.submission = SubmissionState.COMPLETED
            yield ReasoningDelta("Internal receipt reasoning")
            yield answer
            if self.lose_ack:
                self.lose_ack = False
                raise GatewayError("connection_lost", "Lost final delivery signal.", 502)
        else:
            if self.activation_failure:
                self.submission = SubmissionState.SUBMITTED
                raise GatewayError("generation_timeout", "Activation outcome uncertain.", 504)
            self.transcript += [prompt, OUTPUT]
            self.stored_pages[self.page.url] = self.transcript.copy()
            self.submission = SubmissionState.COMPLETED
            yield OUTPUT


def fixture(tmp_path, **fields):
    service, _ = setup(
        context_transfer_dir=tmp_path,
        ui_message_max_chars=4096,
        ui_message_max_bytes=8192,
        submission_burst_size=0,
        **fields,
    )
    worker = TransferWorker()
    # Direct generate tests do not lease a worker; stream tests replace the pool.
    service.scheduler.pool.workers.clear()
    service.scheduler.pool.available = asyncio.Queue()
    service.scheduler.pool.add(worker)
    return service, worker


async def deliver(service, worker, prompt, job=None, **fields):
    return [
        item
        async for item in service.generate(
            worker, prompt, job or request(), "transfer-test", {}, perf_counter() + 60, **fields
        )
    ]


def manifest(tmp_path):
    return json.loads(next(tmp_path.glob("*.json")).read_text())


def test_unicode_split_and_disk_source_are_exact_and_separate_from_message_limit(tmp_path):
    source = ("汉🙂 é\r\n" * 4000) + "LAST_FACT"
    pieces = split_exact(source, 2077, 4099)
    assert "".join(pieces) == source
    assert all(len(part) <= 2077 and len(part.encode()) <= 4099 for part in pieces)
    transfer = TransferStore(tmp_path).open(
        "human-session", source, "https://chat.deepseek.com/a/test", 4096, 8192
    )
    assert transfer.data["total"] > 1
    with next(tmp_path.glob("*.md")).open(newline="", encoding="utf-8") as stream:
        assert stream.read() == source
    assert all(len(transfer.message(i)) <= 4096 for i in range(1, len(transfer.parts) + 1))
    assert "LAST_FACT" in transfer.parts[-1]


async def test_full_context_is_ordered_acknowledged_and_only_activation_emits_tools(tmp_path):
    service, worker = fixture(tmp_path)
    source = "Completed evidence, counterevidence, pending human task.\n" * 200
    items = await deliver(service, worker, source)
    data = manifest(tmp_path)
    assert data["state"] == "completed"
    assert data["acknowledged"] == data["total"] > 1
    transfer = TransferStore(tmp_path).open("other-session", source, worker.page.url, 4096, 8192)
    # Extract native slices using the actual transfer ID, never model summaries.
    actual_id = data["id"]
    pieces = [
        p.split(f"BEGIN_{actual_id}_{i}\n", 1)[1].rsplit(f"\nEND_{actual_id}_{i}", 1)[0]
        for i, p in enumerate(worker.prompts[:-1], 1)
    ]
    assert "".join(pieces) == source
    assert [x for x in items if isinstance(x, str)] == [OUTPUT]
    assert not any(isinstance(x, ReasoningDelta) for x in items)
    assert worker.prompts[-1].startswith("[SeekBridge ACTIVATE")
    assert len(transfer.activation()) < 4096


async def test_interrupt_after_ack_resumes_without_resending_accepted_parts(tmp_path):
    service, worker = fixture(tmp_path)
    source = "source with complete research state\n" * 240
    async with aclosing(
        service.generate(worker, source, request(), "first-http", {}, perf_counter() + 30)
    ) as stream:
        first = await anext(stream)
        second = await anext(stream)
        assert isinstance(first, RetryNotice) and second.attempt == 2
    assert manifest(tmp_path)["acknowledged"] == 1
    original_part = worker.prompts[0]
    # New service object models process-local cache loss; journal is durable.
    service, _ = fixture(tmp_path)
    await deliver(service, worker, source)
    assert worker.prompts.count(original_part) == 1
    assert manifest(tmp_path)["state"] == "completed"


async def test_lost_ack_completion_is_reconciled_from_exact_native_pair(tmp_path):
    service, worker = fixture(tmp_path)
    worker.lose_ack = True
    source = "pending source\n" * 600
    with pytest.raises(GatewayError, match="Lost final"):
        await deliver(service, worker, source)
    assert manifest(tmp_path)["pending"] == 1
    original = worker.prompts[0]
    await deliver(service, worker, source)
    assert worker.prompts.count(original) == 1
    assert manifest(tmp_path)["state"] == "completed"


async def test_wrong_receipt_never_activates_or_replays_uncertain_part(tmp_path):
    service, worker = fixture(tmp_path)
    worker.ack_bad = True
    source = "research facts\n" * 600
    with pytest.raises(GatewayError) as error:
        await deliver(service, worker, source)
    assert error.value.kind == "context_transfer_ack"
    assert not any("ACTIVATE" in p[:40] for p in worker.prompts)
    count = len(worker.prompts)
    with pytest.raises(GatewayError) as error:
        await deliver(service, worker, source)
    assert error.value.kind == "context_transfer_uncertain"
    assert len(worker.prompts) == count


async def test_uncertain_activation_never_automatically_replays(tmp_path):
    service, worker = fixture(tmp_path)
    worker.activation_failure = True
    source = "research facts\n" * 600
    with pytest.raises(GatewayError):
        await deliver(service, worker, source)
    assert manifest(tmp_path)["state"] == "activation_pending"
    count = len(worker.prompts)
    with pytest.raises(GatewayError) as error:
        await deliver(service, worker, source)
    assert error.value.kind == "context_transfer_uncertain"
    assert len(worker.prompts) == count


async def test_explicit_exhaustion_restarts_complete_transfer_once_in_new_chat(tmp_path):
    service, worker = fixture(tmp_path)
    worker.reject_part = True

    async def recover():
        await worker.prepare(None, False)
        return "complete source\n" * 600

    await deliver(service, worker, "complete source\n" * 600, recover_chat=recover)
    assert len(worker.prepared) == 1
    assert manifest(tmp_path)["state"] == "completed"


async def test_detected_editor_prefix_switches_to_smaller_parts_before_send(tmp_path):
    service, worker = fixture(tmp_path)
    service.settings.ui_message_max_chars = 8000
    worker.native_limit = 3500
    source = "Full source and failed attempts.\n" * 180
    await deliver(service, worker, source)
    assert all(len(p) <= 3500 for p in worker.prompts)
    assert manifest(tmp_path)["state"] == "completed"


async def test_changed_native_receipt_or_corrupt_archive_blocks_resume(tmp_path):
    service, worker = fixture(tmp_path)
    source = "retain all facts\n" * 600
    async with aclosing(
        service.generate(worker, source, request(), "first-http", {}, perf_counter() + 30)
    ) as stream:
        await anext(stream)
        await anext(stream)
    worker.transcript[-1] = "manual change"
    with pytest.raises(GatewayError) as error:
        await deliver(service, worker, source)
    assert error.value.kind == "context_transfer_changed"
    next(tmp_path.glob("*.md")).write_text("corrupt")
    with pytest.raises(GatewayError) as error:
        await deliver(service, worker, source)
    assert error.value.kind == "context_transfer_corrupt"


async def test_stream_commits_ordinary_contract_then_reuses_same_native_chat(tmp_path):
    service, worker = fixture(tmp_path, hybrid_chat_reuse_until_failure=True)
    job = request([Message(role="user", content="All previous evidence\n" * 400)])
    await run(service, job)
    assert job._harness_response["tool_calls"][0]["function"]["name"] == "read"
    assert next(tmp_path.glob("*.md")).read_text() == serialized_prompt(job)
    original_count = len(worker.prompts)
    await run(service, request(continuation(job)))
    assert len(worker.prompts) == original_count + 1
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"
    assert worker.prepared[-1] == (None, True)


async def test_bad_ingestion_reconstructs_complete_source_once_before_activation(tmp_path):
    service, worker = fixture(tmp_path, hybrid_chat_reuse_until_failure=True)
    worker.ack_bad_once = True
    job = request([Message(role="user", content="All historical facts\n" * 400)])
    await run(service, job)
    assert len(worker.prepared) == 2
    assert service.metrics.samples[-1]["context_transfer_recovery_count"] == 1
    assert job._harness_response["tool_calls"]
    assert len(list(tmp_path.glob("*.receipt"))) == 2
    assert all(file.read_text() == serialized_prompt(job) for file in tmp_path.glob("*.md"))


async def test_repeated_bad_ingestion_has_one_reconstruction_and_no_activation(tmp_path):
    service, worker = fixture(tmp_path, hybrid_chat_reuse_until_failure=True)
    worker.ack_bad = True
    with pytest.raises(GatewayError) as error:
        await run(service, request([Message(role="user", content="All facts\n" * 700)]))
    assert error.value.kind == "context_transfer_ack"
    assert len(worker.prepared) == 2
    assert all(not p.startswith("[SeekBridge ACTIVATE") for p in worker.prompts)


async def test_large_reconstruction_callback_is_split_before_send(tmp_path):
    service, worker = fixture(tmp_path)

    async def verify():
        return "Complete restored history\n" * 300

    await deliver(service, worker, "Small incremental turn", verify_reuse=verify)
    assert all(len(p) < 4096 for p in worker.prompts)
    assert worker.prompts[0].startswith("[SeekBridge multipart")


async def test_proven_presend_activation_failure_can_reconstruct_without_replaying(tmp_path):
    service, worker = fixture(tmp_path, hybrid_chat_reuse_until_failure=True)
    original = worker.generate
    reject_once = True

    async def generate(prompt, **kwargs):
        nonlocal reject_once
        if prompt.startswith("[SeekBridge ACTIVATE") and reject_once:
            reject_once = False
            worker.submission = SubmissionState.PRE_SUBMIT
            await kwargs["before_submit"]()
            raise GatewayError("context_transfer_changed", "Pre-Send guard changed.", 409)
        async for item in original(prompt, **kwargs):
            yield item

    worker.generate = generate
    await run(service, request([Message(role="user", content="Full original research.\n" * 300)]))
    assert len(worker.prepared) == 2
    assert sum(p.startswith("[SeekBridge ACTIVATE") for p in worker.prompts) == 1
    assert manifest(tmp_path)["state"] == "completed"


@pytest.mark.parametrize("corruption", ["null", "{}", "bad-json", "missing-source", "bad-plan"])
def test_invalid_saved_metadata_or_missing_source_never_silently_restarts(tmp_path, corruption):
    store = TransferStore(tmp_path)
    transfer = store.open(
        "session", "Exact full context\n" * 500, "https://chat.deepseek.com/a/one", 4096, 8192
    )
    if corruption == "missing-source":
        next(tmp_path.glob("*.md")).unlink()
    elif corruption == "bad-plan":
        transfer.data["total"] += 1
        transfer.save()
    else:
        transfer.path.write_text(corruption)
    with pytest.raises(GatewayError) as error:
        store.open("session", transfer.source, transfer.data["url"], 4096, 8192)
    assert error.value.kind == "context_transfer_corrupt"
