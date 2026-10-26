"""Bounded private delivery checkpoints: hashes/locators only, never transcript text."""

import hashlib
import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app.cli.files import write_text

MAX_BYTES = 8 * 1024 * 1024
MAX_RECORDS = 4096


def save(path: Path, records, *, damaged=()) -> None:
    if len(records) > MAX_RECORDS:
        raise ValueError("Continuity association capacity reached; export before adding sessions")
    fields = (
        "history",
        "contract",
        "epoch",
        "url",
        "chars",
        "turns",
        "call_ids",
        "bytes",
        "native_tail",
        "pending",
    )
    value = json.dumps(
        {
            "version": 2,
            "damaged_keys": sorted(damaged),
            "records": [
                {"key": key, **{name: getattr(record, name) for name in fields}}
                for key, record in records.items()
            ],
        },
        ensure_ascii=True,
        separators=(",", ":"),
    )
    if len(value.encode()) > MAX_BYTES:
        raise ValueError("Continuity checkpoint exceeds its bound")
    write_text(path, value)


def load(path: Path, capacity: int | None = None):
    result = read(path).records
    return result[-capacity:] if capacity else result


@dataclass
class LoadReport:
    records: list
    damaged: set
    fresh_errors: bool = False


def quarantine(path):
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError("Oversized continuity checkpoint; original preserved")
    destination = path.with_name(path.name + ".corrupt-" + hashlib.sha256(raw).hexdigest()[:16])
    if not destination.exists():
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    return destination


def read(path):
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return LoadReport([], set())
    if len(raw) > MAX_BYTES:
        raise ValueError("Oversized continuity checkpoint")
    data = json.loads(raw)
    if (
        not isinstance(data, dict)
        or type(data.get("version")) is not int
        or data["version"] not in {1, 2}
    ):
        raise ValueError("Unknown continuity checkpoint")
    records = data.get("records")
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise ValueError("Invalid continuity record count")
    tombstones = data.get("damaged_keys", [])
    if (
        not isinstance(tombstones, list)
        or len(tombstones) > MAX_RECORDS
        or any(
            not isinstance(k, str) or not (k == "<unknown>" or re.fullmatch(r"[\w.:-]{1,128}", k))
            for k in tombstones
        )
    ):
        raise ValueError("Invalid damaged continuity keys")
    result, damaged, fresh_errors = [], set(tombstones), False
    counts = Counter(
        value.get("key")
        for value in records
        if isinstance(value, dict) and isinstance(value.get("key"), str)
    )
    for value in records:
        try:
            key, record = validate_record(value, data["version"])
            if counts[key] != 1:
                raise ValueError("Duplicate continuity key")
            result.append((key, record))
        except (ValueError, TypeError, KeyError):
            fresh_errors = True
            key = value.get("key") if isinstance(value, dict) else None
            damaged.add(
                key
                if isinstance(key, str) and re.fullmatch(r"[\w.:-]{1,128}", key)
                else "<unknown>"
            )
    return LoadReport(result, damaged, fresh_errors)


def validate_record(value, version):
    from app.conversations.hybrid import owned_chat_url

    if not isinstance(value, dict):
        raise ValueError("Invalid continuity record")
    record = dict(value)
    key = record.pop("key", None)
    if version == 1:
        record["native_tail"] = None
    record.setdefault("pending", None)
    expected = {"history", "contract", "epoch", "url", "chars", "turns", "call_ids", "bytes"}
    expected.add("native_tail")
    expected.add("pending")
    if (
        set(record) != expected
        or not isinstance(key, str)
        or not re.fullmatch(r"[\w.:-]{1,128}", key)
    ):
        raise ValueError("Invalid continuity fields")
    history = record["history"]
    if (
        not isinstance(history, list)
        or len(history) > 1001
        or any(
            not isinstance(item, str) or not re.fullmatch(r"[a-f0-9]{64}", item) for item in history
        )
    ):
        raise ValueError("Invalid delivery hashes")
    if (
        not isinstance(record["url"], str)
        or not owned_chat_url(record["url"])
        or len(record["url"]) > 2048
    ):
        raise ValueError("Invalid owned locator")
    if not isinstance(record["contract"], str) or not re.fullmatch(
        r"[a-f0-9]{64}", record["contract"]
    ):
        raise ValueError("Invalid contract hash")
    if not isinstance(record["epoch"], str) or not re.fullmatch(r"[\w.:-]{1,128}", record["epoch"]):
        raise ValueError("Invalid epoch")
    if any(
        type(record[name]) is not int or not 0 <= record[name] <= 10**12
        for name in ("chars", "turns", "bytes")
    ):
        raise ValueError("Invalid continuity counters")
    calls = record["call_ids"]
    if (
        not isinstance(calls, list)
        or len(calls) > 16
        or any(
            not isinstance(pair, list)
            or len(pair) != 2
            or any(not isinstance(item, str) or not 1 <= len(item) <= 256 for item in pair)
            for pair in calls
        )
    ):
        raise ValueError("Invalid tool bindings")
    record["history"] = tuple(history)
    record["call_ids"] = tuple(tuple(pair) for pair in calls)
    tail = record["native_tail"]
    if tail is not None and (
        not isinstance(tail, dict)
        or set(tail) != {"pair", "prefix", "chars", "answer"}
        or type(tail.get("chars")) is not int
        or not 1 <= tail["chars"] <= 2_000_000
        or any(
            not isinstance(tail.get(name), str) or not re.fullmatch(r"[a-f0-9]{64}", tail[name])
            for name in ("pair", "prefix", "answer")
        )
    ):
        raise ValueError("Invalid native conversation fingerprint")
    pending = record["pending"]
    if pending is not None and (
        not isinstance(pending, dict)
        or set(pending) != {"user", "prefix", "chars", "history"}
        or type(pending["chars"]) is not int
        or not 1 <= pending["chars"] <= 2_000_000
        or any(
            not isinstance(pending[k], str) or not re.fullmatch(r"[a-f0-9]{64}", pending[k])
            for k in ("user", "prefix")
        )
        or not isinstance(pending["history"], list)
        or len(pending["history"]) > 1001
        or any(
            not isinstance(item, str) or not re.fullmatch(r"[a-f0-9]{64}", item)
            for item in pending["history"]
        )
    ):
        raise ValueError("Invalid pending dispatch fingerprint")
    return key, record
