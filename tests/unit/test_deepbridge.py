import json
import socket
from pathlib import Path

import pytest

from app.cli import deepbridge as bridge
from app.cli.deepbridge_windows import browser_url


def test_cleanup_restart_preserves_prepared_code_and_configuration(tmp_path, monkeypatch):
    args = bridge.parser().parse_args(["--project", str(tmp_path / "project")])
    prepared = []
    disk = tmp_path / "pending-source.py"
    runtime = tmp_path / "runtime.py"
    disk.write_text("verified code")
    monkeypatch.setattr(bridge, "http_json", lambda *_: (200, {"request_timeout_seconds": 900}))

    def compose(*_args, **_kwargs):
        prepared.append(True)
        runtime.write_text(disk.read_text())
        return tmp_path / "presets"

    monkeypatch.setattr(bridge, "full_history_presets", compose)
    monkeypatch.setattr(
        bridge, "harness_overlay", lambda path, *_: path.write_text("verified config")
    )
    overlay = bridge.prepare_harness(args, tmp_path, tmp_path / "sdk")
    disk.write_text("pending unvalidated source")
    assert bridge.prepare_harness(args, tmp_path, tmp_path / "sdk", reuse_runtime=True) == overlay
    assert runtime.read_text() == "verified code"
    assert overlay.read_text() == "verified config"
    assert len(prepared) == 1
    overlay.unlink()
    with pytest.raises(RuntimeError, match="configuration is missing"):
        bridge.prepare_harness(args, tmp_path, tmp_path / "sdk", reuse_runtime=True)


def test_cleanup_restart_loop_reuses_runtime_without_replaying_launch_actions(monkeypatch):
    outcomes = iter(["cleanup_restart", "cleanup_restart", 0])
    reused = []

    def launch(*_args, reuse_runtime=False):
        reused.append(reuse_runtime)
        return next(outcomes)

    monkeypatch.setattr(bridge, "_run_harness_once", launch)
    assert bridge.run_harness(None, None, None, None) == 0
    assert reused == [False, True, True]


def test_help_documents_short_firefox_transfer_command():
    help_text = bridge.parser().format_help()
    assert "deepbridge --import-firefox --think" in help_text
    assert "no path needed" in help_text


def test_windows_import_discovers_before_draining_and_passes_resolved_profile(
    tmp_path, monkeypatch
):
    from types import SimpleNamespace

    from app.cli import background, deepbridge_windows, firefox_profiles, launcher

    (tmp_path / ".data").mkdir()
    events = []
    source = tmp_path / "firefox-source"

    def discover():
        events.append("discover")
        return source

    def spawn(command, **kwargs):
        events.append("spawn")
        assert command[2:4] == ["--import-firefox", str(source)]
        assert kwargs["env"]["BROWSER_CHANNEL"] == "chromium"
        return SimpleNamespace(pid=123)

    monkeypatch.setattr(deepbridge_windows, "ROOT", tmp_path)
    monkeypatch.setattr(deepbridge_windows, "rpc", lambda *_: {"api_url": "http://127.0.0.1:8001"})
    monkeypatch.setattr(firefox_profiles, "discover_firefox_profile", discover)
    monkeypatch.setattr(launcher, "stop_owned", lambda: events.append("drain"))
    monkeypatch.setattr(background, "spawn_background", spawn)
    args = SimpleNamespace(
        login=False,
        import_firefox=True,
        browser="chromium",
        think=True,
        api_port=8001,
        distro="kali-linux",
        user="tester",
    )
    assert deepbridge_windows.ensure(args)["spawned"]
    assert events == ["discover", "drain", "spawn"]


