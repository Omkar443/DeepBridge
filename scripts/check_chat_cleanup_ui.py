"""Real native Harness + disposable browser deletion test; provider calls forbidden."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from playwright.async_api import TimeoutError as BrowserTimeout
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]


async def verify(url, work):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        try:
            page = await browser.new_page()
            errors = []
            console = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "console",
                lambda message: (
                    console.append(message.text) if message.type in {"error", "warning"} else None
                ),
            )
            await page.goto(url)
            await page.get_by_role("button", name="Continue", exact=True).click(timeout=30000)
            try:
                await page.get_by_role("button", name="Configure later", exact=True).click(
                    timeout=3000
                )
            except BrowserTimeout:
                pass  # A configured provider skips this optional onboarding step.
            (work / "ui-boot.json").write_text(
                json.dumps(
                    await page.evaluate(
                        "({boot:window.__DSH_BOOT__,loader:Object.keys(window.__ModuleLoader__||{})})"
                    )
                ),
                encoding="utf-8",
            )
            await page.get_by_role("button", name="Archived chat cleanup", exact=True).click(
                timeout=20000
            )
            await page.get_by_label(re.compile("Archived cleanup fixture A")).check(timeout=20000)
            await page.get_by_role("button", name="Preview cleanup", exact=True).click()
            await page.get_by_label(re.compile("Keep output:.*result.txt")).check(timeout=20000)
            deletion = page.get_by_role("button", name="Delete permanently", exact=True)
            assert await deletion.is_disabled()
            await page.get_by_label(
                "I confirm permanent deletion of the selected archived chats."
            ).check()
            await deletion.click()
            await page.get_by_text(re.compile(r"Cleanup completed[.]")).wait_for(timeout=120000)
            assert not await page.get_by_label(re.compile("Archived cleanup fixture A")).count()
            assert await page.get_by_label(re.compile("Archived cleanup fixture B")).count() == 1
            await page.get_by_label(re.compile("Archived cleanup fixture B")).check()
            await page.get_by_role("combobox").select_option("cache")
            await page.get_by_role("button", name="Preview cleanup", exact=True).click()
            await page.get_by_label("I confirm removal of the previewed temporary data.").check()
            await page.get_by_role("button", name="Clear temporary data", exact=True).click()
            await page.get_by_text(re.compile(r"Cleanup completed[.]")).wait_for(timeout=20000)
            assert await page.get_by_label(re.compile("Archived cleanup fixture B")).count() == 1
            await page.get_by_role("button", name="Close", exact=True).click()
            await page.get_by_role("button", name="Harness operations", exact=True).click()
            await page.get_by_text("synthetic-worker", exact=True).wait_for(timeout=20000)
            await page.get_by_role("button", name="Safe updates", exact=True).click()
            await page.get_by_role("button", name="Stage and validate", exact=True).click()
            activate = page.get_by_role("button", name="Activate when idle", exact=True)
            await activate.wait_for(timeout=20000)
            await activate.click(timeout=30000)
            cancel = page.get_by_role("button", name="Cancel pending update", exact=True)
            await cancel.click(timeout=20000)
            await page.get_by_role("button", name="Recovery workbench", exact=True).click()
            await page.get_by_role("button", name="Inspect receipt", exact=True).click(
                timeout=20000
            )
            await page.get_by_text("Inspected action receipt", exact=True).wait_for(timeout=20000)
            assert (
                await page.get_by_role("button", name="Recheck confirmed GET", exact=True).count()
                == 0
            )
            assert not errors, errors
            return {
                "native_ui": True,
                "confirmation_required": True,
                "bulk_selection_available": True,
                "deleted_chat_removed": True,
                "other_chat_preserved": True,
                "cache_only_keeps_chat": True,
                "activity_dashboard": True,
                "staging_and_cancel_ui": True,
                "uncertain_receipt_inspection": True,
                "page_errors": len(errors),
            }
        except Exception:
            (work / "ui-text.txt").write_text(
                await page.locator("body").inner_text(), encoding="utf-8"
            )
            (work / "ui-errors.json").write_text(json.dumps(errors), encoding="utf-8")
            (work / "ui-console.json").write_text(json.dumps(console), encoding="utf-8")
            await page.screenshot(path=str(work / "ui.png"))
            raise
        finally:
            await browser.close()


def main():
    work = ROOT / ".tmp" / ("cleanup-ui-" + str(time.time_ns()))
    work.mkdir(parents=True)
    wsl = ["wsl.exe", "-d", os.environ.get("SEEKBRIDGE_WSL_DISTRO", "kali-linux")]
    if user := os.environ.get("SEEKBRIDGE_WSL_USER"):
        wsl += ["--user", user]

    def linux(path):
        return subprocess.check_output(
            [*wsl, "--exec", "/usr/bin/wslpath", "-u", str(path)], text=True
        ).strip()

    linux_work = linux(work)
    linux_root = linux(ROOT)
    discover = """import json,sys,shutil
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from app.cli.deepbridge import node_runtime
node=node_runtime()
candidates=[shutil.which('dsh'),Path.home()/'.npm-global/bin/dsh',node.parent/'dsh',
            Path.home()/'.local/share/deepbridge/harness/node_modules/.bin/dsh']
entry=next((Path(p).resolve() for p in candidates if p and Path(p).is_file()),None)
if entry is None: raise RuntimeError('Install the supported Harness SDK before this offline check')
print(json.dumps({'node':str(node),'entry':str(entry)}))
"""
    runtime = json.loads(
        subprocess.check_output(
            [*wsl, "--exec", "/usr/bin/python3", "-c", discover, linux_root], text=True
        )
    )
    process = None
    try:
        with (work / "native.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [
                    *wsl,
                    "--exec",
                    "/usr/bin/python3",
                    linux_root + "/scripts/cleanup_ui_host.py",
                    linux_work,
                    runtime["entry"],
                    runtime["node"],
                ],
                stdout=log,
                stderr=log,
            )
            deadline = time.monotonic() + 180
            while not (work / "metadata.json").exists():
                if process.poll() is not None or (work / "failure.json").exists():
                    raise RuntimeError(
                        "Disposable Harness failed to initialize; inspect fixture log"
                    )
                if time.monotonic() >= deadline:
                    raise TimeoutError("Disposable Harness startup timeout")
                time.sleep(0.2)
            url = json.loads((work / "metadata.json").read_text())["url"]
            report = asyncio.run(verify(url, work))
            assert (work / "project/main.py").read_text() == "PRESERVE_PROJECT_EXACTLY\n"
            (work / "stop.json").write_text("{}")
            process.wait(timeout=40)
            verification = json.loads((work / "verification.json").read_text())
            assert all(
                verification[key]
                for key in (
                    "project_preserved",
                    "kept_output_preserved",
                    "selected_archive_removed",
                    "other_archive_preserved",
                )
            ), verification
            assert verification["cache_records_removed"] > 0
            report.update(verification)
            calls = json.loads((work / "calls.json").read_text())
            assert calls["model_requests"] == 0
            report.update(calls)
            print(json.dumps(report))
    finally:
        (work / "stop.json").write_text("{}")
        if process is not None and process.poll() is None:
            try:
                process.wait(timeout=40)
            except subprocess.TimeoutExpired:
                raise RuntimeError(
                    "Disposable host still owns its resources; fixture retained"
                ) from None
        # Preserve failed disposable fixtures; successful checks remove their own data.
        if "report" in locals() and (work / "calls.json").exists():
            shutil.rmtree(work)


if __name__ == "__main__":
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".data/browsers"))
    main()
