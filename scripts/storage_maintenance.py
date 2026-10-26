"""Inspect/export explicit evidence roots; never automatically retire source data.

Examples (Windows or WSL Python):
  python scripts/storage_maintenance.py status --root .data/context-transfers
  python scripts/storage_maintenance.py export --root PATH --destination NEW_DIRECTORY

Use only evidence/transfer/archive directories. Browser profiles, cookies, API keys
and configuration secrets are deliberately excluded. SQLite copies use online
backup, including committed WAL data. Exports must be verified before explicitly
retiring inactive data; pending/uncertain receipts must stay available.
"""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
from pathlib import Path
from time import monotonic


def files(root):
    for directory, subdirs, names in os.walk(root, followlinks=False):
        subdirs[:] = [
            name
            for name in subdirs
            if not name.startswith("browser-profile")
            and not (Path(directory) / name).is_symlink()
            and name not in {"Default", "Network", "Local Storage", "Session Storage"}
            and not name.startswith("Profile ")
        ]
        for name in names:
            path = Path(directory) / name
            if path.is_symlink() or path.suffix not in {".json", ".md", ".receipt", ".sqlite"}:
                continue
            if any(
                word in name.lower()
                for word in (
                    "cookie",
                    "token",
                    "api-key",
                    "runtime",
                    "browser",
                    "secret",
                    "config",
                    "login",
                )
            ):
                continue
            yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["status", "export"])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    if not 1 <= args.timeout <= 3600:
        parser.error("--timeout must be between 1 and 3600 seconds")
    deadline = monotonic() + args.timeout
    root = args.root.resolve(strict=True)
    selected = list(files(root))
    if args.operation == "status":
        print(
            json.dumps(
                {
                    "eligible_files": len(selected),
                    "bytes": sum(path.stat().st_size for path in selected),
                    "retention": "No automatic evidence deletion; explicit export/retirement only.",
                }
            )
        )
        return
    if args.destination is None:
        parser.error("export requires --destination NEW_DIRECTORY")
    destination = args.destination.resolve()
    if destination == root or root in destination.parents:
        parser.error("Export outside the source root to a new directory")
    destination.mkdir(parents=True, exist_ok=False, mode=0o700)
    manifest = []

    def progress(*_args):
        if monotonic() >= deadline:
            raise TimeoutError("Export deadline exceeded; source retained and export incomplete")

    for path in selected:
        progress()
        target = destination / path.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.suffix == ".sqlite":
            with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as source:
                with sqlite3.connect(target) as output:
                    source.backup(output, pages=256, progress=progress)
                    if output.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise RuntimeError("Export database integrity check failed")
        else:
            shutil.copyfile(path, target)
        target.chmod(0o600)
        digest = hashlib.sha256()
        with target.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                progress()
                digest.update(chunk)
        manifest.append(
            {
                "path": str(path.relative_to(root)),
                "bytes": target.stat().st_size,
                "sha256": digest.hexdigest(),
            }
        )
    (destination / "manifest.json").write_text(json.dumps({"files": manifest}, indent=2))
    print(json.dumps({"exported": len(manifest), "source_retained": True}))


if __name__ == "__main__":
    main()