def test_firefox_import_is_forwarded_to_windows_even_when_gateway_is_ready(monkeypatch, tmp_path):
    args = bridge.parser().parse_args(["--import-firefox", "--think"])
    (tmp_path / ".venv/Scripts").mkdir(parents=True)
    (tmp_path / ".venv/Scripts/python.exe").touch()
    monkeypatch.setattr(bridge, "ROOT", tmp_path)
    forwarded = []
    monkeypatch.setenv("WSL_DISTRO_NAME", "kali-linux")
    monkeypatch.setattr(bridge, "windows_python", lambda _: ["python.exe"])
    monkeypatch.setattr(bridge, "windows_path", str)

    def run(command, **kwargs):
        forwarded.append(command)
        return type(
            "Result", (), {"returncode": 0, "stdout": '{"api_url":"http://127.0.0.1:8001"}'}
        )()

    monkeypatch.setattr(bridge.subprocess, "run", run)
    monkeypatch.setattr(bridge, "ensure_relay", lambda *_: None)
    monkeypatch.setattr(
        bridge, "http_json", lambda _port, path, **kwargs: (200, {"alive": True, "ready": True})
    )
    bridge.ensure_gateway(args)
    assert len(forwarded) == 1
    assert "--import-firefox" in forwarded[0] and "--think" in forwarded[0]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "file:///tmp/x",
        "http://user@127.0.0.1:3081/",
        "http://127.0.0.1:3081/execute",
        "http://localhost:3081/",
        "http://127.0.0.1:99999/",
    ],
)
def test_browser_opener_rejects_non_harness_targets(url):
    with pytest.raises(ValueError):
        browser_url(url)


def test_target_only_preserves_running_think_mode(monkeypatch):
    args = bridge.parser().parse_args(["--target", "https://audit.example"])
    observed = []

    def fake_http(_port, path, *, body=None, timeout=3):
        observed.append((path, body))
        if path == "/health":
            return 200, {"alive": True}
        if path == "/ready":
            return 200, {"ready": True}
        return 200, {"deepthink_enabled": True}

    monkeypatch.setattr(bridge, "http_json", fake_http)
    bridge.ensure_gateway(args)
    assert args.think is True
    assert observed[-1] == ("/internal/preferences", {"deepthink_enabled": True})


def test_browser_token_is_kept_out_of_process_arguments(monkeypatch, tmp_path):
    args = bridge.parser().parse_args([])
    monkeypatch.setenv("WSL_DISTRO_NAME", "kali-linux")
    monkeypatch.setattr(bridge, "windows_python", lambda _: ["python.exe"])
    monkeypatch.setattr(bridge, "windows_path", str)
    captured = {}

    def run(command, **kwargs):
        captured.update(command=command, **kwargs)
        return type("Result", (), {"returncode": 0, "stdout": '{"opened":true}'})()

    monkeypatch.setattr(bridge.subprocess, "run", run)
    bridge.windows_helper(args, "open", {"url": "http://127.0.0.1:3081/?token=PRIVATE"})
    assert "PRIVATE" not in " ".join(captured["command"])
    assert "PRIVATE" in captured["input"]


@pytest.mark.parametrize("timeout", [60, 900, 1800])
def test_full_history_policy_preserves_tools_and_source(tmp_path, timeout):
    package = tmp_path / "harness"
    entry = package / "lib/bin.js"
    source = package / "node_modules/@deepseek-ai/dsh-agent-presets/presets/standard"
    source.mkdir(parents=True)
    original = """- id: tool-fs
  name: '@deepseek-ai/dsh-tool-fs'
- id: compaction
  name: cordis:group
  config:
    - id: compaction-basic
      name: '@deepseek-ai/dsh-compaction-basic'

    - id: tool-result-pruner
      name: '@deepseek-ai/dsh-compaction-tool-result-pruner'
- id: tool-web
  config:
    searchTimeoutMs: 60000
"""
    (source / "agent.cordis.yml").write_text(original)
    target = bridge.full_history_presets(
        tmp_path / "managed", entry, request_timeout_seconds=timeout
    )
    changed = (target / "standard/agent.cordis.yml").read_text()
    assert "project-memory" in changed and "archiveRoot" in changed
    assert (tmp_path / "managed/target-browser/index.mjs").is_file()
    assert (tmp_path / "managed/branding/client.js").is_file()
    worker = tmp_path / "managed/chat-cleanup/executor/app/cli/native_cleanup_worker.py"
    assert worker.read_bytes() == (bridge.ROOT / "app/cli/native_cleanup_worker.py").read_bytes()
    # Startup must never turn a bundled candidate into an active skill without its lab gate.
    candidates = json.loads((bridge.ROOT / "harness/skill-labs.json").read_text())
    assert all(not (tmp_path / "managed/skills" / name).exists() for name in candidates)
    assert "@deepseek-ai/dsh-compaction-basic" not in changed
    assert "- id: tool-result-pruner\n      disabled: true" in changed
    assert "name: '@deepseek-ai/dsh-tool-fs'" in changed
    expected = bridge.transport_timeout_ms(timeout)
    assert f'"requestTimeoutMs": {expected}' in changed
    assert f'"idleTimeoutMs": {expected}' in changed
    assert f"searchTimeoutMs: {expected}" in changed
    assert (source / "agent.cordis.yml").read_text() == original


