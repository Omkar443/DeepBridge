"""Bounded pure-ASGI admission/authentication without an extra streaming task boundary."""

import asyncio
import logging
import secrets
from time import perf_counter
from uuid import uuid4

from starlette.responses import JSONResponse

from app.errors import GatewayError

CHAT_PATHS = {"/v1/chat/completions", "/chat/completions"}


class GatewayMiddleware:
    def __init__(self, app, settings):
        self.app, self.settings = app, settings
        self.active = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        state = scope.setdefault("state", {})
        state.update(request_id="chatcmpl-" + uuid4().hex, accepted=perf_counter())
        started = False

        async def emit(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", state["request_id"].encode()))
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
                "/internal/target-browser/register",
                "/internal/target-browser/action",
            }
            and scope["method"] == "POST"
        ) or (scope["path"].startswith("/internal/target-browser/") and scope["method"] == "POST")
        if not is_chat:
            return await self.app(scope, receive, emit)
        if self.active >= self.settings.max_http_requests:
            return await reject("server_busy", "HTTP admission limit reached.", 429)
        self.active += 1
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

            await self.app(scope, body_receive, emit)
        except TimeoutError:
            if not started:
                await reject("request_timeout", "Request body deadline exceeded.", 408)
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
