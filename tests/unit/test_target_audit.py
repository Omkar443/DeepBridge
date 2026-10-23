import copy

import pytest

from app.errors import GatewayError
from app.target_audit import AuditStore, response_fingerprint


@pytest.fixture
def store(tmp_path):
    result = AuditStore(tmp_path)
    yield result
    result.close()


def manifest(a="a", b="b"):
    return {
        "sources": {"auth.py": a * 64, "list.py": b * 64},
        "checks": [
            {"id": "auth", "files": ["auth.py"], "routes": ["/private"], "permissions": ["user"]},
            {"id": "billing", "depends_on": ["auth"]},
            {"id": "listing", "files": ["list.py"]},
        ],
    }


def evidence(store, target, snapshot_id=None, recheck_of=None, body="observed"):
    return store.capture(
        target,
        {
            "operation": "get",
            "method": "GET",
            "path": "/private",
            "identity": "authenticated",
            "snapshot_id": snapshot_id,
            "response": {"status": 200, "body": body, "truncated": False},
            "recheck_of": recheck_of,
        },
    )


def test_evidence_restart_isolation_integrity_and_revision_conflicts(tmp_path):
    store = AuditStore(tmp_path)
    eid = evidence(store, "target-a")
    original = store.evidence("target-a", eid)
    store.close()
    store = AuditStore(tmp_path)
    try:
        assert store.evidence("target-a", eid) == original
        with pytest.raises(GatewayError):
            store.evidence("target-b", eid)
        store.write("target-a", "finding", "F1", 0, {"claim": "one"})
        with pytest.raises(GatewayError, match="conflict"):
            store.write("target-a", "finding", "F1", 0, {"claim": "lost update"})
        store.db.execute("UPDATE evidence SET json='{}' WHERE id=?", (eid,))
        with pytest.raises(GatewayError, match="integrity"):
            store.evidence("target-a", eid)
    finally:
        store.close()


def test_change_plan_transitive_coverage_reuse_and_unknown_change(store):
    first = store.snapshot("t", manifest())["snapshot_id"]
    eid = evidence(store, "t", first)
    # Incorporate observed application routes in the baseline.
    baseline = store.snapshot("t", manifest())["snapshot_id"]
    eid = evidence(store, "t", baseline)
    for check in ["auth", "billing", "listing"]:
        store.coverage(
            "t", check, 0, {"status": "reviewed", "snapshot_id": baseline, "evidence_ids": [eid]}
        )
    assert store.report("t")["complete"]
    changed = store.snapshot("t", manifest(a="c"))
    checks = {c["id"]: c for c in changed["plan"]["checks"]}
    assert checks["auth"]["required"] and checks["billing"]["required"]
    assert not checks["listing"]["required"] and checks["listing"]["reused"]
    assert changed["plan"]["changed_files"] == ["auth.py"]
    assert not store.report("t")["complete"]
    unknown = manifest(a="c")
    unknown["sources"]["shared.py"] = "d" * 64
    assert all(c["required"] for c in store.snapshot("t", unknown)["plan"]["checks"])


def test_removed_source_mapping_permissions_and_app_response_invalidate(store):
    store.snapshot("t", manifest())
    changed = manifest()
    del changed["sources"]["auth.py"]
    assert "auth" in [
        c["id"] for c in store.snapshot("t", changed)["plan"]["checks"] if c["affected"]
    ]
    changed["checks"][0]["permissions"] = ["admin"]
    assert store.snapshot("t", changed)["plan"]["conservative"]
    evidence(store, "t", body="changed route")
    assert "authenticated:/private" in store.snapshot("t", changed)["plan"]["changed_routes"]


def test_rich_evidence_transport_noise_does_not_invalidate_unchanged_application(store):
    def capture(date, expires, trace, elapsed, body="stable", revision="42"):
        return store.capture(
            "t",
            {
                "operation": "get",
                "method": "GET",
                "path": "/private",
                "identity": "authenticated",
                "response": {
                    "status": 200,
                    "body": body,
                    "elapsed_ms": elapsed,
                    "truncated": False,
                    "headers": {
                        "date": date,
                        "expires": expires,
                        "x-request-id": trace,
                        "server-timing": f"duration={elapsed}",
                        "x-app-revision": revision,
                    },
                },
            },
        )

    capture("Fri, 23 Oct 2026 10:00:00 GMT", "Fri, 23 Oct 2026 11:00:00 GMT", "first", 1)
    baseline = store.snapshot("t", manifest())["snapshot_id"]
    capture("Fri, 23 Oct 2026 10:05:00 GMT", "Fri, 23 Oct 2026 11:05:00 GMT", "second", 999)
    assert store.snapshot("t", manifest())["snapshot_id"] == baseline
    capture(
        "Fri, 23 Oct 2026 10:05:00 GMT",
        "Fri, 23 Oct 2026 11:05:00 GMT",
        "third",
        100,
        revision="43",
    )
    assert "authenticated:/private" in store.snapshot("t", manifest())["plan"]["changed_routes"]


