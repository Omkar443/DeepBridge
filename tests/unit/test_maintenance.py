import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.deepseek.diagnostics import observer_health
from app.maintenance.__main__ import main
from app.maintenance.catalog import AREAS, area
from app.maintenance.catalog import test_paths as registered_tests
from app.maintenance.compatibility import HARNESS_VERSION, harness_compatibility
from app.maintenance.contracts import check_contract
from app.maintenance.report import collect, connection, diagnose, number
from app.maintenance.targets import target_summary

ROOT = Path(__file__).resolve().parents[2]


def test_catalog_has_repair_manual_and_real_tests_for_each_area():
    assert list(AREAS) == list(range(1, 13))
    for index, (_, _, manual, _) in AREAS.items():
        assert (ROOT / "maintenance" / manual).is_file()
        assert registered_tests(ROOT, index)
    for invalid in (0, 13, "--stop", "$(unsafe)", None):
        with pytest.raises(ValueError):
            area(invalid)


def test_sdk_inspection_is_read_only_and_identifies_layout_mismatch(tmp_path):
    entry = tmp_path / "lib/bin.js"
    entry.parent.mkdir()
    entry.write_text("")
    manifest = tmp_path / "package.json"
    manifest.write_text(json.dumps({"version": HARNESS_VERSION}))
    assert harness_compatibility(entry)["state"] == "mismatch"
    (tmp_path / "node_modules/@deepseek-ai/dsh-agent-presets/presets").mkdir(parents=True)
    assert harness_compatibility(entry)["state"] == "compatible"
    manifest.write_text(json.dumps({"version": "999.0.0"}))
    assert harness_compatibility(entry)["state"] == "mismatch"


def test_tool_contract_smoke_check_executes_nothing():
    assert check_contract() == {"state": "passed", "tools_executed": 0}


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, "not_installed"),
        ({"active": False}, "idle"),
        ({"active": True, "delivery_failures": 1}, "delivery_interrupted"),
        ({"active": True, "last_change_age_ms": 2000}, "waiting_without_new_content"),
        ({"active": True, "reasoning_chars": 1}, "thinking"),
    ],
)
def test_observer_health_has_no_replay_authority(value, expected):
    result = observer_health(value, 1)
    assert result["state"] == expected
    assert result["replay_allowed"] is False


def test_support_output_drops_private_and_unexpected_provider_fields(tmp_path):
    private = "PRIVATE-COOKIE-PROMPT-KEY"
    snapshot = collect(
        lambda path: (
            503,
            {
                "error": {"message": private},
                "active_workers": 1,
                "cookie": private,
                "workers": [{"ui_contract": {"state": private}, "capture": {"state": private}}],
            },
        )
    )
    assert connection(snapshot)["state"] == "busy"
    output = json.dumps(diagnose(tmp_path, [1, 2, 3, 7, 8, 9], snapshot), allow_nan=False)
    assert private not in output
    assert "unknown" not in connection(snapshot).values()
    assert connection({"ready": (401, {}), "stats": (0, {})})["state"] == "local_key_rejected"
    assert connection({"ready": (503, {"error": "service_challenge"})})["state"] == (
        "normal_verification_required"
    )
    assert collect(lambda path: (private, []))["ready"] == (0, {})


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, True, "secret", 10**1000])
def test_report_numbers_are_bounded_and_json_safe(value):
    assert number(value) is None


def test_target_summary_never_equates_open_profile_with_signed_in():
    session = SimpleNamespace(
        context_closed=False,
        login_state="pending",
        active_action_id=None,
        origin="PRIVATE",
        secret_values=["PRIVATE"],
    )
    result = target_summary(SimpleNamespace(sessions={"PRIVATE": session}))
    assert result["sessions"] == 1 and result["login_pending"] == 1
    assert result["authentication_evidence_required"] is True
    assert "PRIVATE" not in json.dumps(result)


def test_support_report_is_exclusive_and_preserves_existing_files(tmp_path, monkeypatch, capsys):
    from app.cli import deepbridge

    monkeypatch.setattr(deepbridge, "http_json", lambda *a, **k: (0, {}))
    report = tmp_path / "support.json"
    assert main(["--doctor", "7", "--support-report", str(report)]) == 0
    original = report.read_bytes()
    assert json.loads(original)["read_only"] is True
    assert main(["--doctor", "7", "--support-report", str(report)]) == 1
    assert report.read_bytes() == original
    assert "failed" in capsys.readouterr().err


def test_collector_never_calls_mutating_or_prompt_routes():
    routes = []

    def http(path):
        routes.append(path)
        raise OSError("PRIVATE")

    snapshot = collect(http)
    assert len(routes) == 3
    assert all(path.startswith(("/ready", "/internal/")) for path in routes)
    assert connection(snapshot)["state"] == "transport_unreachable"


def test_loopback_control_redirect_does_not_forward_key(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from app.cli import deepbridge

    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/stolen")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    monkeypatch.setattr(deepbridge, "api_key", lambda: "FAKE-LOCAL-KEY")
    try:
        assert deepbridge.http_json(server.server_port, "/ready")[0] == 302
        assert calls == ["/ready"]
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


def test_one_broken_inspector_does_not_hide_other_modules(tmp_path, monkeypatch):
    from app.maintenance import report

    def inaccessible(*args):
        raise PermissionError("PRIVATE-FILESYSTEM-DETAIL")

    monkeypatch.setattr(report.shutil, "disk_usage", inaccessible)
    result = diagnose(tmp_path, [7, 11, 3], {})
    assert [row["area"] for row in result["areas"]] == [7, 11, 3]
    assert result["areas"][1]["state"] == "diagnostic_unavailable"
    assert "PRIVATE" not in json.dumps(result)
