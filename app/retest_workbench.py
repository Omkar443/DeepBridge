"""Reviewed comparisons over immutable evidence; no target requests or automatic verdicts."""

import json
import re
import time
from datetime import datetime
from uuid import uuid4

from app.target_audit import digest, fail, response_fingerprint
from app.web_audit.identities import complete_json, pointer
from app.web_audit.queue import policy

OUTCOMES = {"fixed", "still_reproducible", "blocked", "incomparable"}
TOKEN = re.compile(
    r"(?i)(?:bearer\s+\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}|https?://[^\s\"<>]+|"
    r"(?:password|secret|token|cookie|api[_-]?key)\s*[:=]\s*[^\s,;]+)"
)
SECRET_ASSIGNMENT = re.compile(
    r"""(?ix)
    ["']?\b(?:password|passwd|secret|client_secret|(?:access_|refresh_|id_)?token|
    authorization|proxy.authorization|(?:set.)?cookie|api[_-]?key)\b["']?\s*[:=]\s*
    (?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;}\]]+)
    """
)


def scrub(text, terms=()):
    for term in sorted(terms, key=len, reverse=True):
        if term:
            text = text.replace(term, "[REDACTED]")
    return TOKEN.sub("[REDACTED]", SECRET_ASSIGNMENT.sub("[REDACTED]", text))


def request_context(value):
    # Captures already redact credentials; account proof establishes the actor.
    # Compare the remaining observed request conditions without exporting values.
    headers = value.get("request_headers", {})
    if not isinstance(headers, dict):
        return None
    return {
        str(key).lower(): entry
        for key, entry in headers.items()
        if str(key).lower() not in {"authorization", "proxy-authorization", "cookie"}
    }


