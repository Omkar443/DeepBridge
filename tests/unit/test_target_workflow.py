import asyncio
import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.target_browser import PAGE_SCRIPT, TargetBrowserManager
from app.target_evidence import evidence_page
from tests.unit.test_target_browser import empty_lifespan


class ResearchTarget(BaseHTTPRequestHandler):
    hits = Counter()

    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.hits[self.path] += 1
        status, kind = 200, "text/html; charset=utf-8"
        headers = []
        if self.path == "/":
            body = (
                b'<form action="/login" method="post"><input name="user">'
                b"<button>Log in</button></form>"
            )
        elif self.path == "/private":
            authenticated = "sid=RESEARCH_SESSION_SECRET" in self.headers.get("Cookie", "")
            status, kind = (200 if authenticated else 401), "application/json"
            body = json.dumps(
                {
                    "user_id": 42 if authenticated else None,
                    "role": "researcher",
                    "permissions": ["read"] if authenticated else [],
                    "message": "Account evidence" if authenticated else "Login required",
                }
            ).encode()
        elif self.path == "/native":
            native = self.headers.get("Sec-Fetch-Site") == "same-origin"
            logged_in = "sid=RESEARCH_SESSION_SECRET" in self.headers.get("Cookie", "")
            status, body = (200 if native and logged_in else 401), b"Native account 42"
        elif self.path == "/rotate":
            headers = [("Set-Cookie", "sid=TEST_CONTEXT_ROTATION; HttpOnly; Path=/")]
            body = self.headers.get("Cookie", "").encode()
        elif self.path == "/storage":
            body = b"""<body><script>
            document.body.textContent=localStorage.getItem('access_token')+'|'+
              sessionStorage.getItem('session_token')+'|'+localStorage.getItem('owner_id');
            </script></body>"""
        elif self.path == "/exact":
            body = b"x" * 65536
        elif self.path == "/background":
            body = b"<body>Done<script>setTimeout(()=>fetch('/timer'),2000)</script></body>"
        elif self.path == "/large":
            body = b"Original evidence\n" * 80000 + b"DECISIVE_TAIL_42"
        elif self.path == "/latin":
            kind, body = "text/plain; charset=iso-8859-1", "café propriétaire 42".encode("latin-1")
        elif self.path == "/binary":
            kind, body = "application/octet-stream", b"\xff\xfe\x00binary"
        elif self.path == "/page":
            body = b"""<html><head><meta name="csrf-token" content="META_CREDENTIAL_SECRET"></head>
<body>Original account 42 and permission evidence
<a href="/private?invoice_id=42&role=owner">Invoice detail</a>
<form action="/update" method="post"><input type="password" name="password" value="PASSWORD_SECRET">
<input name="csrf_token" value="FORM_CREDENTIAL_SECRET"><input name="owner_id" value="42">
</form><script>window.realApplicationRoute='/private?invoice_id=42';</script></body></html>"""
            headers = [
                ("X-Cache", "HIT"),
                ("X-Application-Revision", "revision-42"),
                ("ETag", '"source-42"'),
                ("X-Custom-Trace", "one"),
                ("X-Custom-Trace", "two"),
                ("X-Auth-Token", "AUTH_HEADER_SECRET"),
                ("Set-Cookie", "probe=RESPONSE_COOKIE_SECRET; HttpOnly; SameSite=Strict"),
            ]
        else:
            status, body = 404, b"Not found"
        self.send_response(status)
        self.send_header("Content-Type", kind)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.hits[self.path] += 1
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path == "/login":
            self.send_response(302)
            self.send_header(
                "Set-Cookie", "sid=RESEARCH_SESSION_SECRET; HttpOnly; SameSite=Lax; Path=/"
            )
            self.send_header("Location", "/private")
        else:
            self.send_response(200)
        self.end_headers()
        if self.path != "/login":
            self.wfile.write(b"Only one mutation completed")


