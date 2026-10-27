from types import SimpleNamespace

import pytest

from app.errors import GatewayError
from app.recovery_workbench import act, receipt
from app.target_audit import AuditStore


def fixture(tmp_path, *, method="GET", operation="get", state="completed"):
    store = AuditStore(tmp_path / "audit")
    target, action = "a" * 16, "b" * 32
    evidence = store.capture(
        target,
        {
            "method": method,
            "operation": operation,
            "path": "/owned",
            "identity": "authenticated",
            "response": {"body": "PRIVATE_PAYLOAD"},
        },
    )
    store.begin_action(target, action, "c" * 64)
    store.finish_action(
        target, action, state, {"result": {"evidence_id": evidence, "secret": "PRIVATE_PAYLOAD"}}
    )
    manager = SimpleNamespace(audit=store)
    return SimpleNamespace(state=SimpleNamespace(target_browser=manager)), target, action


def test_inspection_returns_receipt_without_payload_or_dispatch(tmp_path):
    app, target, action = fixture(tmp_path, state="uncertain")
    try:
        result = receipt(app.state.target_browser, target, action)
        assert result["state"] == "uncertain" and not result["can_recheck"]
        assert "PRIVATE_PAYLOAD" not in str(result)
    finally:
        app.state.target_browser.audit.close()


@pytest.mark.parametrize(
    "state,method,operation",
    [
        ("uncertain", "GET", "get"),
        ("completed", "POST", "request"),
        ("completed", "GET", "request"),
    ],
)
async def test_unsafe_or_uncertain_action_cannot_be_replayed(tmp_path, state, method, operation):
    app, target, action = fixture(tmp_path, method=method, operation=operation, state=state)
    try:
        with pytest.raises(GatewayError):
            await act(app, "recheck", target, action, fingerprint="c" * 64)
    finally:
        app.state.target_browser.audit.close()


async def test_recheck_is_exact_receipt_bound_and_uses_existing_scope_enforcement(tmp_path):
    app, target, action = fixture(tmp_path)
    calls = []

    async def recheck(sid, evidence):
        calls.append((sid, evidence))
        return {"action_id": "d" * 32, "evidence_id": evidence}

    app.state.target_browser.recheck = recheck
    try:
        with pytest.raises(GatewayError):
            await act(app, "recheck", target, action, fingerprint="wrong")
        assert not calls
        result = await act(app, "recheck", target, action, fingerprint="c" * 64)
        assert result["state"] == "rechecked" and len(calls) == 1
    finally:
        app.state.target_browser.audit.close()


async def test_login_confirmation_cannot_resume_a_changed_flow(tmp_path):
    app, target, _action = fixture(tmp_path)
    app.state.target_browser.login_status = lambda _: {"login_id": "d" * 32, "state": "pending"}
    try:
        with pytest.raises(GatewayError, match="changed"):
            await act(app, "complete_login", target, login_id="e" * 32)
    finally:
        app.state.target_browser.audit.close()
