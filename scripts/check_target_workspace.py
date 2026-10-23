"""Opt-in HTTP/browser/audit end-to-end check against the owned local gateway.

Uses two disposable loopback targets and synthetic cookies, closes its own targets,
and never submits a model prompt or opens a desktop action-approval dialog.
"""

import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.cli.deepbridge import api_key  # noqa: E402


def handler(login):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            authenticated = "fixture=LOCAL_SYNTHETIC_COOKIE" in self.headers.get("Cookie", "")
            private = self.path == "/private"
            self.send_response(401 if private and not authenticated else 200)
            if self.path == "/" and login:
                self.send_header(
                    "Set-Cookie", "fixture=LOCAL_SYNTHETIC_COOKIE; Path=/; HttpOnly; SameSite=Lax"
                )
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"SYNTHETIC_RECORD" if authenticated else b"ANONYMOUS")

    return Handler


def main():
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), handler(login)) for login in [True, False]]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    sessions = []
    checks = {}
    try:
        with httpx.Client(
            base_url="http://127.0.0.1:8001",
            timeout=60,
            trust_env=False,
            headers={"Authorization": "Bearer " + api_key()},
        ) as client:

            def post(route, payload):
                response = client.post("/internal/target-browser/" + route, json=payload)
                response.raise_for_status()
                return response.json()

            for server in servers:
                opened = post(
                    "register",
                    {"url": f"http://127.0.0.1:{server.server_port}", "read_paths": ["/private"]},
                )
                sessions.append(opened["session_id"])
            sid = sessions[0]
            compare = post(
                "action", {"session_id": sid, "operation": "compare", "path": "/private"}
            )
            checks["authenticated_comparison"] = (
                compare["authenticated"]["status"] == 200 and compare["anonymous"]["status"] == 401
            )
            second = post(
                "action", {"session_id": sessions[1], "operation": "get", "path": "/private"}
            )
            checks["target_isolation"] = second["status"] == 401
            denied = client.post(
                "/internal/target-browser/action",
                json={"session_id": sid, "operation": "get", "path": "/outside"},
            )
            checks["scope_rejection"] = denied.status_code == 403

            def audit(operation, **fields):
                return post("audit", {"session_id": sid, "operation": operation, **fields})

            manifest = {
                "sources": {"fixture.py": hashlib.sha256(b"original").hexdigest()},
                "checks": [{"id": "fixture", "files": ["fixture.py"], "routes": ["/private"]}],
            }
            baseline = audit("snapshot", record=manifest)["snapshot_id"]
            original = compare["authenticated"]["evidence_id"]
            recheck = post(
                "action", {"session_id": sid, "operation": "recheck", "evidence_id": original}
            )
            evidence = audit("evidence", id=recheck["evidence_id"])
            checks["credential_redaction"] = "LOCAL_SYNTHETIC_COOKIE" not in json.dumps(evidence)
            audit(
                "coverage",
                id="fixture",
                revision=0,
                record={
                    "status": "reviewed",
                    "snapshot_id": baseline,
                    "evidence_ids": [recheck["evidence_id"]],
                },
            )
            audit(
                "finding",
                id="synthetic-check",
                revision=0,
                record={
                    "status": "verified",
                    "claim": "Synthetic fixture observation; not a security finding",
                    "evidence_ids": [original, recheck["evidence_id"]],
                    "counterevidence_ids": [compare["anonymous"]["evidence_id"]],
                    "counterevidence": "Anonymous control returned 401",
                    "poc": "GET the local fixture as authenticated and anonymous test clients",
                    "impact": "Synthetic workflow validation only",
                    "oracle": {"status": 200, "contains": "SYNTHETIC_RECORD"},
                    "snapshot_id": baseline,
                },
            )
            checks["evidence_report_gate"] = audit("report")["complete"]
            manifest["sources"]["fixture.py"] = hashlib.sha256(b"changed").hexdigest()
            audit("snapshot", record=manifest)
            changed = audit("report")
            checks["change_invalidation"] = (
                not changed["complete"]
                and changed["coverage_gaps"] == ["fixture"]
                and changed["findings"][0]["stale"]
            )
            for session_id in sessions:
                post("close", {"session_id": session_id})
            sessions.clear()
            checks["target_cleanup"] = True
    finally:
        if sessions:
            with httpx.Client(
                base_url="http://127.0.0.1:8001",
                timeout=20,
                headers={"Authorization": "Bearer " + api_key()},
            ) as client:
                for sid in sessions:
                    client.post("/internal/target-browser/close", json={"session_id": sid})
        for server in servers:
            server.shutdown()
            server.server_close()
    print(json.dumps({"passed": bool(checks) and all(checks.values()), "checks": checks}))
    return 0 if checks and all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
