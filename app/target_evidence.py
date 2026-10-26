"""Faithful, paged evidence views; previews never stand in for complete captures."""

import hashlib
import json
from http.cookies import CookieError, SimpleCookie

from app.target_audit import fail
from app.target_policy import evidence_url, redact

PREVIEW_CHARS = 48000
MAX_PAGE_CHARS = 96000
VIEWS = {
    "record",
    "body",
    "visible_text",
    "html",
    "headers",
    "request",
    "links",
    "forms",
    "scripts",
    "network",
    "network_responses",
}


def cookie_metadata(headers):
    result = []
    for line in headers.get_list("set-cookie"):
        jar = SimpleCookie()
        try:
            jar.load(line)
        except CookieError:
            continue
        for value in jar.values():
            result.append(
                {
                    "name": value.key,
                    "value": "[REDACTED]",
                    **{
                        key: bool(value[key]) if key in {"secure", "httponly"} else value[key]
                        for key in (
                            "domain",
                            "path",
                            "expires",
                            "max-age",
                            "samesite",
                            "secure",
                            "httponly",
                        )
                    },
                }
            )
    return result


def response_headers(headers, secrets):
    """Retain duplicate/custom headers while masking authentication values."""
    result = {}
    for name, value in headers.multi_items():
        sensitive = name.lower() in {"cookie", "set-cookie", "authorization", "proxy-authorization"}
        sensitive |= any(part in name.lower() for part in ("token", "secret", "api-key", "apikey"))
        safe = (
            "[REDACTED]"
            if sensitive
            else (
                evidence_url(value, secrets)
                if name.lower() in {"location", "content-location"}
                else redact(value, secrets)
            )
        )
        if name in result:
            result[name] = (
                [*result[name], safe] if isinstance(result[name], list) else [result[name], safe]
            )
        else:
            result[name] = safe
    return result


def view_text(evidence, view):
    if view not in VIEWS:
        fail("Unknown evidence view.")
    response = evidence.get("response", {})
    if view == "record":
        value = evidence
    elif view == "request":
        value = {
            key: evidence.get(key)
            for key in (
                "origin",
                "path",
                "method",
                "body",
                "request_headers",
                "identity",
                "captured_at",
            )
        }
    else:
        if view not in response:
            fail("This evidence has no such view; inspect the record's available views.", 404)
        value = response[view]
    return (
        value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    )


def evidence_page(evidence, *, view="record", offset=0, limit=PREVIEW_CHARS):
    if offset < 0 or not 1 <= limit <= MAX_PAGE_CHARS:
        fail("Invalid evidence page range.")
    text = view_text(evidence, view)
    if offset > len(text):
        fail("Evidence offset exceeds this view's length.")
    end = min(offset + limit, len(text))
    return {
        "evidence_id": evidence["evidence_id"],
        "sha256": evidence["sha256"],
        "view": view,
        "view_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "offset": offset,
        "text": text[offset:end],
        "total_chars": len(text),
        "next_offset": end if end < len(text) else None,
        "capture_truncated": bool(evidence.get("response", {}).get("truncated")),
        "capture_complete": evidence.get("response", {}).get(
            "complete", not evidence.get("response", {}).get("truncated", False)
        ),
        "decode_lossy": evidence.get("response", {}).get("decode_lossy", False),
        "available_views": [
            "record",
            "request",
            *sorted(VIEWS & evidence.get("response", {}).keys()),
        ],
    }


def evidence_search(evidence, query, *, view="body", offset=0, limit=20):
    if not query or len(query) > 512 or not 1 <= limit <= 50 or offset < 0:
        fail("Provide a literal query and a valid search range.")
    text = view_text(evidence, view)
    if offset > len(text):
        fail("Evidence offset exceeds this view's length.")
    matches, cursor = [], offset
    while len(matches) < limit:
        found = text.find(query, cursor)
        if found < 0:
            break
        start, end = max(0, found - 240), min(len(text), found + len(query) + 240)
        matches.append({"offset": found, "context_offset": start, "text": text[start:end]})
        cursor = found + len(query)
    more = text.find(query, cursor) >= 0
    return {
        "evidence_id": evidence["evidence_id"],
        "sha256": evidence["sha256"],
        "view": view,
        "matches": matches,
        "next_offset": cursor if more else None,
        "total_chars": len(text),
        "capture_truncated": bool(evidence["response"].get("truncated")),
        "capture_complete": evidence["response"].get(
            "complete", not evidence["response"].get("truncated", False)
        ),
        "decode_lossy": evidence["response"].get("decode_lossy", False),
        "note": "Exact excerpts only; a search result does not establish full-file review.",
    }
