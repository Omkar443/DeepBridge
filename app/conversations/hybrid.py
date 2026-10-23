"""Disposable browser conversation cache. Full API requests remain authoritative.

Only hashes of the supplied transcript are retained here. The durable Harness
evidence archive remains separate and is never trimmed by this cache.
"""

import hashlib
import json
from collections import OrderedDict
from dataclasses import dataclass
from time import perf_counter
from urllib.parse import urlsplit

from app.config import Settings
from app.protocol.schemas import ChatRequest, Message


def owned_chat_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return bool(
            parsed.scheme == "https"
            and parsed.netloc == "chat.deepseek.com"
            and parsed.path.startswith("/a/")
            and len(parsed.path) > 3
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def message_hash(message: Message) -> str:
    # This is the exact text projection used by the browser serializer. Thinking
    # is a separate output channel, not replayed into the UI transcript.
    return digest(message.model_dump(exclude={"reasoning_content"}, exclude_none=True))


def contract_hash(request: ChatRequest, settings: Settings) -> str:
    return digest(
        {
            "request": request.model_dump(
                exclude={"messages", "stream", "conversation_id"}, exclude_none=True
            ),
            "thinking": settings.deepthink_enabled,
        }
    )


@dataclass
class BrowserConversation:
    history: tuple[str, ...]
    contract: str
    epoch: str
    url: str
    signature: str | None
    chars: int
    turns: int
    touched: float
    call_ids: tuple[tuple[str, str], ...]
    bytes: int = 0


class HybridConversations:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.data: OrderedDict[str, BrowserConversation] = OrderedDict()

    def forget(self, key: str | None) -> None:
        if key:
            self.data.pop(key, None)

    def retain_locator(self, key: str, epoch: str, request: ChatRequest, url: str) -> None:
        """Keep an owned locator only; no failed answer is represented as history."""
        if not owned_chat_url(url):
            return
        self.data[key] = BrowserConversation(
            (),
            contract_hash(request, self.settings),
            epoch,
            url,
            None,
            0,
            0,
            perf_counter(),
            (),
        )
        self.data.move_to_end(key)
        while len(self.data) > self.settings.hybrid_chat_cache_size:
            self.data.popitem(last=False)

    def candidate(self, key: str, epoch: str, request: ChatRequest):
        record = self.data.get(key)
        if record is None:
            return None, "new_session"
        sticky = self.settings.hybrid_chat_reuse_until_failure
        if (
            not sticky
            and self.settings.hybrid_chat_idle_seconds
            and (perf_counter() - record.touched > self.settings.hybrid_chat_idle_seconds)
        ):
            self.forget(key)
            return None, "idle_expired"
        if record.epoch != epoch:
            return (record, "rebase_handoff") if sticky else (None, "handoff")
        if record.contract != contract_hash(request, self.settings):
            return (record, "rebase_contract_changed") if sticky else (None, "contract_changed")
        hashes = tuple(message_hash(m) for m in request.messages)
        if len(hashes) <= len(record.history) or hashes[: len(record.history)] != record.history:
            return (record, "rebase_history_changed") if sticky else (None, "history_changed")
        if (
            not sticky
            and self.settings.hybrid_chat_max_turns
            and (record.turns >= self.settings.hybrid_chat_max_turns)
        ):
            return None, "turn_budget"
        self.data.move_to_end(key)
        return record, "matched"

    def commit(self, key, epoch, request, answer, url, signature, chars, turns, byte_size=0):
        if not owned_chat_url(url):
            self.forget(key)
            return
        self.data[key] = BrowserConversation(
            tuple(message_hash(m) for m in [*request.messages, answer]),
            contract_hash(request, self.settings),
            epoch,
            url,
            signature,
            chars,
            turns,
            perf_counter(),
            tuple((call.id, call.function.name) for call in answer.tool_calls or []),
            byte_size,
        )
        self.data.move_to_end(key)
        while len(self.data) > self.settings.hybrid_chat_cache_size:
            self.data.popitem(last=False)


def continuation_prompt(messages: list[Message], record: BrowserConversation) -> str:
    from app.protocol.message_adapter import serialize_messages

    # The website returns function names/arguments; IDs are assigned by our API.
    # Bind result IDs explicitly without repeating the prior answer or schemas.
    binding = (
        "\nExternal IDs for the preceding answer's tool calls, in order: "
        + json.dumps([{"id": i, "name": n} for i, n in record.call_ids], ensure_ascii=False)
        if record.call_ids
        else ""
    )
    return (
        "[SeekBridge verified continuation]\n"
        "Continue with the same instructions and available function schemas. "
        "The following are NEW external messages, not a replacement task or repeated history."
        + binding
        + "\n\n"
        + serialize_messages(messages[len(record.history) :])
        + '\n\nReturn exactly one fenced JSON object: {"content":"progress or final answer",'
        '"tool_calls":[{"name":"function_name","arguments":{}}]}. '
        "Use the existing function schemas and tool-choice constraints. "
        "Batch independent checks when parallel calls are allowed; make cohesive implementation "
        "passes, then verify actual tool results before dependent work. "
        "Never emit DSML/XML tool markup. "
        "Use an empty tool_calls array for a final answer. Do not copy historical call IDs."
    )
