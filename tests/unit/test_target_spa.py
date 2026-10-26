"""A real cross-origin bundle and credentialed POST API must hydrate the account page."""

import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.errors import GatewayError
from app.target_browser import TargetBrowserManager
from tests.unit.test_target_recovery import signed_in
from tests.unit.test_target_workflow import ResearchTarget

pytestmark = pytest.mark.browser


@pytest.fixture
def spa_servers():
    hits = Counter()
    urls = {}

    class API(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", urls["target"])
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.end_headers()

        def reply(self):
            hits[(self.command, self.path)] += 1
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            authenticated = "sid=RESEARCH_SESSION_SECRET" in self.headers.get("Cookie", "")
            self.send_response(200 if authenticated else 401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", urls["target"])
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "orders": [{"orderId": "REAL_LOCAL_ORDER_42"}],
                        "access_token": "API_CREDENTIAL_SECRET",
                        "padding": "x" * 300000 if self.path == "/large" else "",
                    }
                ).encode()
            )

        do_GET = reply
        do_POST = reply

    class Assets(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            hits[("ASSET", self.path)] += 1
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            body = "window.dependencyLoaded=true;"
            if self.path in {"/orders.js", "/large.js"}:
                body += """fetch(__API_URL__+'/orders',{method:'POST',credentials:'include',
                  headers:{'Content-Type':'application/json',
                    'Authorization':'Bearer LOCAL_API_AUTH'},
                  body:JSON.stringify({query:'orders'})}).then(r=>r.json()).then(data=>{
                    document.body.textContent=data.orders[0].orderId;
                    const xhr=new XMLHttpRequest();xhr.open('GET',__API_URL__+'/xhr');
                    xhr.withCredentials=true;xhr.send();
                  });""".replace("__API_URL__", json.dumps(urls["api"]))
                if self.path == "/large.js":
                    body = body.replace("'/orders'", "'/large'")
            self.wfile.write(body.encode())

    class Target(ResearchTarget):
        def do_GET(self):
            if self.path not in {"/", "/account/orders", "/account/large"}:
                return super().do_GET()
            hits[("DOCUMENT", self.path)] += 1
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header(
                "Content-Security-Policy",
                f"default-src 'none'; script-src {urls['assets']}; connect-src {urls['api']}",
            )
            self.end_headers()
            script = "orders.js" if self.path == "/account/orders" else "bootstrap.js"
            if self.path == "/account/large":
                script = "large.js"
            self.wfile.write(
                (
                    f'<body><form action="/login" method="post"><input name="user">'
                    f'<button>Log in</button></form><script src="{urls["assets"]}/{script}">'
                    "</script></body>"
                ).encode()
            )

    servers = [ThreadingHTTPServer(("127.0.0.1", 0), kind) for kind in (Target, Assets, API)]
    for name, server in zip(("target", "assets", "api"), servers, strict=True):
        urls[name] = f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield urls, hits
    for server in servers:
        server.shutdown()
        server.server_close()


async def test_real_cdn_bundle_credentialed_api_and_xhr_are_captured_without_human_tab_takeover(
    tmp_path, spa_servers
):
    urls, hits = spa_servers
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, urls["target"])
        assert urls["assets"] in session.asset_origins  # Learned from the native human window.
        human = session.page
        await manager.configure_application(sid, True, list(session.asset_origins), [urls["api"]])
        await manager._prepare_target_browser(sid, session)
        errors = []
        session.research_page.on("pageerror", lambda error: errors.append(str(error)))
        session.research_page.on(
            "console", lambda item: errors.append(item.text) if item.type == "error" else None
        )
        result = await manager.action(sid, "page", "/account/orders")
        assert result["page_available"] and result["render_settled"]
        assert "REAL_LOCAL_ORDER_42" in result["visible_text"], json.dumps(
            {
                "network": result["network"],
                "errors": errors,
                "hits": {str(key): value for key, value in hits.items()},
            }
        )
        assert hits[("DOCUMENT", "/account/orders")] == 1
        assert hits[("POST", "/orders")] == 1
        assert hits[("GET", "/xhr")] == 1
        assert all(not row["blocked"] for row in result["network"])
        responses = manager.audit.evidence(sid, result["evidence_id"])["response"][
            "network_responses"
        ]
        assert len(responses) == 2
        assert any("REAL_LOCAL_ORDER_42" in row["body"] for row in responses)
        assert any(row["request_body"] == '{"query":"orders"}' for row in responses)
        assert "API_CREDENTIAL_SECRET" not in str(result) + str(responses)
        assert human is session.page and human.url == urls["target"] + "/private"
        # The model can inspect an observed API directly with the native auth context.
        direct = await manager.action(sid, "request", urls["api"] + "/orders", "POST", "{}")
        assert direct["status"] == 200 and "REAL_LOCAL_ORDER_42" in direct["body"]
        asset = await manager.action(sid, "get", urls["assets"] + "/orders.js")
        assert asset["status"] == 200 and "fetch(" in asset["body"]
        with pytest.raises(GatewayError):
            await manager.action(sid, "request", urls["assets"] + "/orders.js", "POST", "{}")
        assert manager._public_session(sid, session)["application_access"]
    finally:
        await manager.close()
    # Per-target human policy survives a service restart.
    restored = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid = (await restored.register(urls["target"]))["session_id"]
        assert restored.session(sid).application_access
        assert urls["api"] in restored.session(sid).application_origins
    finally:
        await restored.close()


