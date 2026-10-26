"""Bounded retries for operations which cannot submit a model prompt."""

import asyncio
import logging
from time import perf_counter

from playwright.async_api import Error, TimeoutError

from app.errors import CONTROL_BLOCKS, GatewayError, control_error


def transient_navigation(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    return isinstance(exc, Error) and any(
        code in str(exc)
        for code in (
            "net::ERR_INTERNET_DISCONNECTED",
            "net::ERR_NETWORK_CHANGED",
            "net::ERR_CONNECTION",
            "net::ERR_NAME_NOT_RESOLVED",
            "net::ERR_TIMED_OUT",
            "net::ERR_EMPTY_RESPONSE",
            "net::ERR_HTTP2_PROTOCOL_ERROR",
            "net::ERR_FAILED",
            'another navigation to "chrome-error://chromewebdata/"',
        )
    )


async def retry_delay(settings, attempt):
    await asyncio.sleep(min(30, settings.network_retry_delay_seconds * 2**attempt))


async def navigate(page, settings, url, *, reload=False):
    """Only reload/navigate the requested URL; never send or create a chat."""
    for attempt in range(settings.network_recovery_attempts + 1):
        try:
            if reload and page.url == url:
                response = await page.reload(
                    wait_until="domcontentloaded",
                    timeout=settings.page_ready_timeout_seconds * 1000,
                )
            else:
                response = await page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=settings.page_ready_timeout_seconds * 1000,
                )
            if response is None or response.status < 500:
                return response
        except Error as exc:
            if not transient_navigation(exc) or page.is_closed():
                raise
            if attempt < settings.network_recovery_attempts:
                # Chromium may commit its own error document AFTER goto raises.
                # Wait for that navigation to settle before retrying; otherwise
                # the error page can interrupt the next healthy navigation.
                try:
                    await page.wait_for_event(
                        "domcontentloaded",
                        timeout=min(1000, settings.page_ready_timeout_seconds * 1000),
                    )
                except TimeoutError:
                    pass
        if attempt < settings.network_recovery_attempts:
            logging.getLogger("gateway").info(
                "network_navigation_retry",
                extra={
                    "fields": {
                        "attempt": attempt + 1,
                        "operation": "reload" if reload else "navigate",
                    }
                },
            )
            await retry_delay(settings, attempt)
    raise GatewayError(
        "network_unavailable",
        "DeepSeek could not load after bounded network retries. "
        "No prompt was sent; the chat checkpoint is preserved.",
        503,
    )


async def wait_for_transport(manager, pool, settings, deadline):
    """Let the owned watchdog recover transient failures before rejecting a turn."""
    task = getattr(manager, "task", None)
    if task is None or task.done():
        return
    until = min(
        deadline,
        perf_counter()
        + (settings.network_recovery_attempts + 1) * settings.page_ready_timeout_seconds
        + 30,
    )
    while not manager.alive or pool.available.empty():
        if manager.error in CONTROL_BLOCKS:
            raise control_error(manager.error)
        # Busy healthy workers belong to the ordinary scheduler queue.
        if manager.alive and any(w.state.value == "busy" for w in pool.workers):
            return
        if perf_counter() >= until:
            raise GatewayError(
                "network_unavailable",
                "Browser transport recovery exceeded its bounded wait. "
                "No prompt was sent; saved chat progress is preserved.",
                503,
            )
        pool.recovery_needed.set()
        await asyncio.sleep(min(0.25, max(0, until - perf_counter())))
