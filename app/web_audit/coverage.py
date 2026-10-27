"""Coverage denominator comes from discovered surfaces and actual capabilities."""

from collections import Counter

from app.target_audit import digest, fail
from app.web_audit.queue import TERMINAL, policy
from app.web_audit.recipes import compile_plan


def report(queue, offset=0):
    plan = compile_plan(queue)
    tasks = queue.tasks()
    required = set(plan["required_task_ids"])
    gaps = list(plan.get("capacity_gaps", []))
    for row in queue.audit.records(queue.sid, "web_gap"):
        task = queue.audit.read(queue.sid, "web_task", row["value"].get("task_id") or "")
        if (
            not task
            or task["value"].get("assurance") != "guided_evidence_review"
            or task["value"]["state"] != "reviewed"
        ):
            gaps.append({"gap_id": row["id"], **row["value"]})
    run = queue.run()["value"]
    required_accounts = {"anonymous": 0, "authenticated": 1, "multi-account": 2}.get(
        run.get("mode", "multi-account"), 2
    )
    account_count = sum(bool(item.get("subject_hash")) for item in run["identities"].values())
    if account_count < required_accounts:
        gaps.append(
            {
                "state": "identity_prerequisite",
                "reason": "requested_account_coverage_missing",
                "required_accounts": required_accounts,
                "bound_accounts": account_count,
            }
        )
    if queue.run()["value"]["scope_hash"] != digest(policy(queue.session)):
        gaps.append({"state": "scope_changed", "reason": "rescope_and_reassess_required"})
    for task in tasks:
        value = task["value"]
        if (
            value["kind"] == "recipe"
            and task["id"] not in required
            and value["state"] not in {"uncertain", "running"}
        ):
            continue
        if value["state"] not in TERMINAL:
            gaps.append(
                {
                    "task_id": task["id"],
                    "phase": value["phase"],
                    "state": value["state"],
                    "path": value["path"],
                    "reason": value.get("reason", "not_tested"),
                    "procedure": value.get("details", {}),
                }
            )
    assets = queue.audit.records(queue.sid, "web_asset")
    surfaces = queue.audit.records(queue.sid, "web_surface")
    observed = {u for s in surfaces for u in s["value"]["examples"]}
    unmapped = [r for r in assets if r["value"]["in_scope"] and r["value"]["url"] not in observed]
    for row in unmapped:
        gaps.append(
            {
                "asset_id": row["id"],
                "state": "unmapped",
                "path": row["value"]["url"],
                "reason": "discovered_surface_not_observed",
            }
        )
    candidates = queue.audit.records(queue.sid, "web_candidate")
    unresolved = [r for r in candidates if r["value"]["state"] not in {"verified", "rejected"}]
    findings = queue.audit.records(queue.sid, "finding")
    unresolved_findings = [
        r["id"] for r in findings if r["value"].get("status") not in {"verified", "rejected"}
    ]
    for check in queue.audit.plan(queue.sid).get("checks", []):
        if check.get("required"):
            gaps.append(
                {
                    "state": "declared_check",
                    "check_id": check["id"],
                    "reason": "existing_audit_check_not_reviewed",
                }
            )
    current_snapshot = queue.audit.plan(queue.sid).get("snapshot_id")
    stale = [
        r["id"]
        for r in findings
        if r["value"].get("status") == "verified"
        and r["value"].get("snapshot_id") != current_snapshot
    ]
    in_scope_assets = sum(r["value"]["in_scope"] for r in assets)
    return {
        "run_id": queue.run()["value"]["run_id"],
        "complete": bool(surfaces)
        and bool(required)
        and not gaps
        and not unresolved
        and not stale
        and not unresolved_findings,
        "coverage_basis": "observed_application_map",
        "required_checks": len(required) + len(plan.get("capacity_gaps", [])),
        "task_counts": dict(Counter(r["value"]["state"] for r in tasks)),
        "surface_count": len(surfaces),
        "in_scope_assets": in_scope_assets,
        "excluded_discovered_assets": len(assets) - in_scope_assets,
        "gaps": gaps[offset : offset + 30],
        "total_gaps": len(gaps),
        "findings": findings[offset : offset + 30],
        "unresolved_candidates": len(unresolved),
        "unresolved_findings": unresolved_findings,
        "stale_findings": stale,
        "next_offset": offset + 30 if offset + 30 < max(len(gaps), len(findings)) else None,
        "assurance": dict(
            Counter(
                r["value"].get("assurance", "builtin_or_unreviewed")
                for r in tasks
                if r["id"] in required
            )
        ),
        "limits": "Coverage applies only to discovered surfaces and recorded procedures. "
        "It does not prove absence of vulnerabilities or undiscovered functionality.",
    }


def extend(queue, additions):
    queue.ensure_scope()
    run = queue.run()
    maximum = {"request_budget": 5000, "query_budget": 40, "page_budget": 250, "seconds": 86400}
    budgets = dict(run["value"]["budgets"])
    if not additions or set(additions) - set(maximum):
        fail("Extend only existing audit budget names.")
    for name, amount in additions.items():
        if type(amount) is not int or amount < 1 or budgets[name] + amount > maximum[name]:
            fail("Budget extension exceeds the configured bounds.")
        budgets[name] += amount
    queue.save("web_run", "current", run["revision"], {**run["value"], "budgets": budgets})
    for task in queue.tasks():
        if (
            task["value"].get("reason") == "audit_budget"
            and task["value"]["state"] == "blocked"
            and not task["value"].get("dispatches")
        ):
            receipt = queue.audit.action_result(queue.sid, task["value"].get("token", ""))
            if receipt is None:
                queue.save(
                    "web_task", task["id"], task["revision"], {**task["value"], "state": "queued"}
                )
    return queue.status()