@pytest.fixture
def target_server():
    ResearchTarget.hits = Counter()
    server = ThreadingHTTPServer(("127.0.0.1", 0), ResearchTarget)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.mark.browser
async def test_chat_target_waits_for_human_while_anonymous_checks_preserve_login_window(
    tmp_path, target_server
):
    ready = asyncio.Event()

    async def human_login(_):
        await ready.wait()
        return True

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, login_reviewer=human_login)
    try:
        opened = await manager.register(target_server, require_resume=True)
        sid = opened["session_id"]
        session = manager.session(sid)
        assert opened["resume_required"] and opened["login_id"]
        pending = await manager.begin_login(sid)
        assert pending["state"] == "pending"
        original_url = session.page.url
        anonymous = await manager.action(sid, "get", "/private", identity="anonymous")
        assert anonymous["status"] == 401 and session.page.url == original_url
        assert session.manual and not session.armed
        with pytest.raises(GatewayError) as blocked:
            await manager.action(sid, "compare", "/private")
        assert blocked.value.kind == "login_required"
        waiter = asyncio.create_task(manager.wait_login(sid, pending["login_id"]))
        await session.page.locator("input[name=user]").fill("researcher")
        await session.page.get_by_role("button", name="Log in").click()
        await session.page.wait_for_url(target_server + "/private")
        assert not waiter.done()  # Only the human Resume signal releases the wait.
        ready.set()
        resumed = await waiter
        assert resumed["state"] == "ready" and not resumed["authentication_verified"]
        compared = await manager.action(sid, "compare", "/private")
        assert compared["authenticated"]["status"] == 200 and compared["anonymous"]["status"] == 401
        assert compared["comparison"]["both_complete"]
        assert "RESEARCH_SESSION_SECRET" not in str(compared)
        assert session.armed and not session.manual
    finally:
        await manager.close()


@pytest.mark.browser
async def test_unavailable_login_dialog_falls_back_to_human_chat_confirmation(
    tmp_path, target_server
):
    async def unavailable(_):
        raise RuntimeError("No desktop available")

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, login_reviewer=unavailable)
    try:
        sid = (await manager.register(target_server, require_resume=True))["session_id"]
        pending = await manager.begin_login(sid)
        result = await manager.wait_login(sid, pending["login_id"])
        assert result["state"] == "unavailable"
        assert manager.session(sid).manual
        with pytest.raises(GatewayError):
            await manager.resume_login(sid, "0" * 32)
        resumed = await manager.resume_login(sid, pending["login_id"])
        assert resumed["state"] == "ready"
        # Readiness did not fabricate a successful login.
        assert (await manager.action(sid, "get", "/private"))["status"] == 401
    finally:
        await manager.close()


@pytest.mark.browser
async def test_login_preparation_timeout_cannot_leave_a_phantom_pending_wait(
    tmp_path, target_server, monkeypatch
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server, require_resume=True))["session_id"]
        page = manager.session(sid).page
        original = page.goto

        async def stall(url, **kwargs):
            if url == "about:blank":
                return await original(url, **kwargs)
            await asyncio.Event().wait()

        monkeypatch.setattr(page, "goto", stall)
        manager.action_timeout = 0.2
        with pytest.raises(GatewayError) as caught:
            await manager.begin_login(sid)
        assert caught.value.kind == "request_timeout"
        state = manager.login_status(sid)
        assert state["state"] == "unavailable"
        assert manager.session(sid).login_event.is_set()
        assert manager.session(sid).login_task is None
    finally:
        await manager.close()


@pytest.mark.browser
async def test_login_expiry_close_and_reopen_preserve_recoverable_state(tmp_path, target_server):
    async def never(_):
        await asyncio.Event().wait()

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, login_reviewer=never)
    manager.login_timeout = 0.02
    try:
        sid = (await manager.register(target_server, require_resume=True))["session_id"]
        pending = await manager.begin_login(sid)
        assert (await manager.wait_login(sid, pending["login_id"]))["state"] == "expired"
        assert manager.session(sid).manual
        await manager.session(sid).context.close()
        reopened = await manager.register(target_server, require_resume=True)
        assert reopened["session_id"] == sid and reopened["opened"]
        assert reopened["login_id"] != pending["login_id"]
        await manager.begin_login(sid)
        await manager.close_target(sid)
        assert not manager.sessions
    finally:
        await manager.close()


