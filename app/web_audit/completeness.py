"""Extraction limits are durable coverage obligations, separate from capture."""

from app.errors import GatewayError
from app.target_audit import digest


def record_gap(queue, evidence_id, source_sid, path, details):
    key = digest([queue.run()["value"]["run_id"], source_sid, evidence_id, details])[:32]
    old = queue.audit.read(queue.sid, "web_gap", key)
    if old:
        return old
    task_id = None
    try:
        task_id = queue.add(
            "mapping",
            "manual",
            path,
            details={
                "gap": "extraction_incomplete",
                "evidence_id": evidence_id,
                "source_session_id": source_sid,
                "limits": details,
            },
        )["id"]
    except GatewayError as exc:
        if exc.kind != "audit_capacity":
            raise
    return queue.save(
        "web_gap",
        key,
        0,
        {
            "state": "extraction_incomplete",
            "path": path,
            "task_id": task_id,
            "source_session_id": source_sid,
            "evidence_id": evidence_id,
            "limits": details,
            "reason": "Original evidence is available; unprocessed ranges require explicit review.",
        },
    )
