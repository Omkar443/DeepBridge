import hashlib
import json

import pytest

from app.cli.skills import validate
from scripts.import_security_skill_repos import import_repositories


def fixture(tmp_path):
    sources, library = tmp_path / "sources", tmp_path / "library"
    repo = sources / "demo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git/HEAD").write_text("a" * 40)
    (repo / "LICENSE").write_text("MIT fixture license")
    skill = repo / "skills/example/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_bytes(
        b"---\r\nname: example\r\ndescription: Source review.\r\n---\r\n[Read this](detail.md)\r\n"
    )
    (skill.parent / "detail.md").write_bytes(b"# Detail\r\nPreserve original bytes.\r\n")
    (library / "_sources").mkdir(parents=True)
    manifest = library / "_sources/manifest.json"
    manifest.write_text(
        json.dumps({"skills": [], "repositories": [{"id": "old", "repository": "old/repo"}]})
    )
    config = {
        "repositories": [
            {
                "id": "demo",
                "checkout": "demo",
                "repository": "demo/skills",
                "commit": "a" * 40,
                "license": "MIT",
                "skills": [
                    {
                        "path": "skills/example/SKILL.md",
                        "name": "demo-example",
                        "domain": "source-audit",
                        "description": "Review supplied source.",
                    }
                ],
            }
        ]
    }
    return sources, library, skill, config


def test_pinned_import_preserves_source_resources_and_existing_provenance(tmp_path):
    sources, library, skill, config = fixture(tmp_path)
    report = import_repositories(sources, library, config)
    assert report["added"] == 1
    assert validate(library)["imported"] == 1
    manifest = json.loads((library / "_sources/manifest.json").read_text())
    assert {row["id"] for row in manifest["repositories"]} == {"old", "demo"}
    item = manifest["skills"][0]
    assert item["source_sha256"] == hashlib.sha256(skill.read_bytes()).hexdigest()
    resource = item["resources"][0]
    path = library / item["name"] / resource["path"]
    assert path.read_bytes() == (skill.parent / "detail.md").read_bytes()
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="resource content changed"):
        validate(library)


def test_unreviewed_commit_is_refused_before_library_mutation(tmp_path):
    sources, library, _skill, config = fixture(tmp_path)
    before = (library / "_sources/manifest.json").read_bytes()
    config["repositories"][0]["commit"] = "b" * 40
    with pytest.raises(ValueError, match="reviewed commit"):
        import_repositories(sources, library, config)
    assert (library / "_sources/manifest.json").read_bytes() == before
    assert not (library / "demo-example").exists()


def test_repeat_import_never_overwrites_an_existing_skill(tmp_path):
    sources, library, _skill, config = fixture(tmp_path)
    import_repositories(sources, library, config)
    path = library / "demo-example/SKILL.md"
    path.write_text("User maintained instructions")
    with pytest.raises(ValueError, match="Existing"):
        import_repositories(sources, library, config)
    assert path.read_text() == "User maintained instructions"


def test_selected_source_cannot_escape_repository(tmp_path):
    sources, library, _skill, config = fixture(tmp_path)
    config["repositories"][0]["skills"][0]["path"] = "../../outside/SKILL.md"
    with pytest.raises(ValueError, match="escaped path"):
        import_repositories(sources, library, config)
    assert not (library / "demo-example").exists()
