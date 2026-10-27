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
    def phase(name):
        (work / "phase.json").write_text(json.dumps({"phase": name}), encoding="utf-8")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        try:
            page = await browser.new_page(
                viewport={"width": 1460, "height": 1050}, color_scheme="dark"
            )
            visual_root = ROOT / ".reports/settings-design"
            visual_root.mkdir(parents=True, exist_ok=True)

            async def capture(name):
                if name == "cleanup-review":
                    await page.get_by_role("heading", name="Review cleanup", exact=True).wait_for()
                await page.wait_for_function("""() =>
                    ![...document.querySelectorAll(
                        '.db-settings .db-status,.db-settings .db-empty')]
                    .some(el=>/^Loading(?:…|\\.\\.\\.| )/.test(el.textContent.trim()))
                """)
                await page.get_by_role("dialog").evaluate("""el=>{
                    document.activeElement?.blur();
                    for(const node of [el,...el.querySelectorAll('*')])node.scrollTop=0;
                }""")
                await page.get_by_role("dialog").screenshot(path=str(visual_root / (name + ".png")))
                assert await page.locator(".db-settings").evaluate(
                    "el=>el.scrollWidth<=el.clientWidth+1"
                )
                assert await page.locator(".db-settings .db-button").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=33 && "
                    "parseFloat(getComputedStyle(el).borderRadius)>=8)"
                )

            lost_cleanup_replies = 0
            manual_status_reads = 0
            list_outage = True
            poll_outages = {"retest": True, "rehearsals": True}
            recovery_outage = True

            async def lose_accepted_cleanup_reply(route):
                nonlocal lost_cleanup_replies, list_outage, manual_status_reads
                if (
                    route.request.post_data_json.get("op") == "status"
                    and route.request.post_data_json.get("id") == "f" * 32
                ):
                    manual_status_reads += 1
                    return await route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {"state": "unverified" if manual_status_reads == 1 else "completed"}
                        ),
                    )
                if route.request.post_data_json.get("op") == "list" and list_outage:
                    list_outage = False
                    return await route.fulfill(
                        status=409,
                        content_type="application/json",
                        body=json.dumps({"error": "Synthetic stored-session unavailable"}),
                    )
                if route.request.post_data_json.get("op") == "commit":
                    response = await route.fetch()
                    if not response.ok:
                        (work / "commit-error.json").write_text(await response.text())
                        return await route.fulfill(response=response)
                    lost_cleanup_replies += 1
                    await route.abort()
                else:
                    await route.continue_()

            await page.route("**/api/deepbridge-cleanup", lose_accepted_cleanup_reply)

            async def temporary_operations_outage(route):
                op = route.request.post_data_json.get("op")
                if op == "recovery" and recovery_outage:
                    return await route.fulfill(
                        status=409,
                        content_type="application/json",
                        body=json.dumps({"error": "Synthetic Recovery unavailable"}),
                    )
                if poll_outages.get(op):
                    poll_outages[op] = False
                    return await route.fulfill(
                        status=409,
                        content_type="application/json",
                        body=json.dumps({"error": "Synthetic polling outage " + op}),
                    )
                await route.continue_()

            await page.route("**/api/deepbridge-operations", temporary_operations_outage)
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
            await page.get_by_role("button", name="Settings", exact=True).click(timeout=20000)
            icon_names = {
                "DeepBridge": "connection",
                "Skills & labs": "book",
                "Target budgets": "wallet",
                "Retest & reports": "report-check",
                "Offline rehearsal": "playback",
                "Chat cleanup": "trash",
            }
            for label, icon_name in icon_names.items():
                nav = page.get_by_role("button", name=label, exact=True)
                assert await nav.get_attribute("data-deepbridge-nav-icon") == icon_name
                assert await nav.evaluate("el=>getComputedStyle(el,'::before').maskImage!=='none'")
            assert (
                await page.get_by_role("button", name="General", exact=True).get_attribute(
                    "data-deepbridge-nav-icon"
                )
                is None
            )
            await page.screenshot(path=str(ROOT / ".tmp/settings-icons-preview.png"))
            await page.get_by_role("button", name="Chat cleanup", exact=True).click(timeout=20000)
            await page.get_by_text("Synthetic stored-session unavailable", exact=True).wait_for()
            assert not await page.get_by_text("No archived chats to clean.", exact=True).count()
            assert await page.get_by_role("button", name="Review cleanup", exact=True).is_disabled()
            await page.get_by_role("button", name="Refresh", exact=True).click()
            await page.get_by_label(re.compile("Archived cleanup fixture A")).check(timeout=20000)
            await page.get_by_label(re.compile("Archived cleanup fixture C")).check()
            await page.get_by_label("Find archived chats", exact=True).fill("fixture A")
            assert await page.get_by_label(re.compile("Archived cleanup fixture A")).count() == 1
            assert await page.get_by_label(re.compile("Archived cleanup fixture C")).count() == 0
            await page.get_by_label("Find archived chats", exact=True).fill("")
            await capture("cleanup")
            await page.get_by_role("button", name="Review cleanup", exact=True).click()
            await capture("cleanup-review")
            await page.get_by_text(
                "1 other memory record(s) reference this context. "
                "Their citations will show that the source chat was deleted.",
                exact=True,
            ).wait_for()
            await page.get_by_role("button", name="Back", exact=True).click()
            await page.get_by_role("button", name="Review cleanup", exact=True).click()
            await page.get_by_label(re.compile("Keep output:.*result.txt")).check(timeout=20000)
            deletion = page.get_by_role("button", name="Delete permanently", exact=True)
            assert await deletion.is_disabled()
            await page.get_by_label(
                "I confirm permanent deletion of the selected archived chats "
                "and listed subagent sessions."
            ).check()

            async def native_identity():
                response = await page.request.post(
                    url.split("/?")[0] + "/api/cleanup-fixture-jobs",
                    data={"op": "snapshot"},
                    headers={"Origin": url.split("/?")[0]},
                )
                assert response.ok
                return (await response.json())["pid"]

            native_pid = await native_identity()
            await page.evaluate("""() => {
                window.cleanupReconnects = 0;
                window.cleanupObserver = new MutationObserver(() => {
                    if (/\\bReconnecting[. …]/.test(document.body.innerText)) {
                        window.cleanupReconnects++;
                    }
                });
                window.cleanupObserver.observe(document.body, {
                    subtree:true, childList:true, characterData:true
                });
            }""")
            await deletion.click()
            await page.get_by_text(re.compile(r"Cleanup completed[.]")).wait_for(timeout=120000)
            await page.get_by_label(re.compile("Archived cleanup fixture A")).wait_for(
                state="detached", timeout=20000
            )
            await page.get_by_label(re.compile("Archived cleanup fixture B")).wait_for(
                timeout=20000
            )
            assert await page.get_by_label(re.compile("Archived cleanup fixture B")).count() == 1
            phase("cleanup_verified")
            assert await native_identity() == native_pid, "Cleanup restarted the native process"
            assert await page.evaluate("window.cleanupReconnects") == 0, (
                "Cleanup disconnected the visible UI"
            )
            await page.evaluate("window.cleanupObserver.disconnect()")
            assert await page.get_by_label(re.compile("Archived cleanup fixture C")).count() == 0
            await page.get_by_label(re.compile("Archived cleanup fixture B")).check()
            await page.get_by_role("combobox").select_option("cache")
            await page.get_by_role("button", name="Review cleanup", exact=True).click()
            await page.get_by_label("I confirm removal of the previewed temporary data.").check()
            await page.get_by_role("button", name="Clear temporary data", exact=True).click()
            await page.get_by_text(re.compile(r"Cleanup completed[.]")).wait_for(timeout=20000)
            await page.get_by_label(re.compile("Archived cleanup fixture B")).wait_for(
                timeout=20000
            )
            assert await page.get_by_label(re.compile("Archived cleanup fixture B")).count() == 1
            await page.get_by_role("button", name="DeepBridge", exact=True).click()
            await page.evaluate(
                "sessionStorage.setItem('deepbridge-cleanup-pending','f'.repeat(32))"
            )
            await page.get_by_role("button", name="Chat cleanup", exact=True).click()
            await page.get_by_role("button", name="Inspect cleanup status", exact=True).click(
                timeout=20000
            )
            await page.get_by_label(re.compile("Archived cleanup fixture B")).wait_for(
                timeout=20000
            )
            assert manual_status_reads == 2 and lost_cleanup_replies == 2
            await page.get_by_role("button", name="DeepBridge", exact=True).click()
            await page.get_by_text("synthetic-worker", exact=True).wait_for(timeout=20000)
            await capture("deepbridge-activity")

            async def native_api(path, body):
                return await page.evaluate(
                    "async ([path,body])=>{const response=await fetch(path,{method:'POST',"
                    "headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});"
                    "return {status:response.status,...await response.json()};}",
                    [path, body],
                )

            await native_api("/api/cleanup-fixture-jobs", {"op": "start"})
            snapshot = await native_api("/api/deepbridge-operations", {"op": "snapshot"})
            child = next(s for s in snapshot["native"]["sessions"] if s["id"] == "activity-child")
            assert child["parent"] == "activity-parent"
            assert any(
                j["owner"] == child["id"] and j["state"] == "running"
                for j in snapshot["native"]["jobs"]
            )
            assert snapshot["update"]["native_idle"] is False
            blocked = await native_api(
                "/api/deepbridge-cleanup",
                {"op": "preview", "mode": "cache", "ids": ["cleanup-fixture-B"]},
            )
            assert blocked["status"] == 409 and "background jobs are active" in blocked["error"]
            await page.get_by_text(re.compile("Child agent")).first.wait_for(timeout=10000)
            await page.get_by_role("tab", name="Updates", exact=True).click()
            await capture("deepbridge-updates")
            await page.get_by_role("button", name="Stage and validate", exact=True).click()
            activate = page.get_by_role("button", name="Activate when idle", exact=True)
            await activate.wait_for(timeout=20000)
            await activate.click(timeout=30000)
            cancel = page.get_by_role("button", name="Cancel pending update", exact=True)
            await cancel.wait_for(timeout=20000)
            state = await native_api("/api/deepbridge-operations", {"op": "snapshot"})
            blocked_update = await native_api(
                "/api/deepbridge-operations",
                {"op": "update_admission", "candidate": state["update"]["candidate"]},
            )
            assert blocked_update.get("idle") is False, blocked_update
            await cancel.click(timeout=20000)
            await native_api("/api/cleanup-fixture-jobs", {"op": "stop"})
            state = await native_api("/api/deepbridge-operations", {"op": "snapshot"})
            assert state["update"]["native_idle"] is True
            phase("activity_and_update_fences_verified")
            await page.get_by_role("tab", name="Recovery", exact=True).click()
            await page.get_by_text(re.compile("Synthetic Recovery unavailable")).wait_for()
            await page.wait_for_timeout(2500)
            assert await page.get_by_text(re.compile("Synthetic Recovery unavailable")).is_visible()
            recovery_outage = False
            await (
                page.get_by_role("group", name="b" * 12, exact=True)
                .get_by_role("button", name="Inspect receipt", exact=True)
                .click(timeout=20000)
            )
            await page.get_by_text("Inspected action receipt", exact=True).wait_for(timeout=20000)
            await capture("deepbridge-recovery")
            assert (
                await page.get_by_role("button", name="Recheck confirmed GET", exact=True).count()
                == 0
            )
            await page.get_by_role("button", name="Show provider login window", exact=True).click()
            await page.get_by_text("provider window focused", exact=True).wait_for()
            await (
                page.get_by_role("group", name="c" * 12, exact=True)
                .get_by_role("button", name="Inspect receipt", exact=True)
                .click()
            )
            recheck = page.get_by_role("button", name="Recheck confirmed GET", exact=True)
            await recheck.wait_for()
            assert await recheck.is_disabled()
            await page.get_by_label(
                "Send one scoped GET recheck for this receipt", exact=True
            ).check()
            await recheck.click()
            await page.get_by_text("rechecked", exact=True).wait_for()
            assert await recheck.is_disabled()
            page.once("dialog", lambda dialog: asyncio.create_task(dialog.accept()))
            await page.get_by_role("button", name="I completed target login", exact=True).click()
            await page.get_by_text("resumed", exact=True).wait_for()
            await page.get_by_role("button", name="Inspect chat", exact=True).click()
            await page.get_by_role("dialog").wait_for(state="hidden")
            await page.get_by_role("button", name="Recovery inspect fixture", exact=True).wait_for(
                timeout=20000
            )
            await page.get_by_text("Synthetic cleanup fixture E", exact=True).wait_for()
            await page.get_by_role("button", name="Settings", exact=True).click()
            await page.get_by_role("button", name="Skills & labs", exact=True).click()
            phase("recovery_verified")
            await page.get_by_role("button", name="Next", exact=True).click()
            await page.get_by_text("Page 2", exact=True).wait_for()
            await page.get_by_role("button", name="Previous", exact=True).click()
            await page.get_by_text("Page 1", exact=True).wait_for()
            await page.get_by_label("Find a skill").fill("hunt-api-contracts")
            skill = page.get_by_role("group", name="hunt-api-contracts", exact=True)
            assert await skill.get_by_role("button", name="Promote", exact=True).is_disabled()
            await skill.get_by_role("button", name="Evaluate", exact=True).click()
            await skill.get_by_text("Evaluation: passed", exact=True).wait_for(timeout=20000)
            await skill.get_by_role("button", name="Promote", exact=True).click()
            await skill.get_by_role("button", name="Available", exact=True).wait_for(timeout=20000)
            assert await skill.get_by_role("button", name="Available", exact=True).is_disabled()
            await capture("skills")
            phase("skills_verified")
            await page.screenshot(path=str(ROOT / ".tmp/settings-skills-preview.png"))
            await page.get_by_role("button", name="Target budgets", exact=True).click()
            await page.get_by_label("Enforce shared limits").check()
            await page.get_by_label("Requests per window", exact=True).fill("12")
            await page.get_by_role("button", name="Save shared limits", exact=True).click()
            await page.get_by_text(
                "Shared limits saved. Existing usage is retained.", exact=True
            ).wait_for(timeout=20000)
            await page.get_by_text("12", exact=True).wait_for(timeout=10000)
            await page.get_by_label("Requests per window", exact=True).fill("99")
            await page.get_by_role("button", name="Refresh policy", exact=True).click()
            assert await page.get_by_label("Requests per window", exact=True).input_value() == "12"
            await capture("budgets")
            await page.get_by_label("Target", exact=True).select_option("d" * 16)
            assert (
                await page.get_by_label("Requests per window", exact=True).input_value() == "1000"
            )
            await page.get_by_label("Target", exact=True).select_option("c" * 16)
            assert await page.get_by_label("Requests per window", exact=True).input_value() == "12"
            await page.get_by_label("Target", exact=True).select_option("")
            assert not await page.get_by_label("Requests per window", exact=True).count()
            await page.get_by_label("Target", exact=True).select_option("c" * 16)
            assert await page.get_by_label("Requests per window", exact=True).input_value() == "12"
            await page.screenshot(path=str(ROOT / ".tmp/settings-budgets-preview.png"))
            phase("budget_settings_verified")
            await page.get_by_role("button", name="Retest & reports", exact=True).click()
            await page.get_by_text("Synthetic polling outage retest", exact=True).wait_for()
            await page.get_by_label("Baseline evidence", exact=True).wait_for(timeout=15000)
            assert not await page.get_by_text("Synthetic polling outage retest", exact=True).count()
            assert "\u00c2\u00b7" not in await page.locator(".db-settings").inner_text()
            await page.get_by_label("Baseline evidence", exact=True).select_option(index=2)
            await page.get_by_label("Later evidence", exact=True).select_option(index=1)
            await page.get_by_role("button", name="Compare evidence", exact=True).click()
            await page.get_by_label("Reviewed outcome", exact=True).select_option("fixed")
            await page.get_by_label("Review note", exact=True).fill(
                'Verified anonymous denial. {"access_token":"SYNTHETIC_SECRET", '
                '"password":"SYNTHETIC_PASS"}'
            )
            await page.get_by_label(
                "I verified the relevant conditions for this outcome.", exact=True
            ).check()
            await page.get_by_role("button", name="Save reviewed outcome", exact=True).click()
            await page.get_by_text("Reviewed outcome saved.", exact=True).wait_for(timeout=15000)
            await capture("retest")
            await page.get_by_label(re.compile("Include review")).check()
            await page.get_by_role("button", name="Prepare redacted bundle", exact=True).click()
            await page.get_by_text("Review redacted document", exact=True).click()
            await page.get_by_label(
                "I reviewed this redacted document for sharing.", exact=True
            ).check()
            async with page.expect_download() as downloaded:
                await page.get_by_role(
                    "button", name="Download reviewed bundle", exact=True
                ).click()
            download = await downloaded.value
            document = json.loads(await asyncio.to_thread(Path(await download.path()).read_text))
            assert document["comparisons"][0]["outcome"] == "fixed"
            assert "fixture.invalid" not in json.dumps(document)
            assert "SYNTHETIC_" not in json.dumps(document)
            await page.get_by_role("button", name="Clear selection", exact=True).click()
            assert await page.get_by_role(
                "button", name="Prepare redacted bundle", exact=True
            ).is_disabled()
            await page.get_by_text("Capture a context checkpoint", exact=True).click()
            assert await page.get_by_role(
                "button", name="Capture checkpoint", exact=True
            ).is_disabled()
            await page.get_by_label("Checkpoint target", exact=True).select_option("c" * 16)
            await page.get_by_role("button", name="Capture checkpoint", exact=True).click()
            await page.get_by_text(
                "Context checkpoint captured. Capture new evidence before comparing.", exact=True
            ).wait_for()
            phase("reviewed_report_verified")
            await page.screenshot(path=str(ROOT / ".tmp/settings-retest-preview.png"))
            await page.get_by_role("button", name="Offline rehearsal", exact=True).click()
            await page.get_by_text("Synthetic polling outage rehearsals", exact=True).wait_for()
            assert not await page.get_by_text("Loading local rehearsals…", exact=True).count()
            await page.get_by_role("button", name="Inspect fixture", exact=True).wait_for(
                timeout=10000
            )
            assert not await page.get_by_text(
                "Synthetic polling outage rehearsals", exact=True
            ).count()
            await page.get_by_role("button", name="Inspect fixture", exact=True).click()
            await page.get_by_text(re.compile("This fixture cannot run")).wait_for()
            await page.get_by_label("I inspected this sanitized local fixture.", exact=True).check()
            assert await page.get_by_role(
                "button", name="Run local rehearsal", exact=True
            ).is_disabled()
            await page.get_by_role("button", name="Remove local fixture", exact=True).click()
            await page.get_by_text("Local fixture removed.", exact=True).wait_for()
            rehearsal_cases = ("malformed_response", "disconnect", "delayed_reply", "browser_race")
            for case in rehearsal_cases:
                await page.get_by_label("Failure class", exact=True).select_option(case)
                await page.get_by_role(
                    "button", name="Create sanitized fixture", exact=True
                ).click()
                await page.get_by_text("Sanitized fixture preview", exact=True).wait_for(
                    timeout=15000
                )
                if case == "malformed_response":
                    await capture("rehearsal")
                run = page.get_by_role("button", name="Run local rehearsal", exact=True)
                assert await run.is_disabled()
                await page.get_by_label(
                    "I inspected this sanitized local fixture.", exact=True
                ).check()
                await run.click()
                await page.get_by_role("group", name="Result · passed", exact=True).wait_for(
                    timeout=15000
                )
                await page.get_by_role("button", name="Remove local fixture", exact=True).click()
                await page.get_by_text("Local fixture removed.", exact=True).wait_for(timeout=10000)
                phase("rehearsal_" + case + "_verified")
            await page.screenshot(path=str(ROOT / ".tmp/settings-rehearsal-preview.png"))
            await page.emulate_media(color_scheme="dark")
            await page.set_viewport_size({"width": 640, "height": 800})
            for label in icon_names:
                await page.get_by_role("button", name=label, exact=True).click()
                await capture("narrow-" + label.lower().replace(" ", "-").replace("&", "and"))
            dark_text = await page.locator(".db-settings").evaluate(
                "el=>getComputedStyle(el).color"
            )
            await page.emulate_media(color_scheme="light")
            await page.set_viewport_size({"width": 1460, "height": 1050})
            await page.wait_for_function(
                "previous=>getComputedStyle(document.querySelector('.db-settings')).color!==previous",
                arg=dark_text,
            )
            for label in icon_names:
                await page.get_by_role("button", name=label, exact=True).click()
                await capture("light-" + label.lower().replace(" ", "-").replace("&", "and"))
            await page.screenshot(path=str(ROOT / ".tmp/settings-narrow-preview.png"))
            assert not errors, errors
            await page.get_by_role("button", name="Chat cleanup", exact=True).click()
            await page.get_by_role("button", name="Done", exact=True).click()
            await page.get_by_role("dialog").wait_for(state="hidden")
            return {
                "native_ui": True,
                "confirmation_required": True,
                "lost_cleanup_replies_reconciled": lost_cleanup_replies == 2,
                "bulk_selection_available": True,
                "deleted_chat_removed": True,
                "native_process_preserved": True,
                "no_reconnecting_during_deletion": True,
                "other_chat_preserved": True,
                "cache_only_keeps_chat": True,
                "activity_dashboard": True,
                "native_child_job_idle_fence": True,
                "conditional_buttons_verified": True,
                "staging_and_cancel_ui": True,
                "uncertain_receipt_inspection": True,
                "settings_integration": True,
                "distinct_native_settings_icons": True,
                "shared_styled_controls": True,
                "all_custom_sections_narrow_layout": True,
                "light_and_dark_settings": True,
                "cleanup_search_preserves_selection": True,
                "skill_evaluation_and_promotion": True,
                "shared_budget_settings": True,
                "reviewed_retest_export": True,
                "offline_rehearsal_settings": True,
                "rehearsal_classes_verified": list(rehearsal_cases),
                "budget_target_switch_isolated": True,
                "narrow_layout_no_overflow": True,
                "failed_listing_not_empty": True,
                "recovery_error_isolated": True,
                "budget_placeholder_reselection": True,
                "transient_errors_clear": True,
                "corrupt_fixture_retirement": True,
                "quoted_credential_redaction": True,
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
                    "referenced_context_deleted",
                    "second_project_preserved",
                    "seeded_child_resumed_without_parent",
                    "owned_subagent_context_deleted",
                )
            ), verification
            assert verification["cache_records_removed"] > 0
            report.update(verification)
            calls = json.loads((work / "calls.json").read_text())
            assert calls["model_requests"] == 0
            assert calls["recovery_actions"] == {
                "inspect": 2,
                "provider_focus": 1,
                "recheck": 1,
                "complete_login": 1,
            }, calls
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
