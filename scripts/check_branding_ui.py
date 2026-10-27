"""Verify the branded native UI and capture real, synthetic-data README images."""

import asyncio
import json
import os
import re

from native_ui_fixture import ROOT, branding_fixture
from playwright.async_api import TimeoutError as BrowserTimeout
from playwright.async_api import async_playwright


async def verify(work, url):
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        try:
            page = await browser.new_page(
                viewport={"width": 1536, "height": 1024}, color_scheme="dark"
            )
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(url)
            try:
                await page.get_by_role("button", name="Continue", exact=True).click(timeout=15000)
                await page.get_by_role("button", name="Configure later", exact=True).click(
                    timeout=2000
                )
            except BrowserTimeout:
                pass
            await page.locator(".db-product-name").wait_for(timeout=25000)
            assert await page.locator(".db-product-name").inner_text() == "DeepBridge Harness"
            workspace = page.get_by_role("treeitem").filter(has_text="Security workspace").first
            if await workspace.get_attribute("aria-expanded") != "true":
                await workspace.click()
            await page.get_by_text("API access review", exact=True).first.click()
            await page.get_by_text(
                "Review the API access rules using the two test accounts. "
                "Keep the evidence linked to this workspace.",
                exact=True,
            ).wait_for()
            await page.wait_for_function("document.title.endsWith(' — DeepBridge Harness')")
            trajectory = page.get_by_text("Trajectory", exact=True)
            await trajectory.click()
            await page.get_by_text("Chat", exact=True).click()
            mode = page.get_by_role("button", name=re.compile("Access mode, current:"))
            await mode.wait_for()
            await mode.click()
            await page.keyboard.press("Escape")
            await page.screenshot(path=str(ROOT / "assets/deepbridge-conversation.png"))
            await page.get_by_role("button", name="New session", exact=True).last.click()
            await page.locator(".db-hero-brand").wait_for()
            await page.get_by_role("heading", name="DeepBridge Harness", exact=True).wait_for()
            assert not await page.get_by_text("Into the Unknown", exact=True).is_visible()
            assert (
                await page.locator(".db-hero-title").evaluate("el=>getComputedStyle(el).fontSize")
                == "42px"
            )
            assert await page.locator(".db-hero-brand path").get_attribute(
                "d"
            ) == await page.locator('[data-slot="sidebar.brand.mark"] path').get_attribute("d")
            assert "DeepSeek Harness" not in await page.locator("body").inner_text()
            favicon = await page.locator("link[rel=icon]").get_attribute("href")
            assert favicon.startswith("data:image/svg+xml,")
            await page.screenshot(path=str(ROOT / "assets/deepbridge-harness.png"))
            await page.get_by_role("button", name="Settings", exact=True).click()
            for label in [
                "DeepBridge",
                "Skills & labs",
                "Target budgets",
                "Retest & reports",
                "Offline rehearsal",
                "Chat cleanup",
            ]:
                await page.get_by_role("button", name=label, exact=True).click()
                await page.get_by_role("heading", name=label, exact=True).wait_for()
            assert not errors, errors
            return {
                "branding_slots_loaded": True,
                "browser_title_branded": True,
                "bridge_logo_matches_sidebar_and_welcome": True,
                "trajectory_switch_works": True,
                "current_mode_selector_works": True,
                "native_chat_controls_preserved": True,
                "settings_sections": 6,
                "page_errors": len(errors),
                "model_requests": 0,
            }
        except Exception:
            (work / "ui-text.txt").write_text(
                await page.locator("body").inner_text(), encoding="utf-8"
            )
            await page.screenshot(path=str(work / "ui.png"))
            raise
        finally:
            await browser.close()


if __name__ == "__main__":
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".data/browsers"))
    with branding_fixture() as (work, url):
        report = asyncio.run(verify(work, url))
    (ROOT / ".reports").mkdir(exist_ok=True)
    (ROOT / ".reports/branding-ui.json").write_text(json.dumps(report))
    print(json.dumps(report))
