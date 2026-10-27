import hashlib
import json
import tempfile
from contextlib import closing, nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.chat_cleanup import ChatCleanup
from app.cli.chat_cleanup import archive_state, execute, project_key
from app.config import Settings
from app.conversations.hybrid import BrowserConversation, HybridConversations
from app.errors import GatewayError


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture
def tmp_path():
    # The executor runs natively on Linux. Keep Windows fixture paths below its
    # legacy path limit even after the readable cwd key is nested in kept outputs.
    with tempfile.TemporaryDirectory(prefix="dbc-") as directory:
        yield Path(directory)


def fixture(tmp_path):
    settings = Settings(_env_file=None, context_transfer_dir=tmp_path / "transfers")
    hybrid = HybridConversations(settings, tmp_path / "continuity.json")
    service = SimpleNamespace(settings=settings, hybrid=hybrid)
    scheduler = SimpleNamespace(active=0, pending=0)
    return ChatCleanup(service, scheduler)


def record():
    return BrowserConversation(
        (), sha("contract"), "epoch", "https://chat.deepseek.com/a/test", None, 4, 1, 0, ()
    )


def transfer(manager, identity, *, state="completed"):
    directory = manager.service.settings.context_transfer_dir
    directory.mkdir(exist_ok=True)
    data = {"id": "a" * 32, "source_hash": sha("synthetic source"), "state": state, "pending": None}
    path = directory / (sha(identity + "\n" + data["source_hash"]) + ".json")
    path.write_text(json.dumps(data))
    (directory / (data["id"] + ".md")).write_text("synthetic source")
    (directory / (data["id"] + ".receipt")).write_text(json.dumps(data))
    return path


def test_delete_exact_main_and_search_namespaces_preserves_other_chats(tmp_path):
    manager = fixture(tmp_path)
    identity = sha("chat")
    keys = [identity, sha("search\0" + identity), sha("other")]
    manager.service.hybrid.data.update({key: record() for key in keys})
    manager.service.hybrid.save(strict=True)
    transfer(manager, identity)
    plan = manager.preview([identity], "delete")
    result = manager.commit(plan["token"])
    assert result["checkpoints_removed"] == 2 and result["bytes_removed"] > 0
    assert list(manager.service.hybrid.data) == [keys[-1]]
    restored = HybridConversations(manager.service.settings, tmp_path / "continuity.json")
    assert restored.get(keys[-1]) is not None
    assert restored.get(identity) is None
    assert not list(manager.service.settings.context_transfer_dir.iterdir())


def test_delete_shared_transfer_removes_only_selected_chat_continuation(tmp_path):
    manager = fixture(tmp_path)
    selected, other = sha("selected"), sha("other")
    selected_manifest = transfer(manager, selected)
    other_manifest = transfer(manager, other)
    plan = manager.preview([selected], "delete")
    assert not plan["blocked"]
    manager.commit(plan["token"])
    assert not selected_manifest.exists()
    assert other_manifest.exists()
    assert (other_manifest.parent / ("a" * 32 + ".md")).exists()
    plan = manager.preview([other], "delete")
    manager.commit(plan["token"])
    assert not list(other_manifest.parent.iterdir())


def test_cache_only_preserves_chat_and_retains_unfinished_delivery(tmp_path):
    manager = fixture(tmp_path)
    identity = sha("chat")
    manager.service.hybrid.data[identity] = record()
    path = transfer(manager, identity, state="activation_pending")
    plan = manager.preview([identity], "cache")
    assert plan["blocked"] and not plan["files"]
    manager.commit(plan["token"])
    assert path.exists() and manager.service.hybrid.get(identity)
    with pytest.raises(GatewayError, match="unfinished"):
        manager.preview([identity], "delete")


@pytest.mark.parametrize("field", ["active", "pending"])
def test_busy_gateway_rejects_preview_and_commit(tmp_path, field):
    manager = fixture(tmp_path)
    plan = manager.preview([sha("chat")], "delete")
    setattr(manager.scheduler, field, 1)
    with pytest.raises(GatewayError):
        manager.commit(plan["token"])
    with pytest.raises(GatewayError):
        manager.preview([sha("chat")], "delete")


