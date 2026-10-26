"""Native auth and recovery regressions, exclusively against a disposable local target."""

import asyncio

import pytest
from playwright.async_api import Error as BrowserError

from app.target_browser import TargetBrowserManager
from tests.unit.test_target_recovery import signed_in
from tests.unit.test_target_workflow import ResearchTarget
from tests.unit.test_target_workflow import target_server as _target_server

target_server = _target_server
pytestmark = pytest.mark.browser


async def test_native_auth_preserves_human_document_and_private_testing_cookie_jar(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, target_server)
        human = session.page
        await human.evaluate("window.humanDocumentMarker='original'")
        comparison = await manager.action(sid, "compare", "/native")
        assert comparison["anonymous"]["status"] == 401
        authenticated = comparison["authenticated"]
        assert authenticated["status"] == 200
        assert authenticated["request_authentication"]["transport"] == "native_chromium"
        assert authenticated["request_authentication"]["authentication_verified"] is None
        rotated = await manager.action(sid, "get", "/rotate")
        assert "RESEARCH_SESSION_SECRET" not in str(rotated)
        cookies = await session.context.cookies()
        assert next(c["value"] for c in cookies if c["name"] == "sid") == "RESEARCH_SESSION_SECRET"
        research_cookies = await session.research_context.cookies()
        assert (
            next(c["value"] for c in research_cookies if c["name"] == "sid")
            == "TEST_CONTEXT_ROTATION"
        )
        # No source change: keep the research jar's server-issued rotation.
        assert (await manager.action(sid, "get", "/private"))["status"] == 401
        await manager.action(sid, "page", "/large", capture_bytes=65536)
        assert human is session.page and human.url == target_server + "/private"
        assert await human.evaluate("window.humanDocumentMarker") == "original"
        assert ResearchTarget.hits["/rotate"] == 1
    finally:
        await manager.close()


async def test_storage_credentials_remain_private_and_new_human_login_refreshes_test_context(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, target_server)
        await session.page.evaluate("""() => {
          localStorage.setItem('access_token','LOCAL_STORAGE_CREDENTIAL');
          localStorage.setItem('owner_id','business-owner-42');
          sessionStorage.setItem('session_token','SESSION_STORAGE_CREDENTIAL');
        }""")
        result = await manager.action(sid, "page", "/storage")
        assert result["page_available"]
        assert "business-owner-42" in result["visible_text"]
        archived = manager.audit.evidence(sid, result["evidence_id"])
        assert "LOCAL_STORAGE_CREDENTIAL" not in str(result) + str(archived)
        assert "SESSION_STORAGE_CREDENTIAL" not in str(result) + str(archived)
        previous = session.research_context
        await session.page.evaluate("localStorage.setItem('access_token','UPDATED_CREDENTIAL')")
        fresh = await manager.action(sid, "page", "/storage")
        assert session.research_context is not previous
        assert "UPDATED_CREDENTIAL" not in str(fresh)
        assert session.page.url == target_server + "/private"
    finally:
        await manager.close()


async def test_closed_research_tab_recovers_without_touching_human_or_replaying_target(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, target_server)
        human, prior_context = session.page, session.research_context
        await session.research_page.close()
        before = ResearchTarget.hits["/private"]
        result = await manager.action(sid, "get", "/private")
        assert result["status"] == 200
        assert session.research_context is not prior_context
        assert session.page is human and human.url == target_server + "/private"
        assert ResearchTarget.hits["/private"] == before + 1
        assert not session.manual
    finally:
        await manager.close()


async def test_native_capture_exact_limit_is_complete(tmp_path, target_server):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server))["session_id"]
        result = await manager.action(sid, "get", "/exact", capture_bytes=65536)
        assert result["complete"] and not result["truncated"]
        assert result["captured_bytes"] == 65536
        assert ResearchTarget.hits["/exact"] == 1
    finally:
        await manager.close()


async def test_failed_human_navigation_restores_native_login_document_automatically(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, target_server)
        await session.page.route("**/fail", lambda route: route.abort("failed"))
        with pytest.raises(BrowserError):
            await session.page.goto(target_server + "/fail")
        assert session.human_navigation_failed
        await manager.action(sid, "status")
        assert session.last_recovery == "restored_human_document"
        assert not session.human_navigation_failed
        assert session.page.url == target_server + "/"
        assert (await manager.action(sid, "get", "/private"))["status"] == 200
    finally:
        await manager.close()


async def test_rendered_scripts_cannot_continue_target_requests_while_model_is_idle(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server))["session_id"]
        result = await manager.action(sid, "page", "/background")
        assert result["page_available"]
        await asyncio.sleep(1.5)
        assert ResearchTarget.hits["/timer"] == 0
        assert not manager.session(sid).research_rendering
    finally:
        await manager.close()


async def test_indexeddb_auth_state_is_copied_only_locally_and_redacted(tmp_path, target_server):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, target_server)
        await session.page.evaluate("""() => new Promise((resolve,reject) => {
          const request=indexedDB.open('synthetic-auth',1);
          request.onupgradeneeded=()=>request.result.createObjectStore('credentials');
          request.onerror=()=>reject(request.error);
          request.onsuccess=()=>{
            const db=request.result,tx=db.transaction('credentials','readwrite');
            tx.objectStore('credentials').put('INDEXED_DB_CREDENTIAL','access_token');
            tx.oncomplete=()=>{db.close();resolve();};
          };
        })""")
        await manager.action(sid, "get", "/private")
        copied = await session.research_page.evaluate("""() => new Promise((resolve,reject) => {
          const request=indexedDB.open('synthetic-auth',1);
          request.onerror=()=>reject(request.error);
          request.onsuccess=()=>{
            const db=request.result,tx=db.transaction('credentials');
            const value=tx.objectStore('credentials').get('access_token');
            value.onsuccess=()=>resolve(value.result);
            tx.oncomplete=()=>db.close();
          };
        })""")
        assert copied == "INDEXED_DB_CREDENTIAL"
        assert copied not in await manager._sanitize(session, copied)
        assert session.page.url == target_server + "/private"
    finally:
        await manager.close()


async def test_repeated_native_checks_recover_research_loss_without_context_accumulation(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, target_server)
        human = session.page
        await human.evaluate("window.continuityMarker='original-human-session'")
        before = ResearchTarget.hits["/native"]
        for iteration in range(24):
            if iteration and iteration % 4 == 0:
                await session.research_context.close()
            result = await manager.action(sid, "compare", "/native")
            assert result["authenticated"]["status"] == 200
            assert result["anonymous"]["status"] == 401
            assert "RESEARCH_SESSION_SECRET" not in str(result)
            assert len(session.context.browser.contexts) == 2
            assert human is session.page and not session.manual
            assert await human.evaluate("window.continuityMarker") == "original-human-session"
        assert ResearchTarget.hits["/native"] == before + 48
    finally:
        await manager.close()
