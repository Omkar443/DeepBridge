"""Independent real-browser checks for the disposable Harness app fixture."""

import argparse
import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright


async def verify(work: Path):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        try:
            page = await browser.new_page(viewport={"width": 375, "height": 812})
            errors = []
            page.on("pageerror", lambda error: errors.append(type(error).__name__))
            await page.goto((work / "index.html").as_uri())
            await page.get_by_role("textbox", name="Task", exact=True).fill("Independent check")
            await page.get_by_role("button", name="Add task", exact=True).click()
            checkbox = page.get_by_role("checkbox")
            assert await checkbox.count() == 1
            await checkbox.check()
            await page.reload()
            assert await page.get_by_role("checkbox").is_checked()
            await page.get_by_role("button", name="Delete task", exact=True).click()
            assert await page.get_by_role("checkbox").count() == 0
            attack = '<img src=x onerror="window.syntheticInjection=1">'
            await page.get_by_role("textbox", name="Task", exact=True).fill(attack)
            await page.get_by_role("button", name="Add task", exact=True).click()
            assert attack in await page.locator("body").inner_text()
            assert await page.locator("img").count() == 0
            assert await page.evaluate("window.syntheticInjection || null") is None
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            await page.evaluate("""() => {
              for (const key of Object.keys(localStorage)) localStorage.setItem(key,'not-json');
            }""")
            await page.reload()
            assert await page.get_by_role("textbox", name="Task", exact=True).is_visible()
            await page.get_by_role("textbox", name="Task", exact=True).fill("Recovery check")
            await page.get_by_role("button", name="Add task", exact=True).click()
            assert "Recovery check" in await page.locator("body").inner_text()
            assert not errors
            return {
                "passed": True,
                "add": True,
                "complete": True,
                "delete": True,
                "persistence": True,
                "text_injection": True,
                "mobile_width": True,
                "malformed_storage": True,
            }
        finally:
            await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    work = args.work.resolve(strict=True)
    expected = Path(__file__).resolve().parents[1] / ".tmp"
    if not work.is_relative_to(expected) or not work.name.startswith("app-build-"):
        parser.error("Only a disposable app-build fixture under the project .tmp is accepted")
    report = asyncio.run(verify(work))
    (work / "browser-result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
