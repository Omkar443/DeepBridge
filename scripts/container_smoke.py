"""Offline Docker/Linux browser smoke: no remote account or service calls."""

import asyncio

from playwright.async_api import async_playwright

from app.config import Settings
from app.deepseek.challenges import check_controls
from app.deepseek.observer import ResponseObserver


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, chromium_sandbox=True)
        try:
            page = await browser.new_page()
            await page.set_content(
                '<textarea></textarea><button aria-label="Send">Send</button>'
                '<button aria-label="Stop">Stop</button><main></main>'
            )
            observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
            await check_controls(page, wait_ms=1000)
            await observer.bind()
            await observer.start()
            await page.evaluate("""() => {
                document.querySelector('main').innerHTML = '<div data-role="assistant">PONG</div>';
            }""")
            first = await asyncio.wait_for(observer.queue.get(), 5)
            assert first["text"] == "PONG"
            await page.evaluate("document.querySelector('[aria-label=Stop]').remove()")
            final = await asyncio.wait_for(observer.queue.get(), 5)
            assert final["type"] == "done" and final["text"] == "PONG"
            await observer.close()
            print("Offline Chromium sandbox, DOM observer and packaged JavaScript: PASS")
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