def test_stale_preview_never_deletes_changed_source(tmp_path):
    manager = fixture(tmp_path)
    identity = sha("chat")
    transfer(manager, identity)
    plan = manager.preview([identity], "delete")
    source = manager.service.settings.context_transfer_dir / ("a" * 32 + ".md")
    source.write_text("new evidence")
    with pytest.raises(GatewayError, match="changed"):
        manager.commit(plan["token"])
    assert source.read_text() == "new evidence"


def test_uncertain_checkpoint_is_preserved(tmp_path):
    manager = fixture(tmp_path)
    identity = sha("chat")
    value = record()
    value.pending = {"unconfirmed": True}
    manager.service.hybrid.data[identity] = value
    with pytest.raises(GatewayError, match="uncertain"):
        manager.preview([identity], "delete")
    assert manager.service.hybrid.get(identity).pending


def test_checkpoint_write_failure_preserves_original_cache(tmp_path, monkeypatch):
    manager = fixture(tmp_path)
    identity = sha("chat")
    manager.service.hybrid.data[identity] = record()
    plan = manager.preview([identity], "delete")
    monkeypatch.setattr(
        "app.conversations.checkpoints.save", lambda *_a, **_k: (_ for _ in ()).throw(OSError())
    )
    with pytest.raises(GatewayError):
        manager.commit(plan["token"])
    assert manager.service.hybrid.data[identity]


