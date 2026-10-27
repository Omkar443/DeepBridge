"""Bounded ASGI admission and one disconnect owner for each complete request."""

import asyncio
import logging
import secrets
from time import perf_counter
from uuid import uuid4

import anyio
from starlette.responses import JSONResponse

from app.errors import GatewayError

CHAT_PATHS = {"/v1/chat/completions", "/chat/completions"}


class GatewayMiddleware:
    def __init__(self, app, settings, lifecycle=None):
        self.app, self.settings = app, settings
        self.lifecycle = lifecycle
        self.active = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        state = scope.setdefault("state", {})
        state.update(request_id="chatcmpl-" + uuid4().hex, accepted=perf_counter())
        started = False
        response_status = None
        response_finished = False
        activity = getattr(getattr(scope.get("app"), "state", None), "activity", None)
        tracked = activity is not None and scope["path"] in CHAT_PATHS | {"/internal/web-search"}

        async def emit(message):
            nonlocal started, response_status, response_finished
            if message["type"] == "http.response.start":
                started = True
                response_status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", state["request_id"].encode()))
                if state.get("trace_id"):
                    headers.append((b"x-deepbridge-trace", state["trace_id"].encode()))
                if scope["path"] in CHAT_PATHS:
                    headers.append(
                        (b"x-seekbridge-context", state.get("context_mode", "stateless").encode())
                    )
                if state.get("harness_request"):
                    headers.extend(
                        [
                            (b"x-seekbridge-tool-mode", b"prompt-emulated"),
                            (b"x-seekbridge-output-limit", b"prompt-advisory"),
                        ]
                    )
                message = {**message, "headers": headers}
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                response_finished = True
            await send(message)

        async def reject(kind, message, status):
            await JSONResponse(GatewayError(kind, message, status).payload(), status_code=status)(
                scope, receive, emit
            )

        headers = dict(scope.get("headers", []))
        key = self.settings.local_api_key.get_secret_value()
        if scope["path"].startswith("/internal/target-browser/") and not key:
            return await reject(
                "authentication_required", "Target browser needs a configured local API key.", 503
            )
        if scope["path"].startswith("/internal/chat-cleanup/") and not key:
            return await reject(
                "authentication_required", "Chat cleanup needs a configured local API key.", 503
            )
        if scope["path"].startswith("/internal/operations/") and not key:
            return await reject(
                "authentication_required", "Operations needs a configured local API key.", 503
            )
        if (
            scope["path"] != "/health"
            and key
            and not secrets.compare_digest(
                headers.get(b"authorization", b""), ("Bearer " + key).encode()
            )
        ):
            return await reject("invalid_api_key", "Invalid local API key.", 401)
        is_chat = (
            scope["path"]
            in CHAT_PATHS
            | {
                "/internal/context-budget",
                "/internal/web-search",
                "/internal/chat-cleanup/preview",
                "/internal/chat-cleanup/commit",
                "/internal/target-browser/register",
                "/internal/target-browser/action",
            }
            and scope["method"] == "POST"
        ) or (scope["path"].startswith("/internal/target-browser/") and scope["method"] == "POST")
        if not is_chat:
            return await self.app(scope, receive, emit)
        if self.lifecycle is not None and not self.lifecycle.accepting:
            return await reject("server_stopping", "Gateway is shutting down.", 503)
        if self.active >= self.settings.max_http_requests:
            return await reject("server_busy", "HTTP admission limit reached.", 429)
        self.active += 1
        if tracked:
            state["trace_id"] = activity.begin(state["request_id"], headers)
        try:
            size = headers.get(b"content-length")
            if size is not None:
                try:
                    declared = int(size)
                    if declared < 0:
                        raise ValueError
                except ValueError:
                    return await reject("invalid_request_error", "Invalid Content-Length.", 400)
                if declared > self.settings.max_request_bytes:
                    return await reject(
                        "request_too_large", "Request exceeds MAX_REQUEST_BYTES.", 413
                    )
            payload = bytearray()
            async with asyncio.timeout(self.settings.request_body_timeout_seconds):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    payload.extend(message.get("body", b""))
                    if len(payload) > self.settings.max_request_bytes:
                        return await reject(
                            "request_too_large", "Request exceeds MAX_REQUEST_BYTES.", 413
                        )
                    if not message.get("more_body", False):
                        break
            sent_body = False

            async def body_receive():
                nonlocal sent_body
                if not sent_body:
                    sent_body = True
                    return {"type": "http.request", "body": bytes(payload), "more_body": False}
                return await receive()

            # One receive owner watches the ENTIRE request, including readiness
            # and acquisition before chat creates its response. Forward the
            # disconnect event to consumers without competing socket readers.
            disconnected = asyncio.Event()
            state["client_disconnected"] = disconnected

            async def watch_disconnect():
                while True:
                    if (await receive())["type"] == "http.disconnect":
                        disconnected.set()
                        return

            async def connected_receive():
                nonlocal sent_body
                if not sent_body:
                    return await body_receive()
                await disconnected.wait()
                return {"type": "http.disconnect"}

            watching = asyncio.create_task(watch_disconnect(), name="http-disconnect")
            producing = None
            try:
                # Already queued cancellation wins before any endpoint can Send.
                await asyncio.sleep(0)
                if watching.done():
                    watching.result()
                    return
                producing = asyncio.create_task(
                    self.lifecycle.run(lambda: self.app(scope, connected_receive, emit))
                    if self.lifecycle is not None
                    else self.app(scope, connected_receive, emit),
                    name="http-request",
                )
                finished, _ = await asyncio.wait(
                    [producing, watching], return_when=asyncio.FIRST_COMPLETED
                )
                if watching in finished:
                    watching.result()
                    return
                await producing
            finally:
                watching.cancel()
                if producing is not None and not producing.done() and not producing.cancelling():
                    producing.cancel()
                with anyio.CancelScope(shield=True):
                    await asyncio.gather(
                        watching,
                        *([producing] if producing is not None else []),
                        return_exceptions=True,
                    )
        except TimeoutError:
            if not started:
                await reject("request_timeout", "Request body deadline exceeded.", 408)
        except GatewayError as exc:
            if not started:
                await reject(exc.kind, exc.message, exc.status)
        except Exception as exc:
            logging.getLogger("gateway").error(
                "http_failed",
                extra={
                    "fields": {"request_id": state["request_id"], "error_type": type(exc).__name__}
                },
            )
            if not started:
                await reject("internal_error", "Gateway request failed.", 500)
        finally:
            self.active -= 1
            if tracked:
                activity.finish(state["request_id"], response_status, not response_finished)
