"""Durable target evidence, finding gates and conservative change impact plans."""

import hashlib
import json
import shutil
import sqlite3
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from uuid import uuid4

from app.errors import GatewayError
from app.storage_budget import require_budget


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def fail(message: str, status=400):
    raise GatewayError("invalid_request_error", message, status)


def response_fingerprint(response):
    volatile = {
        "date",
        "age",
        "server-timing",
        "x-request-id",
        "request-id",
        "x-correlation-id",
        "traceparent",
        "tracestate",
        "cf-ray",
        "x-amzn-trace-id",
        "x-amz-cf-id",
    }
    original = {key.lower(): value for key, value in response.get("headers", {}).items()}
    headers = {key: value for key, value in original.items() if key not in volatile}
    if original.get("date") and original.get("expires"):
        try:
            headers["expires"] = {
                "seconds_from_date": (
                    parsedate_to_datetime(original["expires"])
                    - parsedate_to_datetime(original["date"])
                ).total_seconds()
            }
        except (TypeError, ValueError, OverflowError):
            pass  # Ambiguous cache semantics remain conservatively different.
    return digest(
        {
            "status": response.get("status"),
            "content_type": response.get("content_type"),
            "body": (
                response.get("redacted_body_sha256") if not response.get("decode_lossy") else None
            )
            or response.get("body_sha256")
            or digest(response.get("body", response.get("visible_text", ""))),
            "complete": response.get("complete"),
            "truncated": response.get("truncated"),
            "headers": headers,
            "cookies": [
                {
                    key: cookie.get(key)
                    for key in (
                        "name",
                        "domain",
                        "path",
                        "secure",
                        "httponly",
                        "samesite",
                        "max-age",
                    )
                }
                for cookie in response.get("set_cookie_metadata", [])
            ],
        }
    )


