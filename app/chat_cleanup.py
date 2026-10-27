"""Explicit, previewed cleanup of one Harness namespace; never walk a workspace."""

import hashlib
import json
import re
import secrets
from time import monotonic

from app.errors import GatewayError


def fail(message):
    raise GatewayError("cleanup_conflict", message, 409)


def fingerprint(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        fail("Cleanup encountered a linked or unavailable file; original retained.")
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ChatCleanup:
    def __init__(self, service, scheduler):
        self.service, self.scheduler = service, scheduler
        self.plans = {}

    def idle(self):
        if self.scheduler.active or self.scheduler.pending:
            fail("Browser requests are active or queued. Retry cleanup after they finish.")

    def inspect(self, identities):
        self.idle()
        if not 1 <= len(identities) <= 100 or len(set(identities)) != len(identities):
            fail("Select between 1 and 100 distinct chats.")
        if any(not re.fullmatch(r"[a-f0-9]{64}", value) for value in identities):
            fail("Invalid Harness namespace.")
        keys = sorted(
            {
                key
                for identity in identities
                for key in (identity, hashlib.sha256(("search\0" + identity).encode()).hexdigest())
            }
        )
        hybrid = self.service.hybrid
        if hybrid.write_blocked or hybrid.damaged_keys:
            fail("Damaged continuity data requires repair before cleanup.")
        records = {key: fields for key, fields in hybrid._read_backing()}
        records.update({key: vars(value) for key, value in hybrid.data.items()})
        for key in keys:
            if records.get(key, {}).get("pending"):
                fail("This chat has an uncertain submission. Inspect it before deleting receipts.")
        directory = self.service.settings.context_transfer_dir.resolve()
        files = []
        blocked = []
        if directory.exists():
            if self.service.settings.context_transfer_dir.is_symlink():
                fail("Linked transfer storage cannot be cleaned.")
            paths = list(directory.glob("*.json"))
            if len(paths) > 10000:
                fail("Transfer inventory exceeds the bounded cleanup scan.")
            manifests = []
            scanned_bytes = 0
            for path in paths:
                if path.is_symlink() or path.stat().st_size > 1024 * 1024:
                    continue
                scanned_bytes += path.stat().st_size
                if scanned_bytes > 64 * 1024 * 1024:
                    fail("Transfer inventory exceeds the bounded cleanup byte scan.")
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (ValueError, UnicodeError):
                    continue
                if not isinstance(data, dict) or not re.fullmatch(
                    r"[a-f0-9]{64}", str(data.get("source_hash", ""))
                ):
                    continue
                manifests.append((path, data))
            selected = {
                path
                for path, data in manifests
                if any(
                    path.stem
                    == hashlib.sha256((key + "\n" + data["source_hash"]).encode()).hexdigest()
                    for key in keys
                )
            }
            shared_ids = {data.get("id") for path, data in manifests if path not in selected}
            for path, data in manifests:
                if path not in selected:
                    continue
                if data.get("state") != "completed" or data.get("pending") is not None:
                    blocked.append("An unfinished context transfer is retained.")
                    continue
                transfer_id = data.get("id", "")
                if not isinstance(transfer_id, str) or not re.fullmatch(
                    r"[a-f0-9]{32}", transfer_id
                ):
                    fail("Invalid transfer receipt; original retained.")
                candidates = [path]
                # Remove this chat's continuation manifest even when another chat
                # still owns the deduplicated backing source/receipt.
                if transfer_id not in shared_ids:
                    candidates.extend(
                        [
                            directory / (transfer_id + ".md"),
                            directory / (transfer_id + ".receipt"),
                        ]
                    )
                for candidate in candidates:
                    if candidate.exists():
                        files.append(
                            {
                                "name": candidate.name,
                                "bytes": candidate.stat().st_size,
                                "sha256": fingerprint(candidate),
                            }
                        )
        # A file referenced by two matching manifests cannot be retired twice.
        files = sorted({value["name"]: value for value in files}.values(), key=lambda v: v["name"])
        return {
            "keys": keys,
            "files": files,
            "blocked": blocked,
            "checkpoints": sum(key in records for key in keys),
        }

    def preview(self, identities, mode):
        if mode not in {"cache", "delete"}:
            fail("Unknown cleanup mode.")
        inventory = self.inspect(identities)
        if inventory["blocked"] and mode == "delete":
            fail(inventory["blocked"][0] + " Resolve its delivery state before permanent deletion.")
        now = monotonic()
        self.plans = {key: value for key, value in self.plans.items() if value["expires"] > now}
        if len(self.plans) >= 64:
            fail("Too many pending cleanup previews.")
        token = secrets.token_hex(24)
        self.plans[token] = {
            "identities": identities,
            "mode": mode,
            "inventory": inventory,
            "expires": now + 300,
        }
        return {
            "token": token,
            "files": inventory["files"],
            "blocked": inventory["blocked"],
            "bytes": sum(item["bytes"] for item in inventory["files"]),
            "checkpoints": inventory["checkpoints"] if mode == "delete" else 0,
        }

    def commit(self, token, keep=()):
        plan = self.plans.get(token)
        if not plan or plan["expires"] <= monotonic():
            fail("Cleanup preview expired. Preview again.")
        if "result" in plan:
            return plan["result"]
        inventory = self.inspect(plan["identities"])
        if inventory != plan["inventory"]:
            fail("Chat storage changed after preview. Nothing was deleted; preview again.")
        names = {item["name"] for item in inventory["files"]}
        if not set(keep) <= names:
            fail("Keep selection is outside the approved preview.")
        directory = self.service.settings.context_transfer_dir.resolve()
        removed = 0
        # These synchronous operations cannot interleave with another admitted task.
        if plan["mode"] == "delete":
            self.service.hybrid.forget_many(inventory["keys"])
        for item in inventory["files"]:
            if item["name"] in keep:
                continue
            path = directory / item["name"]
            if fingerprint(path) != item["sha256"]:
                fail("A transfer changed during cleanup; remaining files retained.")
            path.unlink()
            removed += item["bytes"]
        result = {
            "state": "completed",
            "bytes_removed": removed,
            "checkpoints_removed": inventory["checkpoints"] if plan["mode"] == "delete" else 0,
        }
        plan["result"] = result
        return result
