"""Windows coordinator for a real, isolated WSL/Harness/relay/gateway/Chromium soak.

Default duration is two hours. Shorter runs are smoke tests and never satisfy S16.
No production runtime, profile, account or target is used. Only owned subprocess
objects are stopped. Results contain resource/fault metadata, not prompts.
"""

import argparse
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.cli.control import rpc  # noqa: E402 - standalone script bootstrap
from app.cli.files import write_text  # noqa: E402 - standalone script bootstrap
from app.storage_budget import tree_bytes  # noqa: E402 - standalone script bootstrap
from scripts.soak_resources import Resources, metadata  # noqa: E402 - standalone script bootstrap

HTML = r"""<!doctype html><meta charset="utf-8">
<button aria-label="New chat" onclick="fresh()">New chat</button>
<textarea maxlength="12000"></textarea>
<button id="send" aria-label="Send" onclick="send()">Send</button>
<button id="stop" aria-label="Stop" style="display:none" onclick="finish()">Stop</button>
<div id="messages"></div>
<script>
function row(role,text){const el=document.createElement('div');el.className='ds-message';
el.dataset.role=role;el.textContent=text;el.style.whiteSpace='pre-wrap';
messages.append(el);window.fixtureHistoryRows=(window.fixtureHistoryRows || 0)+1;
while(messages.children.length>160) messages.firstElementChild.remove();return el;}
{const initialRows=__MESSAGES__;
initialRows.slice(-160).forEach(item=>row(item.role,item.text));
window.fixtureHistoryRows=__HISTORY_COUNT__;}
function fresh(){messages.replaceChildren();
window.fixtureHistoryRows=0;
history.replaceState({},'', '/a/soak-'+crypto.randomUUID());}
let timer;
function finish(){clearTimeout(timer);document.querySelector('#send').disabled=false;
document.querySelector('#stop').style.display='none';}
async function send(){const input=document.querySelector('textarea'),prompt=input.value;
input.value='';
row('user',prompt);const answer=row('assistant','');document.querySelector('#send').disabled=true;
document.querySelector('#stop').style.display='block';
const response=await fetch('/__fixture/send',{method:'POST',
headers:{'Content-Type':'application/json'},
body:JSON.stringify({path:location.pathname,prompt})});const data=await response.json();
timer=setTimeout(()=>{answer.textContent=data.answer;finish();},data.delay);}
</script>"""


def code_hash():
    digest = hashlib.sha256()
    for parent in (ROOT / "app", ROOT / "harness"):
        for path in sorted(parent.rglob("*")):
            if path.suffix in {".py", ".mjs", ".js", ".json"} and "node_modules" not in path.parts:
                digest.update(path.relative_to(ROOT).as_posix().encode())
                digest.update(path.read_bytes())
    return digest.hexdigest()


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def storage_integrity(work):
    transfers = 0
    interrupted = 0
    for path in (work / "transfers").glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        source = (path.parent / (data["id"] + ".md")).read_bytes()
        if hashlib.sha256(source).hexdigest() != data["source_hash"]:
            raise RuntimeError("Soak transfer source integrity failed")
        if not 0 <= data["acknowledged"] <= data["total"]:
            raise RuntimeError("Soak transfer receipt ordering failed")
        transfers += 1
        interrupted += data["state"] != "completed"
    size = tree_bytes(work)
    if size > 512 * 1024**2:
        raise RuntimeError("Isolated soak storage exceeded its 512 MiB budget")
    return {"bytes": size, "transfers": transfers, "interrupted_transfers": interrupted}


def read_control(path, timeout=10):
    deadline = time.monotonic() + timeout
    while True:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if time.monotonic() >= deadline:
                raise RuntimeError("Isolated fixture metadata did not become readable") from None
            time.sleep(0.05)


