"""Disposable local integration fixture. No real account or third-party target is contacted."""

import argparse
import asyncio
import http.client
import json
import os
import socket
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def request_peer(port):
    value = json.loads(sys.stdin.buffer.read())
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=65)
    try:
        connection.request(
            value["method"], value["path"], body=value.get("body"), headers=value.get("headers", {})
        )
        response = connection.getresponse()
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("Oversized fixture response")
        print(json.dumps({"status": response.status, "body": data.decode("utf-8")}))
    except Exception:
        print(json.dumps({"status": 503, "body": '{"error":{"code":"fixture_unavailable"}}'}))
    finally:
        connection.close()


async def serve():
    from http.server import ThreadingHTTPServer

    import uvicorn

    from app.config import Settings
    from app.main import create_app
    from app.target_browser import TargetBrowserManager
    from tests.unit.test_target_workflow import ResearchTarget

    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".data/browsers"))
    marker = "DECISIVE_TAIL_" + uuid4().hex

    class Target(ResearchTarget):
        def do_GET(self):
            if self.path == "/login":
                self.hits[self.path] += 1
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(
                    b'<form action="/login" method="post"><input name="user">'
                    b"<button>Log in</button></form>"
                )
                return
            if self.path != "/large":
                return super().do_GET()
            self.hits[self.path] += 1
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"Original source context, owner checks and counterevidence.\n" * 24000
                + ("\n" + marker).encode()
            )

    target = ThreadingHTTPServer(("127.0.0.1", 0), Target)
    threading.Thread(target=target.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{target.server_port}"
    work = ROOT / ".tmp" / ("target-harness-" + uuid4().hex)
    work.mkdir(parents=True)
    manager = None
    human_signals = 0

    async def simulated_human(_proposal):
        nonlocal human_signals
        # Test-only stand-in for the private desktop Resume signal. Exercise the
        # actual browser login form, cookie handling and wait/resume state machine.
        session = next(s for s in manager.sessions.values() if s.origin == origin)
        if not await session.page.locator("input[name=user]").count():
            await session.page.goto(origin, wait_until="domcontentloaded")
        await session.page.locator("input[name=user]").fill("synthetic-researcher")
        await session.page.get_by_role("button", name="Log in").click()
        await session.page.wait_for_url(origin + "/private")
        human_signals += 1
        return True

    manager = TargetBrowserManager(work / "profiles", headless=True, login_reviewer=simulated_human)

    @asynccontextmanager
    async def lifespan(_app):
        yield
        await manager.close()

    # WSL does not automatically forward environment variables to Windows.
    # Pass the synthetic/private API key on stdin, never in process arguments.
    config = await asyncio.to_thread(sys.stdin.readline)
    key = json.loads(config)["key"] if config else os.environ["SEEKBRIDGE_API_KEY"]
    app = create_app(Settings(_env_file=None, local_api_key=key), lifespan)
    app.state.target_browser = manager

    @app.get("/fixture/report")
    async def report():
        return {
            "human_signals": human_signals,
            "target_hits": dict(Target.hits),
            "sessions": len(manager.sessions),
        }

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(1000):
            if server.started:
                break
            if task.done():
                await task
            await asyncio.sleep(0.01)
        if not server.started:
            raise RuntimeError("Fixture startup timed out")
        print(
            json.dumps({"port": sock.getsockname()[1], "target": origin, "marker": marker}),
            flush=True,
        )
        await asyncio.to_thread(sys.stdin.readline)
    finally:
        server.should_exit = True
        await task
        target.shutdown()
        target.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=int)
    options = parser.parse_args()
    if options.request:
        request_peer(options.request)
    else:
        asyncio.run(serve())
