"""Bounded local HTTP transport; credentials never leave the local service boundary."""

import asyncio
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from http.cookies import CookieError, SimpleCookie
from time import time
from urllib.parse import urlsplit

import httpx

MAX_CAPTURE = 1024 * 1024
MAX_CAPTURE_ALLOWED = 16 * 1024 * 1024


@dataclass
class CapturedResponse:
    status: int
    headers: httpx.Headers
    body: bytes
    truncated: bool
    cookie_sync_failed: bool
    encoding: str = "utf-8"
    elapsed_ms: float = 0
    body_unavailable: bool = False
    headers_complete: bool = True
    downloaded_bytes: int | None = None


async def sync_cookies(context, url, headers):
    """Let Chromium validate parsed response cookies, including expiry/deletion."""
    host = urlsplit(url).hostname
    failed = False
    for header in headers.get_list("set-cookie"):
        parsed = SimpleCookie()
        try:
            parsed.load(header)
        except CookieError:
            continue
        for morsel in parsed.values():
            domain = morsel["domain"].lower().lstrip(".") or host
            if domain != host and not host.endswith("." + domain):
                continue
            value = {
                "name": morsel.key,
                "value": morsel.value,
                "domain": morsel["domain"] or host,
                "path": morsel["path"] or urlsplit(url).path.rsplit("/", 1)[0] or "/",
                "secure": bool(morsel["secure"]),
                "httpOnly": bool(morsel["httponly"]),
            }
            if morsel["samesite"].lower() in {"lax", "strict", "none"}:
                value["sameSite"] = morsel["samesite"].capitalize()
            try:
                if morsel["max-age"]:
                    value["expires"] = max(0, time() + int(morsel["max-age"]))
                elif morsel["expires"]:
                    value["expires"] = max(0, parsedate_to_datetime(morsel["expires"]).timestamp())
                await context.add_cookies([value])
            except Exception:
                # A bad cookie must not discard evidence of a completed request.
                failed = True
    return failed


async def bounded_fetch(
    context,
    url,
    method="GET",
    body=None,
    headers=None,
    *,
    authenticated=True,
    capture_bytes=MAX_CAPTURE,
):
    from time import perf_counter

    if not 65536 <= capture_bytes <= MAX_CAPTURE_ALLOWED:
        raise ValueError("Invalid capture byte limit")
    started = perf_counter()
    safe_headers = {
        k: v
        for k, v in (headers or {}).items()
        if k.lower() not in {"host", "content-length", "connection", "accept-encoding"}
    }
    safe_headers["accept-encoding"] = "identity"
    if authenticated:
        cookies = await context.cookies([url])
        if cookies:
            safe_headers["cookie"] = "; ".join(c["name"] + "=" + c["value"] for c in cookies)
    async with asyncio.timeout(20):
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=20) as client:
            async with client.stream(method, url, content=body, headers=safe_headers) as response:
                data = bytearray()
                downloaded = 0
                async for chunk in response.aiter_bytes(chunk_size=8192):
                    downloaded += len(chunk)
                    data.extend(chunk[: capture_bytes + 1 - len(data)])
                    if len(data) > capture_bytes:
                        break
                failed = (
                    await sync_cookies(context, url, response.headers) if authenticated else False
                )
                return CapturedResponse(
                    response.status_code,
                    response.headers,
                    bytes(data[:capture_bytes]),
                    len(data) > capture_bytes,
                    failed,
                    response.encoding or "utf-8",
                    (perf_counter() - started) * 1000,
                    downloaded_bytes=downloaded,
                )
