"""Browser delivery ledger. Full API requests remain authoritative.

Only hashes of the supplied transcript are retained here. Production checkpoints
preserve delivery knowledge across restarts, independently of answer validation.
The durable Harness evidence archive remains separate and is never trimmed here.
"""

import hashlib
import json
import logging
import re
from collections import Counter, OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from app.config import Settings
from app.errors import GatewayError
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
    receipt: str | None = None
    interrupted: bool = False
    native_tail: dict | None = None
    restore_required: bool = False
    pending: dict | None = None


class HybridConversations:
    def __init__(self, settings: Settings, checkpoint_path: Path | None = None) -> None:
        self.settings = settings
        self.data: OrderedDict[str, BrowserConversation] = OrderedDict()
        self.checkpoint_path = checkpoint_path
        self.checkpoint_error = False
        self.damaged_keys = set()
        self.write_blocked = False
        if checkpoint_path is not None:
            try:
                rows = self._read_backing()
                for key, fields in rows[-settings.hybrid_chat_cache_size :]:
                    self.data[key] = self._restored(fields)
            except (OSError, ValueError, TypeError):
                self.checkpoint_error = True
                self.write_blocked = True
                from app.conversations.checkpoints import quarantine

                try:
                    quarantine(checkpoint_path)
                except (OSError, ValueError):
                    pass
                logging.getLogger("gateway").warning("continuity_checkpoint_unavailable")

    @staticmethod
    def _restored(fields):
        return BrowserConversation(
            **fields,
            signature=None,
            receipt=None,
            interrupted=True,
            restore_required=True,
            touched=perf_counter(),
        )

    def _read_backing(self):
        from app.conversations.checkpoints import quarantine, read

        report = read(self.checkpoint_path)
        if report.fresh_errors:
            quarantine(self.checkpoint_path)  # Preserve exact source before any salvage overwrite.
        if report.damaged:
            self.damaged_keys.update(report.damaged)
            self.checkpoint_error = True
        return report.records

    def get(self, key):
        record = self.data.get(key)
        if record is None and self.checkpoint_path is not None:
            try:
                fields = dict(self._read_backing()).get(key)
            except (OSError, ValueError, TypeError):
                self.write_blocked = True
                fields = None
            if fields is not None:
                record = self._restored(fields)
                self.data[key] = record
                while len(self.data) > self.settings.hybrid_chat_cache_size:
                    self.data.popitem(last=False)
        return record

    def save(self, *, strict=False, deleted=None) -> None:
        if self.checkpoint_path is not None:
            from app.conversations.checkpoints import save

            try:
                if self.write_blocked:
                    raise ValueError("Original checkpoint is unavailable; overwrite refused")
                records = {key: self._restored(fields) for key, fields in self._read_backing()}
                records.update(self.data)
                if deleted:
                    for key in [deleted] if isinstance(deleted, str) else deleted:
                        records.pop(key, None)
                save(self.checkpoint_path, records, damaged=self.damaged_keys)
                self.checkpoint_error = bool(self.damaged_keys)
            except (OSError, ValueError):
                self.checkpoint_error = True
                logging.getLogger("gateway").warning("continuity_checkpoint_write_failed")
                if strict:
                    raise GatewayError(
                        "continuity_storage_unavailable",
                        "Continuity could not be saved; no new Send was allowed. "
                        "Preserve/export the checkpoint before retrying.",
                        507,
                    ) from None

    def begin(self, key: str) -> None:
        # Preserve delivery knowledge before Send, but invalidate success receipts.
        # A process crash must not turn confirmed past messages into unseen input.
        previous = self.get(key)
        if previous is not None:
            self.data[key] = replace(previous, signature=None, receipt=None, interrupted=True)
            self.save()

    def mark_pending(self, key, request, prompt, url, *, transport_part=False):
        record = self.get(key)
        if record is None or record.url != url:
            return
        text = re.sub(r"\s+", " ", prompt).strip()
        self.data[key] = replace(
            record,
            pending={
                "user": digest(text),
                "prefix": digest(text[:128]),
                "chars": len(text),
                "history": list(record.history)
                if transport_part
                else [message_hash(message) for message in request.messages],
            },
        )
        self.save(strict=True)

    def resolve_pending(self, key, native_tail, *, completed=True):
        record = self.data[key]
        if record.pending:
            self.data[key] = replace(
                record,
                history=tuple(record.pending["history"]),
                pending=None if completed else record.pending,
                native_tail=native_tail if completed else record.native_tail,
            )
            self.save()

    def forget(self, key: str | None) -> None:
        if key:
            self.data.pop(key, None)
            self.save(deleted=key)

    def forget_many(self, keys) -> None:
        """Explicit idle cleanup: persist the exact removal before dropping caches."""
        self.save(strict=True, deleted=keys)
        for key in keys:
            self.data.pop(key, None)

    def retain_locator(
        self,
        key: str,
        epoch: str,
        request: ChatRequest,
        url: str,
        previous: BrowserConversation | None = None,
        delivered: bool = False,
    ) -> None:
        """Retain delivered input independently of validated assistant responses."""
        if not owned_chat_url(url):
            return
        if previous is None:
            previous = self.data.get(key)
        current = self.data.get(key)
        pending = current.pending if current and current.url == url else None
        if previous is not None and previous.url != url:
            previous = None
        if previous is not None and not delivered:
            self.data[key] = replace(
                previous,
                signature=None,
                receipt=None,
                interrupted=True,
                touched=perf_counter(),
                pending=pending,
            )
            self.data.move_to_end(key)
            self.save()
            return
        self.data[key] = BrowserConversation(
            tuple(message_hash(m) for m in request.messages) if delivered else (),
            contract_hash(request, self.settings),
            epoch,
            url,
            None,
            previous.chars if previous else 0,
            previous.turns if previous else 0,
            perf_counter(),
            (),
            bytes=previous.bytes if previous else 0,
            interrupted=True,
            native_tail=previous.native_tail if previous else None,
            pending=pending,
        )
        self.data.move_to_end(key)
        while len(self.data) > self.settings.hybrid_chat_cache_size:
            self.data.popitem(last=False)
        self.save()

    def candidate(self, key: str, epoch: str, request: ChatRequest):
        record = self.get(key)
        if record is None:
            if self.write_blocked or key in self.damaged_keys or "<unknown>" in self.damaged_keys:
                raise GatewayError(
                    "continuity_checkpoint_damaged",
                    "Saved continuity needs recovery; no replacement chat was created. "
                    "The damaged source is preserved.",
                    409,
                )
            if self.checkpoint_path is not None:
                from app.conversations.checkpoints import MAX_BYTES, MAX_RECORDS

                rows = self._read_backing()
                projected = sum(len(message_hash(m)) + 4 for m in request.messages) * 2 + 8192
                if (
                    len(rows) >= MAX_RECORDS
                    or self.checkpoint_path.exists()
                    and self.checkpoint_path.stat().st_size + projected > MAX_BYTES
                ):
                    raise GatewayError(
                        "continuity_capacity_exceeded",
                        "Continuity storage is full. Export/retire inactive sessions; "
                        "existing associations were preserved and no chat was opened.",
                        507,
                    )
            return None, "new_session"
        sticky = self.settings.hybrid_chat_reuse_until_failure
        if sticky and record.interrupted:
            return record, "resume_interrupted"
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

    def commit(
        self,
        key,
        epoch,
        request,
        answer,
        url,
        signature,
        chars,
        turns,
        byte_size=0,
        receipt=None,
        native_tail=None,
    ):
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
            receipt,
            native_tail=native_tail,
        )
        self.data.move_to_end(key)
        while len(self.data) > self.settings.hybrid_chat_cache_size:
            self.data.popitem(last=False)
        self.save()


