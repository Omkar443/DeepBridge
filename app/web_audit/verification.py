"""Independent rechecks and evidence-gated manual assessments."""

from datetime import datetime
from urllib.parse import urlsplit
from uuid import uuid4

from app.target_audit import digest, fail
from app.web_audit.identities import complete_json, pointer, privacy_proof
from app.web_audit.procedures import fetch
from app.web_audit.queue import policy
from app.web_audit.recipes import catalog


def snapshot(queue):
    plan = queue.audit.plan(queue.sid)
    if plan.get("snapshot_id"):
        return plan["snapshot_id"]
    return queue.audit.snapshot(
        queue.sid,
        {
            "sources": {},
            "files": [],
            "scope": policy(queue.session),
            "checks": [
                {
                    "id": "web-object-isolation",
                    "files": [],
                    "routes": [],
                    "permissions": ["anonymous", "authenticated"],
                    "depends_on": [],
                }
            ],
        },
    )["snapshot_id"]


async def verify_object(runner, task):
    queue = runner.queue
    candidate = queue.audit.read(
        queue.sid, "web_candidate", task["value"]["details"]["candidate_id"]
    )
    value = candidate["value"]
    binding = queue.audit.read(queue.sid, "web_object", value["object_id"])["value"]
    accounts = queue.run()["value"]["identities"]
    snapshot_id = snapshot(queue)
    references = []
    for actor in dict.fromkeys([binding["owner"], value["actor"]]):
        if actor == "anonymous":
            continue
        account = accounts[actor]
        eid, source = await fetch(runner, task, account["verification_path"], actor=actor)
        references.append(eid)
        if (
            digest(pointer(complete_json(source), account["subject_pointer"]))
            != account["subject_hash"]
        ):
            fail("Account identity changed during verification.", 409)
    owner_id, owner = await fetch(runner, task, binding["path"], actor=binding["owner"])
    references.append(owner_id)
    owner_json = complete_json(owner)
    positive = (
        binding["marker"] in owner["response"]["body"]
        and privacy_proof(owner_json, binding["privacy_pointer"])
        and digest(pointer(owner_json, binding["owner_pointer"]))
        == accounts[binding["owner"]]["subject_hash"]
    )
    if not positive:
        fail("Private ownership positive control changed; preserve the hypothesis.", 409)
    fresh_id, fresh = await fetch(runner, task, binding["path"], actor=value["actor"])
    references.append(fresh_id)
    response = fresh["response"]
    control = (
        queue.session.origin
        + urlsplit(binding["path"]).path.rsplit("/", 1)[0]
        + "/deepbridge-missing-"
        + uuid4().hex
    )
    control_id, missing = await fetch(runner, task, control, actor=value["actor"])
    references.append(control_id)
    if any(
        r.get("complete") is False or r.get("truncated") for r in (response, missing["response"])
    ):
        return {
            "state": "blocked",
            "reason": "verification_capture_incomplete",
            "evidence_ids": references,
        }
    exposed = 200 <= response.get("status", 0) < 300 and binding["marker"] in response.get(
        "body", ""
    )
    invalid_control = binding["marker"] in missing["response"].get("body", "")
    if not exposed or invalid_control:
        queue.save(
            "web_candidate",
            candidate["id"],
            candidate["revision"],
            {
                **value,
                "state": "rejected" if not exposed else "blocked",
                "counterevidence_ids": references,
            },
        )
        return {
            "state": "reviewed" if not exposed else "blocked",
            "evidence_ids": references,
            "reason": "not_reproduced" if not exposed else "missing_route_control_failed",
        }
    recheck = queue.audit.capture(
        queue.sid,
        {
            **fresh,
            "source_evidence_id": fresh_id,
            "recheck_of": value["positive_evidence_id"],
            "snapshot_id": snapshot_id,
        },
    )
    finding_id = "web-object-" + candidate["id"]
    existing = queue.audit.read(queue.sid, "finding", finding_id)
    finding = queue.audit.finding(
        queue.sid,
        finding_id,
        existing["revision"] if existing else 0,
        {
            "status": "verified",
            "claim": value["claim"],
            "evidence_ids": [value["positive_evidence_id"], recheck],
            "counterevidence_ids": [owner_id, control_id],
            "counterevidence": "Owner subject and private ownership/visibility were revalidated. "
            "The marker was absent from the missing-route control. "
            "This demonstrates only this object read.",
            "impact": "Private content of the bound test object was readable by " + value["actor"],
            "poc": "Use the cited nonowner identity to GET "
            + binding["path"]
            + "; compare owner identity, private visibility, marker and missing-route control.",
            "oracle": {"contains": binding["marker"]},
            "snapshot_id": snapshot_id,
        },
    )
    queue.save(
        "web_candidate",
        candidate["id"],
        candidate["revision"],
        {**value, "state": "verified", "finding_id": finding_id},
    )
    if any(
        c["id"] == "web-object-isolation" for c in queue.audit.plan(queue.sid).get("checks", [])
    ):
        coverage = queue.audit.read(queue.sid, "coverage", "web-object-isolation")
        queue.audit.coverage(
            queue.sid,
            "web-object-isolation",
            coverage["revision"] if coverage else 0,
            {"status": "reviewed", "snapshot_id": snapshot_id, "evidence_ids": [recheck]},
        )
    return {"evidence_ids": [*references, recheck], "finding_id": finding["id"], "verified": True}