class AuditStore:
    def __init__(self, root: Path):
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root = root
        self.max_bytes = 1024 * 1024 * 1024
        self.db = sqlite3.connect(root / "audit.sqlite")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            PRAGMA busy_timeout=5000;
            CREATE TABLE IF NOT EXISTS evidence(
                id TEXT PRIMARY KEY, target TEXT, json TEXT, sha256 TEXT);
            CREATE TABLE IF NOT EXISTS records(
                target TEXT, kind TEXT, id TEXT, revision INTEGER, json TEXT,
                PRIMARY KEY(target,kind,id));
            CREATE TABLE IF NOT EXISTS routes(
                target TEXT, identity TEXT, path TEXT, evidence_id TEXT,
                PRIMARY KEY(target,identity,path));
            CREATE TABLE IF NOT EXISTS actions(
                target TEXT, id TEXT, fingerprint TEXT, state TEXT, json TEXT,
                PRIMARY KEY(target,id));
        """)
        (root / "audit.sqlite").chmod(0o600)
        # The previous executor may have disappeared after sending a request.
        # Restart recovery must never present stale work as still running or
        # claim it was not sent. Evidence/receipts remain available for review.
        with self.db:
            for row in self.db.execute(
                "SELECT target,id,json FROM actions WHERE state='running'"
            ).fetchall():
                value = {
                    **json.loads(row["json"]),
                    "message": (
                        "The service restarted before confirming this action. Inspect evidence; "
                        "do not replay an uncertain request."
                    ),
                }
                self.db.execute(
                    "UPDATE actions SET state='uncertain',json=? WHERE target=? AND id=?",
                    (json.dumps(value), row["target"], row["id"]),
                )

    def close(self):
        self.db.close()

    def capture(self, target: str, payload: dict) -> str:
        self.capacity()
        evidence_id = uuid4().hex
        value = {**payload, "captured_at": datetime.now(UTC).isoformat()}
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
        require_budget(
            self.root,
            self.max_bytes,
            additional=len(encoded.encode()) * 3 + 65536,
            label="Target evidence",
        )
        with self.db:
            self.db.execute(
                "INSERT INTO evidence VALUES(?,?,?,?)",
                (evidence_id, target, encoded, digest(value)),
            )
            if value.get("operation") == "get" and value.get("method") == "GET":
                self.db.execute(
                    "INSERT INTO routes VALUES(?,?,?,?) ON CONFLICT(target,identity,path) "
                    "DO UPDATE SET evidence_id=excluded.evidence_id",
                    (target, value["identity"], value["path"], evidence_id),
                )
        return evidence_id

    def capacity(self):
        require_budget(
            self.root, self.max_bytes * 9 // 10, additional=65536, label="Target evidence admission"
        )
        if shutil.disk_usage(self.root).free < 64 * 1024 * 1024:
            raise GatewayError("insufficient_storage", "Free audit storage before testing.", 503)

    def evidence(self, target: str, evidence_id: str) -> dict:
        row = self.db.execute(
            "SELECT * FROM evidence WHERE id=? AND target=?", (evidence_id, target)
        ).fetchone()
        if row is None:
            fail("Unknown evidence for this target.", 404)
        value = json.loads(row["json"])
        if digest(value) != row["sha256"]:
            fail("Evidence integrity check failed.", 409)
        return {"evidence_id": evidence_id, "sha256": row["sha256"], **value}

    def action_result(self, target, action_id):
        row = self.db.execute(
            "SELECT * FROM actions WHERE target=? AND id=?", (target, action_id)
        ).fetchone()
        return (
            {
                "action_id": action_id,
                "fingerprint": row["fingerprint"],
                "state": row["state"],
                **json.loads(row["json"]),
            }
            if row
            else None
        )

    def begin_action(self, target, action_id, fingerprint):
        self.capacity()
        with self.db:
            self.db.execute(
                "INSERT INTO actions VALUES(?,?,?,?,?)",
                (
                    target,
                    action_id,
                    fingerprint,
                    "running",
                    json.dumps({"started_at": datetime.now(UTC).isoformat()}),
                ),
            )

    def finish_action(self, target, action_id, state, value):
        with self.db:
            self.db.execute(
                "UPDATE actions SET state=?,json=? WHERE target=? AND id=?",
                (
                    state,
                    json.dumps(
                        {**value, "finished_at": datetime.now(UTC).isoformat()}, ensure_ascii=False
                    ),
                    target,
                    action_id,
                ),
            )

    def read(self, target: str, kind: str, item: str) -> dict | None:
        row = self.db.execute(
            "SELECT revision,json FROM records WHERE target=? AND kind=? AND id=?",
            (target, kind, item),
        ).fetchone()
        return (
            {"id": item, "revision": row["revision"], "value": json.loads(row["json"])}
            if row
            else None
        )

    def records(self, target: str, kind: str) -> list[dict]:
        return [
            {"id": r["id"], "revision": r["revision"], "value": json.loads(r["json"])}
            for r in self.db.execute(
                "SELECT * FROM records WHERE target=? AND kind=? ORDER BY id", (target, kind)
            )
        ]

    def write(self, target: str, kind: str, item: str, revision: int, value: dict) -> dict:
        if not item or len(item) > 128 or type(revision) is not int or revision < 0:
            fail("A stable id and expected nonnegative revision are required.")
        if kind in {"finding", "coverage"} and len(json.dumps(value)) > 32768:
            fail("Audit record exceeds 32768 characters; cite paginated evidence instead.")
        with self.db:
            cursor = self.db.execute(
                "UPDATE records SET revision=revision+1,json=? "
                "WHERE target=? AND kind=? AND id=? AND revision=?",
                (json.dumps(value), target, kind, item, revision),
            )
            if cursor.rowcount == 0:
                if revision != 0:
                    fail("Record revision conflict; read the current record.", 409)
                try:
                    self.db.execute(
                        "INSERT INTO records VALUES(?,?,?,?,?)",
                        (target, kind, item, 1, json.dumps(value)),
                    )
                except sqlite3.IntegrityError:
                    fail("Record revision conflict; read the current record.", 409)
        return self.read(target, kind, item)

    def snapshot(self, target: str, value: dict) -> dict:
        sources, checks = value.get("sources"), value.get("checks")
        if not isinstance(sources, dict) or len(sources) > 10000:
            fail("Snapshot requires at most 10000 source hashes.")
        if not isinstance(checks, list) or not checks or len(checks) > 500:
            fail("Snapshot requires 1–500 check mappings.")
        files = value.get("files", sorted(sources))
        if (
            not isinstance(files, list)
            or len(files) > 10000
            or any(not isinstance(path, str) for path in files)
        ):
            fail("Invalid source file inventory.")
        for path, sha in sources.items():
            if (
                not isinstance(path, str)
                or path.startswith(("/", "\\"))
                or ".." in path.split("/")
                or not isinstance(sha, str)
                or len(sha) != 64
                or any(c not in "0123456789abcdef" for c in sha)
            ):
                fail("Invalid source fingerprint.")
        ids = [c.get("id") for c in checks if isinstance(c, dict)]
        if len(ids) != len(checks) or any(not isinstance(i, str) or not i for i in ids):
            fail("Each check requires a stable id.")
        if len(set(ids)) != len(ids):
            fail("Duplicate check id.")
        for check in checks:
            for key in ("files", "depends_on", "routes", "permissions"):
                entries = check.get(key, [])
                if not isinstance(entries, list) or any(not isinstance(p, str) for p in entries):
                    fail("Invalid check mapping.")
            if any(i not in ids for i in check.get("depends_on", [])):
                fail("Check dependency is not declared.")
        observations = self.db.execute(
            "SELECT evidence_id FROM routes WHERE target=?", (target,)
        ).fetchall()
        routes = {}
        for row in observations:
            evidence = self.evidence(target, row["evidence_id"])
            if evidence.get("operation") in {"get", "request"} and evidence.get("method") == "GET":
                key = evidence.get("identity", "authenticated") + ":" + evidence["path"]
                routes[key] = response_fingerprint(evidence["response"])
        snapshot = {
            "sources": sources,
            "checks": checks,
            "routes": routes,
            "scope": value.get("scope", {}),
            "files": files,
            "response_fingerprint_version": 2,
        }
        snapshot_id = digest(snapshot)
        if not self.read(target, "snapshot", snapshot_id):
            self.write(target, "snapshot", snapshot_id, 0, snapshot)
        current = self.read(target, "current", "snapshot")
        previous = current["value"]["snapshot_id"] if current else None
        if previous != snapshot_id:
            self.write(
                target,
                "current",
                "snapshot",
                current["revision"] if current else 0,
                {"snapshot_id": snapshot_id, "previous_id": previous},
            )
            for check in self.plan(target)["checks"]:
                if check["reused"]:
                    old_coverage = self.read(target, "coverage", check["id"])
                    self.write(
                        target,
                        "coverage",
                        check["id"],
                        old_coverage["revision"],
                        {
                            **old_coverage["value"],
                            "snapshot_id": snapshot_id,
                            "carried_from": previous,
                        },
                    )
        return {
            "snapshot_id": snapshot_id,
            "previous_id": self.read(target, "current", "snapshot")["value"]["previous_id"],
            "plan": self.plan(target),
        }

    def plan(self, target: str) -> dict:
        current = self.read(target, "current", "snapshot")
        if not current:
            return {"snapshot_id": None, "checks": [], "reason": "Capture a snapshot first."}
        locator = current["value"]
        new = self.read(target, "snapshot", locator["snapshot_id"])["value"]
        previous = (
            self.read(target, "snapshot", locator["previous_id"])
            if locator["previous_id"]
            else None
        )
        old = previous["value"] if previous else {"sources": {}, "routes": {}, "checks": []}
        changed = sorted(
            k
            for k in new["sources"].keys() | old["sources"].keys()
            if new["sources"].get(k) != old["sources"].get(k)
        )
        routes = sorted(
            k
            for k in new["routes"].keys() | old["routes"].keys()
            if new["routes"].get(k) != old["routes"].get(k)
        )
        all_checks = {c["id"]: c for c in old["checks"] + new["checks"]}
        mapped = {p for c in all_checks.values() for p in c.get("files", [])}
        conservative = (
            previous is None
            or bool(set(changed) - mapped)
            or new["checks"] != old["checks"]
            or new.get("scope") != old.get("scope")
            or new.get("response_fingerprint_version") != old.get("response_fingerprint_version")
        )
        affected = (
            set(all_checks)
            if conservative
            else {
                c["id"]
                for c in all_checks.values()
                if set(c.get("files", [])) & set(changed)
                or any(
                    route.split(":", 1)[1].split("?", 1)[0] in c.get("routes", [])
                    for route in routes
                )
            }
        )
        mapped_routes = {p for c in all_checks.values() for p in c.get("routes", [])}
        if any(route.split(":", 1)[1].split("?", 1)[0] not in mapped_routes for route in routes):
            affected = set(all_checks)
            conservative = True
        while True:
            expanded = affected | {
                c["id"] for c in all_checks.values() if set(c.get("depends_on", [])) & affected
            }
            if expanded == affected:
                break
            affected = expanded
        checks = []
        for check in new["checks"]:
            coverage = self.read(target, "coverage", check["id"])
            value = coverage["value"] if coverage else {}
            # Unaffected checks can carry forward only from the immediately previous baseline.
            reusable = (
                check["id"] not in affected
                and previous is not None
                and value.get("snapshot_id") == locator["previous_id"]
                and value.get("status") == "reviewed"
            )
            fresh = (
                value.get("snapshot_id") == locator["snapshot_id"]
                and value.get("status") == "reviewed"
            )
            checks.append(
                {
                    **check,
                    "required": not (fresh or reusable),
                    "affected": check["id"] in affected,
                    "reused": reusable or (fresh and bool(value.get("carried_from"))),
                }
            )
        return {
            "snapshot_id": locator["snapshot_id"],
            "previous_id": locator["previous_id"],
            "changed_files": changed,
            "changed_routes": routes,
            "conservative": conservative,
            "checks": checks,
            "manifest": {"files": new["files"], "checks": new["checks"]},
        }

    def finding(self, target: str, item: str, revision: int, value: dict) -> dict:
        if not isinstance(value.get("status"), str) or value.get("status") not in {
            "hypothesis",
            "reproduced",
            "verified",
            "rejected",
            "blocked",
        }:
            fail("Invalid finding status.")
        if not isinstance(value.get("claim"), str) or not value["claim"].strip():
            fail("Finding requires a concrete claim.")
        for key in ("evidence_ids", "counterevidence_ids"):
            if (
                not isinstance(value.get(key, []), list)
                or len(value.get(key, [])) > 64
                or any(not isinstance(i, str) for i in value.get(key, []))
            ):
                fail("Evidence ids must be lists.")
            for evidence_id in value.get(key, []):
                self.evidence(target, evidence_id)
        if value["status"] in {"reproduced", "verified"}:
            evidence = [self.evidence(target, i) for i in value.get("evidence_ids", [])]
            if not evidence or any(
                e.get("response", {}).get("truncated")
                or e.get("response", {}).get("complete") is False
                for e in evidence
            ):
                fail("Reproduction requires complete captured evidence.")
            if any(
                not isinstance(value.get(key), str) or not value[key].strip()
                for key in ("poc", "impact")
            ):
                fail("Reproduction requires PoC steps and concrete impact.")
            oracle = value.get("oracle")
            if (
                not isinstance(oracle, dict)
                or not oracle
                or set(oracle) - {"status", "contains"}
                or (
                    "status" in oracle
                    and (type(oracle["status"]) is not int or not 100 <= oracle["status"] <= 599)
                )
                or (
                    "contains" in oracle
                    and (not isinstance(oracle["contains"], str) or not oracle["contains"])
                )
            ):
                fail("Reproduction requires an oracle with expected status and/or contains text.")
            for observation in evidence:
                response = observation.get("response", {})
                if ("status" in oracle and response.get("status") != oracle["status"]) or (
                    "contains" in oracle
                    and oracle["contains"]
                    not in response.get("body", response.get("visible_text", ""))
                ):
                    fail("Captured evidence does not satisfy the finding's reproduction oracle.")
        if value["status"] == "verified":
            if len(set(value["evidence_ids"])) < 2:
                fail("Verification requires original evidence and an independent recheck.")
            if not any(e.get("recheck_of") in value["evidence_ids"] for e in evidence):
                fail("Verification requires a service-recorded recheck of cited evidence.")
            if (
                not isinstance(value.get("counterevidence"), str)
                or not value["counterevidence"].strip()
            ):
                fail("Verification requires a counterevidence assessment.")
            plan = self.plan(target)
            if not plan["snapshot_id"] or value.get("snapshot_id") != plan["snapshot_id"]:
                fail("Verification must cite the current snapshot.")
            fresh = [e for e in evidence if e.get("snapshot_id") == plan["snapshot_id"]]
            if not any(e.get("recheck_of") in value["evidence_ids"] for e in fresh):
                fail("Recheck observations must be captured against the current snapshot.")
        return self.write(target, "finding", item, revision, value)

    def coverage(self, target: str, item: str, revision: int, value: dict) -> dict:
        plan = self.plan(target)
        if item not in {c["id"] for c in plan["checks"]}:
            fail("Coverage check is not declared in the current snapshot.")
        if value.get("snapshot_id") != plan["snapshot_id"]:
            fail("Coverage must reference the current snapshot.")
        if not isinstance(value.get("status"), str) or value.get("status") not in {
            "reviewed",
            "blocked",
            "in_progress",
        }:
            fail("Invalid coverage status.")
        if value["status"] == "reviewed":
            if (
                not isinstance(value.get("evidence_ids"), list)
                or not value["evidence_ids"]
                or len(value["evidence_ids"]) > 64
                or any(not isinstance(i, str) for i in value["evidence_ids"])
            ):
                fail("Reviewed coverage requires captured evidence.")
            for evidence_id in value["evidence_ids"]:
                observation = self.evidence(target, evidence_id)
                if observation.get("snapshot_id") != plan["snapshot_id"]:
                    fail("Coverage requires a fresh observation for the current snapshot.")
                if (
                    observation.get("response", {}).get("truncated")
                    or observation.get("response", {}).get("complete") is False
                ):
                    fail("Reviewed coverage requires complete captured evidence; retain the gap.")
        return self.write(target, "coverage", item, revision, value)

    def report(self, target: str, offset=0) -> dict:
        plan = self.plan(target)
        findings = self.records(target, "finding")
        for finding in findings:
            value = finding["value"]
            finding["stale"] = value.get("snapshot_id") != plan["snapshot_id"]
        gaps = [c["id"] for c in plan["checks"] if c["required"]]
        unresolved = [
            f["id"]
            for f in findings
            if f["value"]["status"] != "rejected"
            and (f["value"]["status"] != "verified" or f["stale"])
        ]
        return {
            "target": target,
            "snapshot_id": plan["snapshot_id"],
            "plan": plan,
            "findings": findings[offset : offset + 30],
            "total_findings": len(findings),
            "next_offset": offset + 30 if offset + 30 < len(findings) else None,
            "coverage_gaps": gaps,
            "unresolved": unresolved,
            "complete": bool(plan["snapshot_id"]) and not gaps and not unresolved,
            "caveat": (
                "Declared scope only. Rechecks record observations; "
                "impact remains a researcher assessment."
            ),
        }
