"""Read-only UI structure inspection: no credentials, values, history or account names."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.async_api import async_playwright

from app.browser.launch import launch_options
from app.config import Settings


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            str(settings.browser_profile_dir.resolve()),
            headless=args.headless,
            chromium_sandbox=True,
            **launch_options(pw),
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(settings.deepseek_url, wait_until="domcontentloaded")
            try:
                await (
                    page.locator('textarea, [contenteditable="true"]')
                    .filter(visible=True)
                    .first.wait_for(state="visible", timeout=20000)
                )
            except Exception:
                pass
            structure = await page.evaluate(r"""() => {
              const visible = el => !!el.getClientRects().length;
              const meta = el => ({tag:el.tagName, role:el.getAttribute('role'),
                class:el.className?.baseVal ?? el.className, id:el.id,
                editable:el.getAttribute('contenteditable'),
                ariaDisabled:el.getAttribute('aria-disabled'),
                dataDisabled:el.getAttribute('data-disabled')});
              const inputs = [...document.querySelectorAll('textarea,[contenteditable="true"]')];
              const known = new RegExp('^(' + [
                'new chat|start new chat|send|send message|stop|stop generating|stop generation',
                'copy|deepthink|search|log in|sign in|新对话|开启新对话|发送|停止生成|复制',
                '深度思考|联网搜索'].join('|') + ')$', 'i');
              const controls = [...document.querySelectorAll('button,[role="button"],a')]
                .filter(visible).map(el => {
                  const name = (el.getAttribute('aria-label') ||
                    el.title || el.innerText || '').trim();
                  return {...meta(el), name: known.test(name) ? name : '<unrecognized>',
                    paths:[...el.querySelectorAll('svg path')].map(p=>p.getAttribute('d'))};
                });
              const ancestors = inputs.map(el => {
                const result=[]; for(let p=el.parentElement, i=0; p && i<4; p=p.parentElement,i++) {
                  result.push(meta(p));
                } return result;
              });
              return {inputs:inputs.filter(visible).map(meta), controls, ancestors,
                responseCandidates:Object.fromEntries(['[data-role="assistant"]',
                  '[data-message-author-role="assistant"]','.ds-markdown'].map(s=>[
                    s,document.querySelectorAll(s).length])),
                visiblePassword: [...document.querySelectorAll('input[type="password"]')]
                  .some(visible)};
            }""")
            print(json.dumps(structure, ensure_ascii=False, indent=2))
        finally:
            await context.close()


if __name__ == "__main__":
    asyncio.run(main())
