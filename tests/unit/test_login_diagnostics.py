import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from playwright.async_api import async_playwright

from app.browser.launch import launch_options
from app.cli.login_diagnostics import LoginDiagnostics


def request(method="POST", url="https://chat.deepseek.com/api/v0/users/login?token=SECRET"):
    return SimpleNamespace(method=method, url=url, failure=None)


def test_login_405_is_captured_without_credentials_or_response_body(tmp_path, capsys):
    path = tmp_path / "report.json"
    context = MagicMock()
    observer = LoginDiagnostics(context, path, "msedge")
    observer.start()
    response = SimpleNamespace(
        request=request(),
        status=405,
        headers={
            "allow": "POST, OPTIONS, SECRET",
            "content-type": "text/html; secret=SECRET",
            "set-cookie": "session=SECRET",
            "authorization": "Bearer SECRET",
        },
        body=lambda: pytest.fail("Must not read the login response body"),
    )
    observer.response(response)
    observer.finish()
    report = json.loads(path.read_text())
    assert report["events"] == [
        {
            "endpoint": "deepseek_login",
            "method": "POST",
            "status": 405,
            "allow": ["OPTIONS", "POST"],
            "content_type": "text/html",
        }
    ]
    assert report["state"] == "closed_without_verified_login"
    assert "SECRET" not in path.read_text() + capsys.readouterr().out
    context.route.assert_not_called()
    context.add_init_script.assert_not_called()
    context.close.assert_not_called()
    assert context.remove_listener.call_count == 2


def test_200_login_is_metadata_only_and_other_successes_are_ignored(tmp_path):
    observer = LoginDiagnostics(MagicMock(), tmp_path / "report.json", "chrome")
    for url in ("https://chat.deepseek.com/api/v0/users/login", "https://fixture.test/private"):
        observer.response(SimpleNamespace(request=request(url=url), status=200, headers={}))
    observer.finish(verified=True)
    assert len(observer.data["events"]) == 1
    assert observer.data["events"][0]["status"] == 200
    assert observer.data["state"] == "verified"


@pytest.mark.parametrize(
    "url,category",
    [
        (
            "https://chat.deepseek.com/api/v0/users/send_email_code?token=SECRET",
            "deepseek_otp_named_api",
        ),
        ("https://chat.deepseek.com/api/v0/users/otp", "deepseek_otp_named_api"),
        ("https://fixture.captcha.awswaf.com/SECRET/verify?token=SECRET", "aws_waf_resource"),
        ("https://fixture.test/captcha/verify/SECRET", "verification_named_resource"),
        ("https://fixture.test/collect/SECRET", "telemetry_named_resource"),
        ("https://awswaf.com.fixture.test/SECRET", "other_resource"),
    ],
)
def test_login_stages_are_distinguished_without_recording_urls(tmp_path, capsys, url, category):
    path = tmp_path / "report.json"
    observer = LoginDiagnostics(MagicMock(), path, "msedge")
    observer.response(SimpleNamespace(request=request(url=url), status=400, headers={}))
    assert observer.data["events"][0]["endpoint"] == category
    assert "SECRET" not in path.read_text() + capsys.readouterr().out


def test_challenge_status_and_otp_200_never_establish_authenticated_login(tmp_path):
    observer = LoginDiagnostics(MagicMock(), tmp_path / "report.json", "msedge")
    for status, action in ((202, "challenge"), (405, "captcha"), (200, "SECRET")):
        observer.response(
            SimpleNamespace(request=request(), status=status, headers={"x-amzn-waf-action": action})
        )
    observer.response(
        SimpleNamespace(
            request=request(url="https://chat.deepseek.com/api/v0/users/send_email_code"),
            status=200,
            headers={"content-type": "application/json"},
        )
    )
    assert [e.get("aws_waf_action") for e in observer.data["events"]] == [
        "challenge",
        "captcha",
        None,
        None,
    ]
    assert observer.data["state"] == "waiting_for_manual_login"
    assert "SECRET" not in json.dumps(observer.data)