def assess(queue, record):
    task = queue.audit.read(queue.sid, "web_task", record.get("task_id", ""))
    if not task or not task["id"].startswith(queue.run()["value"]["run_id"] + ":"):
        fail("Assessment must cite a task in this run.")
    if task["value"]["state"] in {"running", "uncertain", "superseded"}:
        fail("Resolve receipts or use the current task before assessing it.", 409)
    if (
        task["value"]["kind"] == "recipe"
        and catalog()[task["value"]["details"]["recipe_id"]]["runner"] != "manual"
    ):
        fail("Built-in tests cannot be completed through a manual assessment.")
    status = record.get("status")
    if status not in {"reviewed", "not_applicable", "blocked"}:
        fail("Unknown assessment status.")
    assessment = record.get("assessment", {})
    required = {"invariant", "test", "control", "observed", "counterevidence"}
    if not isinstance(assessment, dict) or any(
        not isinstance(assessment.get(k), str) or not 16 <= len(assessment[k]) <= 2000
        for k in required
    ):
        fail("Assessment needs concrete invariant, test, control, observation and counterevidence.")
    ids = record.get("evidence_ids", [])
    if not isinstance(ids, list) or len(ids) > 30 or any(not isinstance(e, str) for e in ids):
        fail("Cite bounded service evidence IDs.")
    if status != "blocked" and len(set(ids)) < (1 if status == "not_applicable" else 2):
        fail("Review needs test/control evidence; inapplicability needs observed evidence.")
    associated = False
    for eid in ids:
        evidence = queue.audit.evidence(queue.sid, eid)
        response = evidence.get("response", {})
        if (
            evidence.get("operation") not in {"get", "page", "request"}
            or type(response.get("status")) is not int
        ):
            fail("Coverage needs actual captured target responses, not search results or notes.")
        if response.get("complete") is False or response.get("truncated"):
            fail("Incomplete capture cannot close a coverage obligation.")
        if (
            datetime.fromisoformat(evidence["captured_at"]).timestamp()
            < queue.run()["value"]["created_at"]
        ):
            fail("Old evidence cannot silently close a new audit.")
        from app.web_audit.surface import route_template

        associated |= route_template(urlsplit(evidence.get("path", "/")).path) == route_template(
            urlsplit(task["value"]["path"]).path
        )
    if status != "blocked" and not associated:
        fail("Assessment evidence must include the task's actual route.")
    return queue.save(
        "web_task",
        task["id"],
        record.get("revision", -1),
        {
            **task["value"],
            "state": status,
            "evidence_ids": ids,
            "assessment": assessment,
            "assurance": "guided_evidence_review",
            "reason": assessment["observed"],
        },
    )
