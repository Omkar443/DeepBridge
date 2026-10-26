import json
from types import SimpleNamespace

import httpx
import pytest

from app.errors import GatewayError
from app.target_audit import AuditStore
from app.target_browser import TargetBrowserManager
from app.target_evidence import evidence_page, evidence_search, response_headers
from app.target_policy import evidence_url, redact


def test_redaction_preserves_json_types_business_ids_and_short_cookie_language():
    original = {
        "user_id": 1,
        "locale": "en",
        "role": "owner",
        "permissions": ["read", "write"],
        "password": "hidden-password",
        "access_token": "SECRET_TOKEN",
        "session": 123,
    }
    value = json.loads(redact(json.dumps(original), ["1", "en", "SECRET_TOKEN"]))
    assert value["user_id"] == 1 and value["locale"] == "en"
    assert value["permissions"] == ["read", "write"] and value["role"] == "owner"
    assert value["password"] == value["access_token"] == value["session"] == "[REDACTED]"
    assert redact("Different evidence, invoice 1, owner", ["1", "en"]) == (
        "Different evidence, invoice 1, owner"
    )


def test_redaction_keeps_query_controls_and_masks_encoded_credentials():
    url = "https://target.test/api/invoices?id=42&role=admin&token=SECRET_TOKEN&limit=7#fragment"
    value = evidence_url(url, ["SECRET_TOKEN"])
    assert "id=42&role=admin" in value and "&limit=7" in value
    assert "SECRET_TOKEN" not in value and "fragment" not in value
    assert "code=[REDACTED]" in evidence_url("https://target.test/oauth/callback?code=123&id=42")
    assert "code=COUPON42" in evidence_url("https://target.test/discount?code=COUPON42")
    assert "a%2Bb%3Dsecret" not in redact("value a%2Bb%3Dsecret", ["a+b=secret"])
    assert redact("token=secret&invoice_id=42") == "token=[REDACTED]&invoice_id=42"


def test_html_credential_fields_are_masked_without_losing_business_form_values():
    html = """<form><input name="password" value="TOP_SECRET_PASSWORD">
<input name="csrf_token" value="123"><input name="invoice_id" value="123">
<meta name="csrf-token" content="META_SECRET"><textarea name="password">123</textarea>
<input name="price" value="42.50"></form>"""
    value = redact(html)
    assert "TOP_SECRET_PASSWORD" not in value and "META_SECRET" not in value
    assert '<input name="invoice_id" value="123">' in value
    assert '<input name="price" value="42.50">' in value
    assert '<textarea name="password">[REDACTED]</textarea>' in value


def test_custom_duplicate_headers_cookie_attributes_and_redirect_queries_are_preserved():
    headers = httpx.Headers(
        [
            ("X-Cache", "HIT"),
            ("X-Custom-Proof", "first"),
            ("X-Custom-Proof", "second"),
            ("ETag", '"v42"'),
            ("Allow", "GET, POST"),
            ("X-Auth-Token", "HEADER_SECRET"),
            ("Set-Cookie", "sid=COOKIE_SECRET; HttpOnly; Secure; SameSite=Strict"),
            ("Location", "/invoices?id=42&access_token=SECRET_TOKEN"),
        ]
    )
    value = response_headers(headers, ["SECRET_TOKEN"])
    assert value["x-cache"] == "HIT" and value["etag"] == '"v42"'
    assert value["x-custom-proof"] == ["first", "second"] and value["allow"] == "GET, POST"
    assert "id=42" in value["location"]
    assert all(
        secret not in str(value) for secret in ["HEADER_SECRET", "COOKIE_SECRET", "SECRET_TOKEN"]
    )


def test_exact_evidence_views_reassemble_without_character_loss_and_search_finds_tail(tmp_path):
    store = AuditStore(tmp_path / "audit")
    body = "Original business evidence.\n漢字🙂" * 6000 + "\nDECISIVE_TAIL_42"
    try:
        eid = store.capture(
            "target", {"response": {"body": body, "truncated": False}, "identity": "anonymous"}
        )
        evidence = store.evidence("target", eid)
        offset, parts = 0, []
        while True:
            page = evidence_page(evidence, view="body", offset=offset)
            parts.append(page["text"])
            assert page["sha256"] == evidence["sha256"] and not page["capture_truncated"]
            if page["next_offset"] is None:
                break
            offset = page["next_offset"]
        assert "".join(parts) == body
        found = evidence_search(evidence, "DECISIVE_TAIL_42")
        assert len(found["matches"]) == 1
        assert found["matches"][0]["offset"] == body.index("DECISIVE_TAIL_42")
        with pytest.raises(GatewayError):
            evidence_page(evidence, view="body", offset=len(body) + 1)
        with pytest.raises(GatewayError):
            evidence_page(evidence, view="cookies")
        with pytest.raises(GatewayError):
            evidence_page(evidence, limit=96001)
    finally:
        store.close()


def test_action_receipts_are_durable_and_isolated(tmp_path):
    root = tmp_path / "audit"
    store = AuditStore(root)
    store.begin_action("a", "receipt", "hash")
    assert store.action_result("a", "receipt")["state"] == "running"
    store.finish_action("a", "receipt", "completed", {"result": {"evidence_id": "proof"}})
    store.begin_action("a", "interrupted", "pending-hash")
    store.close()
    reopened = AuditStore(root)
    try:
        assert reopened.action_result("a", "receipt")["result"]["evidence_id"] == "proof"
        assert reopened.action_result("b", "receipt") is None
        assert reopened.action_result("a", "interrupted")["state"] == "uncertain"
    finally:
        reopened.close()


async def test_basic_and_lowercase_bearer_credential_parts_never_reach_evidence(tmp_path):
    class Context:
        async def cookies(self):
            return []

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    session = SimpleNamespace(
        context=Context(),
        research_context=None,
        research_auth_headers={},
        origin_auth_headers={},
        secret_values=[],
        auth_headers={
            "authorization": "basic dXNlcjpwYXNzd29yZA==",
            "x-auth-token": "bearer LOWERCASE_SECRET",
        },
    )
    try:
        text = await manager._sanitize(session, "echo dXNlcjpwYXNzd29yZA== and LOWERCASE_SECRET")
        assert "dXNlcjpwYXNzd29yZA==" not in text and "LOWERCASE_SECRET" not in text
    finally:
        await manager.close()
