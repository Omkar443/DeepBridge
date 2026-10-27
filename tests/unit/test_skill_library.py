import importlib.util
import json
from pathlib import Path

import pytest

from app.cli import deepbridge, skills

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def isolated_skill_project(tmp_path):
    # A real clone has a .git ancestor. Keep generated skills in each test's
    # disposable project instead of discovering/writing the application checkout.
    (tmp_path / ".git").mkdir()


def test_real_library_has_complete_source_and_resolvable_progressive_references():
    report = skills.validate(ROOT / "harness/skills")
    assert report["skills"] >= 87 and report["imported"] >= 83
    assert report["max_entry_chars"] < 5000


def test_custom_skill_is_project_local_and_never_overwrites_existing_content(tmp_path):
    project = tmp_path / "project"
    (project / ".git").mkdir(parents=True)
    subfolder = project / "src"
    subfolder.mkdir()
    path = skills.create(subfolder, "export-permissions", "Web export permission testing.")
    assert path == project / ".agents/skills/export-permissions/SKILL.md"
    fields, _ = skills.frontmatter(path)
    assert fields["description"] == "Web export permission testing."
    path.write_text("USER AUTHORED", encoding="utf-8")
    with pytest.raises(FileExistsError):
        skills.create(subfolder, "export-permissions")
    assert path.read_text() == "USER AUTHORED"


@pytest.mark.parametrize("name", ["../escape", "a/b", "a\\b", "UpperCase", "a" * 65, ""])
def test_custom_skill_rejects_names_that_escape_or_cannot_be_discovered(tmp_path, name):
    with pytest.raises(ValueError):
        skills.create(tmp_path, name)
    assert not (tmp_path / ".agents").exists()


def test_hot_sync_publishes_new_bundles_and_preserves_user_files(tmp_path):
    original = skills.create(tmp_path / "source", "custom-check")
    source = original.parent.parent
    destination = tmp_path / "managed/skills"
    first = skills.sync(source, destination)
    assert first["added_bundles"] == 1 and not first["restart_required"]
    user_file = destination / "custom-check/user-notes.txt"
    user_file.write_text("USER CONTENT")
    original.write_text(original.read_text() + "\nAdditional reviewed guidance.\n")
    second = skills.sync(source, destination)
    assert second["updated_files"] == 1
    assert user_file.read_text() == "USER CONTENT"
    assert (destination / "custom-check/SKILL.md").read_bytes() == original.read_bytes()
    assert not list(destination.parent.glob(".skills-stage-*"))


def test_invalid_hot_sync_preserves_the_active_library(tmp_path):
    original = skills.create(tmp_path / "source", "custom-check")
    source = original.parent.parent
    destination = tmp_path / "managed/skills"
    skills.sync(source, destination)
    before = (destination / "custom-check/SKILL.md").read_bytes()
    original.write_text(original.read_text() + "\n[Missing](missing.md)\n")
    with pytest.raises(ValueError, match="reference"):
        skills.sync(source, destination)
    assert (destination / "custom-check/SKILL.md").read_bytes() == before


def test_skill_validation_rejects_missing_reference_and_changed_source_bytes(tmp_path):
    path = skills.create(tmp_path, "test-check")
    root = path.parent.parent
    original = path.read_text()
    path.write_text(original + "\n[Reference](references/missing.md)\n")
    with pytest.raises(ValueError, match="reference"):
        skills.validate(root)
    path.write_text(original)
    provenance = root / "_sources"
    provenance.mkdir()
    (provenance / "manifest.json").write_text(
        json.dumps(
            {
                "skills": [
                    {
                        "name": "test-check",
                        "parts": ["SKILL.md"],
                        "source_sha256": "0" * 64,
                    }
                ]
            }
        )
    )
    with pytest.raises(ValueError, match="content changed"):
        skills.validate(root)


def test_skill_maintenance_never_starts_a_browser_or_calls_gateway(monkeypatch, capsys):
    monkeypatch.setattr(deepbridge, "require_wsl", lambda: None)
    monkeypatch.setattr(deepbridge, "ensure_gateway", lambda *_: pytest.fail("No gateway needed"))
    monkeypatch.setattr(deepbridge, "state_directory", lambda: pytest.fail("No runtime needed"))
    assert deepbridge.main(["--skills-check"]) == 0
    assert json.loads(capsys.readouterr().out)["valid"] is True


def test_overlay_registers_bundled_provider_without_replacing_project_discovery(tmp_path):
    path = tmp_path / "overlay.json"
    deepbridge.harness_overlay(path, deepbridge.parser().parse_args([]), 900, tmp_path / "presets")
    rows = json.loads(path.read_text())
    provider = next(
        row
        for group in rows
        for row in group.get("insert", [])
        if row["id"] == "deepbridge-bundled-skills"
    )
    assert provider["config"] == {
        "providerName": "deepbridge-bundled",
        "includeDefaultRoots": False,
        "bundledSkillDir": str((tmp_path / "skills").resolve()),
    }
    assert not any(row.get("id") == "skill-filesystem" for row in rows)


def importer():
    spec = importlib.util.spec_from_file_location(
        "import_skills", ROOT / "scripts/import_claude_skills.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_import_parts_preserve_long_unicode_source_without_large_model_messages():
    module = importer()
    text = "---\r\nname: test\r\n---\r\n" + ("# Section\r\n" + "text\U0001f9ea" * 5000) * 4
    parts = module.source_parts(text)
    assert "".join(parts) == text
    assert len(parts) > 2 and all(len(part) <= module.PART_CHARS for part in parts)


def test_import_refuses_existing_user_skill_before_modifying_other_destinations(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    for name in ("hunt-aaa", "hunt-zzz"):
        path = source / "skills" / name / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(f"---\nname: {name}\ndescription: Web testing.\n---\ncontent")
    for name in ("LICENSE", "LICENSE-CONTENT", "NOTICE", "docs/credits.md"):
        path = source / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("Test fixture attribution")
    existing = target / "hunt-zzz"
    existing.mkdir(parents=True)
    (existing / "SKILL.md").write_text("USER CONTENT")
    with pytest.raises(ValueError, match="Existing skill preserved"):
        importer().import_library(source, target)
    assert not (target / "hunt-aaa").exists()
    assert (existing / "SKILL.md").read_text() == "USER CONTENT"
