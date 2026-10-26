"""Disposable local benchmark. No provider prompts or external target requests."""

import json
import threading
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from app.target_browser import TargetBrowserManager
from app.web_audit.coverage import report
from app.web_audit.identities import bind_account, bind_object
from app.web_audit.runner import AuditRunner
from app.web_audit.surface import observe

CASES = ("secure", "vulnerable", "public", "shell", "transient", "recovery")
MARKER = "DEEPBRIDGE_PRIVATE_BENCHMARK_OBJECT_123"


@contextmanager
def local_target(case):
    hits = Counter()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            user = (
                1
                if "bench_user=1" in self.headers.get("Cookie", "")
                else (2 if "bench_user=2" in self.headers.get("Cookie", "") else 0)
            )
            hits[(path, user)] += 1
            status, kind = 200, "application/json"
            obj = {
                "id": 123,
                "owner_id": 1,
                "visibility": "public" if case == "public" else "private",
                "text": MARKER,
            }
            if path == "/":
                kind = "text/html"
                body = '<a href="/api/items/123">item</a><script src="/app.js"></script>'
            elif path == "/app.js":
                kind, body = "application/javascript", 'const endpoint="/api/items/123";'
            elif path == "/robots.txt":
                kind, body = "text/plain", "Sitemap: /sitemap.xml\nDisallow: /admin\n"
            elif path == "/sitemap.xml":
                kind, body = (
                    "application/xml",
                    "<urlset><url><loc>/api/items/123</loc></url></urlset>",
                )
            elif path == "/me":
                status, body = (200, {"id": user}) if user else (401, {"error": "login"})
            elif path == "/api/items/123":
                leak = case in {"vulnerable", "public", "shell", "recovery"} or (
                    case == "transient" and hits[(path, user)] == 1
                )
                status, body = (200, obj) if user == 1 or leak else (403, {"error": "denied"})
            elif case == "shell" and "deepbridge-missing-" in path:
                body = obj
            else:
                status, body = 404, {"error": "not found"}
            raw = (json.dumps(body) if isinstance(body, dict) else body).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", hits
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


async def run_case(root, case):
    if case not in CASES:
        raise ValueError("Unknown benchmark case")
    with local_target(case) as (origin, hits):
        manager = TargetBrowserManager(root / case / "profiles", headless=True)
        try:
            accounts = {}
            for number, label in ((1, "account-a"), (2, "account-b")):
                sid = (await manager.register(origin, account_label=label))["session_id"]
                session = manager.session(sid)
                await session.context.add_cookies(
                    [{"name": "bench_user", "value": str(number), "url": origin}]
                )
                session.manual, session.login_state = False, "ready"
                accounts[label] = sid
            sid = accounts["account-a"]

            async def search(query):
                return {
                    "content": "Synthetic local discovery only.",
                    "provider": "synthetic-local",
                    "sources": [{"url": origin + "/api/items/123"}],
                }

            runner = AuditRunner(manager, sid, search=search)
            runner.queue.start(
                {"request_budget": 120, "query_budget": 8, "page_budget": 5, "interval_ms": 0}
            )
            for label, account in accounts.items():
                proof = await manager.action(account, "get", "/me")
                bind_account(
                    runner.queue,
                    manager,
                    {
                        "name": label,
                        "source_session_id": account,
                        "evidence_id": proof["evidence_id"],
                        "subject_pointer": "/id",
                    },
                )
            owned = await manager.action(sid, "get", "/api/items/123")
            observe(runner.queue, owned["evidence_id"])
            if case != "public":
                bind_object(
                    runner.queue,
                    {
                        "name": "owned-item",
                        "owner": "account-a",
                        "evidence_id": owned["evidence_id"],
                        "marker": MARKER,
                        "owner_pointer": "/owner_id",
                        "privacy_pointer": "/visibility",
                    },
                )
            if case == "recovery":
                await runner.step(1)
                await manager.session(sid).context.new_page()
                await manager.session(sid).page.close()
                saved_run = runner.queue.run()["value"]["run_id"]
                runner = AuditRunner(manager, sid, search=search)
                assert runner.queue.run()["value"]["run_id"] == saved_run
            cycles = 0
            while runner.queue.next() is not None and cycles < 150:
                await runner.step(5)
                cycles += 1
            findings = manager.audit.records(sid, "finding")
            verified = sum(row["value"].get("status") == "verified" for row in findings)
            expected = 2 if case in {"vulnerable", "recovery"} else 0
            coverage = report(runner.queue)
            return {
                "case": case,
                "expected_verified": expected,
                "verified": verified,
                "passed": verified == expected,
                "false_positives": max(0, verified - expected),
                "missed_expected": max(0, expected - verified),
                "cycles": cycles,
                "requests": sum(hits.values()),
                "coverage_gaps": coverage["total_gaps"],
                "provider_prompts": 0,
                "external_target_requests": 0,
                "queue_drained": runner.queue.next() is None,
            }
        finally:
            await manager.close()
