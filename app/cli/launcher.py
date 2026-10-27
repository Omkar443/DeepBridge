"""Standard-library bootstrap; runtime imports happen only inside the managed venv."""

import argparse
import asyncio
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import venv
import zipfile
from contextlib import ExitStack
from pathlib import Path

from app.cli.control import ControlServer, ProjectLock, rpc
from app.cli.files import write_text

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / ".data" / "seekbridge-runtime.json"
DEPENDENCIES = ("fastapi", "uvicorn", "pydantic_settings", "playwright", "httpx", "jsonschema")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="seekbridge.py",
        description="SeekBridge - login, serve and connect DeepSeek Harness.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python seekbridge.py --setup --login --start    First run (setup is also automatic)
  python seekbridge.py --login --start            Drain owned API, verify login, then restart
  python seekbridge.py --login --start --wsl      Windows API + relay for Linux dsh
  python seekbridge.py --start                    Reuse saved login; Ctrl+C stops cleanly
  python seekbridge.py --status                   Check API health and readiness
  python seekbridge.py --stop                     Gracefully stop this launcher's API
  python seekbridge.py --doctor                   Check Python, browser and configuration
  python seekbridge.py --harness-config           Write a dsh --patch overlay and instructions
  python seekbridge.py --export seekbridge.zip    Package source for another computer

