"""Bind account/object proof from captured responses; labels alone prove nothing."""

import json
import re
from urllib.parse import urlsplit

from app.target_audit import digest, fail
from app.web_audit.recon import permitted
from app.web_audit.surface import PRIVATE_FIELD, route_template


def pointer(value, path):
    if not isinstance(path, str) or not path.startswith("/") or len(path) > 256:
        fail("Provide a bounded JSON pointer to an observed identity/ownership field.")
    for part in path[1:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if PRIVATE_FIELD.search(part):
            fail("Credential fields cannot establish account identity.")
        try:
            value = value[int(part)] if isinstance(value, list) else value[part]
        except (KeyError, IndexError, ValueError, TypeError):
            fail("JSON pointer does not match the captured response.")
    return value


def complete_json(record):
    response = record.get("response", {})
    if (
        record.get("identity") != "authenticated"
        or record.get("operation") != "get"
        or (
            type(response.get("status")) is not int
            or not 200 <= response["status"] < 300
            or response.get("truncated")
            or response.get("complete") is False
        )
    ):
        fail("Account proof requires a complete successful authenticated GET.")
    try:
        return json.loads(response["body"])
    except (KeyError, ValueError, RecursionError):
        fail("Account/ownership proof needs captured JSON; use a manual procedure otherwise.")


def bind_account(queue, browser, record):
    name, sid = record.get("name"), record.get("source_session_id")
    if not isinstance(name, str) or not re.fullmatch(r"account-[a-z0-9-]{1,24}", name):
        fail("Use a stable account-a/account-b or account-role name.")
    target = browser.session(sid)
    if target.origin != queue.session.origin:
        fail("Account profiles must belong to this declared target origin.", 403)
    evidence = queue.audit.evidence(sid, record.get("evidence_id", ""))
    subject = pointer(complete_json(evidence), record.get("subject_pointer"))
    if type(subject) not in {str, int} or not str(subject) or len(str(subject)) > 128:
        fail("A stable scalar account subject is required.")
    run = queue.run()
    identities = run["value"]["identities"]
    if any(
        name != key and item.get("subject_hash") == digest(subject)
        for key, item in identities.items()
    ):
        fail("These profiles identify the same account; isolation testing needs distinct subjects.")
    identities = {
        **identities,
        name: {
            "session_id": sid,
            "verified": True,
            "subject_hash": digest(subject),
            "subject_pointer": record["subject_pointer"],
            "verification_path": evidence["path"],
            "evidence_id": record["evidence_id"],
            "role_verified": False,
        },
    }
    queue.save("web_run", "current", run["revision"], {**run["value"], "identities": identities})
    queue.add("mapping", "render", "/", identity=name, details={"account": name}, priority=100)
    return {"name": name, "account_subject_verified": True, "role_verified": False}


def privacy_proof(value, path):
    observed = pointer(value, path)
    key = path.rsplit("/", 1)[-1]
    return (
        (key == "visibility" and observed == "private")
        or (key in {"is_public", "public"} and observed is False)
        or (key == "private" and observed is True)
    )


def bind_object(queue, record):
    name, owner = record.get("name"), record.get("owner")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name):
        fail("Object binding needs a stable name.")
    actor = queue.run()["value"]["identities"].get(owner)
    if not actor or not actor.get("subject_hash"):
        fail("Bind the owning account with positive account evidence first.")
    source = queue.audit.evidence(actor["session_id"], record.get("evidence_id", ""))
    value = complete_json(source)
    marker = record.get("marker")
    if (
        not isinstance(marker, str)
        or not 12 <= len(marker) <= 256
        or marker not in source["response"]["body"]
        or "[REDACTED]" in marker
    ):
        fail("Use a distinctive noncredential private marker observed in the owned object.")
    if digest(pointer(value, record.get("owner_pointer"))) != actor["subject_hash"]:
        fail("The observed object owner does not match the verified account subject.")
    if not privacy_proof(value, record.get("privacy_pointer")):
        fail(
            "Automatic testing needs server-observed private visibility; otherwise review manually."
        )
    path = source["path"]
    url = path if "://" in path else queue.session.origin + path
    if not permitted(queue.session, url)[0]:
        fail("Owned object is outside this audit's read scope.", 403)
    old = queue.audit.read(queue.sid, "web_object", name)
    return queue.save(
        "web_object",
        name,
        old["revision"] if old else 0,
        {
            "owner": owner,
            "path": path,
            "marker": marker,
            "owner_pointer": record["owner_pointer"],
            "privacy_pointer": record["privacy_pointer"],
            "source_evidence_id": record["evidence_id"],
            "source_session_id": actor["session_id"],
            "route": route_template(urlsplit(url).path),
        },
    )