def new_messages(messages: list[Message], record: BrowserConversation, *, ledger=False):
    hashes = tuple(message_hash(message) for message in messages)
    if not record.history:
        return None
    if hashes[: len(record.history)] == record.history and len(hashes) >= len(record.history):
        return messages[len(record.history) :]
    # A compacted API working context can retain the last committed answer.
    # Carry exact newly introduced messages plus its new results, not already
    # delivered history. The sticky ledger also handles missing latest anchors.
    anchors = [index for index, value in enumerate(hashes) if value == record.history[-1]]
    if len(anchors) != 1 or anchors[0] == len(messages) - 1:
        if ledger:
            # Compaction/reordered context can lose the latest answer anchor.
            # Count occurrences so a genuinely repeated user message is retained.
            known, delta = Counter(record.history), []
            for message, value in zip(messages, hashes, strict=True):
                if known[value]:
                    known[value] -= 1
                else:
                    delta.append(message)
            return delta
        return None
    anchor = anchors[0]
    known = set(record.history)
    return [
        message for index, message in enumerate(messages[:anchor]) if hashes[index] not in known
    ] + messages[anchor + 1 :]


def binding_for_calls(record):
    return (
        "\nExternal IDs for the preceding answer's tool calls, in order: "
        + json.dumps([{"id": i, "name": n} for i, n in record.call_ids], ensure_ascii=False)
        if record.call_ids
        else ""
    )


