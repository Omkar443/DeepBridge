import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.errors import GatewayError
from app.target_browser import TargetBrowserManager
from app.target_identity import identity_key, remember_identity


def test_profile_names_preserve_default_and_isolate_accounts_and_origins(tmp_path):
    origin = "https://example.com"
    default = identity_key(origin)[1]
    assert default == hashlib.sha256(origin.encode()).hexdigest()[:16]
    a = identity_key(origin, "Account-A")[1]
    assert a == identity_key(origin, "account-a")[1]
    assert (
        len(
            {
                default,
                a,
                identity_key(origin, "account-b")[1],
                identity_key("https://other.example", "account-a")[1],
            }
        )
        == 4
    )
    assert remember_identity(tmp_path, a, origin, "account-a", "member") == "member"
    assert remember_identity(tmp_path, a, origin, "account-a", None) == "member"
    path = tmp_path / (a + ".identity.json")
    path.write_text('{"bad":"metadata"}')
    with pytest.raises(GatewayError, match="preserved"):
        remember_identity(tmp_path, a, origin, "account-a", None)
    assert path.read_text() == '{"bad":"metadata"}'


async def test_failed_identity_metadata_write_releases_registration_without_launch(
    tmp_path, monkeypatch
):
    import app.target_identity as metadata

    manager = TargetBrowserManager(tmp_path / "profiles", headless=True)
    launches = []

    async def launch(sid):
        launches.append(sid)
        raise AssertionError("No browser may launch without durable identity metadata")

    def unavailable(*_args):
        raise OSError("Synthetic full disk")

    monkeypatch.setattr(metadata, "write_text", unavailable)
    monkeypatch.setattr(manager, "_launch_target", launch)
    try:
        with pytest.raises(GatewayError) as caught:
            await manager.register("https://example.com", account_label="account-a")
        assert caught.value.status == 507
        assert not launches and not manager.sessions and not manager.opening
        assert not manager.retiring and not manager.cleanup_owners
    finally:
        await manager.close()


@pytest.mark.browser
async def test_accounts_roles_anonymous_evidence_and_profile_restart_are_isolated(tmp_path):
    secrets = {
        "FAKE_ACCOUNT_A": ("account-a", "member"),
        "FAKE_ACCOUNT_B": ("account-b", "member"),
        "FAKE_ADMIN": ("admin", "admin"),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            cookie = self.headers.get("Cookie", "")
            selected = next(
                (value for secret, value in secrets.items() if "sid=" + secret in cookie), None
            )
            if self.path.startswith("/object/a"):
                status = (
                    401 if not selected else 200 if selected[0] in {"account-a", "admin"} else 403
                )
                body = {
                    "account": selected[0] if selected else None,
                    "role": selected[1] if selected else None,
                    "object_id": "business-object-a",
                    "allowed": status == 200,
                }
            else:
                status, body = 200, {"login": "synthetic target"}
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    profiles = tmp_path / "profiles"
    manager = TargetBrowserManager(profiles, headless=True)
    ids = {}
    try:
        for secret, (label, role) in secrets.items():
            sid = (await manager.register(origin + "/", account_label=label, role_label=role))[
                "session_id"
            ]
            ids[label] = sid
            await manager.session(sid).context.add_cookies(
                [
                    {
                        "name": "sid",
                        "value": secret,
                        "url": origin,
                        "httpOnly": True,
                        "expires": time.time() + 3600,
                    }
                ]
            )
        assert len(set(ids.values())) == 3
        assert all(manager.session(sid).account_confirmation_required for sid in ids.values())
        assert len({id(manager.session(sid).context) for sid in ids.values()}) == 3
        for label, expected in (("account-a", 200), ("account-b", 403), ("admin", 200)):
            result = await manager.action(ids[label], "compare", "/object/a")
            assert result["anonymous"]["status"] == 401
            auth = result["authenticated"]
            assert auth["status"] == expected
            assert json.loads(auth["body"])["account"] == label
            assert "business-object-a" in auth["body"]
            assert auth["request_authentication"]["account_label"] == label
            stored = manager.audit.evidence(ids[label], auth["evidence_id"])
            assert stored["account_label"] == label and stored["role_label_verified"] is False
            assert not any(secret in str(result) + str(stored) for secret in secrets)
            if label == "account-a":
                with pytest.raises(GatewayError) as wrong_account:
                    manager.audit.evidence(ids["account-b"], auth["evidence_id"])
                assert wrong_account.value.status == 404
        # Losing A's browser must preserve B and recover only A's exact profile.
        a_session = manager.session(ids["account-a"])
        b_context = manager.session(ids["account-b"]).context
        await a_session.context.close()
        assert (await manager.action(ids["account-b"], "get", "/object/a"))["status"] == 403
        recovered = await manager.action(ids["account-a"], "status")
        assert recovered["account_label"] == "account-a" and recovered["resume_required"]
        assert manager.session(ids["account-b"]).context is b_context
        await manager.resume_login(ids["account-a"], recovered["login_id"])
        assert (await manager.action(ids["account-a"], "get", "/object/a"))["status"] == 200
        # Closing/reopening A must not clear B or change the account/profile mapping.
        await manager.close_target(ids["account-a"])
        assert (await manager.action(ids["account-b"], "get", "/object/a"))["status"] == 403
        reopened = await manager.register(origin, account_label="account-a")
        assert reopened["session_id"] == ids["account-a"] and reopened["role_label"] == "member"
        assert (await manager.action(ids["account-a"], "get", "/object/a"))["status"] == 200
        await manager.close()
        manager = TargetBrowserManager(profiles, headless=True)
        for label, expected in (("account-a", 200), ("account-b", 403), ("admin", 200)):
            reopened = await manager.register(origin, account_label=label)
            assert reopened["session_id"] == ids[label]
            assert (await manager.action(ids[label], "get", "/object/a"))["status"] == expected
    finally:
        await manager.close()
        server.shutdown()
        server.server_close()
