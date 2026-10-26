"""Application map built from observations, not guessed route availability."""

import json
import re
from urllib.parse import parse_qsl, urljoin, urlsplit

from app.target_audit import digest
from app.web_audit.recon import ingest, permitted

FEATURES = {
    "authentication": r"login|sign.?in|password|register|session",
    "objects": r"(?:/\d+(?:/|\s|\?|$)|[?&](?:id|user_id|object_id)=|\{id\})",
    "sharing": r"share|invite|collaborat|permission|member|tenant|workspace|organization",
    "upload": r"upload|multipart|attachment|file",
    "export": r"export|download|report",
    "payments": r"payment|checkout|coupon|billing|refund|subscription|cart",
    "webhook": r"webhook|callback|integration",
    "oauth": r"oauth|openid|saml|sso",
    "passkey": r"webauthn|passkey|credential",
    "graphql": r"graphql",
    "search": r"search|[?&](?:q|query)=",
}
PRIVATE_FIELD = re.compile(
    r"password|token|cookie|secret|authorization|session|csrf|api.?key", re.I
)


def route_template(path):
    return re.sub(r"(?<=/)(?:\d+|[a-f0-9]{8}-[a-f0-9-]{27,}|[a-f0-9]{24,})(?=/|$)", "{id}", path)


def clues(url, fields=(), content_type=""):
    text = url + " " + " ".join(fields) + " " + content_type
    return sorted(name for name, pattern in FEATURES.items() if re.search(pattern, text, re.I))


def observed_json(body):
    if not isinstance(body, str) or len(body) > 1024 * 1024:
        return {}, []
    try:
        value = json.loads(body)
    except (ValueError, RecursionError):
        return {}, []
    fields, objects = {}, []
    pending = [(value, 0)]
    while pending and len(fields) < 100:
        node, depth = pending.pop()
        if depth > 4:
            continue
        if isinstance(node, dict):
            for name, item in list(node.items())[:100]:
                if PRIVATE_FIELD.search(name):
                    continue
                fields[name[:128]] = type(item).__name__
                if re.fullmatch(r"(?:id|\w+_id|\w+Id)", name) and type(item) in {str, int}:
                    if len(str(item)) <= 128:
                        objects.append({"field": name, "value": item})
                if isinstance(item, (dict, list)):
                    pending.append((item, depth + 1))
        elif isinstance(node, list):
            pending.extend((item, depth + 1) for item in node[:20])
    return fields, objects[:50]


def observe(queue, evidence_id, source_sid=None):
    source_sid = source_sid or queue.sid
    run = queue.run()["value"]
    authorized = {entry["session_id"] for entry in run["identities"].values()}
    if source_sid not in authorized:
        from app.target_audit import fail

        fail("Bind this same-origin account before ingesting its evidence.", 403)
    record = queue.audit.evidence(source_sid, evidence_id)
    seen = queue.audit.read(queue.sid, "web_seen", evidence_id)
    if seen:
        return {"already_ingested": True}
    discoveries = ingest(queue, evidence_id, source_sid=source_sid)
    response = record.get("response", {})
    if record.get("operation") == "web_search":
        queue.save("web_seen", evidence_id, 0, {"source_session_id": source_sid})
        return discoveries
    url = urljoin(queue.session.origin + "/", record.get("path", "/"))
    if not permitted(queue.session, url)[0]:
        return {"scope_gap": True}
    method = record.get("method", "GET")
    parts = urlsplit(url)
    fields, objects = observed_json(response.get("body", ""))
    parameters = sorted(
        {name for name, _ in parse_qsl(parts.query) if not PRIVATE_FIELD.search(name)}
    )
    features = clues(url, [*fields, *parameters], response.get("content_type", ""))
    if parameters:
        features = sorted(set(features) | {"inputs"})
    if objects and "objects" not in features:
        features.append("objects")
    identity = (
        "anonymous"
        if record.get("identity") == "anonymous"
        else next(
            (
                name
                for name, item in run["identities"].items()
                if item["session_id"] == source_sid and name != "anonymous"
            ),
            "authenticated_unbound",
        )
    )
    key = digest([parts.netloc, method, route_template(parts.path)])[:32]
    old = queue.audit.read(queue.sid, "web_surface", key)
    previous = old["value"] if old else {}
    observations = previous.get("observations", [])
    observations = [
        *observations[-19:],
        {
            "source_session_id": source_sid,
            "evidence_id": evidence_id,
            "identity": identity,
            "status": response.get("status"),
            "complete": response.get("complete") is not False and not response.get("truncated"),
            "objects": objects,
            "ownership_verified": False,
        },
    ]
    queue.save(
        "web_surface",
        key,
        old["revision"] if old else 0,
        {
            "method": method,
            "route": route_template(parts.path),
            "origin": f"{parts.scheme}://{parts.netloc}",
            "examples": list(dict.fromkeys([*previous.get("examples", []), url]))[-5:],
            "parameters": sorted(set(previous.get("parameters", [])) | set(parameters)),
            "fields": {**previous.get("fields", {}), **fields},
            "features": sorted(set(previous.get("features", [])) | set(features)),
            "observations": observations,
            "existence_verified": False,
            "routing_control_required": True,
        },
    )
    # Forms/API calls are mapped even when they are not safe for automatic replay.
    for asset in queue.audit.records(queue.sid, "web_asset"):
        value = asset["value"]
        if value["in_scope"] and value["kind"] in {"form", "api"}:
            candidate = urlsplit(value["url"])
            stub_id = digest([candidate.netloc, value["method"], route_template(candidate.path)])[
                :32
            ]
            stub = queue.audit.read(queue.sid, "web_surface", stub_id)
            if stub is None:
                queue.save(
                    "web_surface",
                    stub_id,
                    0,
                    {
                        "method": value["method"],
                        "route": route_template(candidate.path),
                        "origin": f"{candidate.scheme}://{candidate.netloc}",
                        "examples": [value["url"]],
                        "parameters": value["fields"],
                        "fields": {},
                        "features": sorted(
                            set(clues(value["url"], value["fields"]))
                            | ({"inputs"} if value["fields"] else set())
                        ),
                        "observations": [],
                        "existence_verified": False,
                        "routing_control_required": True,
                    },
                )
            queue.add(
                "mapping",
                "workflow",
                value["url"],
                details={
                    "method": value["method"],
                    "fields": value["fields"],
                    "features": clues(value["url"], value["fields"]),
                },
            )
    queue.save("web_seen", evidence_id, 0, {"source_session_id": source_sid})
    return {**discoveries, "surface_id": key, "features": features}


def inventory(queue, offset=0):
    surfaces = queue.audit.records(queue.sid, "web_surface")
    assets = queue.audit.records(queue.sid, "web_asset")
    return {
        "surfaces": surfaces[offset : offset + 30],
        "assets": assets[offset : offset + 30],
        "total_surfaces": len(surfaces),
        "total_assets": len(assets),
        "next_offset": offset + 30 if offset + 30 < max(len(surfaces), len(assets)) else None,
        "note": "Observed routes and IDs do not prove existence, ownership or a vulnerability.",
    }