def native_fixture(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    protected = project / "main.py"
    protected.write_text("keep exact project content")
    sessions, archives, state = (tmp_path / value for value in ("sessions", "archives", "cleanup"))
    state.mkdir()
    sid = "chat-one"
    directory = sessions / project_key(str(project)) / sid
    directory.mkdir(parents=True)
    (directory / "session.v3.jsonl.zstd").write_text("synthetic conversation")
    (directory / "session.lock").write_bytes(b"")
    (directory / "output.txt").write_text("keep this output")
    files = [
        {
            "path": p.relative_to(sessions).as_posix(),
            "bytes": p.stat().st_size,
            "sha256": sha(p.read_text()),
            "required": p.name != "output.txt",
        }
        for p in directory.iterdir()
    ]
    import time

    request = {
        "version": 1,
        "id": "b" * 32,
        "mode": "delete",
        "createdAt": time.time() * 1000,
        "headers": [{"id": sid, "cwd": str(project)}],
        "gatewayToken": "fixture",
        "inventory": {"files": files, "archives": [], "protectedPaths": [str(project)]},
        "keep": [next(v["path"] for v in files if not v["required"])],
    }
    (state / "request.json").write_text(json.dumps(request))

    def gateway(_token):
        return {"state": "completed", "bytes_removed": 8}

    return state, sessions, archives, directory, protected, request, gateway


def test_native_retirement_preserves_project_other_chat_and_selected_output(tmp_path):
    state, sessions, archives, directory, protected, request, gateway = native_fixture(tmp_path)
    other = directory.parent / "other"
    other.mkdir()
    (other / "log").write_text("other chat")
    result = execute(state, sessions, archives, gateway, lease=lambda _p: nullcontext())
    assert result["state"] == "completed"
    assert not directory.exists()
    assert (other / "log").read_text() == "other chat"
    assert protected.read_text() == "keep exact project content"
    assert Path(result["kept_files"][0]).read_text() == "keep this output"
    assert not (state / "request.json").exists()
    assert execute(state, sessions, archives, gateway) is None


@pytest.mark.parametrize("change", ["source", "new_file", "escape", "gateway", "lease"])
def test_native_stale_or_blocked_plan_preserves_chat(tmp_path, change):
    state, sessions, archives, directory, protected, request, gateway = native_fixture(tmp_path)

    def lease(_p):
        return nullcontext()

    if change == "source":
        (directory / "session.v3.jsonl.zstd").write_text("new conversation input")
    if change == "new_file":
        (directory / "new.md").write_text("new output")
    if change == "escape":
        request["inventory"]["files"][0]["path"] = "../../project/main.py"
        (state / "request.json").write_text(json.dumps(request))
    if change == "gateway":

        def gateway(_token):
            raise ValueError("unconfirmed gateway")

    if change == "lease":

        def lease(_path):
            raise BlockingIOError()

    result = execute(state, sessions, archives, gateway, lease=lease)
    assert result["state"] == "failed" and not result["files_removed"]
    assert directory.exists() and protected.exists()


def test_shared_evidence_does_not_block_explicit_context_deletion(tmp_path):
    import sqlite3

    database = tmp_path / "project.sqlite"
    with closing(sqlite3.connect(database)) as db:
        db.executescript(
            "CREATE TABLE events(session,seq,json,sha256); CREATE TABLE records(id,revision,json);"
        )
        db.execute(
            "INSERT INTO events VALUES(?,?,?,?)", ("other", 0, '{"session":"selected"}', "hash")
        )
        db.commit()
    assert archive_state(database, {"selected"})


def test_live_cleanup_uses_the_leased_executor_without_legacy_restart_request(tmp_path):
    state, sessions, archives, directory, protected, request, gateway = native_fixture(tmp_path)
    name = "live-" + request["id"] + ".json"
    request["inventory"]["metadata"] = []
    (state / "request.json").write_text(json.dumps(request))
    (state / "request.json").rename(state / name)
    phases = []
    result = execute(
        state,
        sessions,
        archives,
        gateway,
        lease=lambda _p: nullcontext(),
        metadata=phases.append,
        request_name=name,
    )
    assert result["state"] == "completed" and result["reconnect"] is False
    assert result["mode"] == "delete" and phases == ["verify", "delete"]
    assert not directory.exists() and protected.is_file()
    assert not (state / name).exists() and not (state / "request.json").exists()
    assert execute(state, sessions, archives, gateway, request_name=name) is None
    with pytest.raises(ValueError, match="request name"):
        execute(state, sessions, archives, gateway, request_name="../request.json")


def test_referenced_chat_context_deleted_while_other_chat_and_project_preserved(tmp_path):
    import sqlite3

    state, sessions, archives, directory, protected, request, gateway = native_fixture(tmp_path)
    project_id = sha(str(protected.parent))
    archive = archives / project_id / "project.sqlite"
    archive.parent.mkdir(parents=True)
    with closing(sqlite3.connect(archive)) as db:
        db.executescript(
            "CREATE TABLE events(session,seq,json,sha256); "
            "CREATE TABLE records(id,revision,json); CREATE TABLE cursors(session,next);"
        )
        db.executemany(
            "INSERT INTO events VALUES(?,?,?,?)",
            [
                ("chat-one", 0, '"original evidence"', "hash"),
                ("survivor", 0, '{"session":"chat-one"}', "other"),
            ],
        )
        db.executemany(
            "INSERT INTO records VALUES(?,?,?)",
            [
                ("checkpoint/chat-one", 1, "{}"),
                ("finding/shared", 1, '{"session":"chat-one"}'),
            ],
        )
        db.commit()
    request["inventory"]["archives"] = [
        {
            "project": project_id,
            "digest": archive_state(archive, {"chat-one"}),
        }
    ]
    (state / "request.json").write_text(json.dumps(request))
    result = execute(state, sessions, archives, gateway, lease=lambda _p: nullcontext())
    assert result["state"] == "completed", result
    assert result["chats_removed"] == 1
    assert not directory.exists() and protected.exists()
    with closing(sqlite3.connect(archive)) as db:
        assert db.execute("SELECT session FROM events").fetchall() == [("survivor",)]
        assert db.execute("SELECT id FROM records").fetchall() == [("finding/shared",)]
        assert db.execute("SELECT session FROM deleted_sessions").fetchall() == [("chat-one",)]
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


async def test_cleanup_api_requires_local_key_and_explicit_preview(tmp_path):
    import httpx

    from app.main import create_app

    manager = fixture(tmp_path)
    identity = sha("chat")
    transfer(manager, identity)
    app = create_app(Settings(_env_file=None, local_api_key="synthetic"))
    app.state.chat_cleanup = manager
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        denied = await client.post(
            "/internal/chat-cleanup/preview", json={"identities": [identity], "mode": "delete"}
        )
        assert denied.status_code == 401
        client.headers["Authorization"] = "Bearer synthetic"
        plan = await client.post(
            "/internal/chat-cleanup/preview", json={"identities": [identity], "mode": "delete"}
        )
        assert plan.status_code == 200
        assert list(manager.service.settings.context_transfer_dir.iterdir())
        response = await client.post(
            "/internal/chat-cleanup/commit", json={"token": plan.json()["token"]}
        )
        assert response.status_code == 200 and response.json()["state"] == "completed"
        again = await client.post(
            "/internal/chat-cleanup/commit", json={"token": plan.json()["token"]}
        )
        assert (
            again.json() == response.json()
        )  # A receipt is returned; no filesystem action is replayed.


def test_archive_rows_retired_without_touching_surviving_evidence(tmp_path):
    import sqlite3

    state, sessions, archives, directory, protected, request, gateway = native_fixture(tmp_path)
    project_id = sha(str(protected.parent))
    archive = archives / project_id / "project.sqlite"
    archive.parent.mkdir(parents=True)
    with closing(sqlite3.connect(archive)) as db:
        db.executescript(
            "CREATE TABLE events(session,seq,json,sha256); "
            "CREATE TABLE records(id,revision,json); CREATE TABLE cursors(session,next);"
        )
        db.executemany(
            "INSERT INTO events VALUES(?,?,?,?)",
            [
                ("chat-one", 0, '"selected evidence"', "hash"),
                ("survivor", 0, '"keep evidence"', "other"),
            ],
        )
        db.execute("INSERT INTO records VALUES(?,?,?)", ("checkpoint/chat-one", 1, "{}"))
        db.commit()
    request["inventory"]["archives"] = [
        {"project": project_id, "digest": archive_state(archive, {"chat-one"})}
    ]
    (state / "request.json").write_text(json.dumps(request))
    result = execute(state, sessions, archives, gateway, lease=lambda _p: nullcontext())
    assert result["state"] == "completed", result
    with closing(sqlite3.connect(archive)) as db:
        assert db.execute("SELECT session,json FROM events").fetchall() == [
            ("survivor", '"keep evidence"')
        ]
        assert db.execute("SELECT count(*) FROM records").fetchone()[0] == 0
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_unverified_native_admission_rejects_cleanup_without_stopping_work(tmp_path, monkeypatch):
    from app.cli.chat_cleanup import admit

    state, _sessions, _archives, directory, _protected, request, _gateway = native_fixture(tmp_path)

    def unavailable(*_args):
        raise OSError("synthetic unavailable probe")

    monkeypatch.setattr("app.cli.chat_cleanup._admit", unavailable)
    assert admit(state.parent, 3081) is False
    assert directory.exists() and not (state / "request.json").exists()
    assert json.loads((state / (request["id"] + ".json")).read_text())["state"] == "failed"


def test_interrupted_cleanup_is_not_replayed_on_reconnect(tmp_path):
    from app.cli.chat_cleanup import admit

    state, _sessions, _archives, directory, _protected, request, _gateway = native_fixture(tmp_path)
    # Only owner identity metadata is read before finding the durable started receipt.
    (state.parent / "runtime.json").write_text("{}")
    (state.parent / "browser.json").write_text("{}")
    receipt = state / (request["id"] + ".json")
    receipt.write_text(json.dumps({"id": request["id"], "state": "running"}))
    assert admit(state.parent, 3081) is False
    assert json.loads(receipt.read_text())["state"] == "interrupted"
    assert directory.exists() and not (state / "request.json").exists()


def test_shared_context_transfer_is_never_deleted_with_one_chat(tmp_path):
    manager = fixture(tmp_path)
    selected, other = sha("selected"), sha("other")
    first = transfer(manager, selected)
    data = json.loads(first.read_text())
    other_path = first.parent / (sha(other + "\n" + data["source_hash"]) + ".json")
    other_path.write_text(json.dumps(data))
    plan = manager.preview([selected], "cache")
    assert not plan["blocked"] and len(plan["files"]) == 1
    manager.commit(plan["token"])
    assert not first.exists() and other_path.exists()
    assert (first.parent / (data["id"] + ".md")).exists()


def test_home_project_can_retire_private_chat_store_without_touching_project(tmp_path):
    state, sessions, archives, directory, protected, request, gateway = native_fixture(tmp_path)
    request["inventory"]["protectedPaths"].append(str(tmp_path))
    (state / "request.json").write_text(json.dumps(request))
    result = execute(state, sessions, archives, gateway, lease=lambda _p: nullcontext())
    assert result["state"] == "completed", result
    assert not directory.exists() and protected.read_text() == "keep exact project content"


@pytest.mark.parametrize("contents", ['{"incomplete"', "null", '{"id": []}'])
def test_malformed_control_request_never_stops_native_owner(tmp_path, contents):
    from app.cli.chat_cleanup import admit

    state = tmp_path / "cleanup"
    state.mkdir()
    path = state / "request.json"
    path.write_text(contents)
    (tmp_path / "runtime.json").write_text("{}")
    (tmp_path / "browser.json").write_text("{}")
    assert admit(tmp_path, 3081) is False
    assert path.read_text() == contents
