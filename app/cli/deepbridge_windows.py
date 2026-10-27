"""Standard-library Windows side of the WSL DeepBridge launcher."""

import argparse
import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from app.cli.control import ProjectLock, rpc

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / ".data/seekbridge-runtime.json"
RELAY_OWNER = ROOT / ".data/seekbridge-relay-owner.json"


def ensure_relay_owner(args, target_port):
    from app.cli.background import spawn_background

    if not isinstance(target_port, int) or not 1 <= target_port <= 65535:
        raise ValueError("Invalid target port")
    with ProjectLock(ROOT / ".data/deepbridge-relay-bootstrap.lock"):
        if rpc(RELAY_OWNER):
            return {"reused": True}
        with (ROOT / ".data/deepbridge-relay-owner.log").open("a") as log:
            spawn_background(
                [
                    sys.executable,
                    str(ROOT / "scripts/relay_owner.py"),
                    "--distro",
                    args.distro,
                    "--user",
                    args.user,
                    "--target-port",
                    str(target_port),
                    "--listen-port",
                    str(args.relay_port),
                ],
                cwd=ROOT,
                env={
                    **os.environ,
                    "SEEKBRIDGE_RUNTIME_LOG": str(ROOT / ".data/deepbridge-relay-owner.log"),
                },
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
            )
        return {"spawned": True}


def browser_url(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or not parsed.port
        or len(value) > 4096
    ):
        raise ValueError("Only a local Harness browser URL is accepted")
    return value


def ensure(args) -> dict:
    from app.cli.background import spawn_background
    from app.cli.launcher import stop_owned

    with ProjectLock(ROOT / ".data/deepbridge-bootstrap.lock"):
        current = rpc(RUNTIME)
        importing = getattr(args, "import_firefox", False)
        if current and not args.login and not importing:
            return {"running": True, "reused": True, "api_url": current["api_url"]}
        source_profile = None
        if importing:
            from app.cli.firefox_profiles import discover_firefox_profile

            source_profile = discover_firefox_profile()
        log_path = ROOT / ".data/deepbridge-gateway.log"
        if log_path.exists() and log_path.stat().st_size > 4 * 1024 * 1024 and not current:
            log_path.replace(log_path.with_suffix(".previous.log"))
        with log_path.open("a", encoding="utf-8") as log:
            if args.login or importing:
                with contextlib.redirect_stdout(log):
                    stop_owned()
            environment = os.environ.copy()
            environment.update(
                PORT=str(args.api_port),
                BROWSER_HEADLESS="false",
                DEEPTHINK_ENABLED="true" if args.think else "false",
                SEEKBRIDGE_WSL_DISTRO=args.distro,
                SEEKBRIDGE_WSL_USER=args.user,
                PYTHONUTF8="1",
                PYTHONIOENCODING="utf-8",
                SEEKBRIDGE_RUNTIME_LOG=str(log_path),
            )
            if args.browser:
                environment["BROWSER_CHANNEL"] = args.browser
            # A separate Windows owner retains the WSL interop lifetime.
            command = [sys.executable, str(ROOT / "seekbridge.py"), "--start"]
            if args.login:
                command.insert(2, "--login")
            if importing:
                command[2:2] = ["--import-firefox", str(source_profile)]
            process = spawn_background(
                command,
                cwd=ROOT,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
            )
        return {"spawned": True, "pid": process.pid}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["ensure", "stop", "open", "relay", "update"])
    parser.add_argument("--distro", default="")
    parser.add_argument("--user", default="")
    parser.add_argument("--api-port", type=int, default=8001)
    parser.add_argument("--relay-port", type=int, default=8002)
    parser.add_argument("--login", action="store_true")
    parser.add_argument("--import-firefox", action="store_true")
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--browser", choices=["chromium", "chrome", "msedge"])
    args = parser.parse_args(argv)
    if args.login and args.import_firefox:
        parser.error("Use either --login or --import-firefox.")
    if os.name != "nt":
        parser.error("This helper runs through Windows Python, not Linux Python")
    if not 1 <= args.api_port <= 65535 or not 1 <= args.relay_port <= 65535:
        parser.error("Invalid port")
    try:
        # This process is an installation helper, even when WSL launches it from
        # a user project. Relative configuration and key paths belong here.
        os.chdir(ROOT)
        if args.action == "ensure":
            result = ensure(args)
        elif args.action == "update":
            from app.cli.update_windows import reload_gateway

            payload = json.loads(sys.stdin.read(1024))
            result = reload_gateway(payload["candidate"])
        elif args.action == "relay":
            payload = json.loads(sys.stdin.read(8192))
            result = ensure_relay_owner(args, payload["target_port"])
        elif args.action == "open":
            payload = json.loads(sys.stdin.read(8192))
            os.startfile(browser_url(payload["url"]))
            result = {"opened": True}
        else:
            from app.cli.launcher import stop_owned

            # The CLI result is JSON only; keep routine drain messages off stdout.
            with contextlib.redirect_stdout(sys.stderr):
                stopped = stop_owned()
            rpc(RELAY_OWNER, "stop")
            result = {"stopped": stopped}
        print(json.dumps(result), flush=True)
        return 0
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        # Do not echo URLs/tokens, environment values or arbitrary subprocess output.
        print(
            json.dumps(
                {
                    "error": type(exc).__name__,
                    "message": "Windows launcher failed; "
                    "check .data/deepbridge-gateway.log or run deepbridge --status.",
                }
            )
        )
        return 1
