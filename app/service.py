import asyncio
import logging
import math
from collections.abc import AsyncIterator
from contextlib import aclosing
from time import perf_counter

import anyio

from app.browser.states import SubmissionState, WorkerState
from app.config import Settings
from app.conversations.delivery import deliver
from app.conversations.hybrid import HybridConversations, continuation_prompt, owned_chat_url
from app.conversations.store import Conversation, ConversationStore
from app.errors import CONTROL_BLOCKS, GatewayError, context_bytes_exceeded, prompt_too_long
from app.observability.metrics import Metrics
from app.protocol.events import ReasoningDelta, RetryNotice
from app.protocol.harness import instructions, parse_response
from app.protocol.message_adapter import serialize_messages
from app.protocol.schemas import ChatRequest, Message
from app.scheduler.scheduler import EmbeddedScheduler
from app.scheduler.throttle import SubmissionThrottle


class ChatService:
    def __init__(
        self,
        settings: Settings,
        scheduler: EmbeddedScheduler,
        store: ConversationStore,
        metrics: Metrics,
    ) -> None:
        self.settings, self.scheduler, self.store, self.metrics = (
            settings,
            scheduler,
            store,
            metrics,
        )
        self.tasks: set[asyncio.Task] = set()
        self.drained = asyncio.Event()
        self.drained.set()
        self.throttle = SubmissionThrottle(settings)
        self.hybrid = HybridConversations(settings)

    async def generate(
        self,
        worker,
        prompt,
        request,
        request_id,
        timings,
        deadline,
        verify_reuse=None,
        recover_chat=None,
    ):
        """Per-message delivery is independent from the full working-context budget."""
        worker._transfer_signature = None
        chars, byte_limit = self.settings.ui_message_max_chars, self.settings.ui_message_max_bytes
        eligible = request.model == "deepseek-ui-harness" and not request._website_search
        if eligible and hasattr(getattr(worker, "adapter", None), "message_input_limits"):
            chars, byte_limit = await worker.adapter.message_input_limits()
        adaptations, exposed = 0, False

        async def verify():
            nonlocal prompt
            replacement = await verify_reuse() if verify_reuse is not None else None
            if replacement is not None:
                prompt = replacement
                if (
                    eligible
                    and not multipart
                    and (len(prompt) > chars or len(prompt.encode("utf-8")) > byte_limit)
                ):
                    error = GatewayError(
                        "prompt_message_too_large",
                        "Rebuilt context requires multipart delivery; nothing was sent.",
                        413,
                    )
                    error.accepted_chars, error.accepted_bytes = chars, byte_limit
                    raise error
            return replacement

        while True:
            multipart = eligible and (
                len(prompt) > chars or len(prompt.encode("utf-8")) > byte_limit
            )
            stream = (
                deliver(
                    self,
                    worker,
                    prompt,
                    request,
                    request_id,
                    timings,
                    deadline,
                    (chars, byte_limit),
                    verify if verify_reuse else None,
                )
                if multipart
                else self._generate_single(
                    worker,
                    prompt,
                    request,
                    request_id,
                    timings,
                    deadline,
                    verify if verify_reuse else None,
                    recover_chat,
                )
            )
            try:
                async with aclosing(stream) as source:
                    async for item in source:
                        if not isinstance(item, RetryNotice):
                            exposed = True
                        yield item
                return
            except GatewayError as exc:
                if (
                    multipart
                    and not exposed
                    and recover_chat is not None
                    and exc.kind
                    in {
                        "context_transfer_ack",
                        "context_transfer_changed",
                        "context_transfer_uncertain",
                    }
                    and not getattr(exc, "activation_uncertain", False)
                    and not timings.get("context_transfer_recovery_count")
                    and deadline - perf_counter() > self.settings.page_ready_timeout_seconds * 2
                ):
                    # Ingestion is internal: no tool calls have been exposed and
                    # activation has not started. A damaged transfer can safely
                    # reconstruct its complete source once in a replacement chat.
                    prompt = await recover_chat()
                    timings["context_transfer_recovery_count"] = 1
                    timings["hybrid_reason"] = "context_transfer_unusable"
                    verify_reuse = None
                    yield RetryNotice(2, "context_transfer_reconstruct")
                    continue
                if (
                    eligible
                    and not exposed
                    and exc.kind == "prompt_message_too_large"
                    and worker.submission == SubmissionState.PRE_SUBMIT
                    and adaptations < 2
                ):
                    chars = min(chars, int(getattr(exc, "accepted_chars", chars) * 0.9))
                    byte_limit = min(
                        byte_limit, int(getattr(exc, "accepted_bytes", byte_limit) * 0.9)
                    )
                    adaptations += 1
                    timings["context_transfer_limit_adjustments"] = adaptations
                    continue
                if (
                    multipart
                    and exc.kind == "chat_exhausted"
                    and recover_chat is not None
                    and not exposed
                    and not timings.get("chat_recovery_count")
                    and worker.submission in {SubmissionState.PRE_SUBMIT, SubmissionState.REJECTED}
                    and deadline - perf_counter() > self.settings.page_ready_timeout_seconds * 2
                ):
                    prompt = await recover_chat()
                    timings["chat_recovery_count"] = 1
                    verify_reuse = None
                    yield RetryNotice(2, "chat_exhausted")
                    continue
                raise

    async def _generate_single(
        self,
        worker,
        prompt,
        request,
        request_id,
        timings,
        deadline,
        verify_reuse=None,
        recover_chat=None,
        transfer_receipt=False,
    ):
        """Resubmit only proven output-free rejections; never uncertain execution."""
        resend = False
        while True:
            await self.throttle.wait(deadline)

            async def before_submit(resending=resend, verify=verify_reuse):
                await self.throttle.wait(deadline, reserve=True)
                if verify is not None and not resending:
                    return await verify()
                return None

            output_seen = False
            try:
                async with aclosing(
                    worker.generate(
                        prompt,
                        deadline=deadline,
                        json_envelope=bool(request.tools),
                        before_submit=before_submit,
                        **(
                            {"buffer_content": True}
                            if request._website_search or transfer_receipt
                            else {}
                        ),
                        **({"search_enabled": True} if request._website_search else {}),
                        **({"resend_rejected": True} if resend else {}),
                    )
                ) as source:
                    async for delta in source:
                        output_seen = True
                        yield delta
                self.throttle.successful()
                return
            except GatewayError as exc:
                if (
                    exc.kind == "chat_exhausted"
                    and recover_chat is not None
                    and not output_seen
                    and worker.submission in {SubmissionState.PRE_SUBMIT, SubmissionState.REJECTED}
                    and not timings.get("chat_recovery_count")
                    and deadline - perf_counter() > self.settings.page_ready_timeout_seconds * 2
                ):
                    prompt = await recover_chat()
                    timings["chat_recovery_count"] = 1
                    verify_reuse = None
                    resend = False
                    yield RetryNotice(2, "chat_exhausted")
                    continue
                if exc.kind != "message_frequency_rejected":
                    if exc.kind == "rate_limited":
                        self.throttle.rejected()
                    raise
                delay = self.throttle.rejected()
                retries = timings.get("frequency_retry_count", 0)
                can_retry = (
                    worker.submission == SubmissionState.REJECTED
                    and not output_seen
                    and not request.conversation_id
                    and retries < self.settings.message_frequency_retries
                    and deadline - perf_counter()
                    > delay + self.settings.page_ready_timeout_seconds * 2
                )
                if not can_retry:
                    exc.retry_after = max(1, math.ceil(delay))
                    raise
                timings["frequency_retry_count"] = retries + 1
                timings["frequency_cooldown_seconds"] = delay
                logging.getLogger("gateway").warning(
                    "message_frequency_resend",
                    extra={
                        "fields": {
                            "request_id": request_id,
                            "retry": retries + 1,
                            "cooldown_seconds": delay,
                        }
                    },
                )
                yield RetryNotice(retries + 2, "message_frequency_rejected")
                resend = True

    async def stream(
        self,
        request: ChatRequest,
        request_id: str,
        timings: dict,
        *,
        request_deadline: float | None = None,
    ) -> AsyncIterator[str | ReasoningDelta | RetryNotice]:
        started = perf_counter()
        task = asyncio.current_task()
        assert task is not None
        self.tasks.add(task)
        self.drained.clear()
        self.metrics.total += 1
        successful = False
        worker = None
        hybrid_key = request._hybrid_session if self.settings.hybrid_chat_enabled else None
        sticky = bool(hybrid_key and self.settings.hybrid_chat_reuse_until_failure)
        native_url = None
        record = None
        signature = None
        browser_chars = 0
        prepared_chat = False
        try:
            deadline = request_deadline or started + self.settings.request_timeout_seconds
            await self.throttle.wait(deadline)
            async with self.scheduler.lease(
                ("hybrid:" + hybrid_key) if hybrid_key else request.conversation_id,
                timings,
                deadline=deadline,
            ) as worker:
                old = self.store.get(request.conversation_id)
                messages = request.messages
                if old and len(messages) == 1:
                    messages = old.messages + messages
                prefix_matches = bool(old and messages[:-1] == old.messages)
                reuse = bool(
                    request.conversation_id
                    and old
                    and prefix_matches
                    and old.worker_id == worker.id
                    and worker.conversation_id == request.conversation_id
                )
                if not request.conversation_id and request._serialized_prompt is not None:
                    prompt = request._serialized_prompt
                else:
                    prompt = serialize_messages(messages[-1:] if reuse else messages)
                    if request.model == "deepseek-ui-harness":
                        prompt += instructions(request)
                if len(prompt) > self.settings.max_prompt_chars:
                    raise prompt_too_long(len(prompt), self.settings.max_prompt_chars)
                if len(prompt.encode("utf-8")) > self.settings.context_budget_bytes:
                    raise context_bytes_exceeded(
                        len(prompt.encode("utf-8")), self.settings.context_budget_bytes
                    )
                full_prompt = prompt
                if hybrid_key:
                    record, reason = self.hybrid.candidate(
                        hybrid_key, request._hybrid_epoch, request
                    )
                    if record:
                        incremental = (
                            full_prompt
                            if sticky and (reason != "matched" or not record.signature)
                            else continuation_prompt(messages, record)
                        )
                        if len(incremental) > self.settings.max_prompt_chars or (
                            sticky
                            and len(incremental.encode("utf-8"))
                            > self.settings.context_budget_bytes
                        ):
                            if sticky:
                                incremental, reason = full_prompt, "rebase_incremental_budget"
                            else:
                                record, reason = None, "incremental_budget"
                        elif (
                            not sticky
                            and record.chars + len(incremental)
                            > self.settings.hybrid_chat_max_chars
                        ):
                            record, reason = None, "character_budget"
                        elif (
                            not sticky
                            and record.bytes + len(incremental.encode("utf-8"))
                            > self.settings.context_budget_bytes
                        ):
                            record, reason = None, "byte_budget"
                    timings["hybrid_mode"] = "fresh"
                    timings["hybrid_reason"] = reason
                    timings["hybrid_initial_reason"] = reason
                timings["worker_id"] = worker.id
                buffered = bool(request.tools and not self.settings.harness_stream_final_content)
                reasoning_chars = 0
                answer = None
                repair_signature = None
                repair_same_chat = False
                repair_chars = 0
                repair_bytes = 0
                repair_turns = 0
                repair_prompt = (
                    "[SeekBridge response format correction]\n"
                    "Your preceding response failed the function-response contract. "
                    "No tools from that response were executed. Return that answer again in "
                    "the required format, preserving intended arguments exactly. Do not claim "
                    "execution or advance to new operations. Return exactly one fenced JSON "
                    'object: {"content":"progress or final answer, or null",'
                    '"tool_calls":[{"name":"function_name","arguments":{}}]}. '
                    "Use only the available function names and their original parameter schemas "
                    "and tool-choice constraints. Omit call IDs and type wrappers. Arguments "
                    "must be JSON objects. For a final answer use an empty tool_calls array. "
                    "Escape string contents correctly; add no text outside the fenced block."
                    " A promise to check something is not completion. If work remains, return "
                    "the next actual tool call. If blocked, state the actual blocker explicitly."
                )
                base_repair_prompt = repair_prompt
                for attempt in range(self.settings.harness_response_retries + 1):
                    timings["attempts"] = attempt + 1
                    prompt = full_prompt
                    signature = None
                    reuse_existing = False
                    thinking_at_prepare = self.settings.deepthink_enabled
                    preparing = perf_counter()
                    try:
                        async with asyncio.timeout(max(0, deadline - perf_counter())):
                            if repair_signature or repair_same_chat:
                                prompt, signature = repair_prompt, repair_signature
                                reuse_existing = repair_same_chat
                            if hybrid_key:
                                if record and attempt == 0:
                                    if sticky and hasattr(worker.adapter, "restore_chat"):
                                        restored = await worker.adapter.restore_chat(record.url)
                                        if restored:
                                            native_url = record.url
                                            current = None
                                            probe = worker.adapter.conversation_signature
                                            try:
                                                async with asyncio.timeout(
                                                    min(10, max(0, deadline - perf_counter()))
                                                ):
                                                    current = await probe()
                                            except Exception:
                                                pass
                                            exact = bool(
                                                record.signature and current == record.signature
                                            )
                                            if not exact:
                                                incremental = full_prompt
                                                timings["hybrid_reason"] = "rebase_browser_changed"
                                            signature = current
                                            reuse_existing = True
                                    else:
                                        restored = await worker.adapter.restore_conversation(
                                            record.url, record.signature
                                        )
                                        if restored:
                                            signature = record.signature
                                            if sticky:
                                                native_url = record.url
                                                reuse_existing = True
                                    if restored:
                                        prompt = incremental
                                        if not sticky:
                                            signature = record.signature
                                        timings["hybrid_mode"] = (
                                            "rebase"
                                            if sticky and prompt == full_prompt
                                            else "reuse"
                                        )
                                    else:
                                        native_url = None
                                        timings["hybrid_reason"] = (
                                            "chat_unavailable" if sticky else "browser_changed"
                                        )
                                # Invalidate BEFORE any generation: cancellation,
                                # rejection, parsing failure or disconnect cannot
                                # leave a stale reusable record behind.
                                self.hybrid.forget(hybrid_key)
                            await worker.prepare(
                                request.conversation_id,
                                signature is not None
                                or reuse_existing
                                or (reuse if attempt == 0 and not hybrid_key else False),
                            )
                            if sticky:
                                native_url = worker.page.url
                                prepared_chat = True
                            if request._website_search:
                                await worker.adapter.configure_search(True)
                    except TimeoutError:
                        raise GatewayError(
                            "request_timeout", "Request preparation timed out.", 504
                        ) from None
                    timings["prepare_ms"] = (
                        timings.get("prepare_ms", 0) + (perf_counter() - preparing) * 1000
                    )
                    content = []
                    content_chars = 0
                    content_bytes = 0
                    attempt_reasoning_chars = 0
                    attempt_reasoning_bytes = 0

                    async def verify_reuse(expected_url=native_url):
                        nonlocal prompt, signature, record, repair_chars, repair_bytes, repair_turns
                        expected = signature
                        if sticky and expected_url:
                            if worker.page.url != expected_url:
                                raise GatewayError(
                                    "browser_context_changed",
                                    "The selected chat changed before Send; nothing was submitted.",
                                    409,
                                )
                            if expected is None or prompt == full_prompt:
                                return None
                        if expected is None:
                            return None
                        # A native virtual list may settle its measured row heights
                        # only after a full scroll. Confirm a mismatch once before
                        # discarding the lane; actual edits must still match exactly.
                        if (
                            await worker.adapter.conversation_signature() != expected
                            and await worker.adapter.conversation_signature() != expected
                        ):
                            await worker.adapter.observer.close()
                            if sticky and expected_url:
                                prompt, signature = full_prompt, None
                                timings["hybrid_mode"] = "rebase"
                                timings["hybrid_reason"] = "rebase_browser_changed_before_send"
                                return full_prompt
                            await worker.prepare(None, False)
                            prompt, signature, record = full_prompt, None, None
                            repair_chars, repair_turns = 0, 0
                            repair_bytes = 0
                            timings["hybrid_mode"] = "fresh"
                            timings["hybrid_reason"] = "browser_changed_before_send"
                            return full_prompt
                        return None

                    async def recover_chat():
                        nonlocal prompt, signature, record, native_url
                        nonlocal repair_chars, repair_bytes, repair_turns
                        await worker.prepare(None, False)
                        prompt, signature, record = full_prompt, None, None
                        native_url = worker.page.url
                        repair_chars = repair_bytes = repair_turns = 0
                        timings["hybrid_mode"] = "fresh"
                        timings["hybrid_reason"] = "chat_exhausted"
                        return full_prompt

                    async with aclosing(
                        self.generate(
                            worker,
                            prompt,
                            request,
                            request_id,
                            timings,
                            deadline,
                            verify_reuse
                            if signature is not None or (sticky and native_url)
                            else None,
                            recover_chat=recover_chat if sticky else None,
                        )
                    ) as source:
                        async for delta in source:
                            if isinstance(delta, RetryNotice):
                                yield delta
                                current_task = asyncio.current_task()
                                if current_task is not None and current_task is not task:
                                    self.tasks.discard(task)
                                    task = current_task
                                    self.tasks.add(task)
                                continue
                            if isinstance(delta, ReasoningDelta):
                                reasoning_chars += len(delta.text)
                                attempt_reasoning_chars += len(delta.text)
                                attempt_reasoning_bytes += len(delta.text.encode("utf-8"))
                                if reasoning_chars > self.settings.max_reasoning_chars:
                                    raise GatewayError(
                                        "response_too_large",
                                        "Thinking exceeded MAX_REASONING_CHARS.",
                                        502,
                                    )
                            else:
                                content_chars += len(delta)
                                content_bytes += len(delta.encode("utf-8"))
                                if content_chars > self.settings.max_response_chars:
                                    raise GatewayError(
                                        "response_too_large",
                                        "Response exceeded MAX_RESPONSE_CHARS.",
                                        502,
                                    )
                                if request.tools or request.conversation_id or hybrid_key:
                                    content.append(delta)
                            if isinstance(delta, ReasoningDelta) or not buffered:
                                yield delta
                                current_task = asyncio.current_task()
                                if current_task is not None and current_task is not task:
                                    self.tasks.discard(task)
                                    task = current_task
                                    self.tasks.add(task)
                    if request._website_search:
                        async with asyncio.timeout(max(0, deadline - perf_counter())):
                            if hasattr(worker.adapter, "search_ui"):
                                request._website_ui = await worker.adapter.search_ui()
                            request._website_sources = await worker.adapter.search_sources()
                    if getattr(worker, "_transfer_signature", None):
                        signature = worker._transfer_signature
                    if request.tools:
                        validating = perf_counter()
                        try:
                            request._harness_response = parse_response("".join(content), request)
                            answer = Message.model_validate(request._harness_response)
                        except GatewayError as exc:
                            timings["validation_issue"] = getattr(
                                exc, "validation_issue", "unknown"
                            )
                            repair_prompt = (
                                base_repair_prompt
                                + "\nValidation category: "
                                + timings["validation_issue"]
                                + "."
                            )
                            # Correction/reconstruction is allowed only after known
                            # completion, with no answer/tool calls exposed to a client.
                            can_retry = (
                                buffered
                                and not request.conversation_id
                                and exc.kind == "invalid_tool_response"
                                and worker.submission == SubmissionState.COMPLETED
                                and attempt < self.settings.harness_response_retries
                                and deadline - perf_counter()
                                > self.settings.page_ready_timeout_seconds + 0.5
                            )
                            if not can_retry:
                                worker.state = WorkerState.RECOVERING
                                raise
                            timings["retry_count"] = attempt + 1
                            logging.getLogger("gateway").warning(
                                "harness_response_retry",
                                extra={
                                    "fields": {
                                        "request_id": request_id,
                                        "attempt": attempt + 2,
                                        "reason": exc.kind,
                                    }
                                },
                            )
                            yield RetryNotice(attempt + 2)
                            current_task = asyncio.current_task()
                            if current_task is not None and current_task is not task:
                                self.tasks.discard(task)
                                task = current_task
                                self.tasks.add(task)
                            # Yielding and waiting allow disconnect cancellation before
                            # creating another chat. The original deadline is unchanged.
                            await asyncio.sleep(0.5)
                            # Correct a completed, unexposed answer in its own
                            # verified browser conversation. This is a format
                            # correction, never a replay of uncertain execution.
                            accumulated = (
                                (record.chars if record and (signature or reuse_existing) else 0)
                                + repair_chars
                                + len(prompt)
                                + content_chars
                                + attempt_reasoning_chars
                            )
                            repair_signature = None
                            accumulated_bytes = (
                                (record.bytes if record and (signature or reuse_existing) else 0)
                                + repair_bytes
                                + len(prompt.encode("utf-8"))
                                + content_bytes
                                + attempt_reasoning_bytes
                            )
                            try:
                                async with asyncio.timeout(
                                    min(10, max(0, deadline - perf_counter()))
                                ):
                                    if hasattr(worker.adapter, "conversation_signature"):
                                        current = await worker.adapter.conversation_signature()
                                        unchanged = not signature or (
                                            await worker.adapter.conversation_signature(
                                                previous=True
                                            )
                                            == signature
                                        )
                                        if (
                                            current
                                            and attempt == 0
                                            and unchanged
                                            and self.settings.deepthink_enabled
                                            == thinking_at_prepare
                                            and (
                                                sticky
                                                or (
                                                    accumulated + len(repair_prompt)
                                                    <= self.settings.hybrid_chat_max_chars
                                                    and accumulated_bytes
                                                    + len(repair_prompt.encode("utf-8"))
                                                    <= self.settings.context_budget_bytes
                                                )
                                            )
                                        ):
                                            repair_signature = current
                            except Exception:
                                pass
                            repair_same_chat = bool(
                                sticky and attempt == 0 and owned_chat_url(worker.page.url)
                            )
                            if repair_signature or repair_same_chat:
                                if repair_signature is None:
                                    # A completed invalid answer is known not to
                                    # have executed tools. If the optional DOM
                                    # scan failed, rebase the complete request in
                                    # this same chat before considering replacement.
                                    repair_prompt = full_prompt
                                repair_chars = accumulated
                                repair_bytes = accumulated_bytes
                                repair_turns += (
                                    record.turns if record and (signature or reuse_existing) else 0
                                ) + 1
                                record = None
                                timings["response_repair"] = "same_chat"
                                continue
                            repair_chars, repair_turns = 0, 0
                            repair_bytes = 0
                            repair_same_chat = False
                            timings.setdefault(
                                "hybrid_initial_reason", timings.get("hybrid_reason")
                            )
                            record = None
                            native_url = None
                            timings["hybrid_mode"] = "fresh"
                            timings["hybrid_reason"] = "invalid_response"
                            continue
                        timings["tool_validation_ms"] = (perf_counter() - validating) * 1000
                    break
                if hybrid_key:
                    if answer is None:
                        answer = Message(role="assistant", content="".join(content))
                    browser_chars = (
                        (record.chars if record and (signature or reuse_existing) else 0)
                        + repair_chars
                        + len(prompt)
                        + content_chars
                        + attempt_reasoning_chars
                    )
                    browser_bytes = (
                        (record.bytes if record and (signature or reuse_existing) else 0)
                        + repair_bytes
                        + len(prompt.encode("utf-8"))
                        + content_bytes
                        + attempt_reasoning_bytes
                    )
                    signature_after = None
                    try:
                        async with asyncio.timeout(min(30, max(0, deadline - perf_counter()))):
                            signature_after = await worker.adapter.conversation_signature()
                            if signature and (
                                await worker.adapter.conversation_signature(previous=True)
                                != signature
                            ):
                                # The website can remeasure its virtual rows just
                                # after generation. Recheck the complete public DOM
                                # after brief settling; a persistent edit still
                                # invalidates reuse without replaying the request.
                                for _ in range(3):
                                    await asyncio.sleep(0.2)
                                    signature_after = await worker.adapter.conversation_signature()
                                    if (
                                        await worker.adapter.conversation_signature(previous=True)
                                        == signature
                                    ):
                                        timings["transcript_recheck"] = "matched"
                                        break
                                else:
                                    signature_after = None
                                    timings["hybrid_reason"] = "browser_changed_during_generation"
                                    if hasattr(worker.adapter, "conversation_metadata"):
                                        try:
                                            metadata = await worker.adapter.conversation_metadata()
                                            scan = metadata.get("transcript_scan") or {}
                                            timings["transcript_scan_after_generation"] = {
                                                key: scan.get(key)
                                                for key in (
                                                    "virtual",
                                                    "steps",
                                                    "messages",
                                                    "valid",
                                                    "reason",
                                                )
                                            }
                                            if (
                                                record
                                                and scan.get("valid") is False
                                                and isinstance(scan.get("messages"), int)
                                                and scan["messages"] % 2 == 1
                                                and hasattr(worker.adapter, "refresh_conversation")
                                                and await worker.adapter.refresh_conversation(
                                                    record.url
                                                )
                                            ):
                                                signature_after = (
                                                    await worker.adapter.conversation_signature()
                                                )
                                                if (
                                                    await worker.adapter.conversation_signature(
                                                        previous=True
                                                    )
                                                    == signature
                                                ):
                                                    timings["transcript_recheck"] = "remounted"
                                                    timings["hybrid_reason"] = "matched"
                                                else:
                                                    signature_after = None
                                        except Exception:
                                            pass
                    except Exception:
                        # A disposable cache probe must never discard an already
                        # completed, validated answer. Cancellation still propagates.
                        timings["hybrid_reason"] = "cache_probe_unavailable"
                    if self.settings.deepthink_enabled != thinking_at_prepare:
                        if not sticky:
                            signature_after = None
                        timings["hybrid_reason"] = "mode_changed_during_generation"
                    if (
                        signature_after or sticky
                    ) and worker.submission == SubmissionState.COMPLETED:
                        self.hybrid.commit(
                            hybrid_key,
                            request._hybrid_epoch,
                            request,
                            answer,
                            worker.page.url,
                            signature_after,
                            browser_chars,
                            (record.turns if record and (signature or reuse_existing) else 0)
                            + repair_turns
                            + 1,
                            browser_bytes,
                        )
                    timings["hybrid_browser_chars"] = browser_chars
                    timings["hybrid_browser_bytes"] = browser_bytes
                    timings["hybrid_submitted_chars"] = len(prompt)
                    timings["hybrid_full_chars"] = len(full_prompt)
                if request.conversation_id:
                    if answer is None:
                        answer = Message(role="assistant", content="".join(content))
                    history = messages + [answer]
                    # Bound both transcript size and conversation count.
                    if len(serialize_messages(history)) <= self.settings.max_prompt_chars:
                        self.store.put(
                            request.conversation_id,
                            Conversation(history, worker.id, worker.page.url),
                        )
                    else:
                        self.store.data.pop(request.conversation_id, None)
                successful = True
        except GatewayError as exc:
            timings["error_kind"] = exc.kind
            if (
                worker
                and exc.kind in CONTROL_BLOCKS
                and worker.submission != SubmissionState.REJECTED
            ):
                worker.block_reason = exc.kind
            raise
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except Exception as exc:
            # Exception messages can contain prompts or page data. Class only.
            timings["error_kind"] = "browser_error"
            timings["exception_class"] = type(exc).__name__
            if (
                type(exc).__name__ == "TargetClosedError"
                and worker
                and worker.submission == SubmissionState.PRE_SUBMIT
            ):
                timings["error_kind"] = "browser_unavailable"
                raise GatewayError(
                    "browser_unavailable",
                    "The browser closed before Send; no prompt was submitted. "
                    "Wait for browser recovery and check normal website login.",
                    503,
                ) from None
            raise GatewayError(
                "browser_error", "Browser interaction failed; run inspect or check login.", 502
            ) from None
        finally:
            if hybrid_key and not successful:
                self.hybrid.forget(hybrid_key)
                # Retain only an owned chat locator after a failed request. Its
                # transcript is uncertain: the next request must rebase in full,
                # never blindly append or automatically replay submitted work.
                if sticky and worker:
                    retained_url = (
                        worker.page.url if prepared_chat else record.url if record else ""
                    )
                    if owned_chat_url(retained_url):
                        self.hybrid.retain_locator(
                            hybrid_key,
                            request._hybrid_epoch,
                            request,
                            retained_url,
                        )
            # Shield abort/recovery state updates from HTTP disconnect cancellation.
            with anyio.CancelScope(shield=True):
                if (
                    worker
                    and not successful
                    and timings.get("error_kind") != "browser_busy"
                    and worker.submission
                    not in {
                        SubmissionState.COMPLETED,
                        SubmissionState.REJECTED,
                    }
                ):
                    worker.state = WorkerState.RECOVERING
                    try:
                        async with asyncio.timeout(self.settings.shutdown_timeout_seconds):
                            await worker.abort()
                    except Exception:
                        worker.state = WorkerState.FAILED
                if worker:
                    timings.update(worker.timings)
                timings["duration_ms"] = (perf_counter() - started) * 1000
                self.metrics.record(timings, successful)
                logging.getLogger("gateway").info(
                    "request_finished",
                    extra={
                        "fields": {
                            "request_id": request_id,
                            **timings,
                            "status": "successful" if successful else "failed",
                        }
                    },
                )
                self.tasks.discard(task)
                if not self.tasks:
                    self.drained.set()

    async def shutdown(self) -> None:
        self.scheduler.accepting = False
        try:
            await asyncio.wait_for(self.drained.wait(), self.settings.shutdown_timeout_seconds)
        except TimeoutError:
            for task in self.tasks.copy():
                task.cancel()