@pytest.mark.browser
async def test_full_rich_page_evidence_keeps_application_details_and_masks_credentials(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server))["session_id"]
        page = await manager.action(sid, "page", "/page")
        assert page["page_available"] and page["status"] == 200
        assert page["headers"]["x-cache"] == "HIT"
        assert page["headers"]["x-application-revision"] == "revision-42"
        assert page["headers"]["x-custom-trace"] == ["one", "two"]
        assert any("invoice_id=42&role=owner" in item["href"] for item in page["links"])
        assert page["forms"][0]["method"] == "post"
        assert any(
            f["name"] == "owner_id" and f["value"] == "42" for f in page["forms"][0]["fields"]
        )
        assert "realApplicationRoute" in page["html"] and page["scripts"][0]["inline"]
        archived = manager.audit.evidence(sid, page["evidence_id"])
        for secret in [
            "PASSWORD_SECRET",
            "FORM_CREDENTIAL_SECRET",
            "META_CREDENTIAL_SECRET",
            "AUTH_HEADER_SECRET",
            "RESPONSE_COOKIE_SECRET",
        ]:
            assert secret not in json.dumps(page) + json.dumps(archived)
        assert page["set_cookie_metadata"][0]["httponly"] is True
        assert page["set_cookie_metadata"][0]["samesite"] == "Strict"
        assert page["network"][0]["status"] == 200
    finally:
        await manager.close()


@pytest.mark.browser
async def test_large_capture_is_explicitly_incomplete_then_exactly_retrievable_at_higher_limit(
    tmp_path, target_server
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server))["session_id"]
        partial = await manager.action(sid, "get", "/large")
        assert partial["truncated"] and not partial["complete"]
        assert partial["hash_scope"] == "captured_decoded_body_prefix"
        full = await manager.action(sid, "get", "/large", capture_bytes=2 * 1024 * 1024)
        assert full["complete"] and full["preview_truncated"]
        assert full["views"]["body"]["returned_chars"] == 48000
        evidence = manager.audit.evidence(sid, full["evidence_id"])
        assert evidence["response"]["body"].endswith("DECISIVE_TAIL_42")
        offset, parts = 0, []
        while True:
            page = evidence_page(evidence, view="body", offset=offset)
            parts.append(page["text"])
            if page["next_offset"] is None:
                break
            offset = page["next_offset"]
        assert "".join(parts) == evidence["response"]["body"]
        latin = await manager.action(sid, "get", "/latin")
        assert latin["body"] == "café propriétaire 42" and latin["complete"]
        binary = await manager.action(sid, "get", "/binary")
        assert binary["decode_lossy"] and not binary["complete"]
    finally:
        await manager.close()


@pytest.mark.browser
async def test_render_failure_uses_already_captured_http_without_replaying_navigation(
    tmp_path, target_server, monkeypatch
):
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await manager.register(target_server))["session_id"]
        await manager._prepare_target_browser(sid, manager.session(sid))
        page = manager.session(sid).research_page
        original = page.evaluate

        async def failed_render(expression, *args, **kwargs):
            if expression == PAGE_SCRIPT:
                raise RuntimeError("Renderer unavailable")
            return await original(expression, *args, **kwargs)

        monkeypatch.setattr(page, "evaluate", failed_render)
        result = await manager.action(sid, "page", "/page")
        assert result["fallback"] == "captured_navigation_response"
        assert result["page_available"] is False and result["status"] == 200
        assert "owner_id" in result["body"] and "PASSWORD_SECRET" not in result["body"]
        assert ResearchTarget.hits["/page"] == 1
    finally:
        await manager.close()


