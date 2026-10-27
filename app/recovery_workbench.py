"""Receipt-oriented recovery. Inspection never dispatches or repeats an action."""

import re

from app.errors import GatewayError


def fail(message):
    raise GatewayError("recovery_conflict", message, 409)


def receipt(manager, target, action):
    value = manager.audit.action_result(target, action)
    if value is None:
        fail("The exact target/action receipt was not found.")
    evidence_id = value.get("result", {}).get("evidence_id")
    can_recheck = False
    if evidence_id:
        row = manager.audit.db.execute(
            "SELECT json_extract(json,'$.method'),json_extract(json,'$.operation') "
            "FROM evidence WHERE target=? AND id=?",
            (target, evidence_id),
        ).fetchone()
        can_recheck = bool(row and tuple(row) == ("GET", "get") and value["state"] == "completed")
    return {
        "target": target,
        "action_id": action,
        "state": value["state"],
        "fingerprint": value["fingerprint"],
        "evidence_id": evidence_id,
        "finished_at": value.get("finished_at"),
        "can_recheck": can_recheck,
        "automatic_replay": False,
        "next_step": "recheck_captured_get"
        if can_recheck
        else "inspect_existing_evidence"
        if value["state"] == "uncertain"
        else "inspect_receipt",
    }


def snapshot(app):
    service = app.state.service
    hybrid = service.hybrid
    checkpoint_error = hybrid.checkpoint_error
    try:
        records = dict(hybrid._read_backing()) if hybrid.checkpoint_path else {}
    except (OSError, ValueError):
        records = {}
        checkpoint_error = True
    records.update({key: vars(value) for key, value in hybrid.data.items()})
    continuity = [
        {
            "session_key": key,
            "confirmed_turns": record["turns"],
            "pending_submission": bool(record.get("pending")),
            "last_confirmed_receipt": bool(record.get("native_tail")),
            "next_step": "inspect_existing_chat"
            if record.get("pending")
            else "open_chat_to_resume",
        }
        for key, record in list(records.items())[-200:]
    ]
    manager = getattr(app.state, "target_browser", None)
    actions = []
    targets = []
    if manager:
        for row in manager.audit.db.execute(
            "SELECT target,id FROM actions ORDER BY rowid DESC LIMIT 100"
        ):
            actions.append(receipt(manager, row["target"], row["id"]))
        for target, session in list(manager.sessions.items())[-100:]:
            targets.append(
                {
                    "id": target,
                    "login_state": session.login_state,
                    "login_id": session.login_id,
                    "manual_login": session.manual,
                    "requires_resume": session.require_resume,
                    "active_action": session.active_action_id,
                    "next_step": "complete_login" if session.manual else "inspect_receipts",
                }
            )
    requests = app.state.activity.snapshot(app)["requests"]
    return {
        "continuity": continuity,
        "actions": actions,
        "targets": targets,
        "interrupted_requests": [
            row for row in requests if row["state"] in {"interrupted", "failed"}
        ],
        "checkpoint_error": checkpoint_error,
        "damaged_checkpoints": len(hybrid.damaged_keys),
        "automatic_replay": False,
    }


async def act(app, operation, target=None, action_id=None, login_id=None, fingerprint=None):
    manager = getattr(app.state, "target_browser", None)
    if operation == "provider_focus":
        workers = app.state.pool.workers
        if not workers:
            fail("The provider browser is unavailable. Start it normally before signing in.")
        await workers[0].page.bring_to_front()
        return {"state": "provider_window_focused", "automatic_replay": False}
    if not manager or not re.fullmatch(r"[a-f0-9]{16}", target or ""):
        fail("Select an existing target session.")
    if operation in {"inspect", "recheck"}:
        if not re.fullmatch(r"[a-f0-9]{32}", action_id or ""):
            fail("Select the exact action receipt.")
        value = receipt(manager, target, action_id)
        if operation == "inspect":
            return value
        if not value["can_recheck"] or fingerprint != value["fingerprint"]:
            fail("Only the inspected, confirmed GET receipt can be rechecked.")
        # Existing scope, identity, login and consequential-GET rules remain authoritative.
        result = await manager.recheck(target, value["evidence_id"])
        return {
            "state": "rechecked",
            "action_id": result["action_id"],
            "evidence_id": result.get("evidence_id"),
            "automatic_replay": False,
        }
    if operation == "complete_login":
        status = manager.login_status(target)
        if not login_id or login_id != status["login_id"] or status["state"] != "pending":
            fail("The login flow changed. Inspect the current state before resuming.")
        result = await manager.resume_login(target, login_id)
        return {
            "state": result["state"],
            "authentication_verified": None,
            "automatic_replay": False,
        }
    fail("Unsupported recovery action. Uncertain submissions are never resent.")