async def test_hcaptcha_error_flags_are_captured_but_tokens_and_answers_are_not(tmp_path, capsys):
    observer = LoginDiagnostics(MagicMock(), tmp_path / "report.json", "msedge")
    body = json.dumps(
        {
            "pass": False,
            "success": False,
            "generated_pass_UUID": "SECRET_TOKEN",
            "answers": "SECRET_ANSWER",
            "error-codes": ["challenge-expired", "SECRET_CODE"],
            "error": "SECRET_MESSAGE",
        }
    ).encode()
    response = SimpleNamespace(
        request=request(url="https://api.hcaptcha.com/checkcaptcha/SECRET?token=SECRET"),
        status=200,
        headers={"content-type": "application/json", "content-length": str(len(body))},
        body=AsyncMock(return_value=body),
    )
    observer.response(response)
    await asyncio.gather(*observer.tasks)
    assert observer.data["events"][0]["verification"] == {
        "pass": False,
        "success": False,
        "error_codes": ["challenge-expired"],
    }
    assert observer.data["state"] == "waiting_for_manual_login"
    assert "SECRET" not in observer.path.read_text() + capsys.readouterr().out


async def test_hcaptcha_body_is_not_read_for_invalid_or_oversized_declared_length(tmp_path):
    observer = LoginDiagnostics(MagicMock(), tmp_path / "report.json", "msedge")
    for length in ("999999999", "SECRET"):
        headers = {"content-type": "application/json"}
        if length is not None:
            headers["content-length"] = length
        response = SimpleNamespace(
            request=request(url="https://api.hcaptcha.com/checkcaptcha/SECRET"),
            status=200,
            headers=headers,
            body=AsyncMock(side_effect=AssertionError("Must not read an unbounded body")),
        )
        observer.response(response)
        await asyncio.gather(*observer.tasks)
        response.body.assert_not_awaited()
    assert all(
        e["verification_details"] == "declared_body_limit_exceeded" for e in observer.data["events"]
    )


async def test_headerless_hcaptcha_check_is_decoded_without_confusing_load_with_check(
    tmp_path, capsys
):
    observer = LoginDiagnostics(MagicMock(), tmp_path / "report.json", "msedge")
    for phase, passed in (("getcaptcha", True), ("checkcaptcha", False)):
        response = SimpleNamespace(
            request=request(url=f"https://api.hcaptcha.com/{phase}/SECRET?token=SECRET"),
            status=200,
            headers={"content-type": "application/json"},
            body=AsyncMock(return_value=json.dumps({"pass": passed, "token": "SECRET"}).encode()),
        )
        observer.response(response)
        await asyncio.gather(*observer.tasks)
    events = observer.data["events"]
    assert [e["hcaptcha_phase"] for e in events] == ["challenge_load", "challenge_check"]
    assert [e["verification"]["pass"] for e in events] == [True, False]
    assert observer.data["state"] == "waiting_for_manual_login"
    assert "SECRET" not in observer.path.read_text() + capsys.readouterr().out


async def test_headerless_oversized_hcaptcha_body_is_discarded_before_json_parsing(tmp_path):
    observer = LoginDiagnostics(MagicMock(), tmp_path / "report.json", "msedge")
    response = SimpleNamespace(
        request=request(url="https://api.hcaptcha.com/checkcaptcha/SECRET"),
        status=200,
        headers={"content-type": "application/json"},
        body=AsyncMock(return_value=b'{"secret":"' + b"SECRET" * 4000 + b'"}'),
    )
    observer.response(response)
    await asyncio.gather(*observer.tasks)
    assert observer.data["events"][0]["verification_details"] == "body_limit_exceeded"
    assert "verification" not in observer.data["events"][0]
    assert "SECRET" not in observer.path.read_text()


@pytest.mark.browser
async def test_actual_chunked_browser_response_produces_a_check_result(tmp_path):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):
            pass

        def do_GET(self):
            body = b"<p>Local diagnostic fixture</p>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            calls.append("POST")
            body = b'{"pass":false,"error-codes":["invalid-data"],"token":"SECRET"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(f"{len(body):x}\r\n".encode() + body + b"\r\n0\r\n\r\n")
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, channel="chromium", **launch_options(pw)
            )
            try:
                context = await browser.new_context()
                observer = LoginDiagnostics(context, tmp_path / "report.json", "chromium")
                # Substitute only this synthetic local endpoint for the provider.
                observer.endpoint = lambda req: (
                    "hcaptcha_post"
                    if req.url == origin + "/checkcaptcha/fixture"
                    else "other_resource"
                )
                observer.start()
                page = await context.new_page()
                await page.goto(origin)
                await page.evaluate("fetch('/checkcaptcha/fixture', {method:'POST'})")
                if observer.tasks:
                    await asyncio.gather(*observer.tasks)
                event = observer.data["events"][0]
                assert event["hcaptcha_phase"] == "challenge_check"
                assert event["verification"] == {"pass": False, "error_codes": ["invalid-data"]}
                assert calls == ["POST"]
                assert "SECRET" not in observer.path.read_text()
                observer.finish()
            finally:
                await browser.close()
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()
        thread.join(timeout=2)


