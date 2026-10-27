"""One WSL command, using only Python's standard library on the Linux side."""

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from app.cli.control import ControlServer, ProjectLock, rpc
from app.cli.files import write_text
from app.maintenance.compatibility import HARNESS_VERSION
from app.protocol.timeouts import transport_timeout_ms

ROOT = Path(__file__).resolve().parents[2]


class NoControlRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A loopback status/control route must never forward a local bearer key.
        return None


HTTP = build_opener(ProxyHandler({}), NoControlRedirect())
STATUS_BODY_LIMIT = 262144


def status_body(response):
    raw = response.read(STATUS_BODY_LIMIT + 1)
    if len(raw) > STATUS_BODY_LIMIT:
        raise ValueError("Status response exceeds its bounded metadata limit")
    return json.loads(raw)


def parser():
    result = argparse.ArgumentParser(
        prog="deepbridge",
        description="Start the DeepBridge Harness workspace and Windows browser gateway together.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  deepbridge --think                   Start/reuse Harness with DeepThink
  deepbridge --login --think           Sign in manually in the Windows browser
  deepbridge --import-firefox --think  Transfer saved Firefox login to Chromium
  deepbridge --status                  Check gateway and Harness
  deepbridge --doctor                  Diagnose all 12 maintenance areas (read-only)
  deepbridge --manual 1                Show the repair guide for one area
  deepbridge --self-test 1             Run isolated regression tests for that area
  deepbridge --skills-check            Validate the bundled testing skill library
  deepbridge --skills-sync             Publish reviewed skills without a restart
  deepbridge --skill-new my-web-check  Create an editable project-local skill

Firefox import automatically finds your Windows Firefox profile; no path needed.
Sign in to DeepSeek in Firefox first. Import restarts the owned browser/API;
Harness chats remain saved. DeepSeek may still request normal verification.
Run in your project folder. Ctrl+C closes Harness; the browser/API stay warm.
--stop gracefully stops the managed stack.""",
    )
    actions = result.add_mutually_exclusive_group()
    actions.add_argument(
        "--install", action="store_true", help="Install the WSL deepbridge command"
    )
    actions.add_argument("--skills-list", action="store_true", help="List bundled Harness skills")
    actions.add_argument(
        "--skills-sync",
        action="store_true",
        help="Update managed skills without restarting Harness",
    )
    actions.add_argument(
        "--skills-check", action="store_true", help="Validate bundled skill references"
    )
    actions.add_argument("--skill-new", metavar="NAME", help="Create a project-local web skill")
    actions.add_argument(
        "--doctor",
        nargs="?",
        const="all",
        metavar="1..12",
        help="Read-only module diagnostics; no prompts/restarts",
    )
    actions.add_argument(
        "--manual",
        type=int,
        choices=range(1, 13),
        metavar="1..12",
        help="Show a module maintenance guide",
    )
    actions.add_argument(
        "--self-test",
        type=int,
        choices=range(1, 13),
        metavar="1..12",
        help="Run isolated module tests in the Windows gateway runtime",
    )
    actions.add_argument(
        "--audit-benchmark",
        action="store_true",
        help="Run six disposable local web-audit benchmarks; no provider requests",
    )
    actions.add_argument(
        "--reasoning-benchmark",
        action="store_true",
        help="Run local prompt, evidence and installed-Harness integrity benchmarks",
    )
    result.add_argument("--support-report", type=Path, help="New redacted JSON report (--doctor)")
    result.add_argument("--skill-description", help="Description for --skill-new NAME")
    actions.add_argument(
        "--status", action="store_true", help="Show gateway and managed Harness status"
    )
    actions.add_argument(
        "--memory-status",
        action="store_true",
        help="Show durable project archive counts (no prompts)",
    )
    actions.add_argument(
        "--stop", action="store_true", help="Stop managed Harness, owned API and relay"
    )
    result.add_argument(
        "--restart-harness",
        action="store_true",
        help="Reload managed Harness plugins, preserving saved chats and the warm browser/API",
    )
    result.add_argument(
        "--login", action="store_true", help="Verify Windows login, then start everything"
    )
    result.add_argument(
        "--import-firefox",
        action="store_true",
        help="Auto-detect saved Windows Firefox DeepSeek login, import it, then start Harness",
    )
    result.add_argument(
        "--browser",
        choices=["chromium", "chrome", "msedge"],
        help="Installed browser with a dedicated profile; use --login to switch a running API",
    )
    mode = result.add_mutually_exclusive_group()
    mode.add_argument(
        "--think", action="store_true", help="Enable live DeepThink for subsequent requests"
    )
    mode.add_argument(
        "--fast", action="store_true", help="Alias for ordinary chat without DeepThink"
    )
    result.add_argument(
        "--no-open", action="store_true", help="Keep the Harness browser tab closed"
    )
    result.add_argument(
        "--gateway-only", action="store_true", help="Start/reuse the API without Harness"
    )
    result.add_argument(
        "--target-account", default="default", help="Separate target account/profile label"
    )
    result.add_argument(
        "--target-role", help="Human-described target role; verify permissions with evidence"
    )
    result.add_argument(
        "--target", help="Open an HTTPS audit target in a separate visible browser for manual login"
    )
    result.add_argument(
        "--close-target", help="Close one target session; retain its audit evidence"
    )
    result.add_argument(
        "--target-read-path", action="append", help="Allowed read path prefix; repeat"
    )
    result.add_argument(
        "--target-write-path", action="append", help="Allowed write path prefix; repeat"
    )
    result.add_argument(
        "--target-write-method", action="append", choices=["POST", "PUT", "PATCH", "DELETE"]
    )
    result.add_argument(
        "--target-application-access",
        action="store_true",
        help="Authorize normal app/API actions for this test target without per-action approval",
    )
    result.add_argument(
        "--target-default-access",
        choices=["application", "scoped"],
        help="Saved application-access preference for future declared targets",
    )
    result.add_argument(
        "--target-asset-origin", action="append", help="Additional trusted CDN origin; repeat"
    )
    result.add_argument(
        "--target-application-origin",
        action="append",
        help="Additional trusted app/API origin; repeat",
    )
    result.add_argument(
        "--project", type=Path, help="Harness workspace (default: current directory)"
    )
    result.add_argument(
        "--profile", default="seekbridge", help="Harness profile (default: seekbridge)"
    )
    result.add_argument("--port", type=int, help="Harness port; default 3081 or an available port")
    result.add_argument(
        "--api-port", type=int, default=8001, help="Windows API port on a fresh start"
    )
    result.add_argument(
        "--relay-port", type=int, default=8002, help="WSL relay port (default 8002)"
    )
    result.add_argument(
        "--startup-timeout", type=int, default=300, help="Startup/login deadline in seconds"
    )
    result.add_argument("--windows-python", help="Override the Windows Python executable")
    return result


def require_wsl():
    if sys.platform != "linux" or not os.environ.get("WSL_DISTRO_NAME"):
        raise RuntimeError("Run deepbridge inside WSL. The browser automation stays on Windows.")
    if sys.version_info < (3, 11):  # noqa: UP036 -- bootstrap runs before dependency checks
        raise RuntimeError("WSL Python 3.11+ is required")


def state_directory():
    identity = os.environ.get("WSL_DISTRO_NAME", "wsl") + "-" + str(os.getuid())
    return ROOT / ".data/deepbridge" / re.sub(r"[^a-zA-Z0-9_-]", "_", identity)


def api_key():
    if os.environ.get("SEEKBRIDGE_API_KEY"):
        return os.environ["SEEKBRIDGE_API_KEY"]
    # Read the local configured key without importing the Windows dependencies.
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.partition("=")
            if separator and name.strip().upper() == "LOCAL_API_KEY":
                parts = shlex.split(value, comments=True)
                if len(parts) == 1 and parts[0]:
                    return parts[0]
    key_file = ROOT / ".data/seekbridge-api-key"
    return key_file.read_text().strip() if key_file.is_file() else ""


def http_json(port, path, *, body=None, timeout=3):
    key = api_key()
    data = json.dumps(body).encode() if body is not None else None
    request = Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    try:
        with HTTP.open(request, timeout=timeout) as response:
            return response.status, status_body(response)
    except HTTPError as exc:
        try:
            return exc.code, status_body(exc)
        except ValueError:
            return exc.code, {}
    except (URLError, OSError, ValueError):
        return 0, {}


def windows_path(path):
    return subprocess.run(
        ["wslpath", "-w", str(path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    ).stdout.strip()


def windows_python(override=None):
    if override:
        candidate = Path(override)
        if not candidate.is_file():
            raise RuntimeError(
                "--windows-python must be an existing WSL-mounted Windows executable"
            )
        return [str(candidate)]
    managed = ROOT / ".venv/Scripts/python.exe"
    if managed.is_file():
        return [str(managed)]
    py = shutil.which("py.exe")
    if py:
        return [py, "-3"]
    candidate = shutil.which("python.exe")
    if candidate:
        return [candidate]
    raise RuntimeError("Install Windows Python 3.11+, or pass --windows-python")


def windows_helper(args, action, payload=None):
    command = windows_python(args.windows_python) + [
        windows_path(ROOT / "scripts/deepbridge_windows.py"),
        action,
        "--distro",
        os.environ["WSL_DISTRO_NAME"],
        "--user",
        os.environ.get("USER", ""),
        "--api-port",
        str(args.api_port),
        "--relay-port",
        str(args.relay_port),
    ]
    if action == "ensure":
        if args.login:
            command.append("--login")
        if args.import_firefox:
            command.append("--import-firefox")
        if args.think:
            command.append("--think")
        if args.browser:
            command.extend(["--browser", args.browser])
    result = subprocess.run(
        command,
        input=json.dumps(payload) if payload is not None else None,
        capture_output=True,
        text=True,
        timeout=180 if action == "update" else 90,
    )
    try:
        response = json.loads(result.stdout)
    except ValueError:
        raise RuntimeError(
            "Windows Python could not start DeepBridge; check its installation"
        ) from None
    if result.returncode or response.get("error"):
        raise RuntimeError(response.get("message", "Windows helper failed"))
    return response


def ensure_relay(args, api_port):
    state = ROOT / ".data/seekbridge-wsl-runtime.json"
    current = rpc(state)
    if current:
        if urlsplit(current["api_url"]).port != args.relay_port:
            raise RuntimeError("An owned relay uses another port; match --relay-port or use --stop")
        return
    managed_python = ROOT / ".venv/Scripts/python.exe"
    if not managed_python.is_file():
        raise RuntimeError(
            "Windows setup has not finished; wait or check .data/deepbridge-gateway.log"
        )
    # Retain the wsl.exe host in a detached Windows owner. Its interop pipes
    # must not depend on the lifetime of this shell or launcher process.
    windows_helper(args, "relay", {"target_port": api_port})
    until = time.monotonic() + 40
    while time.monotonic() < until:
        if rpc(state):
            return
        time.sleep(0.1)
    raise RuntimeError("The WSL relay could not start; check .data/deepbridge-relay-owner.log")


def ensure_gateway(args):
    code, health = http_json(args.relay_port, "/health")
    if args.browser and not (args.login or args.import_firefox) and code == 200:
        preference_status, preferences = http_json(args.relay_port, "/internal/preferences")
        if preference_status != 200 or preferences.get("browser_channel") != args.browser:
            raise RuntimeError(
                "Switching the running DeepSeek browser requires normal login. "
                f"Run deepbridge --browser {args.browser} --login --think."
            )
    if args.target and not args.think and not args.fast and code == 200:
        preference_status, preferences = http_json(args.relay_port, "/internal/preferences")
        if preference_status == 200:
            args.think = bool(preferences.get("deepthink_enabled", False))
    if args.login or args.import_firefox or code != 200 or not health.get("alive"):
        print("DeepBridge: starting the Windows browser gateway…", flush=True)
        result = windows_helper(args, "ensure")
        port = urlsplit(result.get("api_url", f"http://127.0.0.1:{args.api_port}")).port
        until = time.monotonic() + args.startup_timeout
        while not (ROOT / ".venv/Scripts/python.exe").is_file():
            if time.monotonic() >= until:
                raise RuntimeError("Windows setup timed out; check .data/deepbridge-gateway.log")
            time.sleep(0.5)
        ensure_relay(args, port)
    until = time.monotonic() + args.startup_timeout
    announced = None
    while time.monotonic() < until:
        status, ready = http_json(args.relay_port, "/ready")
        if status == 200 and ready.get("ready"):
            break
        if status == 503 and ready.get("error") is None and ready.get("storage_ready") is True:
            _, stats = http_json(args.relay_port, "/internal/stats")
            if stats.get("active_workers", 0) > 0:
                # Reopen Harness immediately during a long active audit. New
                # requests still use normal bounded queue admission.
                break
        reason = ready.get("error") or "starting or processing another request"
        if status == 401:
            raise RuntimeError("Local API key rejected; check SEEKBRIDGE_API_KEY and LOCAL_API_KEY")
        if reason in {
            "rate_limited",
            "concurrency_limited",
            "upstream_access_denied",
            "upstream_unavailable",
            "insufficient_storage",
        }:
            raise RuntimeError(
                f"Gateway paused: {reason}. Resolve it normally; no prompts were sent."
            )
        if reason != announced:
            if reason in {"authentication_required", "service_challenge"}:
                print(
                    "DeepBridge: complete normal login/verification in Windows Chromium; "
                    "waiting for chat readiness…",
                    flush=True,
                )
            else:
                print("DeepBridge: waiting for the gateway…", flush=True)
            announced = reason
        time.sleep(0.5)
    else:
        raise RuntimeError(
            "Gateway readiness timed out. Its window stays open; use --status or --login."
        )
    status, _ = http_json(
        args.relay_port,
        "/internal/preferences",
        body={"deepthink_enabled": args.think},
    )
    if status != 200:
        raise RuntimeError(
            "The running gateway needs the DeepBridge update; use --stop, then deepbridge"
        )
    print(
        "DeepBridge: gateway connected · " + ("live thinking" if args.think else "default mode"),
        flush=True,
    )


def node_runtime():
    candidates = []
    candidate = shutil.which("node")
    if candidate:
        candidates.append(Path(candidate))
    versions = Path.home() / ".nvm/versions/node"
    candidates.extend(sorted(versions.glob("v*/bin/node"), reverse=True))
    for candidate in candidates:
        if str(candidate).startswith("/mnt/") or not candidate.is_file():
            continue
        version = subprocess.run(
            [str(candidate), "--version"], capture_output=True, text=True, timeout=10
        )
        if version.returncode == 0 and re.match(r"v(?:2[4-9]|[3-9]\d)\.", version.stdout):
            return candidate.resolve()
    raise RuntimeError("Install Node.js 24+ in WSL (not Windows Node); then run deepbridge again")


def harness_runtime(node):
    candidates = []
    executable = shutil.which("dsh")
    if executable:
        candidates.append(Path(executable))
    candidates += [
        Path.home() / ".npm-global/bin/dsh",
        node.parent / "dsh",
        Path.home() / ".local/share/deepbridge/harness/node_modules/.bin/dsh",
    ]
    for candidate in candidates:
        if candidate.is_file() and not str(candidate).startswith("/mnt/"):
            return candidate.resolve()
    npm = node.parent / "npm"
    if not npm.exists():
        raise RuntimeError(
            "Install @deepseek-ai/dsh in WSL; the selected Node installation lacks npm"
        )
    print("DeepBridge: installing Harness in its isolated WSL directory…", flush=True)
    directory = Path.home() / ".local/share/deepbridge/harness"
    environment = os.environ.copy()
    environment["PATH"] = str(node.parent) + os.pathsep + environment.get("PATH", "")
    subprocess.run(
        [str(npm), "install", "--prefix", str(directory), "@deepseek-ai/dsh@" + HARNESS_VERSION],
        env=environment,
        check=True,
        timeout=600,
    )
    return (directory / "node_modules/.bin/dsh").resolve(strict=True)


def project_archive_root():
    # Native Linux storage gives reliable private modes and SQLite WAL locking.
    return Path.home() / ".local/share/deepbridge/projects"


def full_history_presets(
    directory, entry, gateway_port=8002, archive_root=None, request_timeout_seconds=900
):
    """Install verified project-context handoffs into private copies of shipped presets.

    Keep preset ids so existing sessions retain their tools. Never edit the
    installed Harness or the user's authored presets. Fail on unknown layouts.
    """
    package = entry.parent.parent
    manifest = package / "package.json"
    if manifest.is_file() and json.loads(manifest.read_text()).get("version") != HARNESS_VERSION:
        raise RuntimeError(
            "Project memory is validated with Harness 0.1.5-rc.3; install that version"
        )
    source = package / "node_modules/@deepseek-ai/dsh-agent-presets/presets"
    if not source.is_dir():
        raise RuntimeError(
            "Unsupported Harness preset layout; full-history policy cannot be verified"
        )
    destination = directory / "presets"
    dependencies = package / "node_modules"
    for name in (
        "project-memory",
        "website-search",
        "target-browser",
        "recovery-ui",
        "chat-cleanup",
        "operations",
        "branding",
    ):
        module = directory / name
        shutil.copytree(ROOT / "harness" / name, module, dirs_exist_ok=True)
        if sys.platform != "win32" and dependencies.is_dir():
            link = module / "node_modules"
            if link.is_symlink() and link.resolve() != dependencies.resolve():
                link.unlink()
            if not link.exists():
                link.symlink_to(dependencies.resolve(), target_is_directory=True)
    # Cleanup must execute the admitted worker, even if a newer release is on disk.
    executor = directory / "chat-cleanup/executor/app/cli"
    executor.mkdir(parents=True, exist_ok=True)
    for name in ("native_cleanup_worker.py", "chat_cleanup.py", "files.py", "__init__.py"):
        shutil.copy2(ROOT / "app/cli" / name, executor / name)
    shutil.copy2(ROOT / "app/__init__.py", executor.parent / "__init__.py")
    # Native filesystem provider reads bodies on demand. No source repository or
    # external skills installation is required on the destination computer.
    labs = ROOT / "harness/skill-labs.json"
    candidates = set(json.loads(labs.read_text())) if labs.is_file() else set()
    shutil.copytree(
        ROOT / "harness/skills",
        directory / "skills",
        dirs_exist_ok=True,
        ignore=lambda root, names: (
            [name for name in names if name in candidates]
            if Path(root) == ROOT / "harness/skills"
            else []
        ),
    )
    plugin = directory / "project-memory"
    memory_config = {
        "archiveRoot": str((archive_root or project_archive_root()).resolve()),
        "gateway": f"http://127.0.0.1:{gateway_port}",
        "requestTimeoutMs": transport_timeout_ms(request_timeout_seconds),
        "idleTimeoutMs": transport_timeout_ms(request_timeout_seconds),
    }
    for preset in source.iterdir():
        composition = preset / "agent.cordis.yml"
        if not composition.is_file():
            continue
        text = composition.read_text(encoding="utf-8")
        pattern = (
            r"(?m)^([ \t]*)- id: compaction-basic\n"
            r"\1  name: '@deepseek-ai/dsh-compaction-basic'[ \t]*$"
        )
        text, count = re.subn(
            pattern,
            lambda match: (
                match[1]
                + "- id: compaction-basic\n"
                + match[1]
                + "  name: "
                + json.dumps(str((plugin / "index.mjs").resolve()))
                + "\n"
                + match[1]
                + "  config: "
                + json.dumps(memory_config)
            ),
            text,
        )
        if "@deepseek-ai/dsh-compaction-basic" in text and count != 1:
            raise RuntimeError(
                "Harness compaction layout changed; refusing unverified context policy"
            )
        # Manual /compact remains an explicit user choice; its automatic pruner
        # cannot silently discard tool evidence even if it is invoked manually.
        text = re.sub(
            r"(?m)^([ \t]*)- id: tool-result-pruner$",
            r"\1- id: tool-result-pruner\n\1  disabled: true",
            text,
        )
        text = re.sub(
            r"(?m)^(\s*)searchTimeoutMs: 60000$",
            lambda match: (
                match[1] + f"searchTimeoutMs: {transport_timeout_ms(request_timeout_seconds)}"
            ),
            text,
        )
        target = destination / preset.name
        shutil.copytree(preset, target, dirs_exist_ok=True)
        write_text(target / "agent.cordis.yml", text)
    if not (destination / "standard/agent.cordis.yml").is_file():
        raise RuntimeError("Harness standard preset is missing")
    return destination


def memory_status(directory, project):
    identity = hashlib.sha256(str(project.resolve()).encode()).hexdigest()
    path = project_archive_root() / identity / "project.sqlite"
    result = {"project_id": identity, "archive_exists": path.is_file()}
    if path.is_file():
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as database:
            result["archived_events"] = database.execute("SELECT count(*) FROM events").fetchone()[
                0
            ]
            result["archived_sessions"] = database.execute(
                "SELECT count(*) FROM cursors"
            ).fetchone()[0]
            result["handoffs"] = database.execute(
                "SELECT count(*) FROM events WHERE type='compaction/end' "
                "AND json_extract(json,'$.data.error') IS NULL"
            ).fetchone()[0]
            result["project_records"] = database.execute("SELECT count(*) FROM records").fetchone()[
                0
            ]
    return result


def harness_overlay(path, args, timeout, presets=None):
    from app.updates import manifest as source_manifest
    from app.updates import version as source_version

    provider = {
        "displayName": "DeepBridge",
        "apiKeyEnv": "SEEKBRIDGE_API_KEY",
        "api": "openai-completions",
        "baseURL": f"http://127.0.0.1:{args.relay_port}/v1",
        "timeoutMs": max(240000, int((timeout + 30) * 1000)),
        "streamIdleTimeoutMs": max(240000, int((timeout + 30) * 1000)),
        "retryPolicy": {"mode": "normal", "maxRetries": 0},
        "compat": {
            "supportsDeveloperRole": False,
            "supportsStore": False,
            "supportsUsageInStreaming": False,
            "supportsReasoningEffort": False,
            "maxTokensField": "max_tokens",
        },
        "models": [
            {
                "id": "deepseek-ui-harness",
                "name": "DeepBridge",
                # Planning budgets only: the browser has a character limit and
                # cannot enforce native API token caps. No history is trimmed.
                "contextWindow": 32768,
                "maxTokens": 32768,
                "input": ["text"],
                "reasoningEfforts": False,
            }
        ],
    }
    overlay = [
        {"id": "llm-pi-ai", "config": {"providers": {"seekbridge": provider}}},
        {
            "id": "agent-default-model",
            "config": {"provider": "seekbridge", "model": "deepseek-ui-harness"},
        },
    ]
    if presets:
        overlay.append(
            {
                "id": "agent-presets",
                "config": {
                    "default": "standard",
                    "includeShippedRoot": False,
                    "roots": [{"path": str(presets), "trust": "system"}],
                },
            }
        )
        overlay.extend(
            [
                {
                    "id": "session-persistence-jsonl",
                    "disabled": True,
                },
                {"id": "web-search-deepseek", "disabled": True},
                {"id": "ui-brand-official", "disabled": True},
                {
                    "id": "agent-loop",
                    "disabled": True,
                },
                {
                    "id": "workspace",
                    "disabled": True,
                },
                {
                    "id": "session-projection-cache",
                    "disabled": True,
                },
                {"id": "web", "config": {"searchProvider": "deepbridge-website"}},
                {
                    "insert": [
                        {
                            "id": "deepbridge-branding",
                            "name": str((presets.parent / "branding/index.mjs").resolve()),
                        },
                        {
                            "id": "deepbridge-agent-loop",
                            "name": str((presets.parent / "chat-cleanup/agent-loop.mjs").resolve()),
                            "config": {"agents": []},
                        },
                        {
                            "id": "deepbridge-workspace",
                            "name": str((presets.parent / "chat-cleanup/workspace.mjs").resolve()),
                        },
                        {
                            "id": "deepbridge-projection-cache",
                            "name": str(
                                (presets.parent / "chat-cleanup/projection-cache.mjs").resolve()
                            ),
                            "config": {"writeEveryEvents": 200, "writeIntervalMs": 5000},
                        },
                        {
                            "id": "deepbridge-session-persistence",
                            "name": str((presets.parent / "recovery-ui/persistence.mjs").resolve()),
                            "config": {
                                "root": str(
                                    Path(os.environ.get("DSH_HOME", str(Path.home() / ".dsh")))
                                    .expanduser()
                                    .resolve()
                                    / "sessions"
                                )
                            },
                        },
                        {
                            "id": "deepbridge-website-search",
                            "name": str((presets.parent / "website-search/index.mjs").resolve()),
                            "config": {
                                "gateway": f"http://127.0.0.1:{args.relay_port}",
                                "requestTimeoutMs": transport_timeout_ms(timeout),
                            },
                        },
                        {
                            "id": "deepbridge-recovery-ui",
                            "name": str((presets.parent / "recovery-ui/index.mjs").resolve()),
                        },
                        {
                            "id": "deepbridge-operations",
                            "name": str((presets.parent / "operations/index.mjs").resolve()),
                            "config": {
                                "gateway": f"http://127.0.0.1:{args.relay_port}",
                                "stateRoot": str(presets.parent / "operations-state"),
                                "releaseRoot": str(ROOT / ".data/operations/releases"),
                                "archiveRoot": str(project_archive_root()),
                                "nativeVersion": source_version(source_manifest(ROOT)),
                                "bundledSkillRoot": str(ROOT / "harness/skills"),
                                "managedSkillRoot": str(presets.parent / "skills"),
                                "project": str(args.project or Path.cwd()),
                            },
                        },
                        {
                            "id": "deepbridge-chat-cleanup",
                            "name": str((presets.parent / "chat-cleanup/index.mjs").resolve()),
                            "config": {
                                "gateway": f"http://127.0.0.1:{args.relay_port}",
                                "sessionRoot": str(
                                    Path(os.environ.get("DSH_HOME", str(Path.home() / ".dsh")))
                                    / "sessions"
                                ),
                                "archiveRoot": str(project_archive_root()),
                                "storageRoot": str(
                                    Path(os.environ.get("DSH_HOME", str(Path.home() / ".dsh")))
                                    / "storages"
                                ),
                                "stateRoot": str(presets.parent / "cleanup"),
                                "worker": str(
                                    presets.parent
                                    / "chat-cleanup/executor/app/cli/native_cleanup_worker.py"
                                ),
                            },
                        },
                        {
                            "id": "deepbridge-target-browser",
                            "name": str((presets.parent / "target-browser/index.mjs").resolve()),
                            "config": {"gateway": f"http://127.0.0.1:{args.relay_port}"},
                        },
                        {
                            "id": "deepbridge-bundled-skills",
                            "name": "@deepseek-ai/dsh-skill-filesystem",
                            "config": {
                                "providerName": "deepbridge-bundled",
                                "includeDefaultRoots": False,
                                "bundledSkillDir": str((presets.parent / "skills").resolve()),
                            },
                        },
                    ]
                },
            ]
        )
    write_text(
        path,
        json.dumps(
            overlay,
            indent=2,
        )
        + "\n",
    )


def web_url(line, port):
    match = re.search(r"dsh web:\s+(http://127\.0\.0\.1:\d+/\?token=[A-Za-z0-9_-]+)", line)
    if match and urlsplit(match[1]).port == port:
        return match[1]
    return None


def choose_port(requested):
    with socket.socket() as probe:
        if sys.platform != "win32":
            # Node listeners reuse addresses on restart. Match that on Linux
            # so TCP TIME_WAIT from the prior owner isn't a false collision.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if requested:
            probe.bind(("127.0.0.1", requested))
        else:
            try:
                probe.bind(("127.0.0.1", 3081))
            except OSError:
                probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def install():
    command = Path.home() / ".local/bin/deepbridge"
    contents = (
        "#!/bin/sh\nexec "
        + shlex.quote(sys.executable)
        + " "
        + shlex.quote(str(ROOT / "deepbridge.py"))
        + ' "$@"\n'
    )
    if command.exists() and "deepbridge.py" not in command.read_text():
        raise RuntimeError("An unrelated ~/.local/bin/deepbridge already exists; it was preserved")
    write_text(command, contents)
    command.chmod(0o755)
    print("Installed deepbridge. Run it from your project folder.")
    if str(command.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        print('Add ~/.local/bin to PATH once: export PATH="$HOME/.local/bin:$PATH"')


def run_harness(args, directory, node, entry):
    reuse_runtime = False
    while True:
        result = _run_harness_once(args, directory, node, entry, reuse_runtime=reuse_runtime)
        if result == "update_restart":
            restart_after_update(args)
        if result not in {"cleanup_restart", "update_restart"}:
            return result
        reuse_runtime = result == "cleanup_restart"


def restart_after_update(args):
    # Load the new launcher too. Reusing a stale parent would misreport its version.
    # Only idempotent launch options survive; login/target actions are not replayed.
    command = [
        sys.executable,
        str(ROOT / "deepbridge.py"),
        "--no-open",
        "--profile",
        args.profile,
        "--port",
        str(args.port),
        "--relay-port",
        str(args.relay_port),
        "--api-port",
        str(args.api_port),
    ]
    if args.project:
        command += ["--project", str(args.project)]
    # Gateway activation can retire its relay owner; restore that owned read
    # channel before querying preferences for the replacement launcher.
    code, preferences = http_json(args.relay_port, "/internal/preferences")
    if code == 0:
        ensure_relay(args, args.api_port)
        code, preferences = http_json(args.relay_port, "/internal/preferences")
    for _attempt in range(10):
        if code == 200 or code in {401, 403}:
            break
        time.sleep(0.5)
        code, preferences = http_json(args.relay_port, "/internal/preferences")
    if code != 200:
        raise RuntimeError("Updated gateway preferences are unavailable; reconnect explicitly.")
    command.append("--think" if preferences.get("deepthink_enabled") else "--fast")
    browser = preferences.get("browser_channel")
    if browser in {"chromium", "chrome", "msedge"}:
        command += ["--browser", browser]
    os.execv(sys.executable, command)


def prepare_harness(args, directory, entry, *, reuse_runtime=False):
    overlay = directory / "harness.yml"
    if reuse_runtime:
        if not overlay.is_file():
            raise RuntimeError("Prepared Harness configuration is missing; reconnect DeepBridge.")
        # Cleanup changes storage, not code. Keep the admitted runtime rather
        # than copying the whole library or activating pending source edits.
        return overlay
    _, preferences = http_json(args.relay_port, "/internal/preferences")
    presets = full_history_presets(
        directory,
        entry,
        args.relay_port,
        request_timeout_seconds=preferences.get("request_timeout_seconds", 900),
    )
    harness_overlay(overlay, args, preferences.get("request_timeout_seconds", 900), presets)
    return overlay


def _run_harness_once(args, directory, node, entry, *, reuse_runtime=False):
    state = directory / "runtime.json"
    current = rpc(state)
    url_file = directory / "browser.json"
    if current and args.restart_harness:
        # Stop only the authenticated owner; the browser and relay stay warm.
        old = current
        rpc(state, "stop", expected_instance=old["instance"])
        until = time.monotonic() + 25
        while rpc(state, expected_instance=old["instance"]) and time.monotonic() < until:
            time.sleep(0.2)
        if rpc(state, expected_instance=old["instance"]):
            raise RuntimeError("Harness is still draining; reload was cancelled")
        if args.port is None:
            args.port = urlsplit(old["api_url"]).port
        current = rpc(state)
        if current:
            raise RuntimeError("Another Harness owner started during reload; it was preserved")
    if current:
        print("DeepBridge: Harness is already running at " + current["api_url"])
        if not args.no_open and url_file.is_file():
            browser = json.loads(url_file.read_text())
            if browser.get("instance") == current["instance"]:
                windows_helper(args, "open", {"url": browser["url"]})
        return 0
    port = choose_port(args.port)
    overlay = prepare_harness(args, directory, entry, reuse_runtime=reuse_runtime)
    environment = os.environ.copy()
    environment["SEEKBRIDGE_API_KEY"] = api_key()
    environment["PATH"] = str(node.parent) + os.pathsep + environment.get("PATH", "")
    project = (args.project or Path.cwd()).expanduser().resolve(strict=True)
    if not project.is_dir():
        raise RuntimeError("--project must be a directory")
    stopping = threading.Event()
    home = Path(os.environ.get("DSH_HOME", str(Path.home() / ".dsh"))).expanduser()
    initialize = (
        []
        if (home / "profiles" / args.profile / "package.json").is_file()
        else ["--from-default-profile", "web"]
    )
    with ControlServer(state, stopping.set, f"http://127.0.0.1:{port}") as control:
        process = subprocess.Popen(
            [
                str(node),
                str(entry),
                "--profile",
                args.profile,
                *initialize,
                "--patch",
                str(overlay),
                "--port",
                str(port),
                "--host",
                "127.0.0.1",
                "--no-open",
            ],
            cwd=project,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        opened = threading.Event()

        def output():
            for line in process.stdout:
                # The CLI normally displays its local browser login URL. Persist
                # only the private reopen record; never copy it to gateway logs.
                print(line, end="", flush=True)
                url = web_url(line, port)
                if url and not opened.is_set():
                    opened.set()
                    write_text(url_file, json.dumps({"instance": control.instance, "url": url}))
                    if not args.no_open:
                        try:
                            windows_helper(args, "open", {"url": url})
                        except (RuntimeError, subprocess.TimeoutExpired):
                            print("DeepBridge: open the Harness URL printed above in your browser.")

        thread = threading.Thread(target=output, name="harness-output", daemon=True)
        thread.start()
        original = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGTERM, lambda *_: stopping.set())
        cleanup_restart = False
        cleanup_requested = False
        update_plan = None
        next_update_probe = 0
        try:
            print(f"DeepBridge: Harness workspace {project} · port {port}", flush=True)
            while process.poll() is None and not stopping.wait(0.25):
                if (
                    update_plan is None
                    and not cleanup_requested
                    and time.monotonic() >= next_update_probe
                ):
                    from app.cli.operations import update_ready

                    update_plan = update_ready(directory, port)
                    next_update_probe = time.monotonic() + 2
                    if update_plan:
                        os.killpg(process.pid, signal.SIGINT)
                        # No force-kill: the loop waits for graceful native exit.
                        continue
                if not cleanup_requested and (directory / "cleanup/request.json").is_file():
                    from app.cli.chat_cleanup import admit

                    if not admit(directory, port):
                        continue
                    cleanup_requested = True
                    # The native plugin admitted only an idle, explicitly confirmed
                    # plan. Shutdown closes all persistence handles before retirement.
                    os.killpg(process.pid, signal.SIGINT)
                    try:
                        process.wait(timeout=30)
                        cleanup_restart = True
                        break
                    except subprocess.TimeoutExpired:
                        # Cleanup never force-kills an owner or deletes its files.
                        print(
                            "DeepBridge: cleanup is waiting for graceful Harness shutdown.",
                            flush=True,
                        )
            cleanup_restart = cleanup_requested and not stopping.is_set()
        except KeyboardInterrupt:
            stopping.set()
        finally:
            signal.signal(signal.SIGTERM, original)
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGINT)
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=5)
            thread.join(timeout=5)
            process.stdout.close()
            url_file.unlink(missing_ok=True)
        if cleanup_restart:
            from app.cli.chat_cleanup import execute

            def cleanup_gateway(token):
                status, result = http_json(
                    args.relay_port,
                    "/internal/chat-cleanup/commit",
                    body={"token": token},
                    timeout=15,
                )
                if status != 200 or result.get("state") != "completed":
                    raise ValueError(
                        "Gateway cleanup was not confirmed; native chat files retained"
                    )
                return result

            def cleanup_metadata(phase):
                checked = subprocess.run(
                    [
                        str(node),
                        str(directory / "chat-cleanup/metadata.mjs"),
                        str(directory / "cleanup/request.json"),
                        str(home / "storages"),
                        phase,
                    ],
                    capture_output=True,
                    timeout=20,
                )
                if checked.returncode:
                    raise ValueError("Native cache verification failed; inspect cleanup receipt")

            execute(
                directory / "cleanup",
                home / "sessions",
                project_archive_root(),
                cleanup_gateway,
                metadata=cleanup_metadata,
            )
            args.port, args.no_open, args.restart_harness = port, True, False
            return "cleanup_restart"
        if update_plan and not stopping.is_set():
            from app.cli.operations import finish_update

            try:
                result = windows_helper(args, "update", {"candidate": update_plan["candidate"]})
            except (RuntimeError, subprocess.TimeoutExpired):
                result = {"state": "recovery_required", "candidate": update_plan["candidate"]}
            finish_update(directory, result)
            args.port, args.no_open, args.restart_harness = port, True, False
            return "update_restart"
        print(
            "DeepBridge: Harness closed; the gateway stays warm. Use deepbridge --stop to stop it."
        )
        return 0 if stopping.is_set() else process.returncode


def stop(args, directory):
    state = directory / "runtime.json"
    current = rpc(state, "stop")
    if current:
        until = time.monotonic() + 25
        while rpc(state, expected_instance=current["instance"]) and time.monotonic() < until:
            time.sleep(0.2)
        if rpc(state, expected_instance=current["instance"]):
            raise RuntimeError("Harness is still draining; the API was left running")
    windows_helper(args, "stop")
    rpc(ROOT / ".data/seekbridge-wsl-runtime.json", "stop")
    print("DeepBridge: managed Harness, owned Windows API and WSL relay stopped.")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.login and args.import_firefox:
            raise RuntimeError("Use either --login or --import-firefox.")
        if args.import_firefox and not args.browser:
            args.browser = "chromium"
        require_wsl()
        if args.reasoning_benchmark:
            executable = ROOT / ".venv/Scripts/python.exe"
            if not executable.is_file():
                raise RuntimeError("Set up the Windows gateway before running benchmarks")
            checked = subprocess.run(
                [str(executable), windows_path(ROOT / "scripts/benchmark_reasoning.py")],
                cwd=ROOT,
                timeout=240,
            )
            if checked.returncode:
                return checked.returncode
            node = node_runtime()
            entry = harness_runtime(node)
            environment = {
                **os.environ,
                "SEEKBRIDGE_DSH_ENTRY": str(entry),
                "SEEKBRIDGE_CHECK_REASONING": "1",
                "SEEKBRIDGE_CHECK_WEB_AUDIT": "0",
            }
            for capacity in ("0", "1"):
                checked = subprocess.run(
                    [str(node), str(ROOT / "scripts/check_harness_skills.mjs")],
                    cwd=ROOT,
                    env={**environment, "SEEKBRIDGE_CHECK_CAPACITY": capacity},
                    timeout=180,
                )
                if checked.returncode:
                    return checked.returncode
            return subprocess.run(
                [
                    str(node),
                    "--test",
                    "tests/context_integrity.test.mjs",
                    "tests/source_read.test.mjs",
                ],
                cwd=ROOT,
                timeout=60,
            ).returncode
        if args.audit_benchmark:
            executable = ROOT / ".venv/Scripts/python.exe"
            if not executable.is_file():
                raise RuntimeError("Set up the Windows gateway before running local benchmarks")
            return subprocess.run(
                [str(executable), windows_path(ROOT / "scripts/benchmark_web_audit.py")],
                cwd=ROOT,
                timeout=1200,
            ).returncode
        if args.support_report and args.doctor is None:
            raise RuntimeError("--support-report requires --doctor")
        if args.doctor is not None or args.manual or args.self_test:
            if args.self_test:
                executable = ROOT / ".venv/Scripts/python.exe"
                if not executable.is_file():
                    raise RuntimeError("Set up the Windows gateway before running its self-tests")
                return subprocess.run(
                    [
                        str(executable),
                        windows_path(ROOT / "scripts/maintenance.py"),
                        "--self-test",
                        str(args.self_test),
                    ],
                    cwd=ROOT,
                    timeout=930,
                ).returncode
            from app.maintenance.__main__ import main as maintenance_main

            command = (
                ["--manual", str(args.manual)]
                if args.manual
                else [
                    "--doctor",
                    args.doctor,
                    "--port",
                    str(args.relay_port),
                ]
            )
            if args.support_report:
                command += ["--support-report", str(args.support_report)]
            return maintenance_main(command)
        if args.skill_description and not args.skill_new:
            raise RuntimeError("--skill-description requires --skill-new NAME")
        if args.skills_list or args.skills_check or args.skill_new or args.skills_sync:
            from app.cli import skills

            if args.skills_sync:
                print(
                    json.dumps(
                        skills.sync(
                            ROOT / "harness/skills",
                            state_directory() / "skills",
                            excluded_names=json.loads(
                                (ROOT / "harness/skill-labs.json").read_text()
                            )
                            if (ROOT / "harness/skill-labs.json").is_file()
                            else (),
                        ),
                        indent=2,
                    )
                )
            elif args.skill_new:
                path = skills.create(
                    args.project or Path.cwd(), args.skill_new, args.skill_description
                )
                print(
                    f"Created {path}\n"
                    "Edit SKILL.md; Harness discovers project skills automatically."
                )
            elif args.skills_check:
                print(json.dumps(skills.validate(ROOT / "harness/skills"), indent=2))
            else:
                print(json.dumps(skills.catalog(ROOT / "harness/skills"), indent=2))
            return 0
        if not args.target and any(
            (
                args.target_read_path,
                args.target_write_path,
                args.target_write_method,
                args.target_application_access,
                args.target_asset_origin,
                args.target_application_origin,
                args.target_account != "default",
                args.target_role is not None,
            )
        ):
            raise RuntimeError("Target scope flags require --target URL.")
        for value in (args.port, args.api_port, args.relay_port):
            if value is not None and not 1 <= value <= 65535:
                raise RuntimeError("Ports must be between 1 and 65535")
        if not 1 <= args.startup_timeout <= 1800:
            raise RuntimeError("--startup-timeout must be between 1 and 1800 seconds")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.profile):
            raise RuntimeError("Invalid Harness profile name")
        if args.install:
            install()
            return 0
        directory = state_directory()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if args.memory_status:
            print(json.dumps(memory_status(directory, args.project or Path.cwd()), indent=2))
            return 0
        if args.status:
            status, ready = http_json(args.relay_port, "/ready")
            harness = rpc(directory / "runtime.json")
            print(
                json.dumps(
                    {
                        "gateway_ready": status == 200,
                        "gateway": ready,
                        "harness_running": bool(harness),
                        "harness_url": harness["api_url"] if harness else None,
                    },
                    indent=2,
                )
            )
            return 0 if status == 200 else 1
        if args.stop:
            stop(args, directory)
            return 0
        # Check the Linux runtime first, before starting Windows services.
        node = entry = None
        if not args.gateway_only:
            node = node_runtime()
            entry = harness_runtime(node)
        with ProjectLock(directory / "startup.lock"):
            ensure_gateway(args)
            if args.target_default_access:
                status, _ = http_json(
                    args.relay_port,
                    "/internal/target-browser/application-defaults",
                    body={"application_access": args.target_default_access == "application"},
                    timeout=20,
                )
                if status != 200:
                    raise RuntimeError("Target application default could not be saved.")
            if args.close_target:
                status, _ = http_json(
                    args.relay_port,
                    "/internal/target-browser/close",
                    body={"session_id": args.close_target},
                    timeout=20,
                )
                if status != 200:
                    raise RuntimeError("Target could not close; check its session ID.")
                print("DeepBridge: target closed; audit evidence retained.", flush=True)
            if args.target:
                status, opened = http_json(
                    args.relay_port,
                    "/internal/target-browser/register",
                    body={
                        "url": args.target,
                        "account_label": args.target_account,
                        "role_label": args.target_role,
                        "read_paths": args.target_read_path or ["/"],
                        "write_paths": args.target_write_path or [],
                        "write_methods": args.target_write_method or [],
                    },
                    timeout=45,
                )
                if status != 200:
                    raise RuntimeError(
                        "Target browser could not open; check the HTTPS URL and gateway status."
                    )
                if (
                    args.target_application_access
                    or args.target_asset_origin
                    or args.target_application_origin
                ):
                    status, policy = http_json(
                        args.relay_port,
                        "/internal/target-browser/application-policy",
                        body={
                            "session_id": opened["session_id"],
                            "application_access": args.target_application_access
                            or opened.get("application_access", False),
                            "asset_origins": sorted(
                                set(
                                    opened.get("asset_origins", [])
                                    + (args.target_asset_origin or [])
                                )
                            ),
                            "application_origins": sorted(
                                set(
                                    opened.get("application_origins", [])
                                    + (args.target_application_origin or [])
                                )
                            ),
                        },
                        timeout=20,
                    )
                    if status != 200:
                        raise RuntimeError("Target application policy could not be saved.")
                    opened = policy
                print(
                    "DeepBridge: target browser opened for manual login · "
                    + opened["origin"]
                    + " · session "
                    + opened["session_id"],
                    flush=True,
                )
        if args.gateway_only:
            return 0
        return run_harness(args, directory, node, entry)
    except KeyboardInterrupt:
        print("DeepBridge: startup cancelled; no prompts were submitted.", file=sys.stderr)
        return 130
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, RuntimeError | ValueError):
            message = str(exc)
        elif isinstance(exc, OSError):
            message = f"OS error {exc.errno}: {exc.strerror}"
        else:
            message = type(exc).__name__
        print("DeepBridge: " + message, file=sys.stderr)
        return 1