@pytest.mark.browser
async def test_action_receipt_prevents_duplicate_writes_and_recovers_exact_completed_result(
    tmp_path, target_server
):
    async def approve(_):
        return True

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, reviewer=approve)
    try:
        sid = (
            await manager.register(target_server, write_paths=("/write",), write_methods=("POST",))
        )["session_id"]
        proposal = await manager.propose(sid, "/write", "POST", '{"test":42}')
        await asyncio.gather(*manager.tasks)
        action_id = "a" * 32
        jobs = [
            manager.action(
                sid,
                "request",
                "/write",
                "POST",
                '{"test":42}',
                proposal["approval_id"],
                action_id=action_id,
            )
            for _ in range(2)
        ]
        results = await asyncio.gather(*jobs)
        completed = next(r for r in results if r.get("evidence_id"))
        assert ResearchTarget.hits["/write"] == 1
        replayed = await manager.action(
            sid,
            "request",
            "/write",
            "POST",
            '{"test":42}',
            proposal["approval_id"],
            action_id=action_id,
        )
        assert replayed == completed and ResearchTarget.hits["/write"] == 1
        with pytest.raises(GatewayError):
            await manager.action(
                sid,
                "request",
                "/write",
                "POST",
                '{"test":99}',
                proposal["approval_id"],
                action_id=action_id,
            )
        assert manager.audit.evidence(sid, completed["evidence_id"])["action_id"] == action_id
    finally:
        await manager.close()


@pytest.mark.browser
async def test_local_api_login_paging_search_and_receipts_preserve_authentication(
    tmp_path, target_server
):
    async def unavailable(_):
        return False

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True, login_reviewer=unavailable)
    settings = Settings(_env_file=None, local_api_key="local-key")
    app = create_app(settings, lifespan=empty_lifespan)
    app.state.target_browser = manager
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"Authorization": "Bearer local-key"},
        ) as client:
            opened = (
                await client.post(
                    "/internal/target-browser/register",
                    json={"url": target_server, "require_resume": True},
                )
            ).json()
            sid = opened["session_id"]
            blocked = await client.post(
                "/internal/target-browser/action",
                json={"session_id": sid, "operation": "get", "path": "/private"},
            )
            assert (
                blocked.status_code == 409 and blocked.json()["error"]["code"] == "login_required"
            )
            action_id = "b" * 32
            value = (
                await client.post(
                    "/internal/target-browser/action",
                    json={
                        "session_id": sid,
                        "operation": "get",
                        "path": "/large",
                        "identity": "anonymous",
                        "capture_bytes": 2 * 1024 * 1024,
                        "action_id": action_id,
                    },
                )
            ).json()
            assert value["complete"]
            evidence = await client.post(
                "/internal/target-browser/audit",
                json={
                    "session_id": sid,
                    "operation": "evidence",
                    "id": value["evidence_id"],
                    "view": "body",
                    "offset": 48000,
                    "limit": 96000,
                },
            )
            assert evidence.status_code == 200 and len(evidence.json()["text"]) == 96000
            search = await client.post(
                "/internal/target-browser/audit",
                json={
                    "session_id": sid,
                    "operation": "search_evidence",
                    "id": value["evidence_id"],
                    "view": "body",
                    "query": "DECISIVE_TAIL_42",
                },
            )
            assert search.json()["matches"]
            receipt = await client.post(
                "/internal/target-browser/result", json={"session_id": sid, "action_id": action_id}
            )
            assert receipt.json()["state"] == "completed"
            assert receipt.json()["result"]["evidence_id"] == value["evidence_id"]
            login = (
                await client.post("/internal/target-browser/login", json={"session_id": sid})
            ).json()
            await client.post(
                "/internal/target-browser/login/wait",
                json={"session_id": sid, "login_id": login["login_id"]},
            )
            resumed = await client.post(
                "/internal/target-browser/login/resume",
                json={"session_id": sid, "login_id": login["login_id"]},
            )
            assert resumed.json()["state"] == "ready"
    finally:
        await manager.close()