async def test_cdn_support_does_not_grant_unapproved_app_writes_and_policy_can_be_revoked(
    tmp_path, spa_servers
):
    urls, hits = spa_servers
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, urls["target"])
        await manager.configure_application(sid, False, list(session.asset_origins), [urls["api"]])
        result = await manager.action(sid, "page", "/account/orders")
        assert any(
            row["resource_type"] == "script" and not row["blocked"] for row in result["network"]
        )
        assert any(
            row["url"] == urls["api"] + "/orders" and row["blocked"] for row in result["network"]
        )
        assert hits[("POST", "/orders")] == 0
        await manager.configure_application(sid, True, list(session.asset_origins), [urls["api"]])
        with pytest.raises(GatewayError):
            await manager.action(sid, "get", "https://unapproved.example/orders")
        await manager.configure_application(sid, False, list(session.asset_origins), [urls["api"]])
        with pytest.raises(GatewayError):
            await manager.action(sid, "request", urls["api"] + "/orders", "POST", "{}")
        assert hits[("POST", "/orders")] == 0
    finally:
        await manager.close()


async def test_large_spa_api_evidence_has_explicit_limits_and_exact_retrieval(
    tmp_path, spa_servers
):
    from app.target_evidence import evidence_page, evidence_search

    urls, _ = spa_servers
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        sid, session = await signed_in(manager, urls["target"])
        await manager.configure_application(sid, True, list(session.asset_origins), [urls["api"]])
        result = await manager.action(sid, "page", "/account/large")
        assert result["page_available"] and "REAL_LOCAL_ORDER_42" in result["visible_text"]
        archived = manager.audit.evidence(sid, result["evidence_id"])
        response = next(
            row
            for row in archived["response"]["network_responses"]
            if row["url"].endswith("/large")
        )
        assert response["truncated"] and not response["body_complete"]
        assert response["captured_bytes"] == 262144
        assert result["views"]["network_responses"]["next_offset"] == 0
        excerpts = evidence_search(archived, "REAL_LOCAL_ORDER_42", view="network_responses")
        assert excerpts["matches"]
        page = evidence_page(archived, view="network_responses", offset=0, limit=96000)
        assert page["next_offset"] == 96000
        assert "API_CREDENTIAL_SECRET" not in page["text"]
    finally:
        await manager.close()


async def test_universal_default_discovers_previously_unknown_cdn_and_api_without_host_lists(
    tmp_path, spa_servers
):
    urls, hits = spa_servers
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        await manager.configure_application_defaults(True)
        sid, session = await signed_in(manager, urls["target"])
        assert session.application_access
        session.asset_origins.clear()
        session.application_origins.clear()
        result = await manager.action(sid, "page", "/account/orders")
        assert "REAL_LOCAL_ORDER_42" in result["visible_text"]
        assert urls["assets"] in session.asset_origins
        assert urls["api"] in session.application_origins
        assert hits[("POST", "/orders")] == 1
        assert all(not row["blocked"] for row in result["network"])
        assert "authorization" in session.origin_auth_headers[urls["api"]]
        # An unrelated newly declared target inherits the preference too.
        other = (await manager.register(urls["api"]))["session_id"]
        assert manager.session(other).application_access
        await manager.configure_application(other, False, [], [])
        assert not manager.session(other).application_access
    finally:
        await manager.close()
    restored = TargetBrowserManager(tmp_path / "profiles", headless=True)
    try:
        other = (await restored.register(urls["api"]))["session_id"]
        assert not restored.session(other).application_access  # Explicit override wins.
    finally:
        await restored.close()


async def test_multi_host_app_cookie_seed_refresh_and_revocation_stay_inside_target_profile(
    tmp_path, spa_servers
):
    urls, _ = spa_servers
    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    vendor = "https://api.synthetic-vendor.example/orders"
    try:
        await manager.configure_application_defaults(True)
        sid, session = await signed_in(manager, urls["target"])
        cookie = {"name": "vendor_session", "value": "VENDOR_AUTH_SECRET", "url": vendor}
        await session.context.add_cookies([cookie])
        await manager._prepare_target_browser(sid, session)
        assert (await session.research_context.cookies([vendor]))[0][
            "value"
        ] == "VENDOR_AUTH_SECRET"
        await manager._seed_application_cookies(session, vendor)
        assert (await session.research_context.cookies([vendor]))[0][
            "value"
        ] == "VENDOR_AUTH_SECRET"
        await session.research_context.add_cookies([{**cookie, "value": "TESTING_ROTATION_SECRET"}])
        await manager._seed_application_cookies(session, vendor)
        assert (await session.research_context.cookies([vendor]))[0][
            "value"
        ] == "TESTING_ROTATION_SECRET"
        await session.context.add_cookies([{**cookie, "value": "HUMAN_REFRESH_SECRET"}])
        await manager._seed_application_cookies(session, vendor)
        assert (await session.research_context.cookies([vendor]))[0][
            "value"
        ] == "HUMAN_REFRESH_SECRET"
        assert "HUMAN_REFRESH_SECRET" not in await manager._sanitize(
            session, "HUMAN_REFRESH_SECRET"
        )
        await session.context.clear_cookies(name="vendor_session")
        await manager._seed_application_cookies(session, vendor)
        assert not await session.research_context.cookies([vendor])
    finally:
        await manager.close()