def test_successful_captcha_assets_do_not_crowd_out_verification_attempts(tmp_path):
    observer = LoginDiagnostics(MagicMock(), tmp_path / "report.json", "msedge")
    for _ in range(100):
        observer.response(
            SimpleNamespace(
                request=request(method="GET", url="https://imgs.hcaptcha.com/SECRET"),
                status=200,
                headers={"content-type": "image/png"},
            )
        )
    observer.response(SimpleNamespace(request=request(), status=405, headers={}))
    assert len(observer.data["events"]) == 1
    assert observer.data["events"][0]["endpoint"] == "deepseek_login"
    assert observer.data["omitted_events"] == 0


def test_failed_resource_metadata_is_bounded_and_arbitrary_error_text_is_discarded(
    tmp_path, capsys
):
    path = tmp_path / "report.json"
    observer = LoginDiagnostics(MagicMock(), path, "chrome")
    event = request(method="SECRET", url="https://SECRET.invalid/SECRET?key=SECRET")
    event.failure = "net::ERR_FAILED SECRET"
    for _ in range(80):
        observer.failed(event)
    assert len(observer.data["events"]) == 64
    assert observer.data["omitted_events"] == 16
    assert observer.data["events"][0] == {
        "endpoint": "other_resource",
        "method": "OTHER",
        "failure": "request_failed",
    }
    assert "SECRET" not in path.read_text() + capsys.readouterr().out
    assert path.stat().st_size < 32768


def test_observer_storage_failure_does_not_abort_or_repeat_login(tmp_path, monkeypatch, capsys):
    def denied(*_, **__):
        raise PermissionError("SECRET")

    monkeypatch.setattr("app.cli.login_diagnostics.write_text", denied)
    context = MagicMock()
    observer = LoginDiagnostics(context, tmp_path / "report.json", "chromium")
    observer.start()
    observer.response(SimpleNamespace(request=request(), status=405, headers={}))
    observer.finish()
    assert observer.storage_error
    context.close.assert_not_called()
    assert capsys.readouterr().out.count("metadata file unavailable") == 1


@pytest.mark.browser
async def test_native_browser_emits_login_response_without_replaying_request(tmp_path):
    path = tmp_path / "report.json"
    calls = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", **launch_options(pw))
        try:
            context = await browser.new_context()
            observer = LoginDiagnostics(context, path, "chromium")
            observer.start()

            async def serve(route):
                calls.append((route.request.method, route.request.url))
                if "/api/v0/users/login" in route.request.url:
                    await route.fulfill(
                        status=405,
                        headers={"Allow": "POST, OPTIONS"},
                        content_type="text/plain",
                        body="SECRET_RESPONSE",
                    )
                else:
                    await route.fulfill(content_type="text/html", body="<p>Manual login</p>")

            await context.route("**/*", serve)
            page = await context.new_page()
            await page.goto("https://chat.deepseek.com/")
            result = await page.evaluate("""async () => {
                const response = await fetch('/api/v0/users/login?captcha=SECRET', {
                    method: 'POST', body: 'SYNTHETIC_PRIVATE_CREDENTIALS'
                });
                return response.status;
            }""")
            assert result == 405
            observer.finish()
            report = json.loads(path.read_text())
            assert report["events"][0]["status"] == 405
            assert report["events"][0]["method"] == "POST"
            assert len([call for call in calls if call[0] == "POST"]) == 1
            assert await page.locator("p").inner_text() == "Manual login"
            assert "SECRET" not in path.read_text()
            assert "SYNTHETIC_PRIVATE_CREDENTIALS" not in path.read_text()
        finally:
            await browser.close()
