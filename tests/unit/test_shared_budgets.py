import asyncio
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest

from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.shared_budgets import DEFAULT_POLICY, SharedBudgets
from app.target_browser import TargetBrowserManager
from tests.fakes import fake_lifespan
from tests.unit.test_target_recovery import signed_in
from tests.unit.test_target_workflow import ResearchTarget
from tests.unit.test_target_workflow import target_server as _target_server

target_server = _target_server


@pytest.fixture
def ledger(tmp_path):
    db = sqlite3.connect(tmp_path / "budgets.sqlite", check_same_thread=False)
    value = SharedBudgets(db)
    yield value
    db.close()


def enable(ledger, origin="https://fixture.invalid", **changes):
    policy = {**DEFAULT_POLICY, "enabled": True, "requests_per_second": 100, **changes}
    return ledger.configure(origin, policy, ledger.snapshot(origin)["revision"])


def test_parent_child_jobs_share_atomic_request_and_spending_limits(ledger):
    enable(
        ledger, requests=20, concurrency=32, estimated_request_microusd=10, spend_limit_microusd=200
    )

    def dispatch(_):
        try:
            token = ledger.reserve("https://fixture.invalid", 65536)
        except GatewayError:
            return False
        ledger.finish(token, 1)
        ledger.finish(token, 1)  # A repeated receipt must not double-charge or refund.
        return True

    with ThreadPoolExecutor(max_workers=8) as jobs:
        results = list(jobs.map(dispatch, range(40)))
    state = ledger.snapshot("https://fixture.invalid")
    assert sum(results) == 20 and state["active"] == 0
    assert state["used"] == {"requests": 20, "download_bytes": 20, "spend_microusd": 200}
    assert state["remaining"]["requests"] == state["remaining"]["spend_microusd"] == 0


def test_inflight_reservations_and_revision_checks_preserve_usage(ledger):
    enable(ledger, concurrency=1, download_bytes=65536, response_reservation_bytes=65536)
    token = ledger.reserve("https://fixture.invalid")
    with pytest.raises(GatewayError, match="concurrency"):
        ledger.reserve("https://fixture.invalid")
    with pytest.raises(GatewayError, match="active"):
        enable(ledger, requests=2000)
    ledger.finish(token, 10)
    with pytest.raises(GatewayError, match="reservation"):
        ledger.reserve("https://fixture.invalid")
    with pytest.raises(GatewayError, match="changed"):
        ledger.configure("https://fixture.invalid", dict(DEFAULT_POLICY), 0)
    assert ledger.snapshot("https://fixture.invalid")["used"]["requests"] == 1


def test_rate_limits_survive_sequential_callers_and_reset_only_after_time(tmp_path):
    db = sqlite3.connect(tmp_path / "budget.sqlite")
    now = [100.0]
    ledger = SharedBudgets(db, clock=lambda: now[0])
    try:
        enable(ledger, requests_per_second=1)
        ledger.finish(ledger.reserve("https://fixture.invalid", 0), 0)
        with pytest.raises(GatewayError, match="rate"):
            ledger.reserve("https://fixture.invalid", 0)
        now[0] += 1.1
        ledger.finish(ledger.reserve("https://fixture.invalid", 0), 0)
        assert ledger.snapshot("https://fixture.invalid")["used"]["requests"] == 2
    finally:
        db.close()


def test_interrupted_transfer_retains_estimated_spend_and_conservative_bytes(tmp_path):
    db = sqlite3.connect(tmp_path / "budget.sqlite")
    try:
        first = SharedBudgets(db)
        enable(first, estimated_request_microusd=20, spend_limit_microusd=100)
        first.reserve("https://fixture.invalid", 65536)
        restored = SharedBudgets(db)
        value = restored.snapshot("https://fixture.invalid")
        assert value["active"] == 0 and value["uncertain_requests"] == 1
        assert value["used"] == {"requests": 1, "download_bytes": 65536, "spend_microusd": 20}
    finally:
        db.close()


def test_measured_browser_overruns_remain_charged_and_block_next_request(ledger):
    enable(ledger, download_bytes=65536, response_reservation_bytes=65536)
    token = ledger.reserve("https://fixture.invalid")
    ledger.finish(token, 65537)
    assert ledger.snapshot("https://fixture.invalid")["overrun_bytes"] == 1
    with pytest.raises(GatewayError, match="download"):
        ledger.reserve("https://fixture.invalid")


async def test_policy_api_requires_auth_and_groups_existing_account_scopes(ledger):
    settings = Settings(_env_file=None, local_api_key="synthetic")
    app = create_app(settings, fake_lifespan(settings))
    session = SimpleNamespace(origin="https://fixture.invalid")
    browser = SimpleNamespace(
        sessions={"a" * 16: session, "b" * 16: session}, session=lambda _: session, budgets=ledger
    )
    async with app.router.lifespan_context(app):
        app.state.target_browser = browser
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            assert (await client.get("/internal/operations/budgets")).status_code == 401
            client.headers["Authorization"] = "Bearer synthetic"
            items = (await client.get("/internal/operations/budgets")).json()["targets"]
            assert len(items) == 1 and items[0]["accounts"] == 2
            body = {
                "target": "a" * 16,
                "revision": 0,
                "policy": {**DEFAULT_POLICY, "enabled": True},
            }
            assert (
                await client.post("/internal/operations/budgets/policy", json=body)
            ).status_code == 200
            assert (
                await client.post("/internal/operations/budgets/policy", json=body)
            ).status_code == 409


@pytest.mark.browser
async def test_two_account_callers_cannot_bypass_one_shared_target_limit(tmp_path, target_server):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        first = (await manager.register(target_server, account_label="first"))["session_id"]
        second = (await manager.register(target_server, account_label="second"))["session_id"]
        enable(manager.budgets, target_server, requests=1)
        before = ResearchTarget.hits["/private"]
        await manager.action(first, "get", "/private", identity="anonymous")
        with pytest.raises(GatewayError) as caught:
            await manager.action(second, "get", "/private", identity="anonymous")
        assert caught.value.kind == "target_budget_exceeded"
        assert caught.value.target_request_dispatched is False
        assert ResearchTarget.hits["/private"] == before + 1
    finally:
        await manager.close()


@pytest.mark.browser
async def test_native_chromium_dispatch_is_metered_without_replaying_requests(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, _session = await signed_in(manager, target_server)
        enable(manager.budgets, target_server, requests=1)
        before = ResearchTarget.hits["/private"]
        result = await manager.action(sid, "get", "/private")
        assert result["status"] == 200 and result["shared_budget"]["used"]["requests"] == 1
        if manager.tasks:
            await asyncio.gather(*manager.tasks)
        with pytest.raises(GatewayError) as caught:
            await manager.action(sid, "get", "/private")
        assert caught.value.kind == "target_budget_exceeded"
        assert ResearchTarget.hits["/private"] == before + 1
        assert manager.budgets.snapshot(target_server)["active"] == 0
    finally:
        await manager.close()
