import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from time import perf_counter

import anyio
from playwright.async_api import Page

from app.browser.states import SubmissionState, WorkerState
from app.config import Settings
from app.deepseek import selectors
from app.deepseek.adapter import DeepSeekUIAdapter
from app.deepseek.challenges import CONTROL_PATTERNS
from app.deepseek.delta import DeltaAccumulator
from app.deepseek.network import navigate
from app.deepseek.observer import status_metadata
from app.errors import CONTROL_BLOCKS, GatewayError
from app.protocol.events import ReasoningDelta, RetryNotice


class BrowserWorker:
    def __init__(
        self, worker_id: str, page: Page, settings: Settings, on_failure=None, on_ready=None
    ) -> None:
        self.on_failure = on_failure
        self.on_ready = on_ready
        self.ready_listener_bound = False
        self.id, self.page, self.settings = worker_id, page, settings
        self.adapter = DeepSeekUIAdapter(page, settings)
        self.state = WorkerState.STARTING
        self.lease_active = False
        self.block_reason: str | None = None
        self.ui_reload_attempted = False
        self.submission = SubmissionState.PRE_SUBMIT
        self.conversation_id: str | None = None
        self.timings: dict[str, float | str] = {}
        page.on("crash", self.page_failed)
        page.on("close", self.page_failed)

    def page_failed(self, *_args) -> None:
        if self.state != WorkerState.BUSY:
            if self.on_failure:
                self.on_failure(self)
            return
        queue = self.adapter.observer.queue
        if queue.full():
            queue.get_nowait()
        queue.put_nowait({"type": "error", "text": "", "error": "browser_unavailable"})

    async def prewarm(self) -> None:
        if self.on_ready and not self.ready_listener_bound:

            async def ready(source, state):
                if (
                    isinstance(state, dict)
                    and state.get("ready") is True
                    and source["frame"] == self.page.main_frame
                    and self.block_reason in CONTROL_BLOCKS | {"ui_not_ready"}
                ):
                    self.on_ready()

            await self.page.expose_binding("gatewayPageReady", ready)
            script = (Path(__file__).parents[1] / "deepseek/readiness.js").read_text(
                encoding="utf-8"
            )
            config = {
                "input": self.settings.input_selector or selectors.INPUT,
                "auth": selectors.AUTH,
                "challenge": selectors.CHALLENGE,
                "alerts": selectors.ALERT,
                "patterns": CONTROL_PATTERNS,
            }
            await self.page.add_init_script(script="(" + script + ")(" + json.dumps(config) + ")")
            self.ready_listener_bound = True
        await self.adapter.initialize()
        self.state = WorkerState.READY

    async def prepare(self, conversation_id: str | None, reuse: bool) -> None:
        rejected = self.submission == SubmissionState.REJECTED
        self.submission = SubmissionState.PRE_SUBMIT
        self.timings = {}
        try:
            fresh = False
            try:
                await self.adapter.ensure_ready()
            except GatewayError as exc:
                if reuse or not (
                    exc.kind == "chat_exhausted" or (rejected and exc.kind == "rate_limited")
                ):
                    raise
                # A later request has already waited through the shared cooldown.
                # Clearing the old rejected chat is normal navigation, never an
                # automatic retry of its prompt.
                await self.adapter.create_new_chat()
                fresh = True
            await self.adapter.ensure_idle()
            if not reuse and not fresh:
                await self.adapter.create_new_chat()
            await self.adapter.configure_thinking()
            await self.adapter.configure_search(False)
        except GatewayError as exc:
            # Set before scheduler release can wake the recovery task.
            if exc.kind in CONTROL_BLOCKS | {"ui_not_ready"}:
                self.block_reason = exc.kind
            raise
        self.conversation_id = conversation_id

    async def generate(
        self,
        prompt: str,
        *,
        deadline: float | None = None,
        json_envelope: bool = False,
        buffer_content: bool = False,
        search_enabled: bool = False,
        thinking_enabled: bool | None = None,
        resend_rejected: bool = False,
        before_submit=None,
    ) -> AsyncIterator[str | ReasoningDelta | RetryNotice]:
        acc = DeltaAccumulator()
        reasoning_acc = DeltaAccumulator()
        reasoning_conflicted = False
        revisions = (0, 0)
        self.adapter.submission_stage = "not_started"
        if not resend_rejected:
            self.submission = SubmissionState.PRE_SUBMIT
        started = perf_counter()
        self.timings["prompt_chars"] = len(prompt)
        self.timings["prompt_bytes"] = len(prompt.encode("utf-8"))

        async def fill_before_send(value):
            try:
                await self.adapter.fill_prompt(value)
            except GatewayError as exc:
                # A fill failure precedes observer installation and Send. One
                # same-page reload is safe here; submitted requests never enter
                # this recovery path. Reuse is reverified by before_submit below.
                if (
                    exc.kind
                    not in {
                        "prompt_fill_timeout",
                        "prompt_input_mismatch",
                        "prompt_input_unavailable",
                    }
                    or self.submission != SubmissionState.PRE_SUBMIT
                    or self.page.is_closed()
                    or self.timings.get("prompt_entry_recovery")
                    or (deadline is not None and deadline - perf_counter() < 1)
                ):
                    raise
                self.timings["prompt_entry_recovery"] = "reload_before_send"
                response = await navigate(self.page, self.settings, self.page.url, reload=True)
                if response is not None and response.status >= 400:
                    raise exc
                await self.adapter.ensure_ready()
                await self.adapter.configure_thinking(thinking_enabled)
                await self.adapter.configure_search(search_enabled)
                await self.adapter.fill_prompt(value)

        try:
            # Fill before observing: large input events must not trigger response
            # discovery scans. Install before send so fast replies cannot race it.
            budget = (
                max(0, deadline - perf_counter())
                if deadline is not None
                else self.settings.prompt_fill_timeout_seconds
                + 2 * self.settings.page_ready_timeout_seconds
            )
            try:
                async with asyncio.timeout(budget):
                    await self.adapter.configure_thinking(thinking_enabled)
                    if resend_rejected:
                        if self.submission != SubmissionState.REJECTED:
                            raise GatewayError(
                                "resend_unavailable", "No confirmed rejected prompt to edit.", 502
                            )
                        await self.adapter.prepare_rejected_resend(prompt)
                    else:
                        await fill_before_send(prompt)
                    await self.adapter.observer.start(
                        json_envelope=json_envelope,
                        buffer_content=buffer_content
                        or (json_envelope and not self.settings.harness_stream_final_content),
                        submitted_prompt=prompt,
                        **({"replace_rejected": True} if resend_rejected else {}),
                    )
                    if before_submit is not None:
                        replacement = await before_submit()
                        if replacement is not None:
                            # The browser transcript changed before Send. The
                            # service requires full context; reconstruct once
                            # with the full authoritative request, never replay
                            # an uncertain submission or previously executed tools.
                            prompt = replacement
                            self.timings["prompt_chars"] = len(prompt)
                            self.timings["prompt_bytes"] = len(prompt.encode("utf-8"))
                            await fill_before_send(prompt)
                            await self.adapter.observer.start(
                                json_envelope=json_envelope,
                                buffer_content=buffer_content
                                or (
                                    json_envelope and not self.settings.harness_stream_final_content
                                ),
                                submitted_prompt=prompt,
                            )
                            if await before_submit() is not None:
                                raise GatewayError(
                                    "browser_context_changed",
                                    "Browser context could not be stabilized before Send.",
                                    409,
                                )
                    await self.adapter.ensure_idle()
                    await self.adapter.configure_thinking(thinking_enabled)
                    self.submission = SubmissionState.SUBMITTED
                    if resend_rejected:
                        await self.adapter.resend_prompt(prompt)
                    else:
                        try:
                            await self.adapter.send_prompt()
                        except GatewayError as exc:
                            if exc.kind == "prompt_send_not_dispatched":
                                self.submission = SubmissionState.PRE_SUBMIT
                                raise
                            if exc.kind != "prompt_submission_timeout":
                                raise
                            # A real click timeout is not proof of a failed Send.
                            # Keep this observer attached and collect its answer.
                            self.timings["submission_recovery"] = "observe_uncertain_send"
            except TimeoutError:
                if self.adapter.submission_stage == "send_pending":
                    self.submission = SubmissionState.PRE_SUBMIT
                raise GatewayError("request_timeout", "Prompt submission timed out.", 504) from None
            submitted = perf_counter()
            try:
                async with asyncio.timeout(2):
                    self.timings["submission_ui"] = await self.adapter.submission_metadata()
            except Exception:
                pass
            self.timings["submit_ms"] = (submitted - started) * 1000
            generation_deadline = min(
                submitted + self.settings.generation_timeout_seconds,
                deadline if deadline is not None else float("inf"),
            )
            first_deadline = submitted + self.settings.first_content_timeout_seconds
            first = True
            idle_deadline = submitted + self.settings.generation_idle_timeout_seconds
            next_probe = submitted + self.settings.observer_reconcile_interval_seconds
            grace_used = False
            recovery_until = submitted
            while True:
                phase_deadline = min(
                    generation_deadline, first_deadline if first else idle_deadline
                )
                event = None
                try:
                    event = self.adapter.observer.queue.get_nowait()
                except asyncio.QueueEmpty:
                    remaining = min(phase_deadline, next_probe) - perf_counter()
                    if remaining > 0:
                        try:
                            event = await asyncio.wait_for(
                                self.adapter.observer.queue.get(), remaining
                            )
                        except TimeoutError:
                            pass
                if event is None:
                    # Pull this exact run's current snapshot even if a callback
                    # was lost or virtual rows were remounted. Never resubmit,
                    # reload, or count a busy flag/heartbeat as model progress.
                    if perf_counter() < generation_deadline:
                        try:
                            async with asyncio.timeout(
                                min(
                                    self.settings.observer_reconcile_timeout_seconds,
                                    max(0, generation_deadline - perf_counter()),
                                )
                            ):
                                state, recovered = await self.adapter.observer.reconcile()
                            self.timings["observer_reconciliations"] = (
                                self.timings.get("observer_reconciliations", 0) + 1
                            )
                            if state:
                                self.timings["observer_last_probe"] = state
                            if recovered:
                                self.timings["observer_recovered_events"] = (
                                    self.timings.get("observer_recovered_events", 0) + 1
                                )
                        except Exception:
                            self.timings["observer_probe_failures"] = (
                                self.timings.get("observer_probe_failures", 0) + 1
                            )
                    next_probe = perf_counter() + self.settings.observer_reconcile_interval_seconds
                    try:
                        event = self.adapter.observer.queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                if event is None:
                    if perf_counter() < phase_deadline:
                        continue
                    # A temporary network stall may resolve without another Send.
                    # One grace window for the entire turn, never reset by busy
                    # controls, polling or repeated offline/online notifications.
                    grace = min(
                        self.settings.network_response_grace_seconds,
                        max(0, generation_deadline - perf_counter()),
                    )
                    if not grace_used and grace > 0:
                        grace_used = True
                        self.timings["network_response_recovery"] = "wait_existing_response"
                        self.timings["network_response_grace_seconds"] = grace
                        recovery_until = perf_counter() + grace
                        if first:
                            first_deadline = recovery_until
                        else:
                            idle_deadline = recovery_until
                        yield RetryNotice(1, "network_wait_existing_response")
                        continue
                    kind = "generation_timeout"
                    if first and first_deadline < generation_deadline:
                        kind = "first_content_timeout"
                    elif not first and idle_deadline < generation_deadline:
                        kind = "generation_idle_timeout"
                    elapsed = round(perf_counter() - submitted, 1)
                    self.timings["timeout_generation_seconds"] = elapsed
                    messages = {
                        "first_content_timeout": (
                            "No new answer or visible thinking was captured after submission"
                        ),
                        "generation_idle_timeout": (
                            "No new response content or visible thinking arrived "
                            "before the idle deadline"
                        ),
                        "generation_timeout": "The overall generation/request deadline expired",
                    }
                    raise GatewayError(
                        kind,
                        f"{messages[kind]} ({elapsed} seconds since Send). "
                        "The existing response was checked without resending. "
                        "Submission outcome may be uncertain; the prompt was not "
                        "automatically replayed. The bounded recovery window ended; "
                        "the chat checkpoint is preserved for continuation.",
                        504,
                    ) from None
                if event["type"] == "error":
                    kind = event["error"]
                    if kind in {"message_frequency_rejected", "chat_exhausted"}:
                        if event.get("rejected") and self.submission == SubmissionState.SUBMITTED:
                            self.submission = SubmissionState.REJECTED
                            self.conversation_id = None
                        elif kind == "message_frequency_rejected":
                            kind = "rate_limited"
                    raise GatewayError(
                        kind,
                        "DeepSeek rejected the message as too frequent. "
                        "Wait before another request."
                        if kind == "message_frequency_rejected"
                        else "DeepSeek requires manual interaction or the browser is unavailable.",
                        401
                        if kind == "authentication_required"
                        else (
                            502
                            if kind == "response_too_large"
                            else (
                                429
                                if kind.endswith("limited") or kind == "message_frequency_rejected"
                                else 503
                            )
                        ),
                    )
                current_revisions = (
                    event.get("content_revision", 0),
                    event.get("reasoning_revision", 0),
                )
                progressed = current_revisions != revisions
                if current_revisions[0] != revisions[0]:
                    self.timings.setdefault("ttfc_ms", (perf_counter() - submitted) * 1000)
                revisions = current_revisions
                reasoning = ""
                try:
                    reasoning = reasoning_acc.update(event.get("reasoning", ""))
                    if reasoning_conflicted and reasoning:
                        self.timings["reasoning_recovered"] = 1
                        reasoning_conflicted = False
                except GatewayError as exc:
                    if exc.kind != "response_rewritten":
                        raise
                    # SSE cannot retract thinking. Suppress conflicting snapshots,
                    # but resume if a later render recovers the exact emitted prefix.
                    # Final answer capture continues throughout.
                    reasoning_conflicted = True
                    self.timings["reasoning_rewritten"] = 1
                delta = acc.update(event["text"], final=event["type"] == "done")
                if reasoning or delta or progressed:
                    first = False
                    idle_deadline = max(
                        recovery_until,
                        perf_counter() + self.settings.generation_idle_timeout_seconds,
                    )
                    self.submission = SubmissionState.STREAMING
                if reasoning:
                    self.timings.setdefault("ttfr_ms", (perf_counter() - submitted) * 1000)
                    yield ReasoningDelta(reasoning)
                if delta:
                    self.timings.setdefault("ttfc_ms", (perf_counter() - submitted) * 1000)
                    yield delta
                if event["type"] == "done":
                    self.submission = SubmissionState.COMPLETED
                    self.timings["generation_ms"] = (perf_counter() - submitted) * 1000
                    break
        except GatewayError as exc:
            if self.adapter.submission_stage == "send_pending" and not resend_rejected:
                self.submission = SubmissionState.PRE_SUBMIT
            if exc.kind.endswith("timeout"):
                try:
                    async with asyncio.timeout(2):
                        self.timings["observer_at_failure"] = status_metadata(
                            await self.page.evaluate("window.__gatewayObserver?.status?.() || null")
                        )
                except Exception:
                    pass
            if exc.kind in CONTROL_BLOCKS:
                self.block_reason = exc.kind
            raise
        finally:
            self.timings["submission_stage"] = self.adapter.submission_stage
            with anyio.CancelScope(shield=True):
                try:
                    async with asyncio.timeout(self.settings.shutdown_timeout_seconds):
                        await self.adapter.observer.close()
                except Exception:
                    self.state = WorkerState.RECOVERING

    async def abort(self) -> None:
        try:
            await self.adapter.stop_generation()
        finally:
            # Quarantine immediately; manager opens a replacement before closing this tab.
            # Closing the last headed tab here would unnecessarily terminate Chromium.
            self.conversation_id = None
            self.state = WorkerState.RECOVERING
