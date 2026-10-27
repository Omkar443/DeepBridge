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


def observed_json(body, *, metadata=False):
    limits = []
    locations = []

    def limited(reason, pointer=""):
        limits.append(reason)
        if len(locations) < 20:
            locations.append(
                {
                    "reason": reason,
                    "pointer_prefix": pointer[:200],
                    "pointer_complete": len(pointer) <= 200,
                }
            )

    def result(fields, objects):
        info = {
            "complete": not limits,
            "limits": list(dict.fromkeys(limits)),
            "maximum_nodes": 10000,
            "maximum_fields": 100,
            "maximum_objects": 50,
            "unprocessed_locations": locations,
            "original_available": True,
        }
        return (fields, objects, info) if metadata else (fields, objects)

    if not isinstance(body, str):
        return result({}, [])
    if len(body) > 16 * 1024 * 1024:
        limited("json_character_limit")
        return result({}, [])
    try:
        value = json.loads(body)
    except (ValueError, RecursionError):
        if body.lstrip().startswith(("{", "[")):
            limited("json_parse_incomplete")
        return result({}, [])
    fields, objects = {}, []
    pending = [(value, 0, "")]
    visited = 0
    while pending and visited < 10000:
        node, depth, pointer = pending.pop()
        visited += 1
        if depth > 64:
            limited("json_depth_limit", pointer)
            continue
        if isinstance(node, dict):
            for name, item in node.items():
                location = pointer + "/" + name.replace("~", "~0").replace("/", "~1")
                if PRIVATE_FIELD.search(name):
                    continue
                if (
                    len(name) > 128
                    or name not in fields
                    and len(fields) >= 100
                    or len(json.dumps({**fields, name: type(item).__name__})) > 4096
                ):
                    limited("json_field_limit", location)
                else:
                    fields[name] = type(item).__name__
                if (
                    len(name) <= 128
                    and re.fullmatch(r"(?:id|\w+_id|\w+Id)", name)
                    and type(item) in {str, int}
                ):
                    if len(str(item)) <= 128:
                        clue = {"field": name, "value": item}
                        if len(objects) < 50 and len(json.dumps([*objects, clue])) <= 4096:
                            objects.append(clue)
                        else:
                            limited("json_object_limit", location)
                if isinstance(item, (dict, list)):
                    if len(pending) < 10000:
                        pending.append((item, depth + 1, location))
                    else:
                        limited("json_node_limit", location)
        elif isinstance(node, list):
            room = 10000 - len(pending)
            pending.extend(
                (node[index], depth + 1, pointer + "/" + str(index))
                for index in range(min(len(node), room) - 1, -1, -1)
            )
            if len(node) > room:
                limited("json_node_limit", pointer + "/" + str(room))
    if pending:
        for _, _, pointer in pending[:20]:
            limited("json_node_limit", pointer)
    return result(fields, objects)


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
    fields, objects, extraction = observed_json(response.get("body", ""), metadata=True)
    request_fields, _, request_extraction = observed_json(record.get("body", ""), metadata=True)
    fields = {**request_fields, **fields}
    if not request_extraction["complete"] or record.get("request_body_truncated"):
        from app.web_audit.completeness import record_gap

        record_gap(
            queue,
            evidence_id,
            source_sid,
            url,
            {"kind": "request_body_extraction", **request_extraction},
        )
        extraction["complete"] = False
        extraction["limits"].append("request_body_incomplete")
    if not extraction["complete"]:
        from app.web_audit.completeness import record_gap

        record_gap(queue, evidence_id, source_sid, url, extraction)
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
    merged_fields = dict(previous.get("fields", {}))
    for name, kind in fields.items():
        if len(json.dumps({**merged_fields, name: kind})) > 8192:
            from app.web_audit.completeness import record_gap

            record_gap(queue, evidence_id, source_sid, url, {"kind": "surface_field_budget"})
            extraction["complete"] = False
        else:
            merged_fields[name] = kind
    observations = previous.get("observations", [])
    observations = [
        *[
            {
                **{k: v for k, v in item.items() if k not in {"objects", "extraction"}},
                "objects_in_original_evidence": True,
                "objects_count": len(item.get("objects", []))
                if "objects" in item
                else item.get("objects_count", 0),
            }
            for item in observations[-19:]
        ],
        {
            "source_session_id": source_sid,
            "evidence_id": evidence_id,
            "identity": identity,
            "status": response.get("status"),
            "complete": response.get("complete") is not False and not response.get("truncated"),
            "mapping_complete": extraction["complete"],
            "extraction": extraction,
            "objects": objects,
            "objects_count": len(objects),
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
            "fields": merged_fields,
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
    network_mapped = 0
    for index, network in enumerate(response.get("network_responses", [])[:64]):
        network_url = network.get("url", "")
        if not permitted(queue.session, network_url)[0]:
            continue
        child = queue.audit.capture(
            source_sid,
            {
                "operation": "request",
                "method": network.get("method", "GET"),
                "path": network_url,
                "identity": record.get("identity", "authenticated"),
                "parent_evidence_id": evidence_id,
                "network_response_index": index,
                "body": network.get("request_body", ""),
                "request_body_truncated": network.get("request_body_truncated", False),
                "response": network,
            },
        )
        observe(queue, child, source_sid)
        network_mapped += 1
    if (
        len(response.get("network_responses", [])) > 64
        or response.get("network_truncated")
        or response.get("network_response_limits", {}).get("maximum_reached")
    ):
        from app.web_audit.completeness import record_gap

        record_gap(queue, evidence_id, source_sid, url, {"kind": "network_capture_limit"})
    return {
        **discoveries,
        "surface_id": key,
        "features": features,
        "mapping_complete": extraction["complete"],
        "network_responses_mapped": network_mapped,
    }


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
