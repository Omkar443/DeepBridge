"""Small, dependency-free maintenance helpers for native Harness skill bundles."""

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

from app.cli.files import replace_owned_temp

SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def frontmatter(path):
    text = path.read_text(encoding="utf-8-sig")
    match = re.match(r"\A---\n(.*?)\n---(?:\n|$)", text, re.S)
    if not match:
        raise ValueError("Missing YAML frontmatter: " + str(path))
    fields = {}
    for key in ("name", "description"):
        value = re.search(r"(?m)^" + key + r":\s*([^\n]+)", match[1])
        if not value:
            raise ValueError("Missing skill " + key + ": " + str(path))
        raw = value[1].strip()
        if not raw.startswith(('"', "'")) and ": " in raw:
            raise ValueError("Quote YAML metadata containing colons: " + str(path))
        fields[key] = json.loads(raw) if raw.startswith('"') else raw.strip("'")
        if not isinstance(fields[key], str) or not fields[key].strip():
            raise ValueError("Skill metadata must contain text: " + str(path))
    if not SKILL_NAME.fullmatch(fields["name"]) or len(fields["name"]) > 64:
        raise ValueError("Invalid skill name: " + str(path))
    return fields, text[match.end() :]


def catalog(root):
    root = root.resolve()
    rows = []
    if not root.is_dir():
        return rows
    for path in sorted(root.glob("*/SKILL.md")):
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError("Skill symlinks require manual review")
        fields, body = frontmatter(path)
        if fields["name"] != path.parent.name:
            raise ValueError("Skill name must match its folder: " + str(path))
        rows.append({**fields, "path": str(path), "body_chars": len(body)})
    return rows


def validate(root):
    root = root.resolve()
    rows = catalog(root)
    if not rows:
        raise ValueError("No skill bundles found")
    for row in rows:
        bundle = Path(row["path"]).parent
        paths = [Path(row["path"])]
        if (bundle / "references/index.md").is_file():
            paths.append(bundle / "references/index.md")
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for link in re.findall(r"\[[^\]\n]+\]\(([^)\n]+)\)", text):
                parsed = urlsplit(link)
                if parsed.scheme or not parsed.path:
                    continue
                target = (path.parent / unquote(parsed.path)).resolve()
                if not target.is_relative_to(root) or not target.is_file():
                    raise ValueError("Missing or escaped skill reference: " + str(path))
    manifest = root / "_sources/manifest.json"
    imported = 0
    if manifest.is_file():
        provenance = json.loads(manifest.read_text(encoding="utf-8"))
        for row in provenance["skills"]:
            if not SKILL_NAME.fullmatch(row["name"]) or row["name"] not in {
                entry["name"] for entry in rows
            }:
                raise ValueError("Invalid or missing imported bundle")
            bundle = root / row["name"]
            parts = []
            for name in row["parts"]:
                path = (bundle / name).resolve()
                if not path.is_relative_to(bundle.resolve()):
                    raise ValueError("Source part escaped its bundle")
                raw = path.read_bytes()
                if len(raw.decode("utf-8")) > 12000:
                    raise ValueError("Source part exceeds progressive-read bound")
                parts.append(raw)
            raw = b"".join(parts)
            if hashlib.sha256(raw).hexdigest() != row["source_sha256"]:
                raise ValueError("Upstream content changed: " + row["name"])
            for resource in row.get("resources", []):
                path = (bundle / resource["path"]).resolve()
                if not path.is_relative_to(bundle.resolve()) or path.is_symlink():
                    raise ValueError("Imported resource escaped its bundle")
                if hashlib.sha256(path.read_bytes()).hexdigest() != resource["sha256"]:
                    raise ValueError("Imported resource content changed: " + row["name"])
            imported += 1
    return {
        "valid": True,
        "skills": len(rows),
        "imported": imported,
        "max_entry_chars": max(row["body_chars"] for row in rows),
    }


