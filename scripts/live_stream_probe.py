"""Inspect only public generation controls while a harmless UI prompt runs."""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.async_api import async_playwright

from app.browser.launch import launch_options
from app.config import Settings
from app.deepseek.adapter import DeepSeekUIAdapter


async def main() -> None:
    s = Settings()
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            str(s.browser_profile_dir.resolve()),
            headless=False,
            chromium_sandbox=True,
            **launch_options(pw),
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(s.deepseek_url, wait_until="domcontentloaded")
            adapter = DeepSeekUIAdapter(page, s)
            await adapter.ensure_ready()
            await adapter.create_new_chat()
            await page.expose_function(
                "probeControl", lambda state: print(json.dumps(state), flush=True)
            )
            await page.evaluate(r"""() => {
              let previous='';
              const report = () => {
                const el=document.querySelector('[role="button"].ds-button--circle');
                const state={class:el?.className, svg:el?.querySelector('svg')?.outerHTML};
                const serialized=JSON.stringify(state);
                if(serialized!==previous) {previous=serialized; void window.probeControl(state);}
              };
              new MutationObserver(report).observe(document.body,
                {subtree:true,childList:true,attributes:true,attributeFilter:['class','aria-disabled']});
              report();
            }""")
            await adapter.submit_prompt(
                "Write 12 numbered lines, each saying PONG and its line number. No introduction."
            )
            await page.locator(".ds-assistant-message-main-content").wait_for(state="visible")
            await page.get_by_role("button", name="Read aloud", exact=True).wait_for(
                state="visible", timeout=90000
            )
            print(
                json.dumps(
                    await page.evaluate("""() => {
              const el=document.querySelector('[aria-label="Read aloud"]');
              const parents=[]; for(let p=el, i=0;p&&i<6;p=p.parentElement,i++) {
                parents.push({tag:p.tagName,class:p.className,
                  containsAnswer:!!p.querySelector('.ds-assistant-message-main-content')});
              } return {completionParents:parents};
            }"""),
                    indent=2,
                )
            )
        finally:
            await context.close()


if __name__ == "__main__":
    asyncio.run(main())
