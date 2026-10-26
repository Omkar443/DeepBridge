import asyncio
from pathlib import Path
from uuid import uuid4

from playwright.async_api import Page

from app.config import Settings
from app.deepseek import selectors
from app.deepseek.challenges import CONTROL_PATTERNS

SCRIPT = Path(__file__).with_suffix(".js").read_text(encoding="utf-8")
STATUS_FIELDS = frozenset(
    {
        "active",
        "assistant_baseline",
        "assistant_candidates",
        "reasoning_baseline",
        "reasoning_candidates",
        "has_target",
        "has_reasoning_target",
        "has_user_anchor",
        "anchor_established",
        "has_valid_user_anchor",
        "current_assistant_candidates",
        "content_chars",
        "reasoning_chars",
        "saw_busy",
        "busy",
        "code_blocks",
        "sequence",
        "delivery_failures",
        "recovery_scrolls",
        "last_change_age_ms",
    }
)


def status_metadata(value):
    if not isinstance(value, dict):
        return None
    return {
        key: item
        for key, item in value.items()
        if key in STATUS_FIELDS and isinstance(item, (int, float, bool))
    }


class ResponseObserver:
    def __init__(self, page: Page, settings: Settings) -> None:
        self.page, self.settings = page, settings
        self.queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=1)
        self.active = False
        self.run_id = ""
        self.sequence = 0

    def receive(self, event):
        if (
            not self.active
            or not isinstance(event, dict)
            or event.get("run_id") != self.run_id
            or not isinstance(event.get("sequence"), int)
            or event["sequence"] <= self.sequence
        ):
            return False
        self.sequence = event["sequence"]
        if self.queue.full():
            self.queue.get_nowait()
        self.queue.put_nowait(event)
        return True

    async def bind(self) -> None:
        async def receive(_source: dict, event: dict) -> None:
            # Snapshots are cumulative. Coalescing preserves all append-only content.
            if _source["frame"] == self.page.main_frame:
                self.receive(event)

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
        self.sequence = 0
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
                "input": s.input_selector or selectors.INPUT,
                "jsonEnvelope": json_envelope,
                "bufferContent": buffer_content,
                "replaceRejected": replace_rejected,
                "submittedPrompt": submitted_prompt,
            },
        )

    async def reconcile(self):
        """Pull the existing run's exact snapshot; never reload or send a prompt."""
        result = await self.page.evaluate(
            "run => window.__gatewayObserver?.recover?.(run) || null", self.run_id
        )
        if not isinstance(result, dict):
            return None, False
        recovered = self.receive(result.get("event"))
        return status_metadata(result.get("status")), recovered

    async def close(self) -> None:
        self.active = False
        if not self.page.is_closed():
            await self.page.evaluate("window.__gatewayObserver?.close()")
