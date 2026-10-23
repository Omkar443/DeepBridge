"""Noninteractive, headed readiness diagnostic; never logs credentials or page text."""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.async_api import async_playwright

from app.config import Settings
from app.deepseek.adapter import DeepSeekUIAdapter
from app.errors import GatewayError


async def main() -> int:
    settings = Settings()
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            str(settings.browser_profile_dir.resolve()), headless=False, chromium_sandbox=True
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(settings.deepseek_url, wait_until="domcontentloaded", timeout=30000)
            await DeepSeekUIAdapter(page, settings).ensure_ready()
            print(json.dumps({"input_ready": True, "pong_verified": False}))
            return 0
        except GatewayError as exc:
            print(json.dumps({"input_ready": False, "error": exc.kind, "message": exc.message}))
            return 1
        except Exception as exc:
            print(json.dumps({"input_ready": False, "error": type(exc).__name__}))
            return 1
        finally:
            await context.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
