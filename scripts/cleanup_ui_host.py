"""Disposable native Harness host with a loopback-only fake gateway; no model calls."""

import asyncio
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
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.cli import deepbridge as bridge
from app.offline_rehearsal import OfflineRehearsals
from app.retest_workbench import RetestWorkbench
from app.shared_budgets import SharedBudgets
from app.skill_readiness import SkillReadiness
from app.target_audit import AuditStore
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
    calls = {"model_requests": 0, "recovery_actions": {}}
    checkpoint_session = SimpleNamespace(
        origin="https://fixture.invalid",
        read_paths=["/"],
        application_origins=set(),
        asset_origins=set(),
        application_access="read",
        write_paths=[],
        write_methods=[],
    )
    chat_key = hashlib.sha256(
        json.dumps(
            [hashlib.sha256(str(project).encode()).hexdigest(), "cleanup-fixture-E"],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    releases = Releases(root=bridge.ROOT, directory=work / "releases")
    update_state = {"state": "idle", "candidate": None}
    readiness = SkillReadiness(bridge.ROOT, personal=[], directory=work / "skill-evaluations")
    budget_db = sqlite3.connect(work / "budgets.sqlite", check_same_thread=False)
    budgets = SharedBudgets(budget_db)
    audit = AuditStore(work / "audit")
    audit.db.close()
    audit.db = sqlite3.connect(work / "audit/audit.sqlite", check_same_thread=False)
    audit.db.row_factory = sqlite3.Row
    retest = RetestWorkbench(audit)
    audit_lock = threading.RLock()
    rehearsals = OfflineRehearsals(work / "rehearsals")
    broken = rehearsals.create("disconnect", {"kind": "example"})
    (rehearsals.directory / broken["id"] / "record.har").write_text("{broken synthetic HAR")

    # The native fixture checks settings transport/rendering. Real Chromium HAR
    # behavior is independently exercised by test_offline_rehearsal on Windows.
    async def fixture_replay(_identity):
        return {
            "state": "passed",
            "observed": "SyntaxError",
            "response_attempts": 1,
            "unmatched_http_blocked": True,
            "websocket_blocked": True,
            "offline": True,
        }

    rehearsals.replay = fixture_replay
    for tag, status in (("a", 200), ("b", 403)):
        snapshot = audit.snapshot(
            "c" * 16,
            {
                "sources": {"app.py": tag * 64},
                "checks": [{"id": "auth"}],
                "scope": {"origin": "https://fixture.invalid"},
            },
        )
        audit.capture(
            "c" * 16,
            {
                "operation": "get",
                "method": "GET",
                "origin": "https://fixture.invalid",
                "path": "/private",
                "identity": "anonymous",
                "snapshot_id": snapshot["snapshot_id"],
                "response": {
                    "status": status,
                    "body": str(status),
                    "complete": True,
                    "truncated": False,
                },
            },
        )

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path == "/manual-ui":
                # Disposable fixture entry point only; never uses the real profile.
                metadata = report / "metadata.json"
                if not metadata.is_file():
                    self.send_error(503, "Disposable Harness is still starting")
                    return
                self.send_response(303)
                self.send_header("Location", json.loads(metadata.read_text())["url"])
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            value = {"request_timeout_seconds": 900}
            if self.path == "/internal/operations/updates":
                value = {**releases.status(), **update_state, "idle": True}
            elif self.path == "/internal/operations/skills":
                value = readiness.snapshot()
            elif self.path == "/internal/operations/retest":
                with audit_lock:
                    value = {
                        **retest.catalog(),
                        "targets": [{"target": "c" * 16, "origin": "https://fixture.invalid"}],
                    }
            elif self.path == "/internal/operations/rehearsals":
                with audit_lock:
                    value = {**rehearsals.catalog(audit), "evidence": retest.catalog()["evidence"]}
            elif self.path == "/internal/operations/budgets":
                value = {
                    "targets": [
                        {
                            "target": "c" * 16,
                            "origin": "https://fixture.invalid",
                            "accounts": 2,
                            "budget": budgets.snapshot("https://fixture.invalid"),
                        },
                        {
                            "target": "d" * 16,
                            "origin": "https://second-fixture.invalid",
                            "accounts": 1,
                            "budget": budgets.snapshot("https://second-fixture.invalid"),
                        },
                    ]
                }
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
                    "continuity": [
                        {
                            "session_key": hashlib.sha256(chat_key.encode()).hexdigest(),
                            "confirmed_turns": 1,
                            "pending_submission": False,
                        }
                    ],
                    "actions": [
                        {
                            "target": "a" * 16,
                            "action_id": "b" * 32,
                            "state": "uncertain",
                            "next_step": "inspect_existing_evidence",
                        },
                        {
                            "target": "a" * 16,
                            "action_id": "c" * 32,
                            "state": "completed",
                            "next_step": "inspect_receipt",
                        },
                    ],
                    "targets": [{"id": "d" * 16, "login_state": "pending", "login_id": "e" * 32}],
                    "interrupted_requests": [],
                    "checkpoint_error": False,
                    "automatic_replay": False,
                }
            self.wfile.write(json.dumps(value).encode())

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            if "/rehearsals/" in self.path:
                with audit_lock:
                    op = self.path.rsplit("/", 1)[-1]
                    if op == "create":
                        value = rehearsals.create(body["case"], body["source"], audit)
                    elif op == "preview":
                        value = rehearsals.preview(body["id"])
                    elif op == "run":

                        async def run_fixture():
                            started = await rehearsals.start(body["id"], body["sha256"])
                            await rehearsals.close()
                            return started

                        value = asyncio.run(run_fixture())
                    elif op == "remove":
                        value = rehearsals.remove(body["id"], body["sha256"])
            elif "/retest/" in self.path:
                with audit_lock:
                    op = self.path.rsplit("/", 1)[-1]
                    value = (
                        retest.checkpoint(body["target"], checkpoint_session)
                        if op == "checkpoint"
                        else getattr(retest, op)(**body)
                    )
            elif self.path.endswith("/skills/evaluate"):
                result = readiness.run_lab(body["name"], body["version"])
                readiness.receipts[body["name"]] = {**result, "version": body["version"]}
                value = result
            elif self.path.endswith("/skills/promote"):
                value = readiness.approve(body["name"], body["version"])
            elif self.path.endswith("/budgets/policy"):
                value = {
                    "state": "saved",
                    "budget": budgets.configure(
                        "https://fixture.invalid"
                        if body["target"] == "c" * 16
                        else "https://second-fixture.invalid",
                        body["policy"],
                        body["revision"],
                    ),
                }
            elif self.path.endswith("/updates/stage"):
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
                op = body["operation"]
                calls["recovery_actions"][op] = calls["recovery_actions"].get(op, 0) + 1
                if op == "provider_focus":
                    value = {"state": "provider_window_focused", "automatic_replay": False}
                elif op == "complete_login":
                    assert body["target"] == "d" * 16 and body["login_id"] == "e" * 32
                    value = {
                        "state": "resumed",
                        "authentication_verified": None,
                        "automatic_replay": False,
                    }
                elif op == "recheck":
                    assert (
                        body["target"] == "a" * 16
                        and body["action_id"] == "c" * 32
                        and body["fingerprint"] == "f" * 64
                    )
                    value = {"state": "rechecked", "automatic_replay": False}
                else:
                    assert op == "inspect" and body["target"] == "a" * 16
                    confirmed = body["action_id"] == "c" * 32
                    value = {
                        "state": "completed" if confirmed else "uncertain",
                        "action_id": body["action_id"],
                        "target": body["target"],
                        "fingerprint": "f" * 64,
                        "can_recheck": confirmed,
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
    (report / "manual-entry.json").write_text(
        json.dumps({"url": f"http://127.0.0.1:{server.server_port}/manual-ui"})
    )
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
    prepare_presets = bridge.full_history_presets

    def initial_presets_only(*values, **options):
        if (work / "initialized").exists():
            raise AssertionError("Cleanup must reuse its prepared runtime, not load new code")
        return prepare_presets(*values, **options)

    bridge.full_history_presets = initial_presets_only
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
    fixture_name = (
        "branding_ui_fixture.mjs"
        if os.environ.get("DEEPBRIDGE_BRANDING_FIXTURE") == "1"
        else "cleanup_ui_fixture.mjs"
    )
    text = (bridge.ROOT / "scripts" / fixture_name).read_text()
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
        budget_db.close()
        audit.close()
        (report / "calls.json").write_text(json.dumps(calls))
        receipts = [
            json.loads(p.read_text())
            for p in (managed / "cleanup").glob("*.json")
            if p.name != "request.json"
        ]
        completed = next(
            (r for r in receipts if r.get("state") == "completed" and "kept_files" in r), None
        )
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
                owned = db.execute(
                    "SELECT count(*) FROM events WHERE session='cleanup-owned-subagent'"
                ).fetchone()[0]
            second_project = project / "second-project"
            shared_archive = (
                work
                / "projects"
                / hashlib.sha256(str(second_project).encode()).hexdigest()
                / "project.sqlite"
            )
            with closing(sqlite3.connect(shared_archive)) as db:
                shared = db.execute(
                    "SELECT count(*) FROM events WHERE session='cleanup-fixture-C'"
                ).fetchone()[0]
                shared_record = db.execute(
                    "SELECT count(*) FROM records WHERE id='finding/shared'"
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
                        "referenced_context_deleted": shared == 0
                        and shared_record == 1
                        and completed.get("chats_removed") == 3,
                        "owned_subagent_context_deleted": owned == 0,
                        "second_project_preserved": (second_project / "main.py").read_text()
                        == "PRESERVE_SECOND_PROJECT\n",
                        "seeded_child_resumed_without_parent": json.loads(
                            (report / "child-resume.json").read_text()
                        )["seeded_child_resumed_without_parent"],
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