class Fixture:
    def __init__(self):
        self.lock = threading.Lock()
        self.chats, self.flow = {}, {}
        self.bad, self.delay, self.navigation_failures = False, 50, 0
        self.sends, self.parts = 0, 0
        self.retained_bytes = 0

    def handler(self):
        state = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def respond(self, status, body, kind="application/json"):
                data = body.encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.startswith("/target"):
                    if self.path == "/target/private":
                        authenticated = "session=FIXTURE_ACCOUNT_SECRET" in self.headers.get(
                            "Cookie", ""
                        )
                        self.respond(
                            200 if authenticated else 401,
                            json.dumps(
                                {
                                    "account": "fixture" if authenticated else None,
                                    "session": "FIXTURE_ACCOUNT_SECRET" if authenticated else None,
                                }
                            ),
                        )
                    else:
                        self.respond(
                            200, "<html><body>Synthetic target login</body></html>", "text/html"
                        )
                    return
                path = parse_qs(urlsplit(self.path).query).get("path", ["/"])[0]
                with state.lock:
                    if state.retained_bytes > 64 * 1024**2:
                        self.respond(507, "Synthetic fixture history budget exceeded", "text/plain")
                        return
                    if state.navigation_failures:
                        state.navigation_failures -= 1
                        self.respond(503, "Synthetic outage", "text/plain")
                        return
                    history = state.chats.get(path, [])
                    history_count = len(history)
                    # The provider retains the entire chat; its native viewport
                    # mounts only a tail. Do not synthesize a growing giant HTML
                    # document that the real virtualized website never creates.
                    rows = json.dumps(history[-160:], ensure_ascii=True).replace("<", "\\u003c")
                document = HTML.replace("__MESSAGES__", rows).replace(
                    "__HISTORY_COUNT__", str(history_count)
                )
                self.respond(200, document, "text/html; charset=utf-8")

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                prompt, path = data["prompt"], data["path"]
                with state.lock:
                    state.sends += 1
                    if prompt.startswith("[SeekBridge multipart"):
                        answer = re.search(r"^SEEKBRIDGE_ACK .+$", prompt, re.M).group()
                        state.parts += 1
                    elif state.bad:
                        state.bad = False
                        answer = "```json\n{broken synthetic envelope\n```"
                    else:
                        final = state.flow.get(path, False)
                        state.flow[path] = not final
                        answer = (
                            "```json\n"
                            + json.dumps(
                                {
                                    "content": "Synthetic marker evidence checked."
                                    if final
                                    else "Reading fixture.",
                                    "tool_calls": []
                                    if final
                                    else [
                                        {"name": "read", "arguments": {"file_path": "marker.txt"}}
                                    ],
                                }
                            )
                            + "\n```"
                        )
                    state.chats.setdefault(path, []).extend(
                        [{"role": "user", "text": prompt}, {"role": "assistant", "text": answer}]
                    )
                    state.retained_bytes += len(prompt.encode()) + len(answer.encode())
                    delay, state.delay = state.delay, 50
                self.respond(200, json.dumps({"answer": answer, "delay": delay}))

        return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=7200)
    parser.add_argument("--interval-ms", type=int, default=5000)
    parser.add_argument("--work-root", type=Path, help="Short private fixture directory on Windows")
    args = parser.parse_args()
    if os.name != "nt" or not 1 <= args.seconds <= 86400:
        parser.error("Run on Windows with duration between 1 and 86400 seconds")
    work = (args.work_root or ROOT / ".tmp").resolve() / ("stability-soak-" + str(time.time_ns()))
    work.mkdir(parents=True, mode=0o700)
    (work / "marker.txt").write_text("SYNTHETIC_SOAK_MARKER\n" + "Local original evidence.\n" * 600)
    linux_work = subprocess.check_output(
        ["wsl.exe", "--distribution", "kali-linux", "--exec", "wslpath", "-u", str(work)], text=True
    ).strip()
    linux_root = subprocess.check_output(
        ["wsl.exe", "--distribution", "kali-linux", "--exec", "wslpath", "-u", str(ROOT)],
        text=True,
    ).strip()
    linux_python = subprocess.check_output(
        ["wsl.exe", "--distribution", "kali-linux", "--exec", "wslpath", "-u", sys.executable],
        text=True,
    ).strip()
    relay_port = int(
        subprocess.check_output(
            [
                "wsl.exe",
                "--distribution",
                "kali-linux",
                "--exec",
                "python3",
                "-c",
                "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); "
                "print(s.getsockname()[1]); s.close()",
            ],
            text=True,
        )
    )
    fixture = Fixture()
    resources = Resources()
    server = ThreadingHTTPServer(("127.0.0.1", 0), fixture.handler())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    api_port = free_port()
    gateway, linux = None, None
    original_hash = code_hash()
    report = {
        "passed": False,
        "multi_hour": False,
        "faults": {},
        "samples": [],
        "synthetic_only": True,
        "code_hash": original_hash,
        "work": str(work),
    }
    started, last_cycle = time.monotonic(), 0
    headers = {"Authorization": "Bearer SOAK_FIXTURE_ONLY"}
    client = httpx.Client(
        base_url=f"http://127.0.0.1:{api_port}", headers=headers, timeout=30, trust_env=False
    )
    log = (work / "supervisor.log").open("a", encoding="utf-8")
    gateway_logs = []

    def save():
        write_text(work / "report.json", json.dumps(report, indent=2))

    def ready():
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                if client.get("/ready", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        raise RuntimeError("Isolated gateway did not recover within its deadline")

    def start_gateway():
        gateway_log = (work / f"gateway-{len(gateway_logs) + 1}.log").open("a", encoding="utf-8")
        gateway_logs.append(gateway_log)
        process = subprocess.Popen(
            [
                sys.executable,
                str(ROOT / "tests/stability_gateway_fixture.py"),
                "--port",
                str(api_port),
                "--fixture-port",
                str(server.server_port),
                "--directory",
                str(work),
            ],
            cwd=ROOT,
            env={
                **os.environ,
                "PYTHONPATH": str(ROOT),
                "PLAYWRIGHT_BROWSERS_PATH": os.environ.get(
                    "PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".data/browsers")
                ),
            },
            stdin=subprocess.DEVNULL,
            stdout=gateway_log,
            stderr=gateway_log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            ready()
        except BaseException:
            rpc(work / "runtime.json", "stop")
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=10)
            raise
        return process

    def stop_gateway():
        if gateway is not None and gateway.poll() is None:
            if not rpc(work / "runtime.json", "stop"):
                raise RuntimeError("Isolated gateway ownership was unavailable")
            gateway.wait(timeout=30)

    def control(operation):
        response = client.post("/__fixture/control", json={"operation": operation})
        if not response.is_success:
            try:
                error = response.json().get("error", {})
            except ValueError:
                error = {}
            report["control_failure"] = {
                "operation": operation,
                "status": response.status_code,
                "code": error.get("code"),
                "message": str(error.get("message", ""))[:1000],
            }
            save()
            raise RuntimeError("Isolated control failed: " + json.dumps(report["control_failure"]))
        return response.json()

    try:
        gateway = start_gateway()
        linux = subprocess.Popen(
            [
                "wsl.exe",
                "--distribution",
                "kali-linux",
                "--user",
                "RootGhostX",
                "--cd",
                linux_root,
                "--exec",
                "python3",
                "-m",
                "scripts.stability_soak_linux",
                "--work",
                linux_work,
                "--seconds",
                str(args.seconds),
                "--interval-ms",
                str(args.interval_ms),
                "--listen-port",
                str(relay_port),
                "--target-port",
                str(api_port),
                "--windows-python",
                linux_python,
                "--peer-script",
                str(ROOT / "scripts/wsl_bridge.py"),
            ],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        last_progress = time.monotonic()
        while linux.poll() is None:
            try:
                command = json.loads((work / "command.json").read_text())
            except (OSError, ValueError):
                command = {}
            cycle = command.get("cycle", 0)
            if cycle > last_cycle:
                last_cycle, last_progress = cycle, time.monotonic()
                control("clear_faults")
                ready()
                if cycle % 24 == 0:
                    control("target_close")
                target_probe = control("target_probe")
                with fixture.lock:
                    fixture.flow.clear()
                scenario = (cycle - 1) % 13
                label = [
                    "baseline",
                    "slow_response",
                    "malformed_output",
                    "navigation_503",
                    "browser_crash",
                    "gateway_restart",
                    "relay_peer_crash",
                    "low_disk",
                    "cancellation",
                    "multipart",
                    "failed_checkpoint_write",
                    "steady",
                    "interrupted_multipart",
                ][scenario]
                reply = {
                    "cycle": cycle,
                    "expectedFailure": scenario in {7, 10},
                    "cancel": scenario in {8, 12},
                    "multipart": scenario in {9, 12},
                }
                if scenario in {1, 8, 12}:
                    fixture.delay = 4500
                elif scenario == 2:
                    fixture.bad = True
                elif scenario == 3:
                    fixture.navigation_failures = 1
                    control("navigate")
                elif scenario == 4:
                    control("crash_browser")
                    ready()
                    control("preflight_reconnect")
                elif scenario == 5:
                    stop_gateway()
                    gateway = start_gateway()
                elif scenario == 6:
                    old = read_control(work / "peer-status.json")["generations"]
                    write_text(work / "kill-peer.json", json.dumps({"cycle": cycle}))
                    deadline = time.monotonic() + 15
                    while read_control(work / "peer-status.json")["generations"] <= old:
                        if time.monotonic() >= deadline:
                            raise RuntimeError("Owned relay peer did not recover")
                        time.sleep(0.1)
                elif scenario == 7:
                    control("low_disk")
                elif scenario == 10:
                    control("persistence_failure")
                report["faults"][label] = report["faults"].get(label, 0) + 1
                sample = {
                    "cycle": cycle,
                    "elapsed_seconds": time.monotonic() - started,
                    **resources.sample(gateway),
                    "fixture_retained_bytes": fixture.retained_bytes,
                    "coordinator": metadata(os.getpid()),
                    **control("sample"),
                    "target_probe": target_probe,
                }
                if cycle % 13 == 1:
                    sample["storage"] = storage_integrity(work)
                try:
                    sample["harness"] = json.loads((work / "runner-status.json").read_text())
                except (OSError, ValueError):
                    pass
                report["samples"].append(sample)
                save()
                resources.check(sample)
                write_text(work / "command-reply.json", json.dumps(reply))
            if time.monotonic() - last_progress > 150:
                raise RuntimeError("Isolated soak stopped making bounded progress")
            time.sleep(0.2)
        report["supervisor_exit_code"] = linux.returncode
        if (work / "harness-exit.json").exists():
            report["harness_exit"] = read_control(work / "harness-exit.json")
        if not (work / "runner-result.json").exists():
            raise RuntimeError(
                "Isolated Harness exited without its completion receipt; "
                f"supervisor exit={linux.returncode}, Harness={report.get('harness_exit')}. "
                "Inspect private harness-process.log and durable session events."
            )
        result = read_control(work / "runner-result.json")
        report["runner"] = result
        if not result.get("passed"):
            report["error"] = result.get("error", "Isolated runner failed")
        report["code_unchanged"] = code_hash() == original_hash
        report["elapsed_seconds"] = time.monotonic() - started
        report["passed"] = (
            linux.returncode == 0 and result.get("passed") and report["code_unchanged"]
        )
        report["resource_gate"] = resources.baseline is not None
        report["multi_hour"] = (
            report["passed"] and report["resource_gate"] and result.get("elapsedSeconds", 0) >= 7200
        )
    except Exception as exc:
        report["error"] = type(exc).__name__ + ": " + str(exc)
    finally:
        if linux is not None and linux.poll() is None:
            # Stop the private relay through authenticated ownership before its wrapper.
            write_text(work / "stop-soak.json", "{}")
            rpc(work / "relay-runtime.json", "stop")
            try:
                linux.wait(timeout=30)
            except subprocess.TimeoutExpired:
                linux.terminate()
                linux.wait(timeout=10)
        stop_gateway()
        client.close()
        server.shutdown()
        server.server_close()
        log.close()
        for gateway_log in gateway_logs:
            gateway_log.close()
        save()
    print(
        json.dumps(
            {
                "passed": report["passed"],
                "multi_hour": report["multi_hour"],
                "cycles": last_cycle,
                "report": str(work / "report.json"),
                "error": report.get("error"),
            }
        )
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
