"""Durable per-origin reservations shared by every automated target caller."""

import hashlib
import json
import threading
import time
from uuid import uuid4

from app.errors import GatewayError

DEFAULT_POLICY = {
    "enabled": False,
    "window_seconds": 3600,
    "requests": 1000,
    "concurrency": 4,
    "requests_per_second": 10,
    "download_bytes": 64 * 1024 * 1024,
    "response_reservation_bytes": 1024 * 1024,
    "spend_limit_microusd": 0,
    "estimated_request_microusd": 0,
}
LIMITS = {
    "window_seconds": (60, 86400),
    "requests": (1, 1_000_000),
    "concurrency": (1, 32),
    "requests_per_second": (1, 100),
    "download_bytes": (65536, 10 * 1024**3),
    "response_reservation_bytes": (65536, 16 * 1024**2),
    "spend_limit_microusd": (0, 1_000_000_000),
    "estimated_request_microusd": (0, 1_000_000_000),
}


class SharedBudgets:
    def __init__(self, db, *, clock=time.time):
        self.db, self.clock, self.lock = db, clock, threading.RLock()
        db.executescript("""
            CREATE TABLE IF NOT EXISTS shared_budgets(scope TEXT PRIMARY KEY,json TEXT);
            CREATE TABLE IF NOT EXISTS shared_budget_leases(
                id TEXT PRIMARY KEY,scope TEXT,json TEXT);
        """)
        # A process restart cannot establish how many bytes an interrupted transfer read.
        # Charge its reservation, release concurrency, and preserve conservative usage.
        with self.lock, self.db:
            for row in list(db.execute("SELECT id,scope,json FROM shared_budget_leases")):
                value = self._load(row[1])
                lease = json.loads(row[2])
                value["used"]["download_bytes"] += lease["bytes"]
                value["uncertain_requests"] += 1
                self._save(row[1], value)
                db.execute("DELETE FROM shared_budget_leases WHERE id=?", (row[0],))

    @staticmethod
    def key(origin):
        return hashlib.sha256(origin.encode()).hexdigest()

    def _load(self, scope):
        row = self.db.execute("SELECT json FROM shared_budgets WHERE scope=?", (scope,)).fetchone()
        value = (
            json.loads(row[0])
            if row
            else {
                "policy": dict(DEFAULT_POLICY),
                "revision": 0,
                "window_started_at": self.clock(),
                "used": {"requests": 0, "download_bytes": 0, "spend_microusd": 0},
                "recent": [],
                "uncertain_requests": 0,
                "overrun_bytes": 0,
            }
        )
        active = self.db.execute(
            "SELECT count(*) FROM shared_budget_leases WHERE scope=?", (scope,)
        ).fetchone()[0]
        if (
            not active
            and self.clock() >= value["window_started_at"] + value["policy"]["window_seconds"]
        ):
            value.update(
                window_started_at=self.clock(),
                recent=[],
                uncertain_requests=0,
                overrun_bytes=0,
                used={"requests": 0, "download_bytes": 0, "spend_microusd": 0},
            )
        return value

    def _save(self, scope, value):
        self.db.execute(
            "INSERT INTO shared_budgets VALUES(?,?) "
            "ON CONFLICT(scope) DO UPDATE SET json=excluded.json",
            (scope, json.dumps(value)),
        )

    def snapshot(self, origin):
        scope = self.key(origin)
        with self.lock, self.db:
            value = self._load(scope)
            leases = [
                json.loads(row[0])
                for row in self.db.execute(
                    "SELECT json FROM shared_budget_leases WHERE scope=?", (scope,)
                )
            ]
            self._save(scope, value)
            policy, used = value["policy"], value["used"]
            return {
                **value,
                "scope": scope,
                "active": len(leases),
                "reserved_download_bytes": sum(x["bytes"] for x in leases),
                "remaining": {
                    "requests": max(0, policy["requests"] - used["requests"]),
                    "download_bytes": max(
                        0,
                        policy["download_bytes"]
                        - used["download_bytes"]
                        - sum(x["bytes"] for x in leases),
                    ),
                    "spend_microusd": max(
                        0, policy["spend_limit_microusd"] - used["spend_microusd"]
                    ),
                },
                "spending_basis": "configured_estimate",
                "manual_login_browsing_included": False,
            }

    def configure(self, origin, policy, revision):
        if set(policy) != set(DEFAULT_POLICY) or type(policy["enabled"]) is not bool:
            raise GatewayError("budget_invalid", "Supply the complete shared budget policy.", 400)
        for name, (low, high) in LIMITS.items():
            if type(policy[name]) is not int or not low <= policy[name] <= high:
                raise GatewayError("budget_invalid", "Budget values must be bounded integers.", 400)
        if policy["response_reservation_bytes"] > policy["download_bytes"]:
            raise GatewayError(
                "budget_invalid", "Response reservation exceeds the total byte budget.", 400
            )
        scope = self.key(origin)
        with self.lock, self.db:
            value = self._load(scope)
            if value["revision"] != revision:
                raise GatewayError("budget_conflict", "Budget changed. Refresh before saving.", 409)
            if self.db.execute(
                "SELECT 1 FROM shared_budget_leases WHERE scope=?", (scope,)
            ).fetchone():
                raise GatewayError(
                    "budget_busy", "Wait for this target's active transfers to finish.", 409
                )
            value.update(policy=dict(policy), revision=revision + 1)
            self._save(scope, value)
        return self.snapshot(origin)

    def reserve(self, origin, byte_ceiling=None):
        scope = self.key(origin)
        with self.lock, self.db:
            value = self._load(scope)
            policy, used = value["policy"], value["used"]
            if not policy["enabled"]:
                return None
            leases = [
                json.loads(row[0])
                for row in self.db.execute(
                    "SELECT json FROM shared_budget_leases WHERE scope=?", (scope,)
                )
            ]
            amount = policy["response_reservation_bytes"] if byte_ceiling is None else byte_ceiling
            if type(amount) is not int or amount < 0:
                raise ValueError("Invalid response reservation")
            recent = [moment for moment in value["recent"] if moment > self.clock() - 1]
            reason = (
                "concurrency limit"
                if len(leases) >= policy["concurrency"]
                else "request limit"
                if used["requests"] >= policy["requests"]
                else "request rate limit"
                if len(recent) >= policy["requests_per_second"]
                else "download reservation limit"
                if used["download_bytes"] + sum(x["bytes"] for x in leases) + amount
                > policy["download_bytes"]
                else "estimated spending limit"
                if used["spend_microusd"] + policy["estimated_request_microusd"]
                > policy["spend_limit_microusd"]
                else None
            )
            if reason:
                raise GatewayError(
                    "target_budget_exceeded",
                    "Shared target " + reason + " reached. Inspect Settings → Target budgets.",
                    429,
                )
            value["recent"] = [*recent, self.clock()]
            used["requests"] += 1
            used["spend_microusd"] += policy["estimated_request_microusd"]
            token = uuid4().hex
            self.db.execute(
                "INSERT INTO shared_budget_leases VALUES(?,?,?)",
                (token, scope, json.dumps({"bytes": amount})),
            )
            self._save(scope, value)
            return token

    def finish(self, token, downloaded=None):
        if token is None:
            return
        with self.lock, self.db:
            row = self.db.execute(
                "SELECT scope,json FROM shared_budget_leases WHERE id=?", (token,)
            ).fetchone()
            if row is None:
                return
            scope, lease = row[0], json.loads(row[1])
            value = self._load(scope)
            if downloaded is None:
                downloaded = lease["bytes"]
                value["uncertain_requests"] += 1
            if type(downloaded) is not int or downloaded < 0:
                raise ValueError("Invalid transfer byte count")
            value["used"]["download_bytes"] += downloaded
            value["overrun_bytes"] += max(0, downloaded - lease["bytes"])
            self._save(scope, value)
            self.db.execute("DELETE FROM shared_budget_leases WHERE id=?", (token,))

    def capture_limit(self, origin, requested):
        value = self.snapshot(origin)
        return (
            min(requested, value["policy"]["response_reservation_bytes"])
            if value["policy"]["enabled"]
            else requested
        )
