"""Small evidence-producing runners; context-dependent tests remain explicit procedures."""

from urllib.parse import urlsplit
from uuid import uuid4

from app.errors import GatewayError
from app.target_audit import digest, fail
from app.web_audit.identities import complete_json, pointer, privacy_proof
from app.web_audit.recipes import catalog
from app.web_audit.recon import permitted
from app.web_audit.surface import observe


async def fetch(runner, task, path, *, actor="anonymous", sid=None):
    queue = runner.queue
    identities = queue.run()["value"]["identities"]
    binding = identities.get(actor)
    if not binding:
        raise GatewayError("audit_identity_required", "Bind this owned account first.", 409)
    sid = sid or binding["session_id"]
    url = path if "://" in path else queue.session.origin + path
    if not permitted(queue.session, url)[0]:
        raise GatewayError(
            "audit_scope_blocked", "Request is outside the declared read scope.", 403
        )
    queue.consume("request_budget")
    await queue.pace()
    current = queue.audit.read(queue.sid, "web_task", task["id"])
    dispatches = current["value"].get("dispatches", [])
    action_id = digest([task["value"]["token"], sid, path, actor, len(dispatches)])[:32]
    queue.save(
        "web_task",
        task["id"],
        current["revision"],
        {
            **current["value"],
            "dispatches": [*dispatches, {"session_id": sid, "action_id": action_id}],
        },
    )
    response = await runner.browser.action(
        sid,
        "get",
        path,
        identity="anonymous" if actor == "anonymous" else "authenticated",
        action_id=action_id,
    )
    if not response.get("evidence_id"):
        raise GatewayError("audit_receipt_unresolved", "Inspect child request receipts.", 409)
    source = queue.audit.evidence(sid, response["evidence_id"])
    if sid == queue.sid:
        eid = response["evidence_id"]
    else:
        # Mirror only service-captured redacted evidence; retain account provenance.
        eid = queue.audit.capture(
            queue.sid,
            {
                **source,
                "source_session_id": sid,
                "source_evidence_id": response["evidence_id"],
                "identity": actor,
            },
        )
    return eid, source


async def run_recipe(runner, task):
    queue, value = runner.queue, task["value"]
    recipe = catalog()[value["details"]["recipe_id"]]
    surface = queue.audit.read(queue.sid, "web_surface", value["details"]["surface_id"])["value"]
    if surface["method"] != "GET":
        return {
            "state": "needs_analysis",
            "reason": "method_specific_workflow_required",
            "procedure": recipe,
            "method": surface["method"],
        }
    if recipe["runner"] == "manual":
        return {
            "state": "needs_analysis",
            "reason": "guided_procedure_required",
            "procedure": recipe,
        }
    if recipe["runner"] == "object-access":
        return await object_matrix(runner, task)
    eid, baseline = await fetch(runner, task, value["path"])
    observe(queue, eid)
    response = baseline["response"]
    if recipe["runner"] == "headers":
        keys = {key.lower() for key in response.get("headers", {})}
        return {
            "evidence_ids": [eid],
            "observed_headers": sorted(
                keys
                & {
                    "content-security-policy",
                    "x-frame-options",
                    "x-content-type-options",
                    "cache-control",
                    "access-control-allow-origin",
                }
            ),
            "finding_created": False,
        }
    prefix = urlsplit(value["path"]).path.rsplit("/", 1)[0]
    control = queue.session.origin + prefix + "/deepbridge-missing-" + uuid4().hex
    control_id, missing = await fetch(runner, task, control)
    other = missing["response"]
    complete = all(
        r.get("complete") is not False and not r.get("truncated") for r in (response, other)
    )
    same = response.get("status") == other.get("status") and response.get("body") == other.get(
        "body"
    )
    return {
        "state": "blocked" if not complete or same else "reviewed",
        "reason": "routing_ambiguous_or_incomplete" if not complete or same else "",
        "evidence_ids": [eid, control_id],
        "missing_route_equivalent": same,
        "finding_created": False,
    }


async def object_matrix(runner, task):
    queue = runner.queue
    identities = queue.run()["value"]["identities"]
    accounts = [name for name in identities if name != "anonymous"]
    if len(accounts) < 2:
        return {"state": "blocked", "reason": "two_verified_owned_accounts_required"}
    surface = queue.audit.read(queue.sid, "web_surface", task["value"]["details"]["surface_id"])[
        "value"
    ]
    objects = [
        row
        for row in queue.audit.records(queue.sid, "web_object")
        if row["value"]["route"] == surface["route"]
    ]
    if not objects:
        return {"state": "blocked", "reason": "owned_private_object_binding_required"}
    references, candidates = [], []
    offset = task["value"]["details"].get("object_offset", 0)
    selected = objects[offset : offset + 3]
    for obj in selected:
        binding = obj["value"]
        owner = binding["owner"]
        other = next(name for name in accounts if name != owner)
        # Revalidate both account subjects against current browser sessions.
        for actor in (owner, other):
            account = identities[actor]
            proof_id, proof = await fetch(runner, task, account["verification_path"], actor=actor)
            references.append(proof_id)
            if (
                digest(pointer(complete_json(proof), account["subject_pointer"]))
                != account["subject_hash"]
            ):
                raise GatewayError(
                    "audit_identity_changed", "Account changed; rebind it before testing.", 409
                )
        baseline_id, baseline = await fetch(runner, task, binding["path"], actor=owner)
        references.append(baseline_id)
        body = complete_json(baseline)
        if (
            binding["marker"] not in baseline["response"]["body"]
            or not privacy_proof(body, binding["privacy_pointer"])
            or digest(pointer(body, binding["owner_pointer"])) != identities[owner]["subject_hash"]
        ):
            fail("Owned/private object positive control changed; rebind before testing.", 409)
        for actor in ("anonymous", other):
            eid, observation = await fetch(runner, task, binding["path"], actor=actor)
            references.append(eid)
            response = observation["response"]
            if response.get("complete") is False or response.get("truncated"):
                return {
                    "state": "blocked",
                    "reason": "identity_comparison_incomplete",
                    "evidence_ids": references,
                }
            if 200 <= response.get("status", 0) < 300 and binding["marker"] in response.get(
                "body", ""
            ):
                key = digest([obj["id"], actor, binding["path"]])[:32]
                old = queue.audit.read(queue.sid, "web_candidate", key)
                queue.save(
                    "web_candidate",
                    key,
                    old["revision"] if old else 0,
                    {
                        "state": "hypothesis",
                        "object_id": obj["id"],
                        "actor": actor,
                        "positive_evidence_id": eid,
                        "owner_evidence_id": baseline_id,
                        "task_id": task["id"],
                        "path": binding["path"],
                        "claim": "A private owned object marker was readable by a nonowner.",
                    },
                )
                queue.add(
                    "verification", "verify-object", binding["path"], details={"candidate_id": key}
                )
                candidates.append(key)
    next_task = None
    remaining = max(0, len(objects) - offset - len(selected))
    if remaining:
        next_task = queue.add(
            "testing",
            "object-matrix",
            task["value"]["path"],
            details={
                **task["value"]["details"],
                "object_offset": offset + len(selected),
                "parent_task_id": task["value"]["details"].get("parent_task_id", task["id"]),
            },
        )["id"]
    return {
        "evidence_ids": references,
        "candidate_ids": candidates,
        "finding_created": False,
        "identity_matrix_executed": True,
        "identity_matrix_complete": not remaining,
        "tested_bindings": [row["id"] for row in selected],
        "remaining_bindings": remaining,
        "next_task_id": next_task,
    }
