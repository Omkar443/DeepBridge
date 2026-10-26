"""Bounded discovery from captured evidence; discoveries never authorize hosts."""

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

from app.errors import GatewayError
from app.target_audit import digest
from app.target_policy import consequential_get, evidence_url, within_scope

MAX_DISCOVERIES = 500


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.form = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"a", "link", "script", "iframe"}:
            value = attrs.get("href") or attrs.get("src")
            if value:
                self.items.append({"url": value, "kind": "script" if tag == "script" else "link"})
        if tag == "form":
            self.form = {
                "url": attrs.get("action", ""),
                "kind": "form",
                "method": attrs.get("method", "GET").upper(),
                "fields": [],
            }
            self.items.append(self.form)
        if tag in {"input", "select", "textarea"} and self.form and attrs.get("name"):
            if len(self.form["fields"]) < 100:
                self.form["fields"].append(attrs["name"][:128])

    def handle_endtag(self, tag):
        if tag == "form":
            self.form = None


def queries(origin):
    host = urlsplit(origin).hostname
    return [
        f"site:{host} (inurl:api OR inurl:swagger OR inurl:graphql)",
        f"site:{host} (inurl:login OR inurl:account OR inurl:admin)",
        f"site:{host} (filetype:json OR filetype:xml OR filetype:txt)",
        f'site:github.com "{host}" (API OR endpoint)',
        f'site:web.archive.org "{host}"',
    ]


def permitted(session, url, kind="link"):
    parts = urlsplit(url)
    origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
    if parts.username or parts.password or parts.scheme not in {"http", "https"}:
        return False, "unsupported_url"
    if "[REDACTED]" in url:
        return False, "credential_parameter"
    if consequential_get(parts.path + "?" + parts.query):
        return False, "consequential_get_requires_explicit_test"
    if origin == session.origin:
        try:
            return (
                (True, "declared_target")
                if within_scope(parts.path or "/", session.read_paths)
                else (False, "outside_read_paths")
            )
        except GatewayError:
            return False, "ambiguous_path"
    if session.application_access and origin in session.application_origins:
        return True, "approved_application_origin"
    if kind == "script" and origin in session.asset_origins:
        return True, "approved_asset_origin"
    return False, "discovered_host_not_approved"


def extract(record):
    response = record.get("response", {})
    items = []
    raw = response.get("html") or response.get("body") or ""
    raw = raw[: 1024 * 1024]
    parser = Links()
    try:
        parser.feed(raw)
        items.extend(parser.items)
    except (ValueError, RecursionError):
        pass
    for value in response.get("links", [])[:500]:
        items.append({"url": value.get("href", ""), "kind": "link"})
    for value in response.get("scripts", [])[:500]:
        if value.get("src"):
            items.append({"url": value["src"], "kind": "script"})
    for value in response.get("forms", [])[:100]:
        items.append(
            {
                "url": value.get("action", ""),
                "kind": "form",
                "method": value.get("method", "GET").upper(),
                "fields": [f.get("name", "")[:128] for f in value.get("fields", [])[:100]],
            }
        )
    for value in response.get("network", [])[:500]:
        if value.get("url") and not value.get("blocked"):
            items.append(
                {
                    "url": value["url"],
                    "method": value.get("method", "GET"),
                    "kind": "api" if value.get("resource_type") in {"fetch", "xhr"} else "link",
                }
            )
    if "<urlset" in raw or "<sitemapindex" in raw:
        try:
            tree = ElementTree.fromstring(raw)
            items.extend(
                {"url": node.text, "kind": "sitemap"}
                for node in tree.iter()
                if node.tag.rsplit("}", 1)[-1] == "loc" and node.text
            )
        except (ElementTree.ParseError, ValueError):
            pass
    for match in re.finditer(r"(?im)^(?:allow|disallow|sitemap):\s*(\S+)", raw):
        items.append({"url": match[1], "kind": "robots"})
    # Literal routes in shipped code are candidates, never proof the route exists.
    if "javascript" in response.get("content_type", "") or record.get("path", "").split("?")[
        0
    ].endswith(".js"):
        for match in re.finditer(r"""["'`]((?:https?://|/)[^\s"'`<>]{1,1024})["'`]""", raw):
            items.append({"url": match[1], "kind": "script_route"})
    return items[:MAX_DISCOVERIES], len(items) > MAX_DISCOVERIES


def ingest(queue, evidence_id, *, source_sid=None):
    source_sid = source_sid or queue.sid
    record = queue.audit.evidence(source_sid, evidence_id)
    response = record.get("response", {})
    items, limited = extract(record)
    base = urljoin(queue.session.origin + "/", record.get("path", "/"))
    observed = []
    for item in items:
        try:
            url = evidence_url(urljoin(base, item["url"]), queue.session.secret_values)
            parts = urlsplit(url)
            if len(url) > 2048 or parts.scheme not in {"http", "https"}:
                continue
            url = urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))
            allowed, reason = permitted(queue.session, url, item["kind"])
        except (ValueError, TypeError):
            continue
        method = item.get("method", "GET").upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}:
            continue
        key = digest([url, method])[:32]
        old = queue.audit.read(queue.sid, "web_asset", key)
        value = old["value"] if old else {}
        sources = value.get("sources", [])
        reference = {"session_id": source_sid, "evidence_id": evidence_id}
        if reference not in sources:
            sources = [*sources[-19:], reference]
        queue.save(
            "web_asset",
            key,
            old["revision"] if old else 0,
            {
                "url": url,
                "method": method,
                "kind": value.get("kind")
                if value.get("kind") in {"form", "api", "script"}
                else item["kind"],
                "in_scope": allowed,
                "scope_reason": reason,
                "fields": sorted(set(value.get("fields", [])) | set(item.get("fields", [])))[:100],
                "sources": sources,
                "observed_response": value.get("observed_response", False),
            },
        )
        observed.append(key)
        if allowed and method == "GET" and len(queue.tasks()) < 400:
            queue.add("discovery", "http", url, details={"asset_id": key}, priority=40)
    if limited or response.get("truncated") or response.get("complete") is False:
        queue.add("mapping", "manual", base, details={"gap": "discovery_capture_incomplete"})
    return {"assets": len(set(observed)), "limited": limited}


def seed(queue):
    for path in ("/robots.txt", "/sitemap.xml"):
        url = queue.session.origin + path
        if permitted(queue.session, url)[0]:
            queue.add("discovery", "http", url, priority=90)
    for query in queries(queue.session.origin):
        queue.add("discovery", "search", query, priority=20)
