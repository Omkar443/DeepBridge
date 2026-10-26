"""Event-driven manual login. Terminal stdin never controls browser lifetime."""

import asyncio
import json

from playwright.async_api import BrowserContext, Error, Page

from app.config import Settings
from app.deepseek import selectors
from app.deepseek.adapter import DeepSeekUIAdapter
from app.errors import GatewayError

LOGIN_OBSERVER = r"""config => {
  const visible = el => {
    if (!el || getComputedStyle(el).visibility === 'hidden') return false;
    const box = el.getBoundingClientRect(); return box.width > 0 && box.height > 0;
  };
  let previous = null;
  function scan() {
    if (location.origin !== config.origin) return;
    const input = [...document.querySelectorAll(config.input)].some(
      el => visible(el) && !el.disabled && !el.readOnly);
    const blocked = [...document.querySelectorAll(config.auth + ', ' + config.challenge)]
      .some(visible);
    const loginDialog = [...document.querySelectorAll('[role="dialog"]')].some(
      el => visible(el) && /log in|sign in|登录|验证码/i.test(el.innerText));
    const ready = input && !blocked && !loginDialog;
    if (ready !== previous) {
      previous = ready;
      void window.gatewayLoginStatus({ready}).catch(() => {});
    }
  }
  function install() {
    const observer = new MutationObserver(scan);
    observer.observe(document.documentElement, {childList: true, subtree: true,
      attributes: true,
      attributeFilter: ['class', 'style', 'disabled', 'readonly', 'aria-hidden']});
    scan();
  }
  if (document.documentElement) install();
  else addEventListener('DOMContentLoaded', install, {once: true});
}"""


async def manual_login(
    context: BrowserContext, page: Page, settings: Settings, *, close_when_verified: bool = False
) -> None:
    closed = asyncio.Event()
    verified = False
    context.on("close", lambda: closed.set())

    async def status(source: dict, state: dict) -> None:
        nonlocal verified
        if not state.get("ready"):
            verified = False
            return
        try:
            await DeepSeekUIAdapter(source["page"], settings).ensure_ready()
        except (GatewayError, Error):
            return
        if not verified:
            verified = True
            print(
                "LOGIN VERIFIED. Chat input is accessible. "
                + (
                    "Saving and closing the login window."
                    if close_when_verified
                    else "Close the browser window when finished."
                ),
                flush=True,
            )
            if close_when_verified:
                # Let the binding return before context closure disconnects its JavaScript call.
                asyncio.create_task(context.close(), name="close-verified-login")

    await context.expose_binding("gatewayLoginStatus", status)
    config = json.dumps(
        {
            "origin": "https://chat.deepseek.com",
            "input": settings.input_selector or selectors.INPUT,
            "auth": selectors.AUTH,
            "challenge": selectors.CHALLENGE,
        }
    )
    script = f"({LOGIN_OBSERVER})({config})"
    await context.add_init_script(script=script)
    print(
        f"Complete normal login in {settings.browser_channel}. "
        + (
            "The window closes only after login is verified. "
            if close_when_verified
            else "The window stays open until you close it. "
        )
        + "No terminal Enter key is needed.",
        flush=True,
    )
    try:
        await page.goto(settings.deepseek_url, wait_until="domcontentloaded", timeout=30000)
        await page.evaluate(script)
    except Error:
        if not closed.is_set():
            print(
                "Navigation did not finish. The browser remains open; use its normal navigation "
                "or login controls to continue.",
                flush=True,
            )
    await closed.wait()
    if not verified:
        raise GatewayError(
            "authentication_required",
            "Browser closed before login was verified. Run login and wait for LOGIN VERIFIED.",
            401,
        )
    print("Login profile saved. You can now start the API.", flush=True)
