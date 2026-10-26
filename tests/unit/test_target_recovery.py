import asyncio

import pytest
from playwright.async_api import Error as BrowserError

from app.errors import GatewayError
from app.target_browser import TargetBrowserManager
from tests.unit.test_target_workflow import ResearchTarget
from tests.unit.test_target_workflow import target_server as _target_server

target_server = _target_server
pytestmark = pytest.mark.browser


async def signed_in(manager, origin):
    sid = (await manager.register(origin))["session_id"]
    session = manager.session(sid)
    await session.page.locator("input[name=user]").fill("synthetic-researcher")
    await session.page.get_by_role("button", name="Log in").click()
    await session.page.wait_for_url(origin + "/private")
    assert (await manager.action(sid, "get", "/private"))["status"] == 200
    return sid, session


@pytest.mark.parametrize("close_context", [False, True])
async def test_anonymous_http_survives_closed_tab_or_context_without_browser_dependency(
    tmp_path, target_server, close_context
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server, require_resume=True))["session_id"]
        session = manager.session(sid)
        if close_context:
            await session.context.close()
        else:
            await (
                session.context.new_page()
            )  # Keep the browser alive after closing its working tab.
            await session.page.close()
        path = "/login?ret=javascript%3Aalert(1)"
        before = ResearchTarget.hits[path]
        result = await manager.action(sid, "get", path, identity="anonymous", action_id="a" * 32)
        assert result["request_authentication"]["identity"] == "anonymous"
        assert result["request_authentication"]["cookie_names"] == []
        assert ResearchTarget.hits[path] == before + 1
        assert session.page.is_closed() and session.recovery_attempts == 0
        assert (
            await manager.action(sid, "get", path, identity="anonymous", action_id="a" * 32)
            == result
        )
        assert ResearchTarget.hits[path] == before + 1
    finally:
        await manager.close()


async def test_closed_authenticated_tab_reopens_without_losing_cookies_or_replaying_get(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, target_server)
        context, old = session.context, session.page
        await context.new_page()
        await old.close()
        before = ResearchTarget.hits["/private"]
        result = await manager.action(sid, "get", "/private")
        assert result["status"] == 200 and "RESEARCH_SESSION_SECRET" not in str(result)
        assert session.context is context and session.page is not old
        assert session.last_recovery == "reopened_tab" and session.recovery_attempts == 1
        assert ResearchTarget.hits["/private"] == before + 1
        assert session.armed and not session.manual
    finally:
        await manager.close()


async def test_existing_scoped_tab_is_adopted_and_concurrent_status_repairs_only_once(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, target_server)
        replacement = await session.context.new_page()
        await replacement.goto(target_server + "/private")
        await session.page.close()
        results = await asyncio.gather(*(manager.action(sid, "status") for _ in range(3)))
        assert all(result["opened"] for result in results)
        assert session.page is replacement and session.recovery_attempts == 1
        assert session.last_recovery == "adopted_tab"
    finally:
        await manager.close()


async def test_dead_profile_rebuild_preserves_scope_and_requires_current_human_readiness(
    tmp_path, target_server
):
    async def approve(_):
        return True

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, reviewer=approve)
    try:
        sid = (
            await manager.register(
                target_server,
                read_paths=("/private",),
                write_paths=("/write",),
                write_methods=("POST",),
            )
        )["session_id"]
        session = manager.session(sid)
        context = session.context
        session.auth_headers["authorization"] = "Bearer OLD_SECRET_VALUE"
        proposal = await manager.propose(sid, "/write", "POST", "{}")
        await asyncio.gather(*manager.tasks)
        await context.close()
        status = await manager.action(sid, "status")
        assert session is manager.session(sid) and session.context is not context
        assert status["read_paths"] == ("/private",) and status["write_paths"] == ("/write",)
        assert status["resume_required"] and status["login_state"] == "recovery_required"
        assert session.last_recovery == "reopened_profile" and not session.auth_headers
        assert "OLD_SECRET_VALUE" in session.secret_values
        assert not session.proposals
        before = ResearchTarget.hits["/private"]
        with pytest.raises(GatewayError) as caught:
            await manager.action(sid, "get", "/private", action_id="b" * 32)
        assert caught.value.kind == "login_required"
        assert ResearchTarget.hits["/private"] == before
        assert manager.audit.action_result(sid, "b" * 32)["target_request_dispatched"] is False
        await manager.resume_login(sid, status["login_id"])
        with pytest.raises(GatewayError) as denied:
            await manager.action(sid, "request", "/write", "POST", "{}", proposal["approval_id"])
        assert denied.value.status == 403 and ResearchTarget.hits["/write"] == 0
    finally:
        await manager.close()


