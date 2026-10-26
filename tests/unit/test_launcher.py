import json
import os
import socket
import subprocess
import sys
import threading
import zipfile
from types import SimpleNamespace

import pytest

from app.cli import launcher
from app.cli.control import ControlServer, ProjectLock, rpc


def test_low_disk_space_fails_before_setup_or_profile_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher.shutil, "disk_usage", lambda _path: SimpleNamespace(free=0))
    with pytest.raises(RuntimeError, match="Free disk space"):
        launcher.require_disk_space(256, tmp_path)


def test_control_authentication_and_project_exclusion(tmp_path):
    state = tmp_path / "runtime.json"
    stopped = threading.Event()
    with ControlServer(state, stopped.set, "http://127.0.0.1:8001") as control:
        record = json.loads(state.read_text())
        with socket.create_connection(("127.0.0.1", record["control_port"])) as conn:
            conn.sendall(b'{"token":"wrong","command":"stop"}\n')
            assert b"unauthorized" in conn.recv(1024)
        assert not stopped.is_set()
        with socket.create_connection(("127.0.0.1", record["control_port"])) as conn:
            conn.sendall(b"[]\n")
        assert rpc(state)["instance"] == control.instance
        assert rpc(state, "stop", expected_instance="replaced-instance") is None
        assert not stopped.is_set()
        with pytest.raises(RuntimeError, match="Another SeekBridge"):
            with ProjectLock(state.with_suffix(".lock")):
                pytest.fail("Second lifecycle operation must not acquire the project")
        assert rpc(state, "stop")["stopping"]
        assert stopped.is_set()
    assert not state.exists()
    with ProjectLock(state.with_suffix(".lock")):
        pass


def test_stale_stop_record_never_kills_reused_pid(tmp_path, monkeypatch):
    state = tmp_path / "runtime.json"
    state.write_text(json.dumps({"pid": os.getpid(), "control_port": 0, "token": "stale"}))
    monkeypatch.setattr(launcher, "RUNTIME", state)
    monkeypatch.setattr(os, "kill", lambda *_: pytest.fail("Must not signal a saved PID"))
    assert launcher.main(["--stop"]) == 1


def test_portable_export_excludes_private_state_and_config_preserves_key(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.py").write_text("print('public source')")
    (tmp_path / ".data").mkdir()
    (tmp_path / ".data" / "private.json").write_text("PRIVATE_PROFILE")
    (tmp_path / ".env").write_text("LOCAL_API_KEY=PRIVATE_KEY")
    (tmp_path / ".env.example").write_text("PORT=8000\nLOCAL_API_KEY=\nBROWSER_HEADLESS=true\n")
    launcher.write_config()
    assert (tmp_path / ".env").read_text() == "LOCAL_API_KEY=PRIVATE_KEY"
    destination = tmp_path / "portable.zip"
    launcher.export_project(destination)
    with zipfile.ZipFile(destination) as archive:
        assert "seekbridge/app/main.py" in archive.namelist()
        assert "seekbridge/.env.example" in archive.namelist()
        assert not any(".data" in name or name.endswith("/.env") for name in archive.namelist())
        assert b"PRIVATE_KEY" not in b"".join(archive.read(name) for name in archive.namelist())


def test_environment_paths_are_anchored_and_linux_cache_is_separate(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    args = launcher.parser().parse_args(["--start", "--port", "9001", "--headed"])
    env = launcher.environment(args)
    assert env["PORT"] == "9001" and env["BROWSER_HEADLESS"] == "false"
    assert env["PLAYWRIGHT_BROWSERS_PATH"].startswith(str(tmp_path))


def test_stop_owned_waits_for_real_control_and_profile_release(tmp_path, monkeypatch):
    state = tmp_path / "runtime.json"
    monkeypatch.setattr(launcher, "RUNTIME", state)
    # Windows byte locks belong to processes: model the real launcher in another process.
    child = """import sys, threading
from pathlib import Path
from app.cli.control import ControlServer
stopped = threading.Event()
with ControlServer(Path(sys.argv[1]), stopped.set, 'http://127.0.0.1:8001'):
    print('READY', flush=True)
    stopped.wait(15)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", child, str(state)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout.readline().strip() == "READY"
        assert launcher.stop_owned()
        with ProjectLock(state.with_suffix(".lock")):
            assert rpc(state) is None
        assert process.wait(timeout=5) == 0
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()


@pytest.mark.parametrize("flow", ["login", "import", "auto_import"])
def test_combined_login_start_drains_before_login_and_preserves_flags(tmp_path, monkeypatch, flow):
    import sys

    from app.cli import __main__ as browser_cli

    target = tmp_path / ".venv"
    executable = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    executable.parent.mkdir(parents=True)
    executable.touch()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher, "RUNTIME", tmp_path / "runtime.json")
    monkeypatch.setattr(launcher, "venv_path", lambda: target)
    monkeypatch.setattr(sys, "prefix", str(target))
    monkeypatch.setattr(launcher, "environment", lambda _args: {})
    monkeypatch.setattr(
        launcher.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(returncode=0)
    )
    monkeypatch.setattr(launcher, "rpc", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(launcher, "write_config", lambda: None)
    events = []
    monkeypatch.setattr(launcher, "stop_owned", lambda: events.append("drain"))

    async def login(command, **kwargs):
        assert command == "login" and kwargs["close_login_on_success"]
        events.append("login")

    def start(_settings, check, wsl, port):
        assert not check and wsl and port == 9002
        events.append("start")
        return 0

    monkeypatch.setattr(browser_cli, "browser_command", login)
    monkeypatch.setattr(launcher, "start", start)
    arguments = ["--login"]
    if flow in {"import", "auto_import"}:
        from app.cli import firefox_session

        async def importing(profile, settings):
            assert profile == tmp_path / "firefox-source"
            assert settings.browser_channel == "chromium"
            events.append("import")
            return {"imported": True, "login_verified": False}

        monkeypatch.setattr(firefox_session, "import_firefox_session", importing)
        arguments = ["--import-firefox", str(tmp_path / "firefox-source")]
        if flow == "auto_import":
            from app.cli import firefox_profiles

            def discover():
                events.append("discover")
                return tmp_path / "firefox-source"

            monkeypatch.setattr(firefox_profiles, "discover_firefox_profile", discover)
            arguments = ["--import-firefox"]
    assert launcher.main([*arguments, "--start", "--wsl", "--wsl-port", "9002"]) == 0
    assert events == (
        ["discover", "drain", "import", "start"]
        if flow == "auto_import"
        else ["drain", flow, "start"]
    )


def test_auto_import_discovery_failure_preserves_running_gateway(monkeypatch):
    from app.cli import firefox_profiles

    def discover():
        raise RuntimeError("Several Firefox profiles have DeepSeek logins")

    monkeypatch.setattr(firefox_profiles, "discover_firefox_profile", discover)
    monkeypatch.setattr(launcher, "stop_owned", lambda: pytest.fail("Must not drain"))
    assert launcher.main(["--import-firefox", "--start"]) == 1


def test_combined_login_aborts_before_profile_use_if_drain_fails(monkeypatch):
    monkeypatch.setattr(launcher, "environment", lambda _args: {})

    def draining():
        raise RuntimeError("Shutdown is still draining")

    monkeypatch.setattr(launcher, "stop_owned", draining)
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("Must stop before setup/login"),
    )
    assert launcher.main(["--login", "--start"]) == 1
