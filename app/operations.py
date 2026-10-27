"""Bounded operational metadata, independent of model context and research evidence."""

import hashlib
import json
import math
import re
from collections import OrderedDict
from pathlib import Path
from time import time
from uuid import uuid4

from app.cli.files import write_text

HEX32 = re.compile(r"[a-f0-9]{32}")


def opaque(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:24]


class Activity:
    def __init__(self, path=None, clock=time):
        self.path, self.clock = Path(path) if path else None, clock
        self.rows, self.timings = OrderedDict(), {}
        self.storage_error = False
        if self.path and self.path.exists():
            try:
                if self.path.is_symlink() or self.path.stat().st_size > 256 * 1024:
                    raise ValueError("Invalid operations metadata")
                data = json.loads(self.path.read_text(encoding="utf-8"))
                for item in data["requests"][-100:]:
                    if not isinstance(item, dict) or not HEX32.fullmatch(item.get("trace_id", "")):
                        continue
                    # Only our fixed fields survive restoration; foreign JSON is never UI data.
                    row = {
                        key: item.get(key)
                        for key in (
                            "id",
                            "trace_id",
                            "session_key",
                            "started_at",
                            "finished_at",
                            "state",
                            "http_status",
                        )
                    }
                    if row["state"] == "running":
                        row.update(state="interrupted", finished_at=self.clock())
                    if (
                        not isinstance(row["id"], str)
                        or not re.fullmatch(r"[\w.-]{1,100}", row["id"])
                        or row["state"] not in {"completed", "failed", "interrupted"}
                        or not isinstance(row["started_at"], (int, float))
                        or not math.isfinite(row["started_at"])
                        or not isinstance(row["finished_at"], (int, float))
                        or not math.isfinite(row["finished_at"])
                        or (
                            row["session_key"] is not None
                            and (
                                not isinstance(row["session_key"], str)
                                or not re.fullmatch(r"[a-f0-9]{64}", row["session_key"])
                            )
                        )
                        or (
                            row["http_status"] is not None
                            and (
                                not isinstance(row["http_status"], int)
                                or not 100 <= row["http_status"] <= 599
                            )
                        )
                    ):
                        continue
                    self.rows[row["id"]] = row
            except (OSError, ValueError, TypeError, KeyError):
                self.storage_error = True

    def save(self):
        if self.path and not self.storage_error:
            try:
                write_text(
                    self.path,
                    json.dumps({"version": 1, "requests": list(self.rows.values())[-100:]}),
                )
            except OSError:
                self.storage_error = True

    def begin(self, request_id, headers):
        trace = headers.get(b"x-deepbridge-trace", b"").decode("ascii", errors="ignore")
        if not HEX32.fullmatch(trace):
            trace = uuid4().hex
        namespace = headers.get(b"x-deepbridge-session", b"")
        self.rows[request_id] = {
            "id": request_id,
            "trace_id": trace,
            "session_key": hashlib.sha256(namespace).hexdigest() if namespace else None,
            "started_at": self.clock(),
            "finished_at": None,
            "state": "running",
            "http_status": None,
        }
        while len(self.rows) > 100:
            candidate = next(
                (key for key, row in self.rows.items() if row["state"] != "running"), None
            )
            if candidate is None:
                break
            self.rows.pop(candidate)
        self.save()
        return trace

    def bind(self, request_id, timings):
        if request_id in self.rows:
            self.timings[request_id] = timings
            timings["trace_id"] = self.rows[request_id]["trace_id"]

    def finish(self, request_id, status=None, interrupted=False):
        if request_id in self.rows:
            self.rows[request_id].update(
                finished_at=self.clock(),
                http_status=status,
                state="interrupted"
                if interrupted
                else "failed"
                if not status or status >= 400
                else "completed",
            )
            self.timings.pop(request_id, None)
            self.save()

    def snapshot(self, app):
        workers = []
        pool = getattr(app.state, "pool", None)
        for worker in getattr(pool, "workers", []):
            reason = getattr(worker, "block_reason", None)
            workers.append(
                {
                    "id": worker.id,
                    "state": worker.state.value,
                    "submission": worker.submission.value,
                    "wait_reason": reason
                    if reason
                    in {
                        "authentication_required",
                        "service_challenge",
                        "rate_limited",
                        "concurrency_limited",
                        "ui_not_ready",
                    }
                    else None,
                }
            )
        rows = []
        for key, item in self.rows.items():
            timing = self.timings.get(key, {})
            row = {
                **item,
                "elapsed_seconds": max(
                    0, (item["finished_at"] or self.clock()) - item["started_at"]
                ),
                "worker_id": timing.get("worker_id"),
            }
            row["wait_reason"] = (
                "finished"
                if item["state"] != "running"
                else ("browser_work" if row["worker_id"] else "request_admission_or_worker_queue")
            )
            rows.append(row)
        scheduler = getattr(app.state, "scheduler", None)
        manager = getattr(app.state, "manager", None)
        background = []
        for name in ("skill_readiness", "rehearsals"):
            service = getattr(app.state, name, None)
            if service is not None and callable(getattr(service, "jobs", None)):
                background.extend(service.jobs())
        return {
            "background_jobs": background,
            "requests": rows,
            "workers": workers,
            "storage_error": self.storage_error,
            "active_workers": getattr(scheduler, "active", None),
            "queued_requests": getattr(scheduler, "pending", None),
            "provider_state": getattr(manager, "error", None)
            or ("available" if getattr(manager, "alive", False) else "unavailable"),
        }