def test_unknown_compaction_layout_fails_instead_of_silently_summarizing(tmp_path):
    entry = tmp_path / "lib/bin.js"
    source = tmp_path / "node_modules/@deepseek-ai/dsh-agent-presets/presets/standard"
    source.mkdir(parents=True)
    (source / "agent.cordis.yml").write_text("- name: '@deepseek-ai/dsh-compaction-basic'\n")
    with pytest.raises(RuntimeError, match="layout changed"):
        bridge.full_history_presets(tmp_path / "managed", entry)


def test_unvalidated_harness_version_fails_before_installing_context_policy(tmp_path):
    (tmp_path / "package.json").write_text('{"version":"0.9.0"}')
    with pytest.raises(RuntimeError, match="validated"):
        bridge.full_history_presets(tmp_path / "managed", tmp_path / "lib/bin.js")
    assert not (tmp_path / "managed").exists()


def test_project_memory_status_is_readonly_and_reports_no_research_text(tmp_path, monkeypatch):
    import hashlib
    import sqlite3

    monkeypatch.setattr(bridge, "project_archive_root", lambda: tmp_path / "archives")
    project = tmp_path / "project"
    identity = hashlib.sha256(str(project.resolve()).encode()).hexdigest()
    missing = bridge.memory_status(tmp_path, project)
    assert not missing["archive_exists"]
    assert not (tmp_path / "archives").exists()
    path = tmp_path / "archives" / identity / "project.sqlite"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as database:
        database.executescript(
            "CREATE TABLE events(type TEXT,json TEXT); CREATE TABLE cursors(session TEXT); "
            "CREATE TABLE records(json TEXT);"
        )
        database.execute("INSERT INTO events VALUES(?,?)", ("compaction/end", '{"data":{}}'))
        database.execute("INSERT INTO records VALUES(?)", ('{"secret":"PRIVATE_RESEARCH"}',))
    report = bridge.memory_status(tmp_path, project)
    assert report["handoffs"] == 1
    assert report["project_records"] == 1
    assert "PRIVATE_RESEARCH" not in json.dumps(report)


def test_overlay_has_full_answer_budget_and_no_embedded_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SEEKBRIDGE_API_KEY", "PRIVATE")
    path = tmp_path / "overlay.yml"
    bridge.harness_overlay(path, bridge.parser().parse_args([]), 900, tmp_path / "presets")
    value = json.loads(path.read_text())
    model = value[0]["config"]["providers"]["seekbridge"]["models"][0]
    assert model["maxTokens"] == 32768
    assert value[2]["config"]["includeShippedRoot"] is False
    overrides = {row["id"]: row for row in value if "id" in row}
    assert overrides["web-search-deepseek"] == {"id": "web-search-deepseek", "disabled": True}
    assert overrides["web"] == {"id": "web", "config": {"searchProvider": "deepbridge-website"}}
    assert overrides["session-persistence-jsonl"]["disabled"] is True
    assert overrides["ui-brand-official"]["disabled"] is True
    entries = {row["id"]: row for group in value for row in group.get("insert", [])}
    assert Path(entries["deepbridge-branding"]["name"]).parent.name == "branding"
    assert Path(entries["deepbridge-session-persistence"]["name"]).name == "persistence.mjs"
    assert Path(entries["deepbridge-website-search"]["name"]).parent.name == "website-search"
    assert Path(entries["deepbridge-target-browser"]["name"]).parent.name == "target-browser"
    assert Path(entries["deepbridge-recovery-ui"]["name"]).parent.name == "recovery-ui"
    cleanup = entries["deepbridge-chat-cleanup"]
    assert Path(cleanup["name"]).parent.name == "chat-cleanup"
    assert Path(cleanup["config"]["sessionRoot"]).name == "sessions"
    assert Path(cleanup["config"]["storageRoot"]).name == "storages"
    assert Path(cleanup["config"]["stateRoot"]).name == "cleanup"
    assert (
        "executor/app/cli/native_cleanup_worker.py" in Path(cleanup["config"]["worker"]).as_posix()
    )
    assert all(
        overrides[key]["disabled"]
        for key in ("agent-loop", "workspace", "session-projection-cache")
    )
    assert all(
        key in entries
        for key in ("deepbridge-agent-loop", "deepbridge-workspace", "deepbridge-projection-cache")
    )
    assert "PRIVATE" not in path.read_text()


