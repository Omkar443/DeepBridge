"""Headed UI PONG proof and response/control structure discovery, without private APIs."""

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
    settings = Settings()
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            str(settings.browser_profile_dir.resolve()),
            headless=False,
            chromium_sandbox=True,
            **launch_options(pw),
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(settings.deepseek_url, wait_until="domcontentloaded")
            adapter = DeepSeekUIAdapter(page, settings)
            await adapter.ensure_ready()
            await adapter.create_new_chat()
            await adapter.submit_prompt("Reply only with PONG")
            await page.wait_for_function(
                "() => [...document.querySelectorAll('.ds-markdown')].some("
                "el => el.innerText.trim() === 'PONG')",
                timeout=90000,
            )
            info = await page.evaluate(r"""() => {
              const meta = el => ({tag:el.tagName, role:el.getAttribute('role'),
                class:el.className?.baseVal ?? el.className,
                ariaDisabled:el.getAttribute('aria-disabled')});
              const answer = [...document.querySelectorAll('.ds-markdown')]
                .find(el => el.innerText.trim() === 'PONG');
              const parents=[];
              for(let p=answer, i=0; p && i<5; p=p.parentElement,i++) parents.push(meta(p));
              const newChat = [...document.querySelectorAll('body *')].filter(
                el => ['New chat','新对话','开启新对话'].includes(el.innerText?.trim()) &&
                  el.getClientRects().length).map(el=>meta(el));
              const buttons = [...document.querySelectorAll('[role="button"],button')]
                .filter(el=>el.getClientRects().length).map(el=>({...meta(el),
                  aria:['Read aloud','Copy','Send','Stop'].includes(el.getAttribute('aria-label'))
                    ? el.getAttribute('aria-label') : '<unrecognized>',
                  paths:[...el.querySelectorAll('svg path')].map(p=>p.getAttribute('d'))}));
              return {pongVerified:true, answerParents:parents, newChatControls:newChat,
                buttons, markdownContainers:[...document.querySelectorAll('.ds-markdown')]
                  .map(el=>({parent:meta(el.parentElement),
                    isUserPrompt:el.innerText.trim()==='Reply only with PONG',
                    isPong:el.innerText.trim()==='PONG'}))};
            }""")
            print(json.dumps(info, indent=2, ensure_ascii=False))
        finally:
            await context.close()


if __name__ == "__main__":
    asyncio.run(main())
