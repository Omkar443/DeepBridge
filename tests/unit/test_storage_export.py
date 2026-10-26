import hashlib
import json
import sqlite3
import sys

import pytest

from scripts.storage_maintenance import main


def test_export_backs_up_committed_wal_and_preserves_originals(tmp_path, monkeypatch, capsys):
    source = tmp_path / "evidence"
    source.mkdir()
    (source / "original.md").write_text("Exact synthetic evidence.\n", encoding="utf-8")
    (source / "cookies.json").write_text('{"secret":"DO_NOT_EXPORT"}', encoding="utf-8")
    (source / "Default").mkdir()
    (source / "Default" / "browser-state.json").write_text("{}", encoding="utf-8")
    database = source / "project.sqlite"
    destination = tmp_path / "export"
    with sqlite3.connect(database) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE evidence (id INTEGER PRIMARY KEY, body TEXT)")
        writer.execute("INSERT INTO evidence VALUES (1, 'Committed WAL evidence')")
        writer.commit()
        assert database.with_name("project.sqlite-wal").exists()
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "storage_maintenance",
                "export",
                "--root",
                str(source),
                "--destination",
                str(destination),
            ],
        )
        main()
        assert writer.execute("SELECT body FROM evidence").fetchone()[0] == "Committed WAL evidence"
    report = json.loads(capsys.readouterr().out)
    assert report == {"exported": 2, "source_retained": True}
    with sqlite3.connect(destination / "project.sqlite") as restored:
        assert (
            restored.execute("SELECT body FROM evidence").fetchone()[0] == "Committed WAL evidence"
        )
        assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    manifest = json.loads((destination / "manifest.json").read_text())
    for entry in manifest["files"]:
        raw = (destination / entry["path"]).read_bytes()
        assert len(raw) == entry["bytes"]
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
    assert (source / "original.md").read_bytes() == (destination / "original.md").read_bytes()
    assert not (destination / "cookies.json").exists()
    assert not (destination / "Default").exists()
    assert (source / "cookies.json").exists()


def test_export_refuses_destination_inside_source_without_mutating_evidence(tmp_path, monkeypatch):
    source = tmp_path / "evidence"
    source.mkdir()
    original = source / "receipt.json"
    original.write_text('{"state":"uncertain"}', encoding="utf-8")
    destination = source / "export"
    monkeypatch.setattr(
        sys,
        "argv",
        ["storage_maintenance", "export", "--root", str(source), "--destination", str(destination)],
    )
    with pytest.raises(SystemExit):
        main()
    assert not destination.exists()
    assert original.read_text() == '{"state":"uncertain"}'
