import asyncio
import hashlib
import re
from contextlib import aclosing
from time import perf_counter, time

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.deepseek.network import wait_for_transport
from app.errors import (
    CONTROL_BLOCKS,
    GatewayError,
    context_bytes_exceeded,
    control_error,
    prompt_too_long,
)
from app.protocol.content_stream import ContentStream
from app.protocol.events import ReasoningDelta, RetryNotice
from app.protocol.openai import chunk, completion
from app.protocol.prompt import serialized_prompt
from app.protocol.schemas import ChatRequest
from app.protocol.sse import encode_sse
from app.storage import require_storage

router = APIRouter()


@router.post("/v1/chat/completions")
@router.post("/chat/completions", include_in_schema=False)
async def chat(body: ChatRequest, request: Request):
    body._cancel_event = getattr(request.state, "client_disconnected", None)
    require_storage(request.app.state.settings)
    request.state.harness_request = body.model == "deepseek-ui-harness"
    request.state.context_mode = "conversation-extension" if body.conversation_id else "stateless"
    body._serialized_prompt = serialized_prompt(body)
    # Opt-in extension used by the managed Harness transport. Ordinary API
    # clients still get full stateless reconstruction. Never log session IDs.
    if not body._website_search and body.model == "deepseek-ui-harness":
        session = request.headers.get("x-deepbridge-session")
        epoch = request.headers.get("x-deepbridge-epoch", "0")
        if session is not None:
            if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", session) or not re.fullmatch(
                r"[a-zA-Z0-9_.:-]{1,128}", epoch
            ):
                raise GatewayError(
                    "invalid_request_error", "Invalid browser session metadata.", 400
                )
            body._hybrid_session = hashlib.sha256(session.encode()).hexdigest()
            body._hybrid_epoch = epoch
            request.state.context_mode = "hybrid"
            if body.conversation_id:
                raise GatewayError(
                    "invalid_request_error", "Choose hybrid or legacy conversation mode.", 400
                )
    if len(body._serialized_prompt) > request.app.state.settings.max_prompt_chars:
        raise prompt_too_long(
            len(body._serialized_prompt), request.app.state.settings.max_prompt_chars
        )
    service = request.app.state.service
    prompt_bytes = len(body._serialized_prompt.encode("utf-8"))
    if prompt_bytes > request.app.state.settings.context_budget_bytes:
        raise context_bytes_exceeded(prompt_bytes, request.app.state.settings.context_budget_bytes)
    manager = request.app.state.manager
    if not manager.alive or (
        manager.error
        and request.app.state.pool.available.empty()
        and request.app.state.scheduler.active == 0
    ):
        await wait_for_transport(
            manager,
            request.app.state.pool,
            request.app.state.settings,
            request.state.accepted + request.app.state.settings.request_timeout_seconds,
        )
    if not manager.alive:
        raise GatewayError(
            "browser_unavailable", "Browser is unavailable; inspect startup diagnostics."
        )
    request_id, created = request.state.request_id, int(time())
    manager = request.app.state.manager
    if (
        manager.error
        and request.app.state.pool.available.empty()
        and request.app.state.scheduler.active == 0
    ):
        if manager.error in CONTROL_BLOCKS:
            raise control_error(manager.error)
        raise GatewayError(
            manager.error,
            "DeepSeek is not ready. Run login or inspect the UI.",
            401 if manager.error == "authentication_required" else 503,
        )
    timings = {"acceptance_ms": (perf_counter() - request.state.accepted) * 1000}
    request.app.state.activity.bind(request.state.request_id, timings)
    source = service.stream(
        body,
        request_id,
        timings,
        request_deadline=request.state.accepted
        + request.app.state.settings.request_timeout_seconds,
    )

    async def while_connected(awaitable):
        # The ASGI middleware owns cancellation from readiness through final
        # response delivery. Do not race it with a second receive/cancel owner.
        return await awaitable

    if not body.stream:

        async def collect():
            content = []
            reasoning = []
            async with aclosing(source):
                async for delta in source:
                    if isinstance(delta, RetryNotice):
                        if reasoning:
                            reasoning.append("\n\n")
                        continue
                    if isinstance(delta, ReasoningDelta):
                        reasoning.append(delta.text)
                    elif not body.tools:
                        content.append(delta)
            return "".join(content), "".join(reasoning)

        content, reasoning = await while_connected(collect())
        response = completion(request_id, created, content, body.model)
        if body.tools:
            message = body._harness_response
            assert message is not None
            finish = "tool_calls" if message.get("tool_calls") else "stop"
            response["choices"][0].update(message=message, finish_reason=finish)
        if reasoning:
            response["choices"][0]["message"]["reasoning_content"] = reasoning
        return response

    async def payloads():
        decoder = (
            ContentStream()
            if body.tools and request.app.state.settings.harness_stream_final_content
            else None
        )
        thinking_seen = False
        async with aclosing(source):
            async for delta in source:
                if isinstance(delta, RetryNotice):
                    yield delta
                    if thinking_seen:
                        yield {"reasoning_content": "\n\n"}, None
                    continue
                if isinstance(delta, ReasoningDelta):
                    thinking_seen = True
                    yield {"reasoning_content": delta.text}, None
                    continue
                text = decoder.feed(delta) if decoder else ("" if body.tools else delta)
                if text:
                    yield {"content": text}, None
        if body.tools:
            message = body._harness_response
            assert message is not None
            content = message["content"] or ""
            emitted = decoder.emitted if decoder else ""
            if not content.startswith(emitted):
                raise GatewayError(
                    "invalid_tool_response", "Streamed content did not match validated output.", 502
                )
            remainder = content[len(emitted) :]
            if remainder:
                yield {"content": remainder}, None
            calls = message.get("tool_calls")
            if calls:
                yield {"tool_calls": [{"index": i, **call} for i, call in enumerate(calls)]}, None
            yield {}, "tool_calls" if calls else "stop"
        else:
            yield {}, "stop"

    normalized = payloads()
    managed_notices = bool(request.headers.get("x-deepbridge-session"))

    def notice_event(notice):
        if managed_notices:
            return encode_sse(
                {
                    "object": "seekbridge.recovery",
                    "reason": notice.reason,
                    "attempt": notice.attempt,
                    "trace_id": getattr(request.state, "trace_id", None),
                }
            )
        return f": seekbridge retry attempt={notice.attempt} reason={notice.reason}\n\n"

    # Ordinary clients retain pre-header error semantics. Managed clients can
    # receive typed recovery events immediately, followed by typed SSE failure.
    notices = []
    try:
        first = await while_connected(anext(normalized))
        while isinstance(first, RetryNotice) and not managed_notices:
            notices.append(first)
            first = await while_connected(anext(normalized))
    except BaseException:
        await normalized.aclose()
        await source.aclose()
        raise

    async def events():
        pending = None
        try:
            yield encode_sse(
                chunk(request_id, created, {"role": "assistant", "content": ""}, model=body.model)
            )
            timings["first_sse_ms"] = (perf_counter() - request.state.accepted) * 1000
            for notice in notices:
                yield notice_event(notice)
            if isinstance(first, RetryNotice):
                yield notice_event(first)
            else:
                yield encode_sse(chunk(request_id, created, first[0], first[1], model=body.model))
            while True:
                if pending is None:
                    pending = asyncio.create_task(anext(normalized))
                done, _ = await asyncio.wait(
                    [pending], timeout=request.app.state.settings.stream_heartbeat_seconds
                )
                if not done:
                    # SSE comments keep the transport alive without inventing model output
                    # or cancelling the in-flight browser read.
                    yield ": keep-alive\n\n"
                    continue
                try:
                    item = pending.result()
                except StopAsyncIteration:
                    pending = None
                    break
                pending = None
                if isinstance(item, RetryNotice):
                    yield notice_event(item)
                    continue
                delta, finish = item
                yield encode_sse(chunk(request_id, created, delta, finish, model=body.model))
            yield encode_sse("[DONE]")
        except GatewayError as exc:
            # HTTP status cannot change after headers. No success terminator on incomplete output.
            yield encode_sse(exc.payload())
        finally:
            with anyio.CancelScope(shield=True):
                if pending is not None:
                    if not pending.done() and not pending.cancelling():
                        pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                await normalized.aclose()
                await source.aclose()

    class DeadlineResponse(StreamingResponse):
        async def __call__(self, scope, receive, send):
            await self.stream_response(send)
            if self.background is not None:
                await self.background()

        async def stream_response(self, send):
            deadline = request.state.accepted + request.app.state.settings.request_timeout_seconds

            async def bounded_send(message):
                remaining = deadline - perf_counter()
                if remaining <= 0:
                    raise TimeoutError
                await asyncio.wait_for(send(message), remaining)

            try:
                await super().stream_response(bounded_send)
            finally:
                with anyio.CancelScope(shield=True):
                    await self.body_iterator.aclose()
                    await normalized.aclose()
                    await source.aclose()

    return DeadlineResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "X-Queue-Wait-Ms": str(round(timings["queue_wait_ms"], 3)),
        },
    )
