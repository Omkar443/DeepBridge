import asyncio
from pathlib import Path
from time import perf_counter

from playwright.async_api import Error, Page

from app.deepseek import selectors
from app.errors import GatewayError, control_error

CONTROL_PATTERNS = {
    "chat_exhausted": (
        r"(?:this (?:chat|conversation) (?:has reached|exceeds|is at) "
        r"(?:its |the )?(?:maximum |max )?(?:length|limit)|"
        r"(?:maximum|limit).{0,30}(?:conversation|chat) length|"
        r"(?:conversation|chat) (?:is too long|length limit reached)|"
        r"对话(?:长度)?(?:已达|达到|超过)上限)"
    ),
    "service_challenge": r"captcha|verify you are human|security verification|验证码|人机验证",
    "rate_limited": r"too many requests|rate limit|messages too frequent|请求过于频繁|请求频繁",
    "concurrency_limited": r"concurrent|another response|同时生成|并发",
    "authentication_required": r"log in|sign in|login required|请登录|登录已过期",
}
SCRIPT = Path(__file__).with_name("controls.js").read_text(encoding="utf-8")


async def check_controls(
    page: Page, *, wait_ms: float = 0, assistant: str = "", input_selector: str = ""
) -> None:
    deadline = perf_counter() + max(wait_ms / 1000, 0.001)
    while True:
        remaining = max(0, deadline - perf_counter())
        # Register before evaluating so a normal interstitial navigation cannot race us.
        navigation = asyncio.create_task(
            page.wait_for_event("domcontentloaded", timeout=max(1, remaining * 1000))
        )
        await asyncio.sleep(0)  # Schedule the event listener, without a polling delay.
        try:
            try:
                async with asyncio.timeout(max(1, remaining + 1)):
                    kind = await page.evaluate(
                        SCRIPT,
                        {
                            "input": input_selector or selectors.INPUT,
                            "requireInput": bool(wait_ms),
                            "assistant": assistant,
                            "reset": bool(assistant),
                            "waitMs": remaining * 1000,
                            "challenge": selectors.CHALLENGE,
                            "auth": selectors.AUTH,
                            "alerts": selectors.ALERT,
                            "patterns": CONTROL_PATTERNS,
                        },
                    )
            except TimeoutError:
                raise GatewayError(
                    "ui_not_ready", "The page did not answer the bounded readiness probe."
                ) from None
            break
        except Error as exc:
            if (
                not wait_ms
                or remaining <= 0
                or page.is_closed()
                or not any(
                    marker in str(exc)
                    for marker in (
                        "Execution context was destroyed",
                        "Cannot find context with specified id",
                    )
                )
            ):
                raise
            try:
                await navigation
            except Error:
                raise GatewayError(
                    "ui_not_ready", "Page navigation exceeded the readiness deadline."
                ) from None
        finally:
            navigation.cancel()
            await asyncio.gather(navigation, return_exceptions=True)
    if kind:
        raise control_error(kind)