Run from any directory using this script's full path. Copy/extract the whole project,
install Python 3.11+, and run --setup on each computer. Log in normally on that computer.
Linux: --setup --with-deps installs Chromium OS libraries (may need sudo).
Login closes only after verification; --keep-login-open lets you close it manually.
Run --wsl on Windows only. In WSL, run dsh against the generated provider overlay.
""",
    )
    for action, help_text in {
        "setup": "Install an isolated venv, dependencies and matching Chromium",
        "login": "Verify normal login; with --start, gracefully restart the owned API",
        "start": "Start the warm browser API in the foreground",
        "status": "Report health/readiness; exit nonzero if not ready",
        "stop": "Request graceful shutdown of the owned SeekBridge process",
        "doctor": "Check installation without sending prompts",
        "harness-config": "Generate an isolated DeepSeek Harness provider overlay",
        "harness-check": "Run a real isolated Harness tool-loop check (sends prompts)",
    }.items():
        result.add_argument("--" + action, action="store_true", help=help_text)
    result.add_argument(
        "--export", type=Path, metavar="ZIP", help="Create a source-only portable ZIP"
    )
    result.add_argument("--port", type=int, help="API port override (1-65535)")
    result.add_argument(
        "--browser",
        choices=["chromium", "chrome", "msedge"],
        help="DeepSeek browser; Chrome/Edge must already be installed (dedicated login profile)",
    )
    result.add_argument(
        "--import-firefox",
        nargs="?",
        const=Path("auto"),
        type=Path,
        metavar="PROFILE",
        help="Import Firefox DeepSeek login; auto-detect profile when omitted; use with --start",
    )
    result.add_argument(
        "--wsl",
        action="store_true",
        help="Windows: start a key-protected loopback relay for WSL Harness",
    )
    result.add_argument("--wsl-port", type=int, default=8002, help="WSL relay port (default: 8002)")
    mode = result.add_mutually_exclusive_group()
    mode.add_argument("--headed", action="store_true", help="Use visible Chromium (recommended)")
    mode.add_argument(
        "--headless", action="store_true", help="Use background Chromium if the site permits"
    )
    result.add_argument(
        "--keep-login-open", action="store_true", help="Close the login window manually"
    )
    result.add_argument(
        "--with-deps", action="store_true", help="Also install Linux browser OS libraries"
    )
    result.add_argument(
        "--dev", action="store_true", help="Include test and lint dependencies during setup"
    )
    result.add_argument("--output", type=Path, help="Output path for --harness-config")
    result.add_argument("--patch", type=Path, help="Existing provider overlay for --harness-check")
    result.add_argument(
        "--check", action="store_true", help="With --start: verify live PONG, then stop"
    )
    return result


def environment(args) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    cache = ROOT / ".data" / "browsers"
    # Windows' existing legacy cache is preserved; other OS installs use separate caches.
    if os.name != "nt":
        cache = cache / sys.platform
    env["PLAYWRIGHT_BROWSERS_PATH"] = str(cache)
    if args.port is not None:
        env["PORT"] = str(args.port)
    if args.browser:
        env["BROWSER_CHANNEL"] = args.browser
    if args.headed or args.headless:
        env["BROWSER_HEADLESS"] = "true" if args.headless else "false"
    if args.wsl:
        if os.name != "nt":
            raise RuntimeError(
                "Run --login --start --wsl in Windows PowerShell, then run dsh in WSL. "
                "For a separate Linux-hosted API, omit --wsl and use its own browser profile."
            )
        env["HOST"] = "127.0.0.1"
    return env


def venv_path() -> Path:
    primary = ROOT / ".venv"
    executable = primary / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if primary.exists() and not executable.exists():
        return ROOT / (".venv-windows" if os.name == "nt" else ".venv-linux")
    return primary


def run(command: list[str], env: dict[str, str]) -> None:
    try:
        subprocess.run(command, cwd=ROOT, env=env, check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"Setup command failed (exit {exc.returncode}); fix it and rerun --setup."
        ) from None


def require_disk_space(minimum_mib: int, directory: Path = ROOT) -> None:
    free = shutil.disk_usage(directory).free
    if free < minimum_mib * 1024 * 1024:
        raise RuntimeError(
            f"Only {free // (1024 * 1024)} MiB free on the project drive; "
            f"at least {minimum_mib} MiB is required. Free disk space before retrying."
        )


def write_config() -> None:
    destination = ROOT / ".env"
    if destination.exists():
        return
    contents = (ROOT / ".env.example").read_text(encoding="utf-8")
    contents = re.sub(r"(?m)^PORT=.*$", "PORT=8001", contents)
    contents = re.sub(r"(?m)^BROWSER_HEADLESS=.*$", "BROWSER_HEADLESS=false", contents)
    write_text(destination, contents, replace=False)


def setup(args, env: dict[str, str], target: Path) -> Path:
    if rpc(RUNTIME):
        raise RuntimeError("Stop SeekBridge with --stop before changing its environment.")
    require_disk_space(2048, ROOT)
    executable = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not executable.exists():
        print("Creating isolated Python environment...", flush=True)
        try:
            venv.EnvBuilder(with_pip=True).create(target)
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError(
                "Cannot create venv. On Linux install python3-venv, then retry."
            ) from None
    print("Installing SeekBridge dependencies...", flush=True)
    if subprocess.run(
        [str(executable), "-m", "pip", "--version"], env=env, capture_output=True
    ).returncode:
        run([str(executable), "-m", "ensurepip", "--upgrade"], env)
    install = [str(executable), "-m", "pip", "install"]
    if (ROOT / "requirements.lock").is_file():
        install.extend(["-c", str(ROOT / "requirements.lock")])
    run([*install, "-e", ".[dev]" if args.dev else "."], env)
    command = [str(executable), "-m", "playwright", "install"]
    if args.with_deps:
        command.append("--with-deps")
    command.append("chromium")
    run(command, env)
    write_config()
    print("Setup complete. Next: python seekbridge.py --login --start", flush=True)
    return executable


def export_project(destination: Path) -> None:
    destination = destination.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    require_disk_space(10, destination.parent)
    # An allowlist avoids bundling credentials, profiles, logs or unknown local artifacts.
    directories = (
        "app",
        "harness",
        "scripts",
        "examples",
        "tests",
        "docker",
        ".github",
        "maintenance",
    )
    filenames = (
        "deepbridge.py",
        "DEEPBRIDGE.md",
        "PROJECT_MEMORY.md",
        "INSTALL.md",
        "MAINTENANCE.md",
        "WEB_AUDIT.md",
        "REASONING_INTEGRITY.md",
        "AGENTS.md",
        "SKILLS.md",
        "TARGET_AUDITS.md",
        "RELIABILITY.md",
        "seekbridge.py",
        "pyproject.toml",
        "README.md",
        "VALIDATION.md",
        "HARNESS.md",
        "REPOSITORY_TREE.txt",
        ".env.example",
        ".gitignore",
        ".dockerignore",
        "Makefile",
        "Dockerfile",
        "requirements.lock",
        "PRODUCTION.md",
        "COMPATIBILITY.md",
        "docker-compose.yml",
    )
    files = [ROOT / name for name in filenames if (ROOT / name).is_file()]
    for directory in directories:
        for path in (ROOT / directory).rglob("*"):
            if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts:
                if path.name in {"LICENSE", "LICENSE-CONTENT", "NOTICE"} or path.suffix in {
                    ".py",
                    ".js",
                    ".mjs",
                    ".sh",
                    ".json",
                    ".md",
                    ".txt",
                    ".yml",
                    ".yaml",
                    ".woff2",
                }:
                    files.append(path)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.write(path, "seekbridge/" + path.relative_to(ROOT).as_posix())
    print(f"Portable source saved: {destination}\nExtract, then run --setup on the destination.")


def api_url(settings) -> str:
    host = settings.host
    if host in {"0.0.0.0", "::"}:
        host = "127.0.0.1" if host == "0.0.0.0" else "::1"
    return f"http://{'[' + host + ']' if ':' in host else host}:{settings.port}"


def read_status(settings) -> bool:
    import httpx

    owned = rpc(RUNTIME)
    url = owned["api_url"] if owned else api_url(settings)
    headers = {"Authorization": "Bearer " + (settings.local_api_key.get_secret_value() or "local")}
    try:
        with httpx.Client(timeout=5, trust_env=False, headers=headers) as client:
            response = client.get(url + "/ready")
            data = response.json()
        ready = response.status_code == 200 and data.get("ready") is True
        print(json.dumps({"api": url + "/v1", "owned": owned is not None, **data}, indent=2))
        return ready
    except (httpx.HTTPError, ValueError):
        print(f"API unreachable at {url}. Start it with --start.")
        return False


def doctor(settings) -> bool:
    from playwright.sync_api import Error, sync_playwright

    from app.browser.launch import launch_options

    with sync_playwright() as pw:
        installed = launch_options(pw, "chromium").get(
            "executable_path", pw.chromium.executable_path
        )
        chromium_installed = Path(installed).is_file()
        if settings.browser_channel == "chromium":
            ok = chromium_installed
        else:
            try:
                # Check the requested installed channel without opening any
                # website or touching its persistent login profile.
                browser = pw.chromium.launch(
                    headless=True,
                    chromium_sandbox=True,
                    timeout=20000,
                    **launch_options(pw, settings.browser_channel),
                )
                browser.close()
                ok = True
            except Error:
                ok = False
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "platform": platform.system(),
                "project": str(ROOT),
                "venv": sys.prefix,
                "chromium_installed": chromium_installed,
                "browser_channel": settings.browser_channel,
                "selected_browser_available": ok,
                "config_exists": (ROOT / ".env").is_file(),
                "profile": str(settings.browser_profile_path.resolve()),
                "browser_mode": "background" if settings.browser_headless else "visible",
                "api": api_url(settings) + "/v1",
                "harness_model": "deepseek-ui-harness",
                "workers": settings.browser_workers,
                "project_disk_free_mib": shutil.disk_usage(ROOT).free // (1024 * 1024),
            },
            indent=2,
        )
    )
    if not ok:
        if settings.browser_channel == "chromium":
            print("Run --setup to install Chromium. Linux missing libraries: --setup --with-deps.")
        else:
            print("Install the selected Chrome/Edge browser and check its launch policies.")
    return ok


def harness_config(settings, output: Path | None, wsl: bool = False, wsl_port: int = 8002) -> None:
    from app.cli.harness import write_harness_config

    write_harness_config(
        settings, output or ROOT / "seekbridge.dsh.yml", wsl=wsl, wsl_port=wsl_port
    )


def stop_owned() -> bool:
    """Drain the authenticated instance and wait for its browser lifecycle lock."""
    owned = rpc(RUNTIME)
    if not owned:
        return False
    instance = owned["instance"]
    if not rpc(RUNTIME, "stop", expected_instance=instance):
        raise RuntimeError("The owned API changed or became unreachable; use --status and retry.")
    print("Graceful shutdown requested. Active work drains before Chromium closes.", flush=True)
    rpc(RUNTIME, "wait", timeout=121, expected_instance=instance)
    # Closing control sockets can drop the wait reply before __exit__ releases its lock.
    # Acquiring that lock confirms Chromium and the relay have finished closing.
    deadline = time.monotonic() + 5
    while True:
        try:
            with ProjectLock(RUNTIME.with_suffix(".lock")):
                break
        except RuntimeError:
            if time.monotonic() >= deadline:
                raise RuntimeError("Shutdown is still draining; use --status and retry.") from None
            time.sleep(0.05)
    print("SeekBridge stopped.", flush=True)
    return True


def start(settings, check: bool = False, wsl: bool = False, wsl_port: int = 8002) -> int:
    from app.cli.runtime_logs import install_runtime_output

    install_runtime_output()
    import uvicorn

    from app.main import create_app

    require_disk_space(256, ROOT)

    if rpc(RUNTIME):
        raise RuntimeError("SeekBridge already runs. Use --status or --stop first.")
    family = socket.AF_INET6 if ":" in settings.host else socket.AF_INET
    with socket.socket(family) as probe:
        try:
            probe.bind((settings.host, settings.port))
        except OSError:
            raise RuntimeError(
                f"Port {settings.port} is unavailable. Choose --port PORT; no process was stopped."
            ) from None
    application = create_app(settings)
    if check:
        from app.cli.check import attach_check

        attach_check(application, settings)
    application.state.http_started = asyncio.Event()

    class ManagedServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                application.state.http_started.set()

    server = ManagedServer(
        uvicorn.Config(
            application,
            host=settings.host,
            port=settings.port,
            workers=1,
            log_level=settings.log_level.lower(),
            access_log=False,
            timeout_graceful_shutdown=settings.shutdown_timeout_seconds,
        )
    )
    if check:
        application.state.check_server = server
    print(
        f"SeekBridge API: {api_url(settings)}/v1\n"
        "Models: deepseek-ui (text), deepseek-ui-harness (agent tools)\n"
        "Keep this terminal and Chromium open. Ctrl+C or --stop closes cleanly.",
        flush=True,
    )
    relay = None
    with ExitStack() as stack:
        stack.enter_context(
            ControlServer(RUNTIME, lambda: setattr(server, "should_exit", True), api_url(settings))
        )
        if wsl:
            from app.cli.wsl import WSLRelay

            relay = stack.enter_context(
                WSLRelay(
                    ROOT, settings.port, wsl_port, lambda: setattr(server, "should_exit", True)
                )
            )
        server.run()
    if (relay and relay.failed) or not server.started:
        return 1
    return 0 if not check or getattr(application.state, "check_passed", False) else 1


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    options = parser()
    args = options.parse_args(args_list)
    for field in ("output", "patch", "import_firefox"):
        path = getattr(args, field)
        if field == "import_firefox" and path == Path("auto"):
            continue
        if path is not None and not path.is_absolute():
            setattr(args, field, Path(os.environ.get("SEEKBRIDGE_CALLER_DIR", os.getcwd())) / path)
    actions = [
        args.setup,
        args.login,
        args.start,
        args.status,
        args.stop,
        args.doctor,
        args.harness_config,
        args.harness_check,
        args.export is not None,
        args.import_firefox is not None,
    ]
    if not any(actions):
        options.print_help()
        return 0
    if args.port is not None and not 1 <= args.port <= 65535:
        options.error("--port must be between 1 and 65535")
    if not 1 <= args.wsl_port <= 65535:
        options.error("--wsl-port must be between 1 and 65535")
    exclusive = [
        args.status,
        args.stop,
        args.doctor,
        args.harness_config,
        args.harness_check,
        args.export is not None,
    ]
    if sum(exclusive) > 1 or (
        any(exclusive) and any([args.setup, args.login, args.start, args.import_firefox])
    ):
        options.error("Use one maintenance action, or combine --setup --login --start.")
    if args.with_deps and not args.setup:
        options.error("--with-deps requires --setup")
    if args.dev and not args.setup:
        options.error("--dev requires --setup")
    if args.output and not args.harness_config:
        options.error("--output requires --harness-config")
    if args.patch and not args.harness_check:
        options.error("--patch requires --harness-check")
    if args.check and not args.start:
        options.error("--check requires --start")
    if args.keep_login_open and not args.login:
        options.error("--keep-login-open requires --login")
    if args.import_firefox and args.login:
        options.error("Use either --import-firefox or --login, optionally with --start.")
    try:
        if sys.version_info < (3, 11):  # noqa: UP036 -- launcher runs before installation
            raise RuntimeError("Install Python 3.11 or newer.")
        if args.export:
            export_project(args.export)
            return 0
        if args.stop:
            if stop_owned():
                return 0
            print("No owned SeekBridge process is running; nothing was stopped.")
            return 1
        target = venv_path()
        executable = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        env = environment(args)
        if args.import_firefox == Path("auto"):
            from app.cli.firefox_profiles import discover_firefox_profile

            # Discovery must succeed before draining any running browser/API.
            args.import_firefox = discover_firefox_profile()
        if (args.login or args.import_firefox) and args.start:
            stop_owned()
        env.setdefault("SEEKBRIDGE_CALLER_DIR", os.getcwd())
        installed = (
            subprocess.run(
                [str(executable), "-c", "import " + ",".join(DEPENDENCIES)],
                cwd=ROOT,
                env=env,
                capture_output=True,
            ).returncode
            == 0
            if executable.exists()
            else False
        )
        if args.setup or (not installed and (args.start or args.login or args.import_firefox)):
            with ProjectLock(RUNTIME.with_suffix(".lock")):
                executable = setup(args, env, target)
        elif not installed:
            raise RuntimeError("Runtime is missing. Run python seekbridge.py --setup first.")
        if Path(sys.prefix).resolve() != target.resolve() or args.setup:
            forwarded = [
                item for item in args_list if item not in {"--setup", "--dev", "--with-deps"}
            ]
            if not forwarded:
                return 0
            return subprocess.run(
                [str(executable), str(ROOT / "seekbridge.py"), *forwarded],
                cwd=ROOT,
                env=env,
            ).returncode
        os.chdir(ROOT)
        os.environ.update(env)
        from app.config import Settings

        settings = Settings()
        key_path = ROOT / ".data" / "seekbridge-api-key"
        if (
            args.wsl or args.start or args.harness_config
        ) and not settings.local_api_key.get_secret_value():
            import secrets

            key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            write_text(key_path, secrets.token_urlsafe(32), replace=False)
        if not settings.local_api_key.get_secret_value() and key_path.is_file():
            from pydantic import SecretStr

            cached_key = key_path.read_text(encoding="utf-8").strip()
            if not cached_key:
                raise RuntimeError(
                    "Cached API key is empty. Stop SeekBridge, restore disk space, "
                    "and remove only .data/seekbridge-api-key before restarting."
                )
            settings.local_api_key = SecretStr(cached_key)
        if args.status:
            return 0 if read_status(settings) else 1
        if args.doctor:
            return 0 if doctor(settings) else 1
        if args.harness_config:
            harness_config(settings, args.output, args.wsl, args.wsl_port)
            return 0
        if args.harness_check:
            import shlex

            check_env = os.environ.copy()
            check_env["SEEKBRIDGE_API_KEY"] = settings.local_api_key.get_secret_value() or "local"
            script = ROOT / "scripts" / "check_harness.mjs"
            if args.wsl:
                from app.cli.wsl import linux_path

                # Environment forwarding avoids secrets in argv or generated patch files.
                existing = check_env.get("WSLENV", "")
                check_env["WSLENV"] = existing + (":" if existing else "") + "SEEKBRIDGE_API_KEY"
                command = [
                    "wsl.exe",
                    "--exec",
                    "bash",
                    "-lc",
                    "node "
                    + shlex.quote(linux_path(script))
                    + (" " + shlex.quote(linux_path(args.patch)) if args.patch else ""),
                ]
            else:
                command = ["node", str(script)]
                if args.patch:
                    command.append(str(args.patch))
            return subprocess.run(command, cwd=ROOT, env=check_env).returncode
        if args.import_firefox:
            if rpc(RUNTIME):
                raise RuntimeError(
                    "The API owns the destination profile. Combine import with --start."
                )
            from app.cli.firefox_session import import_firefox_session

            with ProjectLock(RUNTIME.with_suffix(".lock")):
                report = asyncio.run(import_firefox_session(args.import_firefox, settings))
                write_text(ROOT / ".data/firefox-session-import-report.json", json.dumps(report))
                print(json.dumps(report), flush=True)
        if args.login:
            if rpc(RUNTIME):
                raise RuntimeError(
                    "The API owns Chromium. Use --login --start to drain it and log in, "
                    "or --stop before login alone."
                )
            from app.cli.__main__ import browser_command

            with ProjectLock(RUNTIME.with_suffix(".lock")):
                asyncio.run(
                    browser_command(
                        "login",
                        settings=settings,
                        close_login_on_success=not args.keep_login_open,
                    )
                )
        if args.start:
            write_config()
            return start(settings, args.check, args.wsl, args.wsl_port)
        return 0
    except KeyboardInterrupt:
        print("SeekBridge cancelled.")
        return 130
    except (OSError, RuntimeError) as exc:
        print(f"SeekBridge: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # Do not echo validation input, browser launch arguments or credential values.
        print(
            f"SeekBridge failed ({type(exc).__name__}). Run --doctor; check .env and login.",
            file=sys.stderr,
        )
        return 1