def project_skill_root(directory):
    directory = directory.resolve()
    for parent in (directory, *directory.parents):
        if (parent / ".git").exists():
            return parent / ".agents/skills"
    return directory / ".agents/skills"


def sync(source, destination, *, excluded_names=()):
    """Publish complete skill bundles to the watched managed root, without restarts."""
    for path in (source, destination):
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError("Linked skill roots require manual review")
    source, destination = source.resolve(), destination.resolve()
    if source == destination or destination.is_relative_to(source):
        raise ValueError("Managed skill destination must be separate from source")
    validate(source)
    for path in source.rglob("*"):
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError("Linked source resources require manual review")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=".skills-stage-", dir=destination.parent)).resolve()
    added, updated = 0, 0
    try:
        shutil.copytree(
            source,
            staged,
            dirs_exist_ok=True,
            ignore=lambda directory, names: (
                [name for name in names if name in excluded_names]
                if Path(directory) == source
                else []
            ),
        )
        validate(staged)
        destination.mkdir(exist_ok=True)
        # Attribution/resources land before new entrypoints become discoverable.
        for folder in sorted(staged.iterdir(), key=lambda path: path.name != "_sources"):
            target = destination / folder.name
            if not folder.is_dir():
                continue
            if target.is_symlink() or (hasattr(target, "is_junction") and target.is_junction()):
                raise ValueError("Managed skill links require manual review")
            if not target.exists():
                os.replace(folder, target)
                added += (target / "SKILL.md").is_file()
                continue
            # Preserve unknown/user files; update only files owned by the source.
            files = sorted(folder.rglob("*"), key=lambda path: path.name == "SKILL.md")
            for path in files:
                if not path.is_file():
                    continue
                output = target / path.relative_to(folder)
                if not output.resolve().is_relative_to(destination):
                    raise ValueError("Managed skill resource escaped destination")
                output.parent.mkdir(parents=True, exist_ok=True)
                if not output.is_file() or output.read_bytes() != path.read_bytes():
                    replace_owned_temp(path, output)
                    updated += 1
        return {
            **validate(destination),
            "added_bundles": added,
            "updated_files": updated,
            "restart_required": False,
        }
    finally:
        if staged.parent != destination.parent or not staged.name.startswith(".skills-stage-"):
            raise ValueError("Unexpected skill staging path; cleanup refused")
        shutil.rmtree(staged)


def create(directory, name, description=None):
    if not SKILL_NAME.fullmatch(name) or len(name) > 64:
        raise ValueError("Use a kebab-case skill name of at most 64 characters")
    if description is not None and (not description.strip() or len(description) > 500):
        raise ValueError("Skill description must contain 1–500 characters")
    root = project_skill_root(directory)
    for path in (root.parent, root):
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError("Linked skill roots require manual review")
    target = root / name
    # Never merge into or overwrite a user-authored bundle.
    target.mkdir(parents=True, exist_ok=False)
    desc = description or (
        f"Apply the {name} check during web/API security testing when its stated surface "
        "and prerequisites match. Not for standalone reverse engineering."
    )
    text = f"""---
name: {name}
description: {json.dumps(desc)}
metadata:
  domain: web
---

# {name}

Use only for the human's active web/API testing objective and approved scope.
Describe this check's observed surface, prerequisites and security invariant here
before extending the procedure. A URL found in unrelated work is not activation.

## Procedure

1. Establish a valid baseline with an owned test object/account.
2. Vary one input or identity relevant to this check and state the expected result.
3. Capture decisive evidence and compare a negative control/counterexample.
4. Record actual impact, limitations and coverage using web-coverage-and-recovery.

Load detailed references only when relevant. Follow the existing target action
policy, keep credentials local, and never replay an uncertain submitted action.
"""
    (target / "SKILL.md").write_text(text, encoding="utf-8")
    return target / "SKILL.md"
