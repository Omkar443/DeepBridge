import asyncio
import re
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from playwright.async_api import Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from app.config import Settings
from app.conversations.hybrid import owned_chat_url
from app.deepseek import selectors
from app.deepseek.challenges import check_controls
from app.deepseek.network import navigate, retry_delay
from app.deepseek.observer import ResponseObserver
from app.errors import GatewayError, control_error

TRANSCRIPT_SCRIPT = Path(__file__).with_name("transcript.js").read_text(encoding="utf-8")


class DeepSeekUIAdapter:
    def __init__(self, page: Page, settings: Settings) -> None:
        self.page, self.settings = page, settings
        self.observer = ResponseObserver(page, settings)
        self.submission_stage = "not_started"
        self.resend_button: Locator | None = None
        self.resend_editor: Locator | None = None
        self._previous_signature: str | None = None
        self._signature_at = 0.0
        self._signature_url = ""
        self._transfer_receipts = {}
        self._continuity_receipts = {}
        self._expected_prompt: str | None = None

    async def message_action(self, scope: Locator, names: str) -> Locator | None:
        """Use accessible labels or the website's visible native hover tooltip."""
        pattern = re.compile(names, re.I)
        named = scope.get_by_role("button", name=pattern).filter(visible=True)
        if await named.count():
            return named.first
        buttons = scope.locator('button, [role="button"]').filter(visible=True)
        for button in await buttons.all():
            for attribute in ("title", "aria-label"):
                if pattern.fullmatch((await button.get_attribute(attribute) or "").strip()):
                    return button
            await button.hover(timeout=2000)
            tooltip = (
                self.page.locator('.ds-tooltip, [role="tooltip"]')
                .filter(has_text=pattern)
                .filter(visible=True)
            )
            try:
                await tooltip.first.wait_for(timeout=600)
                if pattern.fullmatch((await tooltip.first.inner_text()).strip()):
                    return button
            except PlaywrightTimeoutError:
                pass
        return None

    async def rejected_message(self, prompt: str) -> Locator:
        # Exact text matching normalizes display whitespace only. Never rewrite
        # the original prompt or select an arbitrary page-level retry button.
        original = self.page.get_by_text(prompt, exact=True).filter(visible=True).last
        if not await original.count():
            raise GatewayError(
                "resend_unavailable", "The original rejected prompt is no longer visible.", 502
            )
        message = original.locator(
            "xpath=ancestor-or-self::*["
            "contains(concat(' ',normalize-space(@class),' '),' ds-message ') "
            "or @data-role='user' or @data-message-author-role='user'][1]"
        )
        if not await message.count():
            raise GatewayError(
                "resend_unavailable",
                "The rejected prompt's native message controls cannot be identified.",
                502,
            )
        return message

    async def prepare_rejected_resend(self, prompt: str) -> None:
        self.submission_stage = "resend_prepare"
        self.resend_button = self.resend_editor = None
        try:
            await check_controls(self.page, input_selector=self.settings.input_selector)
        except GatewayError as exc:
            if exc.kind != "rate_limited":
                raise
        generating = (
            self.page.locator(selectors.GENERATING)
            .or_(self.page.get_by_role("button", name=re.compile(selectors.STOP_NAME, re.I)))
            .filter(visible=True)
        )
        if await generating.count():
            raise GatewayError(
                "resend_unavailable", "Generation is already running; no prompt was resent.", 502
            )
        message = await self.rejected_message(prompt)
        original = await message.element_handle()
        frequency = re.compile(r"^Messages too frequent\.?\s*Try again later\.?$", re.I)
        answers = self.page.locator(self.settings.assistant_selector or selectors.ASSISTANT)
        for answer in await answers.filter(visible=True).all():
            if not await answer.evaluate(
                "(el, user) => !!(user.compareDocumentPosition(el) & "
                "Node.DOCUMENT_POSITION_FOLLOWING)",
                original,
            ):
                continue
            text = (await answer.inner_text()).strip()
            if text and not frequency.fullmatch(text):
                raise GatewayError(
                    "resend_unavailable",
                    "An answer appeared after rejection; no prompt was resent.",
                    502,
                )
        thoughts = self.page.locator(self.settings.reasoning_selector or selectors.REASONING)
        for thought in await thoughts.filter(visible=True).all():
            if not await thought.evaluate(
                "(el, user) => !!(user.compareDocumentPosition(el) & "
                "Node.DOCUMENT_POSITION_FOLLOWING)",
                original,
            ):
                continue
            if (await thought.inner_text()).strip():
                raise GatewayError(
                    "resend_unavailable",
                    "Thinking appeared after rejection; no prompt was resent.",
                    502,
                )
        warning = (
            self.page.get_by_text(
                re.compile(r"^Messages too frequent\.?\s*Try again later\.?$", re.I)
            )
            .filter(visible=True)
            .last
        )
        if await warning.count():
            error_message = warning.locator(
                "xpath=ancestor-or-self::*["
                "contains(concat(' ',normalize-space(@class),' '),' ds-message ') "
                "or @data-role='submission-error' or @role='alert'][1]"
            )
            if await error_message.count():
                retry = await self.message_action(
                    error_message, r"^(Retry|Try again|Regenerate|重试|重新生成)$"
                )
                if retry is not None:
                    self.resend_button = retry
                    return
        await message.hover()
        edit = await self.message_action(message, r"^(Edit|Edit message|编辑)$")
        if edit is None:
            raise GatewayError(
                "resend_unavailable",
                "Native Retry/Edit controls are unavailable; no prompt was resent.",
                502,
            )
        await edit.click()
        for editor in (
            await self.page.locator(self.settings.input_selector or selectors.INPUT)
            .filter(visible=True)
            .all()
        ):
            value = await editor.evaluate("el => el.value ?? el.textContent ?? ''")
            if value == prompt:
                scope = editor.locator(
                    "xpath=ancestor::*["
                    "contains(concat(' ',normalize-space(@class),' '),' ds-message ') "
                    "or @data-role='user'][1]"
                )
                if await scope.count():
                    self.resend_editor = editor
                    self.resend_button = await self.message_action(
                        scope, r"^(Send|Save & Send|Save and Send|发送|保存并发送)$"
                    )
                    break
        if self.resend_button is None:
            raise GatewayError(
                "resend_unavailable",
                "Unchanged edit text and its Send control could not be verified.",
                502,
            )

    async def resend_prompt(self, prompt: str) -> None:
        if self.resend_button is None:
            raise GatewayError(
                "resend_unavailable", "No verified resend control is available.", 502
            )
        if self.resend_editor is not None:
            value = await self.resend_editor.evaluate("el => el.value ?? el.textContent ?? ''")
            if value != prompt:
                raise GatewayError(
                    "resend_unavailable", "Edited text changed; no prompt was resent.", 502
                )
        else:
            await self.rejected_message(prompt)
        self.submission_stage = "resend"
        await self.resend_button.click(timeout=self.settings.page_ready_timeout_seconds * 1000)
        self.submission_stage = "submitted"

    async def initialize(self) -> None:
        await self.observer.bind()
        response = await navigate(self.page, self.settings, self.settings.deepseek_url)
        if response is not None:
            if response.status == 403:
                raise control_error("upstream_access_denied")
            if response.status == 429:
                raise control_error("rate_limited")
            if response.status >= 500:
                raise control_error("upstream_unavailable")
        await self.ensure_ready()

    async def input(self) -> Locator:
        editors = self.page.locator(self.settings.input_selector or selectors.INPUT).filter(
            visible=True
        )
        if await editors.count() != 1:
            raise GatewayError(
                "ui_input_ambiguous",
                "Expected exactly one visible chat input. Review maintenance/01-website-ui.md; "
                "no prompt was sent.",
                503,
            )
        return editors.first

    async def message_input_limits(self):
        editor = await self.input()
        native = await editor.get_attribute("maxlength")
        # HTML maxlength counts UTF-16 units. Halving is conservative for astral
        # Unicode without ever clipping data to fit the composer.
        native = int(native) if native and native.isdecimal() else 0
        return (
            min(self.settings.ui_message_max_chars, max(1, native // 2))
            if native
            else self.settings.ui_message_max_chars,
            self.settings.ui_message_max_bytes,
        )

    async def incremental_input_limits(self):
        """Try complete NEW evidence once; exact editor verification detects clipping."""
        editor = await self.input()
        native = await editor.get_attribute("maxlength")
        native = int(native) if native and native.isdecimal() else 0
        return (
            min(self.settings.max_prompt_chars, max(1, native // 2))
            if native
            else self.settings.max_prompt_chars,
            self.settings.context_budget_bytes,
        )

    async def conversation_receipt(self, expected=None):
        from app.conversations.hybrid import digest

        proof = await self.page.evaluate(
            """expected => {
              const proof=window.__gatewayCompletedTurn;
              if(proof?.matches()) return expected ? {id:proof.id} : proof.snapshot();
              return null;
            }""",
            expected,
        )
        if proof:
            if expected:
                return expected if proof["id"] == expected else None
            self._continuity_receipts[proof["id"]] = {
                "url": self.page.url,
                "pair": digest([proof["prompt"], proof["text"]]),
                "prefix": digest(proof["prompt"][:128]),
                "chars": len(proof["prompt"]),
                "answer": digest(proof["text"]),
            }
            while len(self._continuity_receipts) > 64:
                del self._continuity_receipts[next(iter(self._continuity_receipts))]
            return proof["id"]
        saved = self._continuity_receipts.get(expected)
        if not saved or saved["url"] != self.page.url:
            return None
        # Restoring another owned lane reloads its document. Verify the exact
        # last public pair against local hashes instead of replaying its history.
        pair = await self.page.evaluate(
            r"""assistant => {
              const visible=el=>!!el.getClientRects().length;
              const answers=[...document.querySelectorAll(assistant)]
                .filter(el=>!el.parentElement?.closest(assistant) && visible(el));
              const users=[...document.querySelectorAll(
                '[data-role="user"],[data-message-author-role="user"],.ds-user-message,.ds-message')]
                .filter(el=>!el.matches(assistant) && !el.querySelector(assistant) && visible(el) &&
                  !el.matches('.ds-think-content,[data-role="reasoning"]') &&
                  !el.querySelector('.ds-think-content,[data-role="reasoning"]'));
              const user=users.at(-1),answer=answers.at(-1);
              if(!user || !answer || !(user.compareDocumentPosition(answer)&
                Node.DOCUMENT_POSITION_FOLLOWING)) return null;
              const source=user.cloneNode(true);
              source.querySelectorAll('button,[role="button"],svg,textarea,.ds-tooltip,[role="tooltip"]')
                .forEach(el=>el.remove());
              const code=answer.querySelectorAll('pre code');
              const pre=!code.length ? answer.querySelectorAll('pre') : [];
              const raw=code.length===1 ? code[0].textContent :
                pre.length===1 ? pre[0].textContent : null;
              return [source.textContent.replace(/\s+/g,' ').trim(),
                raw !== null && /^\s*[{[]/.test(raw) ? raw : answer.innerText];
            }""",
            self.settings.assistant_selector or selectors.ASSISTANT,
        )
        if not pair:
            return None
        exact = digest(pair) == saved["pair"]
        folded = (
            128 <= len(pair[0]) < saved["chars"]
            and digest(pair[0][:128]) == saved["prefix"]
            and digest(pair[1]) == saved["answer"]
        )
        return expected if exact or folded else None

    def continuity_checkpoint(self, receipt):
        """Export only locally observed public-content hashes, never chat text."""
        proof = self._continuity_receipts.get(receipt)
        if not proof or proof["url"] != self.page.url:
            return None
        return {key: proof[key] for key in ("pair", "prefix", "chars", "answer")}

    async def verify_checkpoint(self, expected, pending=None):
        """Verify restored public rows with bounded hashes before any new Send."""
        self._restored_checkpoint = None
        for attempt in range(6):
            pairs = await self.page.evaluate(
                r"""async assistant => {
              const host=document.querySelector('.ds-virtual-list-visible-items');
              for(let scroll=host?.parentElement;scroll;scroll=scroll.parentElement) {
                if(/auto|scroll/.test(getComputedStyle(scroll).overflowY) &&
                    scroll.scrollHeight>scroll.clientHeight+4) {
                  scroll.scrollTop=scroll.scrollHeight;
                  await new Promise(resolve=>setTimeout(resolve,100));
                  break;
                }
              }
              const visible=el=>!!el.getClientRects().length;
              const answers=[...document.querySelectorAll(assistant)]
                .filter(el=>!el.parentElement?.closest(assistant) && visible(el)).slice(-12);
              const users=[...document.querySelectorAll(
                '[data-role="user"],[data-message-author-role="user"],.ds-user-message,.ds-message')]
                .filter(el=>!el.matches(assistant) && !el.querySelector(assistant) && visible(el) &&
                  !el.matches('.ds-think-content,[data-role="reasoning"]') &&
                  !el.querySelector('.ds-think-content,[data-role="reasoning"]')).slice(-24);
              const hash=async value=>Array.from(new Uint8Array(await crypto.subtle.digest(
                'SHA-256',new TextEncoder().encode(JSON.stringify(value)))))
                .map(v=>v.toString(16).padStart(2,'0')).join('');
              const result=[];
              const latest=answers.at(-1), lastUser=users.at(-1);
              if(!lastUser)return [];
              const current=latest && (lastUser.compareDocumentPosition(latest)&
                Node.DOCUMENT_POSITION_FOLLOWING) ? latest : null;
              for(const answer of [current]) {
                const user=lastUser;
                const source=user.cloneNode(true);
                source.querySelectorAll('button,[role="button"],svg,textarea,.ds-tooltip,[role="tooltip"]')
                  .forEach(el=>el.remove());
                const prompt=source.textContent.replace(/\s+/g,' ').trim();
                const code=answer?.querySelectorAll('pre code') || [];
                const pre=!code.length ? answer?.querySelectorAll('pre') || [] : [];
                const raw=code.length===1 ? code[0].textContent :
                  pre.length===1 ? pre[0].textContent : null;
                const text=raw !== null && /^\s*[{[]/.test(raw) ? raw : answer?.innerText || '';
                if(!prompt || prompt.length>2000000 || text.length>400000)continue;
                const points=Array.from(prompt);
                result.push({complete:!!text,user:await hash(prompt),pair:await hash([prompt,text]),
                  prefix:await hash(points.slice(0,128).join('')),
                  chars:points.length,answer:await hash(text)});
              }
              return result;
            }""",
                self.settings.assistant_selector or selectors.ASSISTANT,
            )
            if expected is None and pending is None and pairs and pairs[-1]["complete"]:
                # Upgrade v1 checkpoints without dropping their owned association.
                self._restored_checkpoint = {
                    k: pairs[-1][k] for k in ("pair", "prefix", "chars", "answer")
                }
                return "legacy_visible"
            pair = pairs[-1] if pairs else None
            if pending is not None and pair and pair["user"] == pending["user"]:
                self._restored_checkpoint = (
                    {k: pair[k] for k in ("pair", "prefix", "chars", "answer")}
                    if pair["complete"]
                    else None
                )
                return "pending_completed" if pair["complete"] else "pending_observed"
            if (
                expected is not None
                and pair
                and (
                    pair["pair"] == expected["pair"]
                    or (
                        128 <= pair["chars"] < expected["chars"]
                        and pair["prefix"] == expected["prefix"]
                        and pair["answer"] == expected["answer"]
                    )
                )
            ):
                self._restored_checkpoint = dict(expected)
                return "matched"
            if attempt < 5:
                await asyncio.sleep(0.2)
        return None

    def restored_checkpoint(self):
        value = getattr(self, "_restored_checkpoint", None)
        return dict(value) if value else None

    async def transfer_receipt(self, prompt, receipt):
        """Verify a native ACK, retaining local proof across row collapse/remount."""
        from app.conversations.hybrid import digest

        prompt = prompt.replace("\r\n", "\n").replace("\r", "\n")
        key = digest([prompt, receipt])
        for attempt in range(3):
            result = await self.page.evaluate(
                r"""async ([assistant, prompt, receipt, cached, restore]) => {
              if(restore) {
                const host=document.querySelector('.ds-virtual-list-visible-items');
                for(let scroll=host?.parentElement;scroll;scroll=scroll.parentElement) {
                  if(/auto|scroll/.test(getComputedStyle(scroll).overflowY) &&
                      scroll.scrollHeight>scroll.clientHeight+4) {
                    scroll.scrollTop=scroll.scrollHeight;
                    await new Promise(resolve=>setTimeout(resolve,60));
                    break;
                  }
                }
              }
              const clean = el => {
                const copy=el.cloneNode(true);
                copy.querySelectorAll('button,[role="button"],svg,textarea,.ds-tooltip,' +
                  '[role="tooltip"],[data-role="reasoning"],[data-message-part="reasoning"],.ds-think-content')
                  .forEach(node=>node.remove());
                return (copy.textContent || '').trim();
              };
              const visible=el=>!!el.getClientRects().length;
              const answers=[...document.querySelectorAll(assistant)]
                .filter(el=>!el.parentElement?.closest(assistant) && visible(el));
              const users=[...document.querySelectorAll(
                '[data-message-author-role="user"],[data-role="user"],.ds-user-message,.ds-message')]
                .filter(el=>visible(el) && !el.matches(assistant) && !el.querySelector(assistant));
              const user=users.at(-1), answer=answers.at(-1);
              const ack=!!answer && clean(answer).replace(/\s+/g,' ').trim()===receipt;
              const exact=!!user && !!answer && clean(user)===prompt.trim() &&
                !!(user.compareDocumentPosition(answer)&Node.DOCUMENT_POSITION_FOLLOWING);
              const observed=window.__gatewayObserver?.completedReceipt?.(prompt,receipt)===true;
              return ack && (exact || cached || observed);
            }""",
                [
                    self.settings.assistant_selector or selectors.ASSISTANT,
                    prompt,
                    receipt,
                    self._transfer_receipts.get(key) == self.page.url,
                    bool(attempt),
                ],
            )
            if result is True:
                self._transfer_receipts[key] = self.page.url
                while len(self._transfer_receipts) > 64:
                    del self._transfer_receipts[next(iter(self._transfer_receipts))]
                return True
            if attempt < 2:
                await asyncio.sleep(0.1)
        return False

    async def ensure_ready(self) -> None:
        for attempt in range(self.settings.network_recovery_attempts + 1):
            try:
                await check_controls(
                    self.page,
                    input_selector=self.settings.input_selector,
                    wait_ms=self.settings.page_ready_timeout_seconds * 1000,
                )
                return
            except GatewayError as exc:
                if (
                    exc.kind != "ui_not_ready"
                    or attempt == self.settings.network_recovery_attempts
                    or self.page.is_closed()
                ):
                    raise
            # Check actual access controls before refreshing. An active manual
            # generation or a login/challenge must never be navigated away from.
            await check_controls(self.page, input_selector=self.settings.input_selector)
            await self.ensure_idle()
            url = self.page.url
            if urlsplit(url).netloc != "chat.deepseek.com":
                raise GatewayError("ui_not_ready", "DeepSeek's page is not ready.")
            await retry_delay(self.settings, attempt)
            if self.page.url != url:
                raise GatewayError("browser_context_changed", "The browser tab changed.", 409)
            response = await navigate(self.page, self.settings, url, reload=True)
            if response is not None and response.status in {401, 403, 429}:
                raise control_error(
                    {
                        401: "authentication_required",
                        403: "upstream_access_denied",
                        429: "rate_limited",
                    }[response.status]
                )

    async def conversation_signature(self, *, previous: bool = False) -> str | None:
        """Hash public transcript DOM, excluding controls and transient tooltips.

        Unknown UI layouts disable incremental reuse. No page text is persisted or logged.
        Reloads/edits/manual extra turns must match before an incremental send.
        """
        from app.conversations.hybrid import digest

        # Compute both hashes from one full scan. The immediate post-generation
        # prefix check must compare that same snapshot, not rescan changing UI.
        if (
            previous
            and self._signature_url == self.page.url
            and perf_counter() - self._signature_at < 1
        ):
            return self._previous_signature
        try:
            snapshot = await self.page.evaluate(
                TRANSCRIPT_SCRIPT, [self.settings.assistant_selector or selectors.ASSISTANT]
            )
        except BaseException:
            try:
                await self.page.evaluate("window.__gatewayTranscriptAbort = true")
            except Exception:
                pass
            raise
        self._signature_at, self._signature_url = perf_counter(), self.page.url
        self._previous_signature = (
            digest({"text": snapshot["text"][:-2]})
            if snapshot and len(snapshot["text"]) >= 4
            else None
        )
        return self._previous_signature if previous else digest(snapshot) if snapshot else None

    async def conversation_metadata(self) -> dict:
        """Public layout counts only, for diagnosing disabled reuse without text."""
        return await self.page.evaluate(
            """assistant => ({
              assistant_count: [...document.querySelectorAll(assistant)]
                .filter(el => !el.parentElement?.closest(assistant)).length,
              generic_message_count: document.querySelectorAll('.ds-message').length,
              explicit_user_count: document.querySelectorAll(
                '[data-message-author-role="user"], [data-role="user"], .ds-user-message').length,
              transcript_scan: window.__gatewayTranscriptScan || null,
              generic_shapes: [...document.querySelectorAll('.ds-message')].slice(-12).map(el => ({
                assistant: el.matches(assistant) || !!el.querySelector(assistant),
                reasoning: !!el.querySelector('.ds-think-content,[data-role="reasoning"]'),
                markdown: el.querySelectorAll('.ds-markdown').length,
                classes: [...el.classList],
                ancestors: [el.parentElement,el.parentElement?.parentElement]
                  .map(p => p ? [...p.classList] : [])
              })),
              assistant_shapes: [...document.querySelectorAll(assistant)]
                .filter(el => !el.parentElement?.closest(assistant)).slice(-12).map(el => ({
                  classes: [...el.classList],
                  ancestors: [el.parentElement,el.parentElement?.parentElement]
                    .map(p => p ? [...p.classList] : [])
                }))
            })""",
            self.settings.assistant_selector or selectors.ASSISTANT,
        )

    async def restore_conversation(self, url: str, signature: str) -> bool:
        if not await self.restore_chat(url):
            return False
        return (
            await self.conversation_signature() == signature
            or await self.conversation_signature() == signature
        )

    async def restore_chat(self, url: str) -> bool:
        """Restore an owned chat without requiring a complete virtualized transcript.

        Callers synchronize new messages using their delivery ledger; a missing
        virtual-list signature does not justify bulk replay. Never move away
        from active manual generation.
        """
        if not owned_chat_url(url):
            return False
        try:
            await self.ensure_ready()
        except GatewayError as exc:
            if exc.kind != "chat_exhausted":
                raise
            if self.page.url == url:
                return False
        await self.ensure_idle()
        if self.page.url != url:
            response = await navigate(self.page, self.settings, url)
            if response is not None and response.status >= 400:
                if response.status in {401, 403, 429}:
                    raise control_error(
                        {
                            401: "authentication_required",
                            403: "upstream_access_denied",
                            429: "rate_limited",
                        }[response.status]
                    )
                if response.status in {404, 410}:
                    # A deleted native conversation can have no composer. Return
                    # to the ordinary home UI before the caller prepares a new one.
                    await navigate(self.page, self.settings, "https://chat.deepseek.com/")
                    await self.ensure_ready()
                return False
            try:
                await self.ensure_ready()
            except GatewayError as exc:
                if exc.kind != "chat_exhausted":
                    raise
                return False
        return self.page.url == url

    async def refresh_conversation(self, url: str) -> bool:
        """Reload the same native chat to remount virtualized history."""
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.netloc != "chat.deepseek.com"
            or parsed.path == "/"
            or parsed.query
            or parsed.fragment
            or self.page.url != url
        ):
            return False
        await self.ensure_idle()
        response = await navigate(self.page, self.settings, url, reload=True)
        if response is not None and response.status >= 400:
            return False
        await self.ensure_ready()
        return self.page.url == url

    async def ensure_idle(self) -> None:
        active = (
            self.page.locator(selectors.GENERATING)
            .or_(self.page.get_by_role("button", name=re.compile(selectors.STOP_NAME, re.I)))
            .filter(visible=True)
        )
        if await active.count():
            # A manual/in-flight generation must never be silently interrupted.
            raise GatewayError("browser_busy", "The browser is already generating a response.", 409)

    def button(self, css: str, name: str) -> Locator:
        return (
            (
                self.page.locator(css)
                if css
                else self.page.get_by_role("button", name=re.compile(name, re.I))
            )
            .filter(visible=True)
            .first
        )

    async def create_new_chat(self) -> None:
        await self.ensure_idle()
        control = self.button(self.settings.new_chat_selector, selectors.NEW_CHAT_NAME)
        if not self.settings.new_chat_selector:
            pattern = re.compile(selectors.NEW_CHAT_NAME, re.I)
            control = (
                control.or_(self.page.get_by_role("link", name=pattern))
                .or_(self.page.get_by_text(pattern, exact=True))
                .filter(visible=True)
                .first
            )
        await control.click()
        # A blank textbox alone does not prove old context was removed.
        await check_controls(
            self.page,
            wait_ms=self.settings.page_ready_timeout_seconds * 1000,
            assistant=self.settings.assistant_selector or selectors.ASSISTANT,
            input_selector=self.settings.input_selector,
        )

    async def fill_prompt(self, prompt: str) -> None:
        self._expected_prompt = None
        if self.settings.assistant_selector or self.settings.reasoning_selector:
            from app.deepseek.diagnostics import inspect_ui

            report = await inspect_ui(self.page, self.settings)
            if report["state"] in {"invalid_selector", "unsafe_answer_selector"}:
                raise GatewayError(
                    "ui_selector_invalid",
                    "Reviewed UI selectors failed safety checks; see maintenance/01-website-ui.md. "
                    "No prompt was sent.",
                    503,
                )
        self.submission_stage = "fill"
        editor = await self.input()
        expected = prompt.replace("\r\n", "\n").replace("\r", "\n")
        timeout_ms = self.settings.prompt_fill_timeout_seconds * 1000
        try:
            async with asyncio.timeout(self.settings.prompt_fill_timeout_seconds):
                await editor.wait_for(state="visible", timeout=timeout_ms)
                is_textarea = await editor.evaluate("el => el.tagName === 'TEXTAREA'")
                if is_textarea and len(prompt) >= 65536:
                    # Enter the complete value through the public textarea and its
                    # normal input event. Avoid Chromium's large keyboard-insertion
                    # path; no website state, private API or text clipping is used.
                    await self.page.wait_for_function(
                        "el => el.isConnected && !el.disabled && !el.readOnly",
                        arg=await editor.element_handle(),
                        timeout=timeout_ms,
                    )
                    accepted = await editor.evaluate(
                        """(el, value) => {
                          if (!el.isConnected || el.disabled || el.readOnly) return false;
                          const setter = Object.getOwnPropertyDescriptor(
                            HTMLTextAreaElement.prototype, 'value').set;
                          el.focus({preventScroll:true});
                          setter.call(el, value);
                          el.dispatchEvent(new InputEvent('input', {
                            bubbles:true, inputType:'insertFromPaste', data:null
                          }));
                          return true;
                        }""",
                        prompt,
                        timeout=timeout_ms,
                    )
                    if not accepted:
                        raise GatewayError(
                            "prompt_input_unavailable", "The prompt editor is unavailable.", 503
                        )
                else:
                    await editor.fill(prompt, timeout=timeout_ms)
                # Controlled editors may replace their node or rewrite the value
                # after an input event. Never send a clipped or altered prompt.
                await asyncio.sleep(0.05)
                current = await (await self.input()).evaluate(
                    "el => el.value ?? el.textContent ?? ''", timeout=timeout_ms
                )
                if current != expected:
                    if len(current) >= 1024 and expected.startswith(current):
                        error = GatewayError(
                            "prompt_message_too_large",
                            "The editor retained only a strict prefix; nothing was sent. "
                            "Use smaller context parts.",
                            413,
                        )
                        error.accepted_chars = len(current)
                        error.accepted_bytes = len(current.encode("utf-8"))
                        raise error
                    raise GatewayError(
                        "prompt_input_mismatch",
                        "The browser did not retain the complete prompt; nothing was sent.",
                        502,
                    )
        except (PlaywrightTimeoutError, TimeoutError):
            raise GatewayError(
                "prompt_fill_timeout", "The browser could not enter the prompt in time.", 504
            ) from None
        self._expected_prompt = expected
        self.submission_stage = "filled"

    async def composer_send(self) -> Locator | None:
        # Long chats add circular scroll/navigation controls above the composer.
        # Never treat the first page-wide idle circle as the Send arrow.
        editor = await self.input()
        ancestors = await editor.locator("xpath=ancestor::*").all()
        for scope in reversed(ancestors):
            controls = scope.locator(selectors.SEND_IDLE).filter(visible=True)
            count = await controls.count()
            if count == 1:
                return controls.first
            if count > 1:
                return None  # Ambiguous; ordinary Enter on the exact input is safer.
        return None

    async def send_prompt(self) -> None:
        send = self.button(self.settings.send_selector, selectors.SEND_NAME)
        self.submission_stage = "send_pending"
        expected_url = self.page.url
        expected_input = self._expected_prompt
        if expected_input is None:
            raise GatewayError(
                "prompt_send_not_dispatched", "No verified complete prompt is ready to send.", 409
            )
        if not self.settings.send_selector:
            if not await send.count():
                send = await self.composer_send()
        # Trial performs actionability checks without dispatching a click. Only
        # this stage is retried. A timed-out real click may already have sent.
        for attempt in range(self.settings.network_recovery_attempts + 1):
            try:
                await check_controls(self.page, input_selector=self.settings.input_selector)
                if send is not None and await send.count():
                    await self.page.wait_for_function(
                        "el => el.isConnected && !el.disabled && "
                        "el.getAttribute('aria-disabled') !== 'true' && "
                        "!el.classList.contains('ds-button--disabled')",
                        arg=await send.element_handle(),
                    )
                    await send.click(trial=True)
                else:
                    await (await self.input()).wait_for(state="visible")
                break
            except PlaywrightTimeoutError:
                if attempt == self.settings.network_recovery_attempts:
                    raise GatewayError(
                        "prompt_send_not_dispatched",
                        "Send stayed unavailable after bounded retries; no click was dispatched.",
                        503,
                    ) from None
                await retry_delay(self.settings, attempt)
        if (
            self.page.url != expected_url
            or await (await self.input()).evaluate("el => el.value ?? el.textContent ?? ''")
            != expected_input
        ):
            raise GatewayError(
                "browser_context_changed", "The tab or prompt changed before Send.", 409
            )
        await check_controls(self.page, input_selector=self.settings.input_selector)
        await self.ensure_idle()
        if (
            await (await self.input()).evaluate("el => el.value ?? el.textContent ?? ''")
            != expected_input
        ):
            raise GatewayError(
                "prompt_send_not_dispatched",
                "The verified prompt changed; no Send was dispatched.",
                409,
            )
        self.submission_stage = "send"
        try:
            if send is not None and await send.count():
                await send.click()
            else:
                await (await self.input()).press("Enter")
        except PlaywrightTimeoutError:
            raise GatewayError(
                "prompt_submission_timeout",
                "Prompt submission timed out; its outcome is uncertain and was not retried.",
                504,
            ) from None
        self.submission_stage = "submitted"

    async def submission_metadata(self) -> dict:
        return await self.page.evaluate(
            """([input, assistant, reasoning]) => ({
              input_lengths: [...document.querySelectorAll(input)]
                .filter(el => el.getClientRects().length)
                .map(el => (el.value ?? el.textContent ?? '').length),
              assistant_count: document.querySelectorAll(assistant).length,
              reasoning_count: document.querySelectorAll(reasoning).length,
              message_count: document.querySelectorAll('.ds-message').length
            })""",
            [
                self.settings.input_selector or selectors.INPUT,
                self.settings.assistant_selector or selectors.ASSISTANT,
                self.settings.reasoning_selector or selectors.REASONING,
            ],
        )

    async def submit_prompt(self, prompt: str) -> None:
        await self.fill_prompt(prompt)
        await self.send_prompt()

    async def configure_thinking(self, enabled: bool | None = None) -> None:
        control = self.page.locator(self.settings.deepthink_selector or selectors.DEEPTHINK)
        if not self.settings.deepthink_selector:
            control = control.filter(has_text=re.compile(selectors.DEEPTHINK_NAME, re.I))
        control = control.filter(visible=True).first
        requested = self.settings.deepthink_enabled if enabled is None else enabled
        if not await control.count():
            if requested:
                raise GatewayError(
                    "thinking_mode_unavailable",
                    "DeepThink was requested but its control is unavailable; no prompt was sent.",
                    503,
                )
            return
        desired = "true" if requested else "false"
        try:
            if await control.get_attribute("aria-pressed") != desired:
                await control.click()
                await self.page.wait_for_function(
                    "([el, state]) => el.getAttribute('aria-pressed') === state",
                    arg=[await control.element_handle(), desired],
                    timeout=self.settings.page_ready_timeout_seconds * 1000,
                )
        except PlaywrightTimeoutError:
            raise GatewayError(
                "thinking_mode_unavailable",
                "The requested thinking mode could not be verified; no prompt was sent.",
                503,
            ) from None

    async def stop_generation(self) -> None:
        stop = self.button(self.settings.stop_selector, selectors.STOP_NAME)
        if not self.settings.stop_selector:
            stop = stop.or_(self.page.locator(selectors.STOP)).filter(visible=True).first
        if await stop.count():
            await stop.click(timeout=2000)

    async def configure_search(self, enabled: bool) -> None:
        control = self.page.locator(self.settings.search_selector or selectors.SEARCH)
        if not self.settings.search_selector:
            control = control.filter(has_text=re.compile(selectors.SEARCH_NAME, re.I))
        control = control.filter(visible=True).first
        if not await control.count():
            if enabled:
                raise GatewayError(
                    "website_search_unavailable", "The website Search toggle is unavailable.", 503
                )
            return
        desired = "true" if enabled else "false"
        if await control.get_attribute("aria-pressed") != desired:
            await control.click()
            await self.page.wait_for_function(
                "([el, state]) => el.getAttribute('aria-pressed') === state",
                arg=[await control.element_handle(), desired],
                timeout=self.settings.page_ready_timeout_seconds * 1000,
            )

    async def search_sources(self) -> list[dict]:
        # Public DOM only. Do not accept URLs invented in model prose/JSON as
        # search evidence. The script also opens the website's native sources UI.
        from pathlib import Path

        script = (Path(__file__).with_name("search_sources.js")).read_text(encoding="utf-8")
        try:
            sources = await self.page.evaluate(
                script,
                {
                    "assistant": self.settings.assistant_selector or selectors.ASSISTANT,
                    "override": self.settings.search_sources_selector,
                },
            )
        finally:
            await self.page.keyboard.press("Escape")
        if not sources:
            raise GatewayError(
                "website_search_sources_missing",
                "Website search finished without observable native source links. "
                "No search evidence was fabricated.",
                502,
            )
        return sources

    async def search_ui(self) -> dict:
        from app.deepseek.search_ui import SCRIPT

        return await self.page.evaluate(
            SCRIPT, self.settings.assistant_selector or selectors.ASSISTANT
        )

    async def detect_authentication_state(self) -> None:
        await self.ensure_ready()

    async def detect_service_challenge(self) -> None:
        await check_controls(self.page, input_selector=self.settings.input_selector)
