import pytest

from app.updates import Releases, coordinated_reload, manifest, version


def fixture(tmp_path):
    root = tmp_path / "source"
    (root / "app").mkdir(parents=True)
    (root / "app/main.py").write_text("VERSION = 1\n")
    (root / ".env").write_text("PRIVATE_KEY=keep")
    (root / ".data").mkdir()
    (root / ".data/evidence.json").write_text("PRIVATE_EVIDENCE")
    releases = Releases(root, tmp_path / "releases")
    releases.snapshot(releases.running_files)
    (root / "app/main.py").write_text("VERSION = 2\n")
    return releases, root


def test_stage_is_immutable_and_excludes_runtime_and_credentials(tmp_path):
    releases, root = fixture(tmp_path)
    stylesheet = root / "harness/operations/styles.mjs"
    stylesheet.parent.mkdir(parents=True)
    stylesheet.write_text("export default `.db-button { border-radius: 9px; }`;\n")
    candidate = releases.stage(validator=lambda _source: None)
    assert candidate != releases.running
    assert version(manifest(root)) == candidate
    assert not list((releases.directory / candidate / "source").glob(".env"))
    assert not (releases.directory / candidate / "source/.data").exists()
    assert (
        releases.directory / candidate / "source/harness/operations/styles.mjs"
    ).read_bytes() == stylesheet.read_bytes()
    releases.approved(candidate)
    (root / "app/main.py").write_text("VERSION = 3\n")
    with pytest.raises(ValueError, match="changed"):
        releases.approved(candidate)


@pytest.mark.parametrize("failed_write", [1, 2])
async def test_staging_metadata_failure_is_retryable_and_never_claims_validation(
    tmp_path, monkeypatch, failed_write
):
    import app.updates as updates

    releases, _ = fixture(tmp_path)
    state = updates.UpdateState(releases)
    monkeypatch.setattr(releases, "stage", lambda: "a" * 64)
    actual_write, calls = updates.write_text, 0

    def fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == failed_write:
            raise OSError("Synthetic metadata write failure")
        return actual_write(*args, **kwargs)

    monkeypatch.setattr(updates, "write_text", fail_once)
    await state.stage()
    if state.task:
        await state.task
    assert state.value["state"] == "validation_failed"
    assert state.value["candidate"] is None
    assert not state.task or state.task.done()
    await state.stage()
    await state.task
    assert state.value == {"state": "validated", "candidate": "a" * 64}


async def test_failed_drain_metadata_does_not_close_gateway_admission(tmp_path, monkeypatch):
    import httpx

    import app.updates as updates
    from app.config import Settings
    from app.main import create_app
    from tests.fakes import fake_lifespan

    releases, _ = fixture(tmp_path)
    state = updates.UpdateState(releases)
    state.value = {"state": "validated", "candidate": "a" * 64}
    monkeypatch.setattr(releases, "approved", lambda _: None)
    monkeypatch.setattr(updates, "write_text", lambda *_: (_ for _ in ()).throw(OSError("full")))
    settings = Settings(_env_file=None, local_api_key="synthetic")
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        app.state.updates = state
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"Authorization": "Bearer synthetic"},
        ) as client:
            response = await client.post(
                "/internal/operations/updates/drain", json={"candidate": "a" * 64}
            )
        assert response.status_code == 503
        assert app.state.scheduler.accepting and app.state.requests.accepting
        assert state.value["state"] == "validated"


def test_relative_release_directory_runs_the_staged_regression_suite(tmp_path, monkeypatch):
    from app.updates import VALIDATION_TESTS

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "project"
    tests = root / "tests/unit"
    tests.mkdir(parents=True)
    for name in VALIDATION_TESTS:
        (tests / name).write_text("def test_staged_source():\n    assert 2 + 2 == 4\n")
    releases = Releases(root, "relative-releases")
    candidate = releases.stage()
    releases.approved(candidate)


def test_busy_update_does_not_drain_or_restart(tmp_path):
    releases, _root = fixture(tmp_path)
    candidate = releases.stage(validator=lambda _: None)

    def forbidden():
        raise AssertionError("Busy work must be preserved")

    result = coordinated_reload(
        releases,
        candidate,
        idle=lambda: False,
        drain=forbidden,
        stop=forbidden,
        start=forbidden,
        healthy=lambda _: False,
    )
    assert result["state"] == "waiting_for_idle"


@pytest.mark.parametrize("works", [True, False])
def test_verified_reload_or_rollback_preserves_private_data(tmp_path, works):
    releases, root = fixture(tmp_path)
    candidate = releases.stage(validator=lambda _: None)
    calls = []
    result = coordinated_reload(
        releases,
        candidate,
        idle=lambda: True,
        drain=lambda: True,
        stop=lambda: calls.append("stop"),
        start=lambda: calls.append("start"),
        healthy=lambda value: works or value == releases.running,
    )
    assert result["state"] == ("completed" if works else "rolled_back")
    assert (root / ".env").read_text() == "PRIVATE_KEY=keep"
    assert (root / ".data/evidence.json").read_text() == "PRIVATE_EVIDENCE"
    assert "VERSION = " + ("2" if works else "1") in (root / "app/main.py").read_text()


def test_tampered_staged_snapshot_never_stops_services(tmp_path):
    releases, _root = fixture(tmp_path)
    candidate = releases.stage(validator=lambda _: None)
    (releases.directory / candidate / "source/app/main.py").write_text("tampered")
    with pytest.raises(ValueError, match="integrity"):
        releases.approved(candidate)


