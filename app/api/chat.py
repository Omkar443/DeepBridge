import asyncio
import hashlib
import re
from contextlib import aclosing
from time import perf_counter, time

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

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
    if not request.app.state.manager.alive:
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
    source = service.stream(
        body,
        request_id,
        timings,
        request_deadline=request.state.accepted
        + request.app.state.settings.request_timeout_seconds,
    )

    async def while_connected(awaitable):
        async def disconnected():
            while True:
                if (await request.receive())["type"] == "http.disconnect":
                    return

        producing = asyncio.create_task(awaitable)
        watching = asyncio.create_task(disconnected())
        try:
            finished, _ = await asyncio.wait(
                [producing, watching], return_when=asyncio.FIRST_COMPLETED
            )
            if producing not in finished:
                raise GatewayError("client_disconnected", "Client disconnected.", 499)
            return producing.result()
        finally:
            watching.cancel()
            producing.cancel()
            with anyio.CancelScope(shield=True):
                await asyncio.gather(producing, watching, return_exceptions=True)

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
    # Fail before HTTP 200 when acquisition/login/first-content fails.
    notices = []
    try:
        first = await while_connected(anext(normalized))
        while isinstance(first, RetryNotice):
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
                yield (f": seekbridge retry attempt={notice.attempt} reason={notice.reason}\n\n")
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
                    yield (f": seekbridge retry attempt={item.attempt} reason={item.reason}\n\n")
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
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                await normalized.aclose()
                await source.aclose()

    class DeadlineResponse(StreamingResponse):
        async def __call__(self, scope, receive, send):
            # Always listen for disconnects, including while waiting for a DOM event.
            async with anyio.create_task_group() as group:

                async def pump():
                    await self.stream_response(send)
                    group.cancel_scope.cancel()

                group.start_soon(pump)
                await self.listen_for_disconnect(receive)
                group.cancel_scope.cancel()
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
