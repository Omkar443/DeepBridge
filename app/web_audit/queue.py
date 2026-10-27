"""Durable CAS work queue over the existing private audit database."""

import json
import time
from collections import Counter
from uuid import uuid4

from app.errors import GatewayError
from app.storage_budget import require_budget
from app.target_audit import digest, fail

PHASES = ("discovery", "mapping", "testing", "verification", "reporting")
TERMINAL = {"reviewed", "not_applicable", "superseded"}
MAX_TASKS = 2000


def policy(session):
    return {
        "origin": session.origin,
        "read_paths": list(session.read_paths),
        "application_origins": sorted(session.application_origins),
        "asset_origins": sorted(session.asset_origins),
        "application_access": session.application_access,
        "write_paths": list(session.write_paths),
        "write_methods": list(session.write_methods),
    }


class WorkQueue:
    def __init__(self, audit, sid, session, *, clock=time.time):
        self.audit, self.sid, self.session, self.clock = audit, sid, session, clock

    def save(self, kind, item, revision, value):
        encoded = json.dumps(value, allow_nan=False)
        if len(encoded.encode()) > 32768:
            fail("Workflow record exceeds 32 KiB; cite captured evidence instead.")
        require_budget(self.audit.root, self.audit.max_bytes, additional=len(encoded) * 3 + 65536)
        return self.audit.write(self.sid, kind, item, revision, value)

    def run(self):
        record = self.audit.read(self.sid, "web_run", "current")
        if record is None:
            fail("Start this web audit first.", 409)
        return record

    def start(self, options=None):
        options = options or {}
        if set(options) - {
            "request_budget",
            "query_budget",
            "page_budget",
            "seconds",
            "mode",
            "interval_ms",
        }:
            fail("Unknown audit budget field.")
        mode = options.get("mode", "multi-account")
        if mode not in {"anonymous", "authenticated", "multi-account"}:
            fail("Audit mode must be anonymous, authenticated or multi-account.")
        interval_ms = options.get("interval_ms", 200)
        if type(interval_ms) is not int or not 0 <= interval_ms <= 30000:
            fail("Request interval must be 0..30000 milliseconds.")
        options = {
            key: value for key, value in options.items() if key not in {"mode", "interval_ms"}
        }
        defaults = {"request_budget": 200, "query_budget": 8, "page_budget": 30, "seconds": 3600}
        maximum = {"request_budget": 5000, "query_budget": 40, "page_budget": 250, "seconds": 86400}
        for name, value in options.items():
            if type(value) is not int or not 1 <= value <= maximum[name]:
                fail("Audit budgets must be positive bounded integers.")
        existing = self.audit.read(self.sid, "web_run", "current")
        if existing:
            self.ensure_scope(existing)
            if not self.tasks():
                self.add("discovery", "document", "/", identity="anonymous", priority=100)
            return self.status()
        self.save(
            "web_run",
            "current",
            0,
            {
                "run_id": uuid4().hex,
                "mode": mode,
                "interval_ms": interval_ms,
                "scope_hash": digest(policy(self.session)),
                "created_at": self.clock(),
                "budgets": {**defaults, **options},
                "used": {"request_budget": 0, "query_budget": 0, "page_budget": 0},
                "identities": {"anonymous": {"session_id": self.sid, "verified": True}},
            },
        )
        self.add("discovery", "document", "/", identity="anonymous", priority=100)
        return self.status()

    def ensure_scope(self, record=None):
        record = record or self.run()
        if record["value"]["scope_hash"] != digest(policy(self.session)):
            raise GatewayError(
                "audit_scope_changed",
                "Target policy changed. Preserve this run; "
                "use rescope to reassess its remaining tasks.",
                409,
            )

    def new_run(self, options=None):
        options = options or {}
        self.start(options)  # Validate options and current scope before archiving anything.
        if any(row["value"]["state"] in {"running", "uncertain"} for row in self.tasks()):
            fail("Resolve running/uncertain receipts before starting a fresh audit.", 409)
        old = self.run()
        self.audit.capacity()
        value = {
            "run_id": uuid4().hex,
            "scope_hash": digest(policy(self.session)),
            "created_at": self.clock(),
            "mode": options.get("mode", old["value"].get("mode", "multi-account")),
            "interval_ms": options.get("interval_ms", old["value"].get("interval_ms", 200)),
            "budgets": {
                **old["value"]["budgets"],
                **{k: v for k, v in options.items() if k in old["value"]["budgets"]},
            },
            "used": {"request_budget": 0, "query_budget": 0, "page_budget": 0},
            "identities": {"anonymous": {"session_id": self.sid, "verified": True}},
        }
        kinds = (
            "web_task",
            "web_asset",
            "web_surface",
            "web_candidate",
            "web_object",
            "web_seen",
            "web_gap",
        )
        with self.audit.db:
            self.audit.db.execute(
                "INSERT INTO records VALUES(?,?,?,?,?)",
                (
                    self.sid,
                    "web_history",
                    old["value"]["run_id"],
                    old["revision"],
                    json.dumps(old["value"]),
                ),
            )
            for kind in kinds:
                self.audit.db.execute(
                    "UPDATE records SET kind=? WHERE target=? AND kind=?",
                    (old["value"]["run_id"] + ":" + kind, self.sid, kind),
                )
            cursor = self.audit.db.execute(
                "UPDATE records SET json=?,revision=revision+1 "
                "WHERE target=? AND kind='web_run' AND id='current' AND revision=?",
                (json.dumps(value), self.sid, old["revision"]),
            )
            if cursor.rowcount != 1:
                fail("Fresh-audit revision conflict; original state was preserved.", 409)
        self.add("discovery", "document", "/", identity="anonymous", priority=100)
        return self.status()

    def history(self, offset=0):
        rows = self.audit.records(self.sid, "web_history")
        return {
            "runs": rows[offset : offset + 30],
            "next_offset": offset + 30 if offset + 30 < len(rows) else None,
            "note": "Historical queue/map records and all evidence "
            "remain in the private audit store.",
        }

    def tasks(self):
        prefix = self.run()["value"]["run_id"] + ":"
        return [
            {"id": row["id"], "revision": row["revision"], "value": json.loads(row["json"])}
            for row in self.audit.db.execute(
                "SELECT id,revision,json FROM records WHERE target=? "
                "AND kind='web_task' AND id LIKE ? ORDER BY id",
                (self.sid, prefix + "%"),
            )
        ]

    def task_count(self):
        prefix = self.run()["value"]["run_id"] + ":%"
        return self.audit.db.execute(
            "SELECT count(*) FROM records WHERE target=? AND kind='web_task' AND id LIKE ?",
            (self.sid, prefix),
        ).fetchone()[0]

    def add(self, phase, kind, path, *, identity="anonymous", priority=50, details=None):
        if phase not in PHASES or not isinstance(path, str) or len(path) > 2048:
            fail("Invalid audit task.")
        details = details or {}
        run = self.run()["value"]
        key_details = {} if kind in {"http", "document", "search"} else details
        item = run["run_id"] + ":" + digest([phase, kind, path, identity, key_details])[:24]
        existing = self.audit.read(self.sid, "web_task", item)
        if existing:
            return existing
        if self.task_count() >= MAX_TASKS:
            raise GatewayError(
                "audit_capacity",
                "Audit work queue reached its bound; report the remaining discovery gap.",
                429,
            )
        return self.save(
            "web_task",
            item,
            0,
            {
                "phase": phase,
                "kind": kind,
                "path": path,
                "identity": identity,
                "priority": priority,
                "details": details,
                "state": "queued",
                "attempts": 0,
                "evidence_ids": [],
            },
        )

    def next(self):
        self.ensure_scope()
        tasks = self.tasks()
        ordered = sorted(
            tasks,
            key=lambda r: (PHASES.index(r["value"]["phase"]), -r["value"]["priority"], r["id"]),
        )
        return next((row for row in ordered if row["value"]["state"] == "queued"), None)

    def claim(self, item, *, lease_seconds=120):
        self.ensure_scope()
        record = self.audit.read(self.sid, "web_task", item)
        if record is None or not item.startswith(self.run()["value"]["run_id"] + ":"):
            fail("Unknown task in this audit.", 404)
        if record["value"]["state"] != "queued":
            fail("Task is already claimed or settled; inspect it instead of redispatching.", 409)
        run = self.run()
        if self.clock() - run["value"]["created_at"] >= run["value"]["budgets"]["seconds"]:
            raise GatewayError(
                "audit_budget", "Audit time budget reached; report remaining work.", 429
            )
        token = uuid4().hex
        return self.save(
            "web_task",
            item,
            record["revision"],
            {
                **record["value"],
                "state": "running",
                "lease_until": self.clock() + lease_seconds,
                "token": token,
                "attempts": record["value"]["attempts"] + 1,
            },
        )

    def finish(self, item, token, status, *, evidence_ids=(), reason="", result=None):
        record = self.audit.read(self.sid, "web_task", item)
        if not record or record["value"].get("token") != token:
            fail("Task receipt conflict; no result was overwritten.", 409)
        if record["value"]["state"] != "running":
            fail("Task already settled; its dispatch cannot be repeated.", 409)
        if status not in {"reviewed", "blocked", "uncertain", "not_applicable", "needs_analysis"}:
            fail("Unknown task outcome.")
        for eid in evidence_ids:
            self.audit.evidence(self.sid, eid)
        return self.save(
            "web_task",
            item,
            record["revision"],
            {
                **record["value"],
                "state": status,
                "evidence_ids": list(dict.fromkeys(evidence_ids)),
                "reason": reason[:1024],
                "result": result or {},
                "finished_at": self.clock(),
            },
        )

    def consume(self, name, amount=1):
        run = self.run()
        current = run["value"]
        if current["used"][name] + amount > current["budgets"][name]:
            raise GatewayError("audit_budget", "Audit request/page/query budget reached.", 429)
        self.save(
            "web_run",
            "current",
            run["revision"],
            {**current, "used": {**current["used"], name: current["used"][name] + amount}},
        )

    def analysis_next(self):
        return next((r for r in self.tasks() if r["value"]["state"] == "needs_analysis"), None)

    async def pace(self):
        import asyncio

        run = self.run()
        now = self.clock()
        start = max(now, run["value"].get("next_request_at", now))
        self.save(
            "web_run",
            "current",
            run["revision"],
            {
                **run["value"],
                "next_request_at": start + run["value"].get("interval_ms", 200) / 1000,
            },
        )
        if start > now:
            await asyncio.sleep(start - now)

    def status(self, offset=0):
        run = self.run()
        tasks = self.tasks()
        counts = Counter(row["value"]["state"] for row in tasks)
        expired = sum(
            row["value"]["state"] == "running" and row["value"].get("lease_until", 0) < self.clock()
            for row in tasks
        )
        return {
            "run": run,
            "counts": dict(counts),
            "expired_leases": expired,
            "tasks": tasks[offset : offset + 30],
            "next_offset": offset + 30 if offset + 30 < len(tasks) else None,
            "queue_settled": bool(tasks) and all(r["value"]["state"] in TERMINAL for r in tasks),
            "complete": False,
            "note": "Queue settlement alone does not establish coverage.",
        }