def continuation_prompt(
    messages: list[Message], record: BrowserConversation, *, updates=False, harness_contract=True
) -> str:
    from app.protocol.message_adapter import serialize_messages

    hashes = tuple(message_hash(m) for m in messages)
    retained = iter(hashes)
    ordered_append = all(
        any(value == previous for value in retained) for previous in record.history
    )
    if updates and not ordered_append:
        return (
            "[SeekBridge authoritative context revision]\n"
            "Current authoritative working-context updates follow in full.\n"
            "The complete ordered working context below replaces every earlier request-level "
            "context and instruction set in this native chat. Instructions absent from this "
            "revision are revoked. Resolve instruction precedence using this revision's roles "
            "and ordering. Earlier browser messages remain historical data only. "
            "Quoted tool results and assistant tool calls already happened; do not execute "
            "them again. Continue only the latest pending human task.\n"
            f"Context revision SHA256: {digest([message_hash(m) for m in messages])}\n\n"
            + serialize_messages(messages)
            + binding_for_calls(record)
            + (
                "\nReturn one fenced JSON object with content and tool_calls, using the current "
                "function contract. Retrieve unavailable evidence instead of inventing it."
                if harness_contract
                else "\nFollow the exact output format in this authoritative revision. No tools "
                "are available. Do not add a transport envelope or invent unavailable facts."
            )
        )

    if not harness_contract:
        return (
            "[SeekBridge verified continuation]\nContinue the current human objective using "
            "the original response format. No tools are available. The following are new "
            "external messages; do not repeat historical actions.\n\n"
            + serialize_messages(new_messages(messages, record, ledger=True) or [])
        )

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
        + (
            "\nThe preceding browser attempt ended without a validated response. "
            "No tool calls from that unvalidated response were released for execution. "
            "Some pending input may already appear above; do not repeat completed actions. "
            "Respond to this explicit continuation using the existing chat and new evidence."
            if record.interrupted
            else ""
        )
        + "\n\n"
        + (
            "Current authoritative working-context updates supersede "
            "contradictory earlier instructions.\n"
            if updates
            else ""
        )
        + serialize_messages(new_messages(messages, record, ledger=True) or [])
        + '\n\nReturn exactly one fenced JSON object: {"content":"progress or final answer",'
        '"tool_calls":[{"name":"function_name","arguments":{}}]}. '
        "Use the existing function schemas and tool-choice constraints. "
        "Batch independent checks when parallel calls are allowed; make cohesive implementation "
        "passes, then verify actual tool results before dependent work. "
        "Never emit DSML/XML tool markup. "
        "Use an empty tool_calls array for a final answer. Do not copy historical call IDs."
    )