def test_install_quotes_paths_and_preserves_unrelated_command(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(bridge, "ROOT", tmp_path / "project with spaces")
    bridge.install()
    command = tmp_path / ".local/bin/deepbridge"
    assert "'" in command.read_text() and '"$@"' in command.read_text()
    command.write_text("unrelated program")
    with pytest.raises(RuntimeError, match="unrelated"):
        bridge.install()
    assert command.read_text() == "unrelated program"


def test_explicit_port_collision_does_not_stop_other_services():
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        with pytest.raises(OSError):
            bridge.choose_port(occupied.getsockname()[1])


def test_status_metadata_above_16k_is_parsed_and_still_bounded():
    from io import BytesIO

    original = {"active_workers": 1, "diagnostics": "x" * 20000}
    assert bridge.status_body(BytesIO(json.dumps(original).encode())) == original
    with pytest.raises(ValueError, match="bounded"):
        bridge.status_body(BytesIO(b"x" * (bridge.STATUS_BODY_LIMIT + 1)))


def test_running_audit_does_not_delay_reopening_harness(monkeypatch):
    def http(_port, path, **kwargs):
        if path == "/health":
            return 200, {"alive": True}
        if path == "/ready":
            return 503, {"ready": False, "error": None, "storage_ready": True}
        if path == "/internal/stats":
            return 200, {"active_workers": 1}
        assert path == "/internal/preferences"
        assert kwargs["body"] == {"deepthink_enabled": False}
        return 200, {}

    monkeypatch.setattr(bridge, "http_json", http)
    monkeypatch.setattr(bridge, "windows_helper", lambda *_: pytest.fail("No restart while busy"))
    monkeypatch.setattr(
        bridge.time, "sleep", lambda *_: pytest.fail("Do not wait for the active audit")
    )
    bridge.ensure_gateway(bridge.parser().parse_args([]))


def test_update_restart_restores_relay_before_reading_saved_preferences(monkeypatch):
    events = []
    args = bridge.parser().parse_args(["--project", "/synthetic/project"])
    monkeypatch.setattr(bridge, "ensure_relay", lambda *_: events.append("relay"))

    def preferences(*_args):
        if not events:
            return 0, {}
        assert events == ["relay"]
        events.append("preferences")
        return 200, {"deepthink_enabled": True, "browser_channel": "chromium"}

    monkeypatch.setattr(bridge, "http_json", preferences)
    monkeypatch.setattr(bridge.os, "execv", lambda executable, command: events.append(command))
    bridge.restart_after_update(args)
    command = events[-1]
    assert "--think" in command and "--no-open" in command
    assert command[command.index("--project") + 1] == str(args.project)
    assert not any(flag in command for flag in ("--login", "--target", "--import-firefox"))


async def test_preferences_require_auth_and_strict_boolean():
    import httpx

    from app.config import Settings
    from app.main import create_app
    from tests.fakes import fake_lifespan

    settings = Settings(_env_file=None, local_api_key="PRIVATE", deepthink_enabled=True)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            assert (
                await client.post("/internal/preferences", json={"deepthink_enabled": False})
            ).status_code == 401
            assert settings.deepthink_enabled
            client.headers["Authorization"] = "Bearer PRIVATE"
            for body in (
                {"deepthink_enabled": "false"},
                {"deepthink_enabled": False, "unknown": True},
            ):
                assert (await client.post("/internal/preferences", json=body)).status_code == 400
                assert settings.deepthink_enabled
            assert (
                await client.post("/internal/preferences", json={"deepthink_enabled": False})
            ).status_code == 200
            assert not settings.deepthink_enabled
