"""Disposable native Harness host with a loopback-only fake gateway; no model calls."""

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.cli import deepbridge as bridge
from app.updates import Releases


def main():
    report, entry, node = map(Path, sys.argv[1:4])
    work = Path(tempfile.mkdtemp(prefix="deepbridge-cleanup-test-"))
    (report / "fixture-root.json").write_text(json.dumps({"root": str(work)}))
    project = report / "project"
    project.mkdir(exist_ok=True)
    (project / "main.py").write_text("PRESERVE_PROJECT_EXACTLY\n")
    home = work / "harness-home"
    os.environ["DSH_HOME"] = str(home)
    os.environ["SEEKBRIDGE_API_KEY"] = "cleanup-fixture-key"
    calls = {"model_requests": 0}
    releases = Releases(root=bridge.ROOT, directory=work / "releases")
    update_state = {"state": "idle", "candidate": None}

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            value = {"request_timeout_seconds": 900}
            if self.path == "/internal/operations/updates":
                value = {**releases.status(), **update_state, "idle": True}
            elif self.path == "/internal/operations/status":
                value = {
                    "requests": [],
                    "workers": [
                        {
                            "id": "synthetic-worker",
                            "state": "ready",
                            "submission": "completed",
                            "wait_reason": None,
                        }
                    ],
                    "active_workers": 0,
                    "queued_requests": 0,
                }
            elif self.path == "/internal/operations/recovery":
                value = {
                    "continuity": [],
                    "actions": [
                        {
                            "target": "a" * 16,
                            "action_id": "b" * 32,
                            "state": "uncertain",
                            "next_step": "inspect_existing_evidence",
                        }
                    ],
                    "targets": [],
                    "interrupted_requests": [],
                    "checkpoint_error": False,
                    "automatic_replay": False,
                }
            self.wfile.write(json.dumps(value).encode())

        def do_POST(self):
            json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            if self.path.endswith("/updates/stage"):
                update_state.update(state="validating", candidate=None)

                def validate():
                    try:
                        update_state.update(
                            state="validated", candidate=releases.stage(validator=lambda _: None)
                        )
                    except Exception:
                        update_state.update(state="validation_failed", candidate=None)

                threading.Thread(target=validate, daemon=True).start()
                value = update_state
            elif self.path.endswith("/recovery/action"):
                value = {
                    "state": "uncertain",
                    "action_id": "b" * 32,
                    "can_recheck": False,
                    "automatic_replay": False,
                    "next_step": "inspect_existing_evidence",
                }
            elif self.path.endswith("/preview"):
                value = {"token": "a" * 48, "files": [], "bytes": 0, "blocked": []}
            elif self.path.endswith("/commit"):
                value = {"state": "completed", "bytes_removed": 0}
            else:
                calls["model_requests"] += 1
                value = {"error": "Provider calls forbidden in this fixture"}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(value).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    managed = work / "managed"
    bridge.api_key = lambda: "cleanup-fixture-key"
    bridge.project_archive_root = lambda: work / "projects"
    # This fixture verifies queue/cancel without invoking the real Windows reload helper.
    import app.cli.operations as operations

    operations.update_ready = lambda *_args: None
    copytree = bridge.shutil.copytree

    def copy_fixture(source, destination, *args, **kwargs):
        if Path(source) == bridge.ROOT / "harness/skills":
            Path(destination).mkdir(parents=True, exist_ok=True)
            return destination
        return copytree(source, destination, *args, **kwargs)

    bridge.shutil.copytree = copy_fixture
    presets = bridge.full_history_presets(managed, entry, server.server_port, work / "projects")
    args = bridge.parser().parse_args(
        ["--project", str(project), "--no-open", "--relay-port", str(server.server_port)]
    )
    args.profile = "cleanup-fixture"
    patch = managed / "harness.yml"
    bridge.harness_overlay(patch, args, 900, presets)
    # Fixture imports resolve against this isolated runtime, not installed sources.
    # The fixture module is copied next to the managed native dependency link.
    copied = managed / "cleanup_ui_fixture.mjs"
    text = (bridge.ROOT / "scripts/cleanup_ui_fixture.mjs").read_text()
    copied.write_text(
        text.replace("../harness/chat-cleanup/storage.mjs", "./chat-cleanup/storage.mjs").replace(
            "../harness/project-memory/store.mjs", "./project-memory/store.mjs"
        )
    )
    dependencies = entry.parent.parent / "node_modules"
    (managed / "node_modules").symlink_to(dependencies, target_is_directory=True)
    build_overlay = bridge.harness_overlay

    def fixture_overlay(path, *args, **kwargs):
        build_overlay(path, *args, **kwargs)
        overlay = json.loads(path.read_text())
        for row in overlay:
            for plugin in row.get("insert", []):
                if plugin.get("id") == "deepbridge-operations":
                    plugin["config"]["releaseRoot"] = str(work / "releases")
        overlay.append(
            {
                "insert": [
                    {
                        "id": "cleanup-fixture",
                        "name": str(copied),
                        "config": {
                            "work": str(work),
                            "report": str(report),
                            "project": str(project),
                            "home": str(home),
                            "archiveRoot": str(work / "projects"),
                        },
                    }
                ]
            }
        )
        path.write_text(json.dumps(overlay))

    bridge.harness_overlay = fixture_overlay
    try:
        return bridge.run_harness(args, managed, node, entry)
    finally:
        server.shutdown()
        server.server_close()
        (report / "calls.json").write_text(json.dumps(calls))
        receipts = [
            json.loads(p.read_text())
            for p in (managed / "cleanup").glob("*.json")
            if p.name != "request.json"
        ]
        completed = next((r for r in receipts if r.get("state") == "completed"), None)
        if completed:
            kept = list((managed / "cleanup/kept").rglob("result.txt"))
            archive = (
                work
                / "projects"
                / hashlib.sha256(str(project).encode()).hexdigest()
                / "project.sqlite"
            )
            with closing(sqlite3.connect(archive)) as db:
                selected = db.execute(
                    "SELECT count(*) FROM events WHERE session='cleanup-fixture-A'"
                ).fetchone()[0]
                survivor = db.execute(
                    "SELECT count(*) FROM events WHERE session='cleanup-fixture-B'"
                ).fetchone()[0]
            (report / "verification.json").write_text(
                json.dumps(
                    {
                        "project_preserved": (project / "main.py").read_text()
                        == "PRESERVE_PROJECT_EXACTLY\n",
                        "kept_output_preserved": len(kept) == 1
                        and kept[0].read_text() == "kept fixture output",
                        "selected_archive_removed": selected == 0,
                        "other_archive_preserved": survivor > 0,
                        "native_deletion_receipt": completed["state"],
                        "cache_records_removed": completed.get("cache_records_removed", 0),
                    }
                )
            )
        if work.parent == Path(tempfile.gettempdir()) and work.name.startswith(
            "deepbridge-cleanup-test-"
        ):
            shutil.rmtree(work)


if __name__ == "__main__":
    raise SystemExit(main())
