"""Immutable, bounded code releases; private runtime data never enters a release."""

import ast
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.cli.files import replace_owned_temp, write_text

ROOT = Path(__file__).resolve().parents[1]
VALIDATION_TESTS = (
    "test_operations.py",
    "test_safe_updates.py",
    "test_recovery_workbench.py",
    "test_sticky_chat.py",
)


def source_files(root):
    paths = []
    for directory in ("app", "harness", "scripts", "tests"):
        for path in (root / directory).rglob("*"):
            relative = path.relative_to(root)
            if any(part in {"node_modules", "__pycache__", "skills"} for part in relative.parts):
                continue
            if path.suffix in {".py", ".mjs", ".js", ".json", ".toml"} and path.is_file():
                if path.is_symlink() or root.resolve() not in path.resolve().parents:
                    raise ValueError("Linked source cannot be staged")
                paths.append(path)
    for name in ("seekbridge.py", "deepbridge.py", "pyproject.toml"):
        if (root / name).is_file():
            paths.append(root / name)
    return sorted(paths)


def manifest(root):
    result = {}
    total = 0
    for path in source_files(root):
        data = path.read_bytes()
        total += len(data)
        if len(result) >= 3000 or total > 48 * 1024 * 1024:
            raise ValueError("Release exceeds bounded code inventory")
        result[path.relative_to(root).as_posix()] = hashlib.sha256(data).hexdigest()
    return result


def version(files):
    return hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class Releases:
    def __init__(self, root=ROOT, directory=None):
        self.root = Path(root).resolve()
        self.directory = Path(directory or self.root / ".data/operations/releases").resolve()
        self.running_files = manifest(self.root)
        self.running = version(self.running_files)
        self._status_cache = None
        self._status_at = 0

    def snapshot(self, files):
        release = version(files)
        destination = self.directory / release
        if (
            self.directory.exists()
            and sum(p.stat().st_size for p in self.directory.rglob("*") if p.is_file())
            > 192 * 1024 * 1024
        ):
            raise ValueError(
                "Release storage budget reached. Retire an old staged release explicitly."
            )
        if not destination.exists():
            if shutil.disk_usage(self.root).free < 512 * 1024 * 1024:
                raise ValueError("Insufficient space to stage an update")
            self.directory.mkdir(parents=True, exist_ok=True)
            temporary = Path(tempfile.mkdtemp(prefix=".staging-", dir=self.directory))
            try:
                for name, sha in files.items():
                    source = self.root / name
                    data = source.read_bytes()
                    if hashlib.sha256(data).hexdigest() != sha:
                        raise ValueError("Source changed during staging")
                    target = temporary / "source" / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                write_text(
                    temporary / "manifest.json", json.dumps({"version": release, "files": files})
                )
                temporary.rename(destination)
            finally:
                if temporary.exists():
                    shutil.rmtree(temporary)
        self.verify(release)
        return release

    def verify(self, release):
        if (
            not isinstance(release, str)
            or len(release) != 64
            or any(c not in "0123456789abcdef" for c in release)
        ):
            raise ValueError("Invalid release identity")
        path = self.directory / release
        stored = json.loads((path / "manifest.json").read_text())
        if version(stored["files"]) != release or manifest(path / "source") != stored["files"]:
            raise ValueError("Staged release integrity check failed")
        return stored["files"]

    def stage(self, validator=None):
        files = manifest(self.root)
        candidate = self.snapshot(files)
        source = self.directory / candidate / "source"
        for path in source.rglob("*.py"):
            ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        if validator:
            validator(source)
        else:
            tests = [
                str(source / "tests/unit" / name)
                for name in VALIDATION_TESTS
                if (source / "tests/unit" / name).exists()
            ]
            if len(tests) != len(VALIDATION_TESTS):
                raise ValueError("Release validation suite is incomplete")
            checked = subprocess.run(
                [sys.executable, "-m", "pytest", *tests, "-q", "--tb=no"],
                cwd=source,
                capture_output=True,
                timeout=180,
            )
            if checked.returncode:
                raise ValueError(
                    "Staged release regression tests failed; active services unchanged"
                )
        self.verify(candidate)
        if version(manifest(self.root)) != candidate:
            raise ValueError("Files changed during validation. Stage again.")
        write_text(
            self.directory / candidate / "validated.json",
            json.dumps(
                {
                    "version": candidate,
                    "validated_at": time.time(),
                    "checks": list(VALIDATION_TESTS),
                }
            ),
        )
        return candidate

    def approved(self, candidate):
        self.verify(candidate)
        receipt = json.loads((self.directory / candidate / "validated.json").read_text())
        if receipt["version"] != candidate or time.time() - receipt["validated_at"] > 86400:
            raise ValueError("Release validation expired; stage again")
        if version(manifest(self.root)) != candidate:
            raise ValueError("Disk source changed after staging")

    def restore(self, release):
        files = self.verify(release)
        current = manifest(self.root)
        # Only code paths in our allowlisted inventory can be changed or removed.
        for name in current.keys() - files.keys():
            (self.root / name).unlink()
        for name in files:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary_name = tempfile.mkstemp(prefix=".restore-", dir=target.parent)
            temporary = Path(temporary_name)
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write((self.directory / release / "source" / name).read_bytes())
                    handle.flush()
                    os.fsync(handle.fileno())
                replace_owned_temp(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)

    def status(self):
        if self._status_cache is not None and time.monotonic() - self._status_at < 5:
            return dict(self._status_cache)
        disk = version(manifest(self.root))
        self._status_cache = {
            "running": self.running,
            "disk": disk,
            "update_available": disk != self.running,
        }
        self._status_at = time.monotonic()
        return dict(self._status_cache)


