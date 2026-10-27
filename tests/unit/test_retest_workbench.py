import json
from types import SimpleNamespace

import httpx
import pytest

from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.retest_workbench import RetestWorkbench, scrub
from app.target_audit import AuditStore
from tests.fakes import fake_lifespan

SID = "a" * 16
OTHER = "b" * 16


@pytest.mark.parametrize(
    "note",
    [
        '{"access_token":"SYNTHETIC_ACCESS", "password":"SYNTHETIC_PASS with spaces"}',
        "{'refresh_token': 'SYNTHETIC_REFRESH', 'client_secret':'SYNTHETIC_CLIENT'}",
        'Authorization: "Bearer SYNTHETIC_AUTH with space"',
        'api-key=SYNTHETIC_API; Cookie: "session=SYNTHETIC_COOKIE; more=value"',
        '{"password":"SYNTHETIC_ESCAPED\\"still_secret"}',
    ],
)
def test_common_copied_credential_assignments_are_removed_from_review_notes(note):
    assert "SYNTHETIC_" not in scrub(note)


def test_redaction_keeps_nonsecret_review_context():
    assert (
        scrub("Status 403 verified for the private object.")
        == "Status 403 verified for the private object."
    )


@pytest.fixture
def audit(tmp_path):
    store = AuditStore(tmp_path / "audit")
    yield store
    store.close()


def snapshot(audit, sid=SID, tag="first", scope=None):
    return audit.snapshot(
        sid,
        {
            "sources": {"app.py": tag[0] * 64},
            "checks": [{"id": "auth"}],
            "scope": scope or {"origin": "https://fixture.invalid"},
        },
    )["snapshot_id"]


def capture(audit, snap, sid=SID, body="baseline", identity="anonymous", **response):
    return {
        "target": sid,
        "id": audit.capture(
            sid,
            {
                "operation": "get",
                "method": "GET",
                "path": "/private",
                "origin": "https://fixture.invalid",
                "identity": identity,
                "snapshot_id": snap,
                "response": {
                    "status": 200,
                    "body": body,
                    "complete": True,
                    "truncated": False,
                    **response,
                },
            },
        ),
    }


def pair(audit):
    before = capture(audit, snapshot(audit, tag="a"))
    after = capture(audit, snapshot(audit, tag="b"), body="denied", status=403)
    return before, after


def test_review_needs_evidence_conditions_and_report_needs_hash_bound_review(audit):
    work = RetestWorkbench(audit)
    before, after = pair(audit)
    result = work.compare(before, after)
    assert result["comparable"] and result["changed"] and "fixed" in result["allowed_outcomes"]
    with pytest.raises(GatewayError, match="Confirm"):
        work.review(before, after, "retest", "fixed", "Verified denial", False)
    reviewed = work.review(
        before, after, "retest", "fixed", "Token=secret email user@example.com client Acme", True
    )
    selection = [{"target": SID, "id": reviewed["id"], "revision": 1}]
    preview = work.prepare(selection, ["Acme"])
    encoded = json.dumps(preview["document"])
    assert "secret" not in encoded and "user@example" not in encoded and "Acme" not in encoded
    assert (
        "fixture.invalid" not in encoded and "/private" not in encoded and "denied" not in encoded
    )
    with pytest.raises(GatewayError, match="Review"):
        work.export(preview["preview_id"], preview["sha256"], False)
    assert (
        work.export(preview["preview_id"], preview["sha256"], True)["document"]
        == preview["document"]
    )
    snapshot(audit, tag="c")
    assert not work.catalog()["reviews"][0]["current"]
    with pytest.raises(GatewayError, match="snapshot"):
        work.export(preview["preview_id"], preview["sha256"], True)


@pytest.mark.parametrize(
    "response", [{"complete": False}, {"truncated": True}, {"decode_lossy": True}, {"status": 503}]
)
def test_incomplete_observations_never_support_fixed(audit, response):
    snap = snapshot(audit, tag="a")
    before, after = capture(audit, snap), capture(audit, snap, **response)
    assert RetestWorkbench(audit).compare(before, after)["allowed_outcomes"] == [
        "blocked",
        "incomparable",
    ]


def test_labels_do_not_prove_accounts_and_cross_identity_cannot_claim_fix(audit):
    snap = snapshot(audit, tag="a")
    other_snap = snapshot(audit, OTHER, tag="a")
    before = capture(audit, snap, identity="authenticated")
    after = capture(audit, other_snap, OTHER, identity="authenticated", body="denied", status=403)
    work = RetestWorkbench(audit)
    assert not work.compare(before, after)["comparable"]
    before["proof"] = capture(audit, snap, identity="authenticated", body='{"id":"account-a"}')[
        "id"
    ]
    before["pointer"] = "/id"
    after["proof"] = capture(
        audit, other_snap, OTHER, identity="authenticated", body='{"id":"account-b"}'
    )["id"]
    after["pointer"] = "/id"
    assert not work.compare(before, after)["comparable"]
    comparison = work.compare(before, after, "identity_comparison")
    assert comparison["comparable"] and "fixed" not in comparison["allowed_outcomes"]