def test_native_update_probe_failure_keeps_running_work(tmp_path, monkeypatch):
    from app.cli.operations import update_ready

    state = tmp_path / "operations-state"
    state.mkdir()
    path = state / "update-request.json"
    path.write_text('{"candidate":"' + "a" * 64 + '"}')

    def unavailable(*_args):
        raise OSError("synthetic unavailable host")

    monkeypatch.setattr("app.cli.operations.native_request", unavailable)
    assert update_ready(tmp_path, 3081) is None
    assert path.exists() and not (state / "draining").exists()


def test_validation_failure_keeps_running_baseline_and_private_state(tmp_path):
    releases, root = fixture(tmp_path)

    def rejected(_source):
        raise ValueError("synthetic failing regression")

    with pytest.raises(ValueError):
        releases.stage(validator=rejected)
    assert (root / ".env").read_text() == "PRIVATE_KEY=keep"
    assert not any(releases.directory.glob("*/validated.json"))


def test_interrupted_native_activation_is_recorded_without_replay(tmp_path):
    import json

    from app.cli.operations import update_ready

    state = tmp_path / "operations-state"
    state.mkdir()
    value = {"candidate": "a" * 64, "state": "running"}
    (state / "update-request.json").write_text(json.dumps(value))
    (state / "update-result.json").write_text(json.dumps(value))
    (state / "draining").write_text("a" * 64)
    assert update_ready(tmp_path, 3081) is None
    assert json.loads((state / "update-result.json").read_text())["state"] == "recovery_required"
    assert not (state / "draining").exists()
    assert not (state / "update-request.json").exists()


def test_target_approval_or_startup_blocks_idle_admission():
    from types import SimpleNamespace as NS

    from app.updates import gateway_idle

    targets = NS(sessions={}, tasks=set(), opening=set(), retiring={})
    state = NS(scheduler=NS(active=0, pending=0), requests=NS(tasks=set()), target_browser=targets)
    app = NS(state=state)
    assert gateway_idle(app)
    targets.tasks.add("pending-desktop-approval")
    assert not gateway_idle(app)
    targets.tasks.clear()
    targets.opening.add("target-starting")
    assert not gateway_idle(app)


@pytest.mark.parametrize("thinking", [True, False])
def test_native_reconnect_preserves_current_gateway_preferences(monkeypatch, thinking):
    from app.cli import deepbridge

    args = deepbridge.parser().parse_args(["--port", "3081", "--project", "/synthetic"])
    monkeypatch.setattr(
        deepbridge,
        "http_json",
        lambda *_: (200, {"deepthink_enabled": thinking, "browser_channel": "msedge"}),
    )
    commands = []
    monkeypatch.setattr(deepbridge.os, "execv", lambda _exe, command: commands.append(command))
    deepbridge.restart_after_update(args)
    command = commands[0]
    assert ("--think" in command) == thinking
    assert ("--fast" in command) != thinking
    assert command[command.index("--browser") + 1] == "msedge"
    assert command[command.index("--project") + 1] == str(args.project)


def test_windows_redirector_child_is_a_verified_launch_owner():
    import os
    import subprocess
    import sys

    from app.cli.update_windows import launched_owner

    if os.name != "nt":
        pytest.skip("Windows launcher redirector")
    child = subprocess.Popen(
        [sys.executable, "-c", "import os,sys;print(os.getpid(),flush=True);sys.stdin.read(1)"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        actual_pid = int(child.stdout.readline())
        assert launched_owner(actual_pid, child.pid)
        assert not launched_owner(os.getpid(), child.pid)
        assert not launched_owner(actual_pid, None)
    finally:
        child.communicate("\n", timeout=5)


def test_windows_update_helper_uses_installation_configuration_from_foreign_project(
    tmp_path, monkeypatch, capsys
):
    import io
    import json
    import os
    import sys

    from app.cli import deepbridge_windows, update_windows
    from app.config import Settings

    if os.name != "nt":
        pytest.skip("Windows helper boundary")
    installation, project = tmp_path / "installation", tmp_path / "project"
    installation.mkdir()
    project.mkdir()
    (installation / ".data").mkdir()
    (installation / ".env").write_text("LOCAL_API_KEY=synthetic-installation\n")
    (installation / ".data/seekbridge-api-key").write_text("synthetic-managed-key")
    (project / ".env").write_text("LOCAL_API_KEY=synthetic-project\n")
    monkeypatch.delenv("LOCAL_API_KEY", raising=False)
    monkeypatch.chdir(project)
    monkeypatch.setattr(deepbridge_windows, "ROOT", installation)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"candidate": "a" * 64})))
    observed = []

    def inspect_only(candidate):
        observed.append(
            (
                candidate,
                Settings().local_api_key.get_secret_value(),
                (deepbridge_windows.Path.cwd() / ".data/seekbridge-api-key").read_text(),
            )
        )
        return {"state": "inspected"}

    monkeypatch.setattr(update_windows, "reload_gateway", inspect_only)
    assert deepbridge_windows.main(["update"]) == 0
    assert observed == [("a" * 64, "synthetic-installation", "synthetic-managed-key")]
    assert json.loads(capsys.readouterr().out) == {"state": "inspected"}
    assert (project / ".env").read_text() == "LOCAL_API_KEY=synthetic-project\n"


def test_reconnect_rechecks_transient_preferences_without_replaying_actions(monkeypatch):
    from app.cli import deepbridge

    replies = iter([(503, {}), (200, {"deepthink_enabled": True})])
    monkeypatch.setattr(deepbridge, "http_json", lambda *_: next(replies))
    monkeypatch.setattr(deepbridge.time, "sleep", lambda _: None)
    commands = []
    monkeypatch.setattr(deepbridge.os, "execv", lambda _exe, command: commands.append(command))
    deepbridge.restart_after_update(deepbridge.parser().parse_args(["--port", "3081"]))
    assert len(commands) == 1 and "--think" in commands[0]