def coordinated_reload(releases, candidate, *, idle, drain, stop, start, healthy):
    """Dependency-injected transaction: uncertainty never authorizes process killing."""
    releases.approved(candidate)
    if not idle():
        return {"state": "waiting_for_idle", "candidate": candidate}
    if not (releases.directory / releases.running / "manifest.json").exists():
        raise ValueError("Running release baseline is unavailable; active service retained")
    if not drain():
        return {"state": "waiting_for_idle", "candidate": candidate}
    stop()
    try:
        releases.approved(candidate)
        start()
        if not healthy(candidate):
            raise ValueError("Updated service failed its health check")
        return {"state": "completed", "candidate": candidate}
    except Exception:
        try:
            stop()
            releases.restore(releases.running)
            start()
            return {
                "state": "rolled_back" if healthy(releases.running) else "recovery_required",
                "candidate": candidate,
                "restored": releases.running,
            }
        except Exception:
            return {"state": "recovery_required", "candidate": candidate, "automatic_replay": False}


class UpdateState:
    def __init__(self, releases):
        self.releases, self.task = releases, None
        self.value = {"state": "idle", "candidate": None}
        self.path = releases.directory.parent / "update-state.json"
        # Persist the exact code baseline while it still matches the running boot.
        try:
            releases.snapshot(releases.running_files)
        except (OSError, ValueError):
            self.value = {"state": "baseline_unavailable", "candidate": None}

    def save(self):
        write_text(self.path, json.dumps(self.value))

    def transition(self, value):
        # Publish a state only after its durable write succeeds.
        write_text(self.path, json.dumps(value))
        self.value = value

    def storage_failure(self):
        self.value = {
            "state": "validation_failed",
            "candidate": None,
            "reason": "state_storage_unavailable",
        }

    async def stage(self):
        if self.value["state"] == "baseline_unavailable":
            return self.value
        if self.task and not self.task.done():
            return self.value
        try:
            self.transition({"state": "validating", "candidate": None})
        except OSError:
            self.storage_failure()
            return self.value

        async def validate():
            try:
                candidate = await asyncio.to_thread(self.releases.stage)
                result = {"state": "validated", "candidate": candidate}
            except Exception:
                result = {"state": "validation_failed", "candidate": None}
            try:
                self.transition(result)
            except OSError:
                self.storage_failure()

        self.task = asyncio.create_task(validate(), name="update-validation")
        return self.value

    def status(self):
        return {**self.releases.status(), **self.value}


def gateway_idle(app):
    scheduler = app.state.scheduler
    targets = getattr(app.state, "target_browser", None)
    sessions = getattr(targets, "sessions", {})
    return not (
        scheduler.active
        or scheduler.pending
        or app.state.requests.tasks
        or getattr(getattr(app.state, "service", None), "tasks", set())
        or any(s.active_action_id or s.lock.locked() for s in sessions.values())
        or getattr(targets, "tasks", set())
        or getattr(targets, "opening", set())
        or getattr(getattr(app.state, "skill_readiness", None), "running", False)
        or getattr(getattr(app.state, "rehearsals", None), "running", False)
        or getattr(targets, "retiring", {})
    )