def test_rotated_redacted_credentials_do_not_hide_business_or_cookie_policy_changes():
    first = {
        "status": 200,
        "body_sha256": "original-token",
        "redacted_body_sha256": "same-body",
        "set_cookie_metadata": [{"name": "sid", "secure": True, "httponly": True}],
    }
    rotated = {**first, "body_sha256": "rotated-token", "elapsed_ms": 100}
    assert response_fingerprint(first) == response_fingerprint(rotated)
    assert response_fingerprint(first) != response_fingerprint(
        {**rotated, "redacted_body_sha256": "changed-role"}
    )
    assert response_fingerprint(first) != response_fingerprint(
        {**rotated, "set_cookie_metadata": [{"name": "sid", "secure": False, "httponly": True}]}
    )


@pytest.mark.parametrize(
    "response",
    [
        {"body": "partial", "truncated": True},
        {"body": "lossy", "truncated": False, "complete": False},
    ],
)
def test_incomplete_captures_cannot_close_reviewed_coverage(store, response):
    baseline = store.snapshot("t", manifest())["snapshot_id"]
    eid = store.capture(
        "t",
        {
            "operation": "get",
            "method": "GET",
            "path": "/private",
            "identity": "authenticated",
            "snapshot_id": baseline,
            "response": response,
        },
    )
    with pytest.raises(GatewayError, match="complete captured evidence"):
        store.coverage(
            "t", "auth", 0, {"status": "reviewed", "snapshot_id": baseline, "evidence_ids": [eid]}
        )


def test_finding_gate_requires_fresh_recheck_poc_and_counterevidence(store):
    snap = store.snapshot("t", manifest())["snapshot_id"]
    original = evidence(store, "t", snap)
    value = {
        "claim": "Observable access-control candidate",
        "status": "verified",
        "evidence_ids": [original],
        "counterevidence": "Anonymous control denies access",
        "poc": "GET /private as test user",
        "impact": "Test account sees test record",
        "snapshot_id": snap,
        "oracle": {"status": 200, "contains": "observed"},
    }
    with pytest.raises(GatewayError, match="independent recheck"):
        store.finding("t", "F1", 0, value)
    unrelated = evidence(store, "t", snap)
    value["evidence_ids"].append(unrelated)
    with pytest.raises(GatewayError, match="service-recorded recheck"):
        store.finding("t", "F1", 0, value)
    recheck = evidence(store, "t", snap, recheck_of=original)
    value["evidence_ids"] = [original, recheck]
    result = store.finding("t", "F1", 0, value)
    assert result["value"]["status"] == "verified"
    store.snapshot("t", manifest(a="c"))
    assert store.report("t")["findings"][0]["stale"]
    assert "F1" in store.report("t")["unresolved"]
    value["snapshot_id"] = store.plan("t")["snapshot_id"]
    with pytest.raises(GatewayError, match="current snapshot"):
        store.finding("t", "F1", 1, value)
    value["status"] = "rejected"
    store.finding("t", "F1", 1, value)
    assert not store.report("t")["unresolved"]


def test_coverage_cannot_use_evidence_from_an_old_snapshot(store):
    first = store.snapshot("t", manifest())["snapshot_id"]
    eid = evidence(store, "t", first)
    second = store.snapshot("t", manifest(a="c"))["snapshot_id"]
    with pytest.raises(GatewayError, match="fresh"):
        store.coverage(
            "t", "auth", 0, {"status": "reviewed", "snapshot_id": second, "evidence_ids": [eid]}
        )
    assert not store.report("t")["complete"]


@pytest.mark.parametrize(
    "mutation",
    [
        lambda m: m.update(checks=[]),
        lambda m: m["checks"].append(copy.deepcopy(m["checks"][0])),
        lambda m: m["checks"][0].update(depends_on=["unknown"]),
        lambda m: m["sources"].update({"../secret": "a" * 64}),
        lambda m: m["sources"].update({"bad": "invalid"}),
    ],
)
def test_invalid_change_manifests_fail_closed(store, mutation):
    value = manifest()
    mutation(value)
    with pytest.raises(GatewayError):
        store.snapshot("t", value)
    assert not store.report("t")["complete"]
