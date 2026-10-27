"""Owned gateway update transaction; credentials and runtime data stay in place."""

import contextlib
import io
import json
import os
import subprocess
import time
from argparse import Namespace
from pathlib import Path

import httpx

from app.cli.control import rpc
from app.cli.deepbridge_windows import ensure
from app.cli.launcher import RUNTIME, stop_owned
from app.config import Settings
from app.updates import Releases, coordinated_reload


def launched_owner(owner_pid, launched_pid):
    """Accept the authenticated process or its live Windows launcher descendant."""
    if not all(isinstance(pid, int) and 0 < pid < 2**32 for pid in (owner_pid, launched_pid)):
        return False
    if owner_pid == launched_pid:
        return True
    if os.name != "nt":
        return False
    # Windows venv redirectors may retain a wrapper PID while Python owns control.
    # Check a bounded, live ancestry chain and creation times, never command text.
    command = (
        "$ErrorActionPreference='Stop';"
        f"$child=Get-CimInstance Win32_Process -Filter 'ProcessId={owner_pid}';"
        "for($i=0;$i -lt 8;$i++){"
        "if(!$child){exit 1};"
        "$parent=Get-CimInstance Win32_Process -Filter ('ProcessId='+$child.ParentProcessId);"
        "if(!$parent -or $parent.CreationDate -gt $child.CreationDate){exit 1};"
        f"if($parent.ProcessId -eq {launched_pid}){{exit 0}};"
        "$child=$parent};exit 1"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=10,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def reload_gateway(candidate):
    owner = rpc(RUNTIME)
    if not owner:
        raise ValueError("Gateway ownership is unavailable")
    settings = Settings()
    key = (
        settings.local_api_key.get_secret_value()
        or Path(".data/seekbridge-api-key").read_text().strip()
    )
    with httpx.Client(
        headers={"Authorization": "Bearer " + key}, timeout=5, trust_env=False
    ) as client:
        owned_instances = {owner["instance"]}

        def get(path):
            response = client.get(owner["api_url"] + path)
            response.raise_for_status()
            return response.json()

        state = get("/internal/operations/updates")
        preferences = get("/internal/preferences")
        releases = Releases()
        releases.running = state["running"]

        def idle():
            return get("/internal/operations/updates")["idle"]

        def drain():
            response = client.post(
                owner["api_url"] + "/internal/operations/updates/drain",
                json={"candidate": candidate},
            )
            response.raise_for_status()
            return response.json().get("state") == "drained"

        def stop():
            current = rpc(RUNTIME)
            if current and current["instance"] not in owned_instances:
                raise ValueError("Gateway owner changed; replacement retained")
            with contextlib.redirect_stdout(io.StringIO()):
                stop_owned()

        def start():
            os.environ["REQUEST_TIMEOUT_SECONDS"] = str(preferences["request_timeout_seconds"])
            args = Namespace(
                login=False,
                import_firefox=False,
                api_port=int(owner["api_url"].rsplit(":", 1)[1]),
                relay_port=8002,
                think=preferences["deepthink_enabled"],
                browser=preferences["browser_channel"],
                distro=os.environ.get("SEEKBRIDGE_WSL_DISTRO", "kali-linux"),
                user=os.environ.get("SEEKBRIDGE_WSL_USER", ""),
            )
            if rpc(RUNTIME):
                raise ValueError("A replacement gateway owns the port; it was preserved")
            launched = ensure(args)
            until = time.monotonic() + 10
            while time.monotonic() < until:
                current = rpc(RUNTIME)
                if current:
                    if not launched_owner(current["pid"], launched.get("pid")):
                        raise ValueError("Gateway owner differs from the launched process")
                    owned_instances.add(current["instance"])
                    break
                time.sleep(0.1)

        def healthy(expected):
            deadline = time.monotonic() + 50
            while time.monotonic() < deadline:
                try:
                    ready = get("/ready")
                    loaded = get("/internal/operations/updates")
                    if ready.get("ready") and loaded.get("running") == expected:
                        return True
                except (httpx.HTTPError, ValueError):
                    pass
                time.sleep(0.5)
            return False

        result = coordinated_reload(
            releases, candidate, idle=idle, drain=drain, stop=stop, start=start, healthy=healthy
        )
        from app.cli.files import write_text

        write_text(releases.directory.parent / "last-update.json", json.dumps(result))
        return result
