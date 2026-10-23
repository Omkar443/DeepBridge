"""Phase 1: ordinary headed UI interaction, with a dedicated profile."""

import argparse
import asyncio
from pathlib import Path

from playwright.async_api import async_playwright


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default=".data/browser-profile")
    parser.add_argument(
        "--response-selector",
        required=True,
        help="Verified assistant-only response selector from UI inspection",
    )
    args = parser.parse_args()
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            str(Path(args.profile).resolve()), headless=False, chromium_sandbox=True
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto("https://chat.deepseek.com/", wait_until="domcontentloaded")
            textbox = page.locator('textarea, [contenteditable="true"][role="textbox"]').first
            try:
                await textbox.wait_for(state="visible", timeout=15000)
            except Exception:
                raise RuntimeError(
                    "Login/input unavailable. Run login manually; inspect the UI."
                ) from None
            before = await page.locator(args.response_selector).count()
            await textbox.fill("Reply only with PONG")
            await textbox.press("Enter")
            response = page.locator(args.response_selector).nth(before)
            await response.wait_for(state="visible", timeout=60000)
            await page.wait_for_function(
                "([selector,index]) => "
                "document.querySelectorAll(selector)[index]?.innerText.trim() === 'PONG'",
                arg=[args.response_selector, before],
                timeout=60000,
            )
            print("Verified UI response: PONG")
        finally:
            await context.close()


if __name__ == "__main__":
    asyncio.run(main())
