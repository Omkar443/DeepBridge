import asyncio
from pathlib import Path
from uuid import uuid4

from playwright.async_api import Page

from app.config import Settings
from app.deepseek import selectors
from app.deepseek.challenges import CONTROL_PATTERNS

SCRIPT = Path(__file__).with_suffix(".js").read_text(encoding="utf-8")


class ResponseObserver:
    def __init__(self, page: Page, settings: Settings) -> None:
        self.page, self.settings = page, settings
        self.queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=1)
        self.active = False
        self.run_id = ""

    async def bind(self) -> None:
        async def receive(_source: dict, event: dict) -> None:
            if not self.active or event.get("run_id") != self.run_id:
                return
            # Snapshots are cumulative. Coalescing preserves all append-only content.
            if self.queue.full():
                self.queue.get_nowait()
            self.queue.put_nowait(event)

        await self.page.expose_binding("gatewaySnapshot", receive)

    async def start(
        self,
        *,
        json_envelope: bool = False,
        buffer_content: bool = False,
        replace_rejected: bool = False,
        submitted_prompt: str | None = None,
    ) -> None:
        self.active = True
        self.run_id = uuid4().hex
        while not self.queue.empty():
            self.queue.get_nowait()
        s = self.settings
        await self.page.evaluate(
            SCRIPT,
            {
                "runId": self.run_id,
                "maxChars": s.max_response_chars,
                "maxReasoningChars": s.max_reasoning_chars,
                "assistant": s.assistant_selector or selectors.ASSISTANT,
                "reasoningSelector": s.reasoning_selector or selectors.REASONING,
                "stopSelector": s.stop_selector or selectors.GENERATING,
                "sendSelector": s.send_selector or selectors.SEND_IDLE,
                "finishedSelector": s.finished_selector,
                "stableMs": s.response_stable_ms,
                "completionConfirmMs": s.response_completion_confirm_ms,
                "patterns": CONTROL_PATTERNS,
                "alerts": selectors.ALERT,
                "challenge": selectors.CHALLENGE,
                "auth": selectors.AUTH,
                "input": selectors.INPUT,
                "jsonEnvelope": json_envelope,
                "bufferContent": buffer_content,
                "replaceRejected": replace_rejected,
                "submittedPrompt": submitted_prompt,
            },
        )

    async def close(self) -> None:
        self.active = False
        if not self.page.is_closed():
            await self.page.evaluate("window.__gatewayObserver?.close()")
