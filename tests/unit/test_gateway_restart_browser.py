import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.cli.control import rpc
from tests.unit.test_hybrid import TOOLS

pytestmark = pytest.mark.browser
ROOT = Path(__file__).resolve().parents[2]

HTML = """<!doctype html><meta charset="utf-8">
<button class="ds-toggle-button" aria-pressed="true" onclick="this.setAttribute('aria-pressed',
this.getAttribute('aria-pressed')==='true'?'false':'true')">DeepThink</button>
<button aria-label="New chat" onclick="fresh()">New chat</button>
<textarea></textarea><button id="send" aria-label="Send" onclick="send()">Send</button>
<button id="stop" aria-label="Stop" style="display:none">Stop</button><div id="messages"></div>
<script>
const previous=__MESSAGES__;
function row(role,text){const el=document.createElement('div');el.className='ds-message';
 el.dataset.role=role;el.textContent=text;el.style.whiteSpace='pre-wrap';
 document.querySelector('#messages').append(el);return el;}
previous.forEach(item=>row(item.role,item.text));
function fresh(){document.querySelector('#messages').replaceChildren();
 history.replaceState({},'', '/a/fixture-'+crypto.randomUUID());}
async function send(){
 const input=document.querySelector('textarea'),prompt=input.value;input.value='';
 row('user',prompt);const answer=row('assistant','');
 document.querySelector('#send').disabled=true;document.querySelector('#stop').style.display='block';
 const response=await fetch('/__fixture/send',{method:'POST',
 headers:{'Content-Type':'application/json'},
 body:JSON.stringify({path:location.pathname,prompt})});
 const data=await response.json();
 setTimeout(()=>{answer.textContent=data.answer;document.querySelector('#send').disabled=false;
 document.querySelector('#stop').style.display='none';},50);
}
</script>"""


@pytest.fixture
def fixture_site():
    state = {"chats": {}, "prompts": []}
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def respond(self, code, value, content_type):
            raw = value.encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = parse_qs(urlsplit(self.path).query).get("path", ["/"])[0]
            with lock:
                messages = state["chats"].get(path)
                if path != "/" and messages is None:
                    self.respond(404, "Missing fixture chat", "text/plain")
                    return
                value = json.dumps(messages or [], ensure_ascii=True).replace("<", "\\u003c")
            self.respond(200, HTML.replace("__MESSAGES__", value), "text/html; charset=utf-8")

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            answer = (
                '```json\n{"content":"Checked.","tool_calls":[{"name":"read","arguments":{}}]}\n```'
            )
            with lock:
                messages = state["chats"].setdefault(data["path"], [])
                messages.extend(
                    [
                        {"role": "user", "text": data["prompt"]},
                        {"role": "assistant", "text": answer},
                    ]
                )
                state["prompts"].append((data["path"], data["prompt"]))
            self.respond(200, json.dumps({"answer": answer}), "application/json")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port, state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_complete_gateway_process_restart_restores_same_verified_chat(tmp_path, fixture_site):
    fixture_port, state = fixture_site
    port = free_port()
    runtime = tmp_path / "runtime.json"
    process = None
    log = (tmp_path / "gateway.log").open("w", encoding="utf-8")
    client = httpx.Client(
        base_url=f"http://127.0.0.1:{port}",
        timeout=40,
        headers={
            "Authorization": "Bearer RESTART_FIXTURE",
            "x-deepbridge-session": "restart-fixture",
        },
    )

    def start():
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT)
        child = subprocess.Popen(
            [
                sys.executable,
                str(ROOT / "tests/restart_gateway_fixture.py"),
                "--port",
                str(port),
                "--fixture-port",
                str(fixture_port),
                "--directory",
                str(tmp_path),
            ],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        until = time.monotonic() + 25
        try:
            while time.monotonic() < until:
                if child.poll() is not None:
                    raise AssertionError("Isolated gateway exited during startup")
                try:
                    if client.get("/ready", timeout=1).status_code == 200:
                        return child
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            raise AssertionError("Isolated gateway startup timed out")
        except BaseException:
            child.terminate()
            child.wait(10)
            raise

    def stop(child):
        if child is not None and child.poll() is None:
            rpc(runtime, "stop")
            try:
                child.wait(15)
            except subprocess.TimeoutExpired:
                child.terminate()
                child.wait(10)

    try:
        process = start()
        source = "PRIVATE_RESTART_CONTEXT_42\n" * 500
        messages = [{"role": "user", "content": source}]
        body = {
            "model": "deepseek-ui-harness",
            "messages": messages,
            "tools": TOOLS,
            "tool_choice": "required",
        }
        first = client.post("/v1/chat/completions", json=body).raise_for_status().json()
        answer = first["choices"][0]["message"]
        assert len(state["chats"]) == 1
        original_url = state["prompts"][0][0]
        checkpoint = tmp_path / "profile-continuity.json"
        saved = json.loads(checkpoint.read_text())
        assert saved["version"] == 2 and saved["records"][0]["native_tail"]
        assert "PRIVATE_RESTART_CONTEXT_42" not in checkpoint.read_text()
        stop(process)
        assert process.returncode == 0
        process = start()
        messages.extend(
            [
                {key: answer[key] for key in ("role", "content", "tool_calls")},
                {
                    "role": "tool",
                    "tool_call_id": answer["tool_calls"][0]["id"],
                    "content": "NEW_TOOL_EVIDENCE_AFTER_RESTART_42",
                },
            ]
        )
        second = client.post("/v1/chat/completions", json=body).raise_for_status().json()
        assert second["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "read"
        assert len(state["prompts"]) == 2 and len(state["chats"]) == 1
        assert state["prompts"][-1][0] == original_url
        assert "PRIVATE_RESTART_CONTEXT_42" not in state["prompts"][-1][1]
        assert "NEW_TOOL_EVIDENCE_AFTER_RESTART_42" in state["prompts"][-1][1]
        stats = client.get("/internal/stats").raise_for_status().json()
        assert stats["requests"]["recent_timings_ms"][-1]["restart_chat_verification"] == "matched"
    finally:
        stop(process)
        client.close()
        log.close()