def test_changed_request_inputs_cannot_be_reviewed_as_a_fix(audit):
    before, after = pair(audit)
    # Import a separately captured POST with a different input, not a genuine retest.
    values = []
    for ref, body in ((before, '{"object":1}'), (after, '{"object":2}')):
        old = audit.evidence(ref["target"], ref["id"])
        values.append(
            {"target": SID, "id": audit.capture(SID, {**old, "method": "POST", "body": body})}
        )
    result = RetestWorkbench(audit).compare(*values)
    assert not result["comparable"] and "fixed" not in result["allowed_outcomes"]
    assert "Captured request bodies differ." in result["reasons"]


@pytest.mark.parametrize(
    "changed",
    [
        {"User-Agent": "different-client"},
        {"Content-Type": "text/plain"},
        {"Origin": "https://other.invalid"},
    ],
)
def test_changed_captured_headers_cannot_support_a_fixed_review(audit, changed):
    before, after = pair(audit)
    refs = []
    for ref, headers in (
        (before, {"User-Agent": "normal", "Content-Type": "application/json"}),
        (after, {"User-Agent": "normal", "Content-Type": "application/json", **changed}),
    ):
        record = audit.evidence(ref["target"], ref["id"])
        refs.append(
            {"target": SID, "id": audit.capture(SID, {**record, "request_headers": headers})}
        )
    work = RetestWorkbench(audit)
    result = work.compare(*refs)
    assert not result["comparable"] and "fixed" not in result["allowed_outcomes"]
    with pytest.raises(GatewayError):
        work.review(*refs, "retest", "fixed", "Unexpected client denial", True)


def test_header_case_differences_do_not_change_request_semantics(audit):
    before, after = pair(audit)
    refs = []
    for ref, headers in ((before, {"User-Agent": "normal"}), (after, {"user-agent": "normal"})):
        record = audit.evidence(ref["target"], ref["id"])
        refs.append(
            {"target": SID, "id": audit.capture(SID, {**record, "request_headers": headers})}
        )
    assert RetestWorkbench(audit).compare(*refs)["comparable"]


def test_integrity_conflicts_and_expired_preview_refuse_export(audit):
    work = RetestWorkbench(audit, clock=lambda: 10)
    before, after = pair(audit)
    record = work.review(before, after, "retest", "fixed", "Expected denial observed.", True)
    preview = work.prepare([{"target": SID, "id": record["id"], "revision": 1}], [])
    with pytest.raises(GatewayError, match="expired"):
        RetestWorkbench(audit, clock=lambda: 1000).export(
            preview["preview_id"], preview["sha256"], True
        )
    with audit.db:
        audit.db.execute(
            "UPDATE evidence SET json=replace(json,'denied','forged') WHERE id=?", (after["id"],)
        )
    with pytest.raises(GatewayError, match="integrity"):
        work.export(preview["preview_id"], preview["sha256"], True)


def test_checkpoint_preserves_source_mapping_and_invalidates_current_review(audit):
    before, after = pair(audit)
    work = RetestWorkbench(audit)
    record = work.review(before, after, "retest", "fixed", "Verified relevant denial.", True)
    session = SimpleNamespace(
        origin="https://fixture.invalid",
        read_paths=["/"],
        application_origins=set(),
        asset_origins=set(),
        application_access="read",
        write_paths=[],
        write_methods=[],
    )
    checkpoint = work.checkpoint(SID, session)
    assert checkpoint["snapshot_id"] != record["value"]["snapshots"][1]
    saved = audit.read(SID, "snapshot", checkpoint["snapshot_id"])["value"]
    assert saved["sources"] == {"app.py": "b" * 64} and saved["checks"] == [{"id": "auth"}]


async def test_retest_routes_authenticate_and_never_dispatch(audit):
    settings = Settings(_env_file=None, local_api_key="synthetic")
    app = create_app(settings, fake_lifespan(settings))
    before, after = pair(audit)
    async with app.router.lifespan_context(app):
        app.state.target_browser = SimpleNamespace(audit=audit, sessions={})
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            assert (await client.get("/internal/operations/retest")).status_code == 401
            client.headers["Authorization"] = "Bearer synthetic"
            assert len((await client.get("/internal/operations/retest")).json()["evidence"]) == 2
            result = await client.post(
                "/internal/operations/retest/compare", json={"before": before, "after": after}
            )
            assert result.status_code == 200 and result.json()["comparable"]