class RetestWorkbench:
    def __init__(self, audit, *, clock=time.time):
        self.audit, self.clock = audit, clock

    def catalog(self):
        # Extract metadata inside SQLite rather than loading response bodies for the list.
        evidence = [
            dict(row)
            for row in self.audit.db.execute(
                "SELECT target,id,sha256,json_extract(json,'$.path') AS path,"
                "json_extract(json,'$.method') AS method,"
                "json_extract(json,'$.identity') AS identity,"
                "json_extract(json,'$.response.status') AS status,"
                "json_extract(json,'$.snapshot_id') AS snapshot_id,"
                "json_extract(json,'$.captured_at') AS captured_at "
                "FROM evidence ORDER BY rowid DESC LIMIT 100"
            )
        ]
        records = []
        for row in self.audit.db.execute(
            "SELECT target,id,revision,json FROM records WHERE kind='retest' "
            "ORDER BY rowid DESC LIMIT 50"
        ):
            value = json.loads(row["json"])
            records.append(
                {
                    "target": row["target"],
                    "id": row["id"],
                    "revision": row["revision"],
                    "outcome": value["outcome"],
                    "mode": value["mode"],
                    "reviewed_at": value["reviewed_at"],
                    "current": self.current(value),
                }
            )
        return {"evidence": evidence, "reviews": records, "limit": 100}

    def checkpoint(self, sid, session):
        current = self.audit.read(sid, "current", "snapshot")
        old = self.audit.read(sid, "snapshot", current["value"]["snapshot_id"]) if current else None
        previous = old["value"] if old else {}
        return self.audit.snapshot(
            sid,
            {
                "sources": previous.get("sources", {}),
                "files": previous.get("files", []),
                "checks": previous.get("checks") or [{"id": "manual-retest"}],
                "scope": {**policy(session), "workbench_checkpoint": uuid4().hex},
            },
        )

    def _load(self, ref):
        return self.audit.evidence(ref["target"], ref["id"])

    def _snapshot(self, ref, value):
        snapshot = value.get("snapshot_id")
        record = self.audit.read(ref["target"], "snapshot", snapshot) if snapshot else None
        if not record or digest(record["value"]) != snapshot:
            return None
        return record["value"]

    def _subject(self, ref, value):
        if value.get("identity") == "anonymous":
            return "anonymous"
        proof_ref = ref.get("proof")
        if not proof_ref:
            return None
        proof = self.audit.evidence(ref["target"], proof_ref)
        if proof.get("response", {}).get("complete") is not True or proof["response"].get(
            "decode_lossy"
        ):
            fail("Account proof must be complete and lossless.")
        subject = pointer(complete_json(proof), ref.get("pointer", ""))
        if type(subject) not in {str, int} or not str(subject) or len(str(subject)) > 128:
            fail("Identity proof requires a stable scalar subject.")
        if (
            proof.get("origin") != value.get("origin")
            or proof.get("snapshot_id") != value.get("snapshot_id")
            or abs(
                (
                    datetime.fromisoformat(proof["captured_at"])
                    - datetime.fromisoformat(value["captured_at"])
                ).total_seconds()
            )
            > 300
        ):
            fail("Account proof must share this origin, snapshot and five-minute capture window.")
        return digest(subject)

    def compare(self, before, after, mode="retest"):
        if mode not in {"retest", "identity_comparison"}:
            fail("Unknown comparison mode.")
        left, right = self._load(before), self._load(after)
        snapshots = [self._snapshot(ref, value) for ref, value in ((before, left), (after, right))]
        reasons = []
        if before["id"] == after["id"]:
            reasons.append("Choose two separate observations.")
        if mode == "retest" and right["captured_at"] < left["captured_at"]:
            reasons.append("The later observation must follow the baseline capture.")
        if any(
            left.get(key) != right.get(key) or not left.get(key)
            for key in ("origin", "path", "method")
        ):
            reasons.append("Origin, exact path and method must match.")
        if digest(left.get("body")) != digest(right.get("body")):
            reasons.append("Captured request bodies differ.")
        if request_context(left) is None or request_context(left) != request_context(right):
            reasons.append("Captured request headers differ or cannot be compared.")
        if left.get("operation") != right.get("operation"):
            reasons.append("Capture operations differ.")
        if any("[REDACTED]" in value.get("path", "") for value in (left, right)):
            reasons.append("Redacted request paths cannot establish exact input equivalence.")
        if not all(snapshots):
            reasons.append("Both observations need valid captured snapshots.")
        elif {k: v for k, v in snapshots[0]["scope"].items() if k != "workbench_checkpoint"} != {
            k: v for k, v in snapshots[1]["scope"].items() if k != "workbench_checkpoint"
        }:
            reasons.append("Declared scope differs between observations.")
        subjects = [self._subject(ref, value) for ref, value in ((before, left), (after, right))]
        if not all(subjects):
            reasons.append("Authenticated observations need captured account proof on each side.")
        elif (mode == "retest") != (subjects[0] == subjects[1]):
            reasons.append(
                "Retests require the same proven actor; "
                "identity comparisons require different actors."
            )
        current = self.audit.read(after["target"], "current", "snapshot")
        if not current or right.get("snapshot_id") != current["value"]["snapshot_id"]:
            reasons.append("The later observation is outside the current snapshot.")
        responses = [value.get("response", {}) for value in (left, right)]
        complete = all(
            r.get("complete") is True
            and not r.get("truncated")
            and not r.get("decode_lossy")
            and 100 <= r.get("status", 0) < 500
            for r in responses
        )
        if not complete:
            reasons.append("Incomplete, lossy or server-error evidence requires a blocked review.")
        changed = response_fingerprint(responses[0]) != response_fingerprint(responses[1])
        eligible = not reasons
        return {
            "before": before,
            "after": after,
            "mode": mode,
            "comparable": eligible,
            "changed": changed,
            "reasons": reasons,
            "allowed_outcomes": (
                ["still_reproducible"] + (["fixed"] if changed and mode == "retest" else [])
                if eligible
                else []
            )
            + ["blocked", "incomparable"],
            "evidence_hashes": [left["sha256"], right["sha256"]],
            "snapshots": [left.get("snapshot_id"), right.get("snapshot_id")],
            "statuses": [r.get("status") for r in responses],
            "context": [
                {
                    "source_count": len(s.get("sources", {})),
                    "source_hash": digest(s.get("sources", {})),
                }
                if s
                else None
                for s in snapshots
            ],
        }

    def current(self, value):
        current = self.audit.read(value["after"]["target"], "current", "snapshot")
        return bool(current and current["value"]["snapshot_id"] == value["snapshots"][1])

    def review(self, before, after, mode, outcome, note, verified, item=None, revision=0):
        result = self.compare(before, after, mode)
        if outcome not in result["allowed_outcomes"]:
            fail("This evidence does not support the selected outcome.", 409)
        if not note.strip() or len(note) > 2000:
            fail("Record a bounded review note describing the observed conditions.")
        if outcome in {"fixed", "still_reproducible"} and not verified:
            fail("Confirm that you verified the relevant conditions before recording a verdict.")
        self.audit.capacity()
        return self.audit.write(
            after["target"],
            "retest",
            item or uuid4().hex,
            revision,
            {
                **result,
                "outcome": outcome,
                "note": note,
                "verified": verified,
                "reviewed_at": self.clock(),
            },
        )

    def _records(self, selections):
        if not 1 <= len(selections) <= 25:
            fail("Select 1–25 reviewed comparisons.")
        values = []
        for ref in selections:
            record = self.audit.read(ref["target"], "retest", ref["id"])
            if not record or record["revision"] != ref["revision"]:
                fail("A review changed; prepare the report again.", 409)
            value = record["value"]
            fresh = self.compare(value["before"], value["after"], value["mode"])
            if (
                not self.current(value)
                or value["evidence_hashes"] != fresh["evidence_hashes"]
                or value["outcome"] not in fresh["allowed_outcomes"]
            ):
                fail("Evidence or snapshot changed; review the current observations again.", 409)
            values.append(record)
        return values

    def prepare(self, selections, redactions):
        if len(redactions) > 25 or any(not 1 <= len(term) <= 256 for term in redactions):
            fail("Use at most 25 bounded additional redaction terms.")
        records = self._records(selections)
        # Deliberately exclude raw traffic, paths, origins, account subjects and request payloads.
        document = {
            "format": "deepbridge-reviewed-evidence-v1",
            "prepared_at": self.clock(),
            "redaction": "Metadata and evidence hashes only; review notes scrubbed.",
            "comparisons": [
                {
                    "review_id": r["id"],
                    "revision": r["revision"],
                    **{
                        k: r["value"][k]
                        for k in (
                            "outcome",
                            "mode",
                            "reviewed_at",
                            "changed",
                            "evidence_hashes",
                            "snapshots",
                            "statuses",
                            "context",
                        )
                    },
                    "observations": [
                        {
                            "target": r["value"][side]["target"],
                            "evidence_id": r["value"][side]["id"],
                        }
                        for side in ("before", "after")
                    ],
                    "note": scrub(r["value"]["note"], redactions),
                }
                for r in records
            ],
        }
        preview_id = uuid4().hex
        sha = digest(document)
        self.audit.capacity()
        self.audit.write(
            "workbench",
            "report_preview",
            preview_id,
            0,
            {
                "document": document,
                "sha256": sha,
                "selections": selections,
                "expires_at": self.clock() + 900,
            },
        )
        return {"preview_id": preview_id, "sha256": sha, "document": document}

    def export(self, preview_id, sha256, reviewed):
        preview = self.audit.read("workbench", "report_preview", preview_id)
        if not preview or not reviewed:
            fail("Review the prepared redacted document before exporting.", 409)
        value = preview["value"]
        if (
            value["expires_at"] < self.clock()
            or sha256 != value["sha256"]
            or digest(value["document"]) != sha256
        ):
            fail("The report preview expired or changed. Prepare it again.", 409)
        self._records(value["selections"])
        return {
            "filename": "deepbridge-reviewed-evidence-" + preview_id[:8] + ".json",
            "sha256": sha256,
            "document": value["document"],
        }