async def test_lost_pending_login_tab_is_restored_without_replacing_human_wait(
    tmp_path, target_server
):
    async def pending(_):
        await asyncio.Event().wait()

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, login_reviewer=pending)
    try:
        sid = (await manager.register(target_server, require_resume=True))["session_id"]
        login = await manager.begin_login(sid)
        session = manager.session(sid)
        await session.context.new_page()
        await session.page.close()
        restored = await manager.wait_login(sid, login["login_id"], wait_seconds=0)
        assert restored["state"] == "pending" and restored["login_id"] == login["login_id"]
        assert await session.page.locator("input[name=user]").count() == 1
    finally:
        await manager.close()


async def test_pending_login_recovers_closed_profile_and_replaces_its_wait_locator(
    tmp_path, target_server
):
    async def pending(_):
        await asyncio.Event().wait()

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, login_reviewer=pending)
    try:
        sid = (await manager.register(target_server, require_resume=True))["session_id"]
        login = await manager.begin_login(sid)
        await manager.session(sid).context.close()
        restored = await manager.wait_login(sid, login["login_id"], wait_seconds=0)
        assert restored["state"] == "pending" and restored["login_id"] != login["login_id"]
        assert await manager.session(sid).page.locator("input[name=user]").count() == 1
    finally:
        await manager.close()


async def test_close_during_preparation_repairs_before_one_target_dispatch(
    tmp_path, target_server, monkeypatch
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server))["session_id"]
        session = manager.session(sid)
        original = manager._ensure_research
        calls = 0

        async def closed(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                await original(*args, **kwargs)
                await session.research_context.close()
                raise BrowserError("Target page, context or browser has been closed")
            return await original(*args, **kwargs)

        monkeypatch.setattr(manager, "_ensure_research", closed)
        before = ResearchTarget.hits["/private"]
        result = await manager.action(sid, "get", "/private")
        assert result["status"] == 401 and ResearchTarget.hits["/private"] == before + 1
        assert calls == 2 and not session.page.is_closed()
    finally:
        await manager.close()


async def test_failed_launch_is_bounded_but_anonymous_work_still_continues(
    tmp_path, target_server, monkeypatch
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server))["session_id"]
        session = manager.session(sid)
        await session.context.close()
        calls = 0

        async def failed(_sid):
            nonlocal calls
            calls += 1
            raise RuntimeError("Synthetic launch failure")

        monkeypatch.setattr(manager, "_launch_target", failed)
        for _ in range(2):
            with pytest.raises(GatewayError) as caught:
                await manager.action(sid, "status")
            assert caught.value.kind == "browser_recovery_failed"
        assert calls == 1 and session.recovery_attempts == 1
        assert (await manager.action(sid, "get", "/private", identity="anonymous"))["status"] == 401
    finally:
        await manager.close()


async def test_post_dispatch_failure_never_triggers_browser_repair_or_request_replay(
    tmp_path, target_server, monkeypatch
):
    async def approve(_):
        return True

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, reviewer=approve)
    try:
        sid = (
            await manager.register(target_server, write_paths=("/write",), write_methods=("POST",))
        )["session_id"]
        proposal = await manager.propose(sid, "/write", "POST", "{}")
        await asyncio.gather(*manager.tasks)
        fetch = manager._native_fetch

        async def lost(*args, **kwargs):
            await fetch(*args, **kwargs)
            raise BrowserError("Synthetic response lost after dispatch")

        monkeypatch.setattr(manager, "_native_fetch", lost)
        with pytest.raises(GatewayError):
            await manager.action(
                sid, "request", "/write", "POST", "{}", proposal["approval_id"], action_id="c" * 32
            )
        receipt = manager.audit.action_result(sid, "c" * 32)
        assert receipt["target_request_dispatched"] is True
        assert ResearchTarget.hits["/write"] == 1
        replay = await manager.action(
            sid, "request", "/write", "POST", "{}", proposal["approval_id"], action_id="c" * 32
        )
        assert replay["target_request_dispatched"] is True and ResearchTarget.hits["/write"] == 1
        assert manager.session(sid).recovery_attempts == 0
    finally:
        await manager.close()
