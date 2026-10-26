import argparse
import asyncio
import json
import re
from contextlib import suppress
from pathlib import Path

import uvicorn
from playwright.async_api import Error, async_playwright

from app.browser.launch import launch_options
from app.cli.login import manual_login
from app.cli.login_diagnostics import LoginDiagnostics
from app.config import Settings
from app.deepseek import selectors
from app.errors import GatewayError


async def browser_command(
    command: str, settings: Settings | None = None, *, close_login_on_success: bool = False
) -> None:
    settings = settings or Settings()
    settings.browser_profile_path.mkdir(mode=0o700, parents=True, exist_ok=True)
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            str(settings.browser_profile_path.resolve()),
            headless=False,
            chromium_sandbox=True,
            **launch_options(pw, settings.browser_channel),
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            if command == "login":
                diagnostics = LoginDiagnostics(
                    context,
                    settings.browser_profile_path.parent
                    / f"login-diagnostics-{settings.browser_channel}.json",
                    settings.browser_channel,
                )
                diagnostics.start()
                verified = False
                try:
                    await manual_login(
                        context, page, settings, close_when_verified=close_login_on_success
                    )
                    verified = True
                finally:
                    diagnostics.finish(verified=verified)
            else:
                await page.goto(settings.deepseek_url, wait_until="domcontentloaded")
                info = await page.evaluate("""() => ({
                    inputs: [...document.querySelectorAll(
                      'textarea, [contenteditable="true"]')].map(el => ({
                        tag: el.tagName, role: el.getAttribute('role'),
                        editable: el.isContentEditable})),
                    buttons: [...document.querySelectorAll('button, [role="button"]')].map(
                      el => el.getAttribute('aria-label') ||
                        el.getAttribute('title') || el.innerText || ''),
                    response_candidates: Object.fromEntries([
                      '[data-message-author-role="assistant"]', '[data-role="assistant"]',
                      '.ds-markdown'].map(s => [s, document.querySelectorAll(s).length]))
                })""")
                safe_names = re.compile(
                    "|".join(
                        [
                            selectors.NEW_CHAT_NAME,
                            selectors.SEND_NAME,
                            selectors.STOP_NAME,
                            selectors.COPY_NAME,
                        ]
                    ),
                    re.I,
                )
                info["buttons"] = [
                    name
                    if safe_names.fullmatch(name.strip())
                    else f"<unrecognized name, {len(name)} characters>"
                    for name in info["buttons"]
                ]
                print(json.dumps(info, indent=2, ensure_ascii=False))
                if settings.debug_screenshots:
                    Path(".debug").mkdir(exist_ok=True)
                    await page.screenshot(path=".debug/inspect.png")
                    print("Saved .debug/inspect.png; it can contain private account data.")
                print("Use Chromium DevTools to verify assistant and generation control selectors.")
                await asyncio.to_thread(input, "Press Enter to close the inspector browser: ")
        finally:
            with suppress(Error):
                await context.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["login", "inspect", "serve"])
    parser.add_argument("--port", type=int, help="Server port override (serve only)")
    args = parser.parse_args()
    if args.port is not None and (args.command != "serve" or not 1 <= args.port <= 65535):
        parser.error("--port requires serve and a value from 1 to 65535")
    if args.command == "serve":
        settings = Settings()
        uvicorn.run(
            "app.main:app",
            host=settings.host,
            port=args.port if args.port is not None else settings.port,
            workers=1,
            log_level=settings.log_level.lower(),
            access_log=False,
        )
    else:
        try:
            asyncio.run(browser_command(args.command))
        except GatewayError as exc:
            parser.exit(1, f"{exc.kind}: {exc.message}\n")
        except KeyboardInterrupt:
            parser.exit(130, "Browser bootstrap cancelled.\n")
        except Exception as exc:
            parser.exit(
                1,
                f"Browser bootstrap failed ({type(exc).__name__}). "
                "Install Chromium and close any other process using this browser profile.\n",
            )


if __name__ == "__main__":
    main()
