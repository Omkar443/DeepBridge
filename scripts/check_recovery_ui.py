"""Isolated installed-Harness Web UI rendering check; no provider requests."""

import asyncio
import json
import shutil
import subprocess
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]


async def verify(url, work):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        try:
            page = await browser.new_page()
            failures = []
            page.on("pageerror", lambda error: failures.append(str(error)))
            await page.goto(url)
            notice = page.get_by_role("button", name="Continue", exact=True)
            await notice.wait_for(timeout=20000)
            await notice.click()
            await page.get_by_role("button", name="Configure later", exact=True).click(
                timeout=20000
            )
            await page.locator('[data-deepbridge-recovery="waiting_verification"]').wait_for(
                timeout=20000
            )
            text = await page.locator("[data-deepbridge-recovery]").all_text_contents()
            assert (
                len(text) == 4
                and "normal website verification" in text[0]
                and "response format" in text[1]
                and "context part" in text[2]
                and "activating" in text[3]
            )
            await page.reload()
            await page.locator('[data-deepbridge-recovery="invalid_tool_response"]').wait_for(
                timeout=20000
            )
            assert await page.locator("[data-deepbridge-recovery]").count() == 4
            assert not failures, failures
            return {
                "passed": True,
                "rendered_notices": len(text),
                "survived_reload": True,
                "page_errors": len(failures),
            }
        except Exception:
            (work / "ui-text.txt").write_text(
                await page.locator("body").inner_text(), encoding="utf-8"
            )
            (work / "ui-errors.json").write_text(json.dumps(failures), encoding="utf-8")
            await page.screenshot(path=str(work / "ui.png"))
            raise
        finally:
            await browser.close()


def main():
    work = ROOT / ".tmp" / ("recovery-ui-" + str(time.time_ns()))
    work.mkdir(parents=True)

    def linux(path):
        return subprocess.check_output(
            ["wsl.exe", "--distribution", "kali-linux", "--exec", "wslpath", "-u", str(path)],
            text=True,
        ).strip()

    linux_work = linux(work)
    entry = "/home/RootGhostX/.npm-global/lib/node_modules/@deepseek-ai/dsh/lib/bin.js"
    shutil.copyfile(ROOT / "scripts/recovery_ui_fixture.mjs", work / "runner.mjs")
    shutil.copytree(ROOT / "harness/recovery-ui", work / "recovery-ui")
    plugin = linux_work + "/recovery-ui/index.mjs"
    patch = [
        {"id": "session-persistence-jsonl", "disabled": True},
        {
            "id": "web-app",
            "config": {"openBrowser": False, "printUrl": False, "surfaceContext": False},
        },
        {
            "insert": [
                {
                    "id": "deepbridge-session-persistence",
                    "name": linux_work + "/recovery-ui/persistence.mjs",
                    "config": {"root": linux_work + "/home/sessions"},
                },
                {"id": "deepbridge-recovery-ui", "name": plugin},
                {
                    "id": "recovery-ui-fixture",
                    "name": linux_work + "/runner.mjs",
                    "config": {"work": linux_work},
                },
            ]
        },
    ]
    (work / "patch.json").write_text(json.dumps(patch), encoding="utf-8")
    code = """import os,sys,subprocess
from pathlib import Path
work=Path(sys.argv[1]); dependencies=Path(sys.argv[2]).parent.parent/'node_modules'
(work/'node_modules').symlink_to(dependencies,target_is_directory=True)
env={**os.environ,'DSH_HOME':str(work/'home')}
p=subprocess.Popen(['node',sys.argv[2],'--profile','recovery-fixture','--from-default-profile','web','--patch',str(work/'patch.json'),'--no-open','--port','0','--host','127.0.0.1'],cwd=work,env=env)
try: sys.exit(p.wait())
finally:
 if p.poll() is None: p.terminate(); p.wait(timeout=15)
"""
    with (work / "process.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen(
            [
                "wsl.exe",
                "--distribution",
                "kali-linux",
                "--user",
                "RootGhostX",
                "--exec",
                "python3",
                "-c",
                code,
                linux_work,
                entry,
            ],
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            deadline = time.monotonic() + 90
            while not (work / "metadata.json").exists():
                if (work / "failure.json").exists():
                    raise RuntimeError(json.loads((work / "failure.json").read_text())["error"])
                if child.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(
                        "Isolated UI fixture did not start; inspect its private process.log"
                    )
                time.sleep(0.2)
            url = json.loads((work / "metadata.json").read_text())["url"]
            report = asyncio.run(verify(url, work))
            (work / "result.json").write_text(json.dumps(report, indent=2))
            print(json.dumps({**report, "report": str(work / "result.json")}))
        finally:
            (work / "stop.json").write_text("{}")
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                child.terminate()
                child.wait(timeout=10)


if __name__ == "__main__":
    main()
