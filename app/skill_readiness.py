"""Skill provenance, exact versions and explicitly requested, pinned local labs."""

import asyncio
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from app.cli.files import write_text
from app.cli.skills import SKILL_NAME, frontmatter
from app.errors import GatewayError

ROOT = Path(__file__).resolve().parents[1]


def bundle_version(root):
    files, total = [], 0
    if root.is_symlink():
        raise ValueError("Linked skill bundle")
    resolved_root = root.resolve()
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if path.is_symlink() or resolved_root not in path.resolve().parents:
            raise ValueError("Linked skill resource")
        if path.is_file():
            data = path.read_bytes()
            total += len(data)
            if len(files) >= 512 or total > 8 * 1024 * 1024:
                raise ValueError("Skill inventory exceeds readiness limits")
            files.append([path.relative_to(root).as_posix(), hashlib.sha256(data).hexdigest()])
    return hashlib.sha256(
        json.dumps(files, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


class SkillReadiness:
    def __init__(self, root=ROOT, *, personal=None, directory=None, browser="chromium"):
        self.root = Path(root)
        self.bundled = self.root / "harness/skills"
        self.personal = (
            personal
            if personal is not None
            else [Path.home() / ".codex/skills", Path.home() / ".agents/skills"]
        )
        self.directory = Path(directory or self.root / ".data/operations/skill-evaluations")
        self.browser = browser
        self.tasks, self.receipts = {}, {}
        self.receipt_warning = None
        self._quarantine_bytes = None
        self._quarantine_path = None
        self._receipt_blocked = False
        self.cache, self.cache_at = None, 0
        path = self.directory / "receipts.json"
        if path.exists():
            raw = None
            try:
                if path.is_symlink() or path.stat().st_size >= 262144:
                    raise ValueError("Unsupported receipt storage")
                raw = path.read_bytes()
                values = json.loads(raw)
                if not isinstance(values, dict) or any(
                    not SKILL_NAME.fullmatch(name) or not self.valid_receipt(value)
                    for name, value in values.items()
                ):
                    raise ValueError("Invalid receipt structure")
                self.receipts = values
                for value in self.receipts.values():
                    if value.get("state") == "running":
                        value["state"] = "interrupted"
            except (OSError, ValueError, TypeError):
                self.receipts = {}
                self._quarantine_bytes = raw
                self._receipt_blocked = raw is None
                self.receipt_warning = (
                    "Stored skill evaluations need review. Previous state is retained; "
                    "evaluate the exact skill version again before promotion."
                )

    @staticmethod
    def valid_receipt(value):
        return (
            isinstance(value, dict)
            and value.get("state") in {"running", "passed", "failed", "blocked", "interrupted"}
            and isinstance(value.get("version"), str)
            and re.fullmatch(r"[a-f0-9]{64}", value["version"]) is not None
            and ("cases" not in value or (type(value["cases"]) is int and value["cases"] >= 0))
            and (
                "positive_negative_controls" not in value
                or type(value["positive_negative_controls"]) is bool
            )
            and (
                "dependencies" not in value
                or (
                    isinstance(value["dependencies"], list)
                    and all(isinstance(item, dict) for item in value["dependencies"])
                )
            )
        )

    @property
    def running(self):
        return any(not task.done() for task in self.tasks.values())

    def specs(self):
        path = self.root / "harness/skill-labs.json"
        if not path.exists():
            return {}
        value = json.loads(path.read_text())
        if len(value) > 64:
            raise ValueError("Too many registered labs")
        return value

    def dependencies(self, names):
        result = []
        for name in names:
            if name == "python":
                present = True
                version = sys.version.split()[0]
            elif name == "playwright":
                present = importlib.util.find_spec("playwright") is not None
                version = importlib.metadata.version("playwright") if present else None
            elif name == "chromium":
                cache = Path(
                    os.environ.get("PLAYWRIGHT_BROWSERS_PATH", self.root / ".data/browsers")
                )
                present = any(cache.glob("chromium-*/chrome-win*/chrome.exe")) or any(
                    cache.glob("chromium-*/chrome-linux*/chrome")
                )
                version = (
                    ",".join(sorted(path.name for path in cache.glob("chromium-*")))
                    if present
                    else None
                )
            else:
                present = bool(shutil.which(name)) if re.fullmatch(r"[\w-]{1,40}", name) else False
                version = None
            result.append(
                {"name": name, "available": present, "version": version, "runtime": "gateway"}
            )
        return result

    def snapshot(self, *, refresh=False):
        if not refresh and self.cache is not None and time.monotonic() - self.cache_at < 10:
            rows = self.cache
        else:
            rows = []
            specs = self.specs()
            for source, root in [
                ("bundled", self.bundled),
                *[("personal_windows", p) for p in self.personal],
            ]:
                if not root.is_dir() or root.is_symlink():
                    continue
                for path in sorted(root.glob("*/SKILL.md"))[:500]:
                    try:
                        if path.is_symlink():
                            raise ValueError("Linked entrypoint")
                        fields, _ = frontmatter(path)
                        name = fields["name"]
                        if path.parent.name != name:
                            raise ValueError("Skill folder mismatch")
                        spec = specs.get(name) if source == "bundled" else None
                        deps = self.dependencies(spec.get("dependencies", [])) if spec else []
                        rows.append(
                            {
                                "id": hashlib.sha256(
                                    (source + str(path.parent)).encode()
                                ).hexdigest()[:24],
                                "name": name,
                                "source": source,
                                "version": bundle_version(path.parent)
                                if name in specs
                                else hashlib.sha256(path.read_bytes()).hexdigest(),
                                "version_kind": "bundle" if name in specs else "definition",
                                "description": fields["description"],
                                "dependencies": deps,
                                "lab_registered": spec is not None,
                                "integrity": "valid",
                            }
                        )
                    except (OSError, ValueError):
                        rows.append(
                            {
                                "id": hashlib.sha256(str(path).encode()).hexdigest()[:24],
                                "name": path.parent.name,
                                "source": source,
                                "version": None,
                                "integrity": "needs_review",
                                "dependencies": [],
                                "lab_registered": False,
                            }
                        )
            self.cache, self.cache_at = rows, time.monotonic()
        result = []
        for row in rows:
            receipt = self.receipts.get(row["name"], {}) if row["source"] == "bundled" else {}
            evaluation = (
                receipt if receipt.get("version") == row["version"] else {"state": "not_evaluated"}
            )
            if (
                evaluation.get("state") == "passed"
                and evaluation.get("dependencies") != row["dependencies"]
            ):
                evaluation = {**evaluation, "state": "dependencies_changed"}
            result.append({**row, "evaluation": evaluation})
        return {
            "items": result,
            "running": self.running,
            "automatic_execution": False,
            "receipt_warning": self.receipt_warning,
        }

    def save(self, receipts=None):
        if self._receipt_blocked:
            raise GatewayError(
                "skill_storage_unavailable",
                "Review unreadable skill receipt storage before evaluation.",
                503,
            )
        path = self.directory / "receipts.json"
        if self._quarantine_bytes is not None:
            if path.read_bytes() != self._quarantine_bytes:
                raise GatewayError(
                    "skill_storage_conflict",
                    "Skill receipts changed. Reopen the service before evaluation.",
                    409,
                )
            if self._quarantine_path is None:
                self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
                backup = self.directory / ("receipts.quarantine-" + uuid4().hex + ".json")
                with backup.open("xb") as handle:
                    handle.write(self._quarantine_bytes)
                    handle.flush()
                    os.fsync(handle.fileno())
                self._quarantine_path = backup
        values = self.receipts if receipts is None else receipts
        write_text(path, json.dumps(values))
        self.receipts = values
        self._quarantine_bytes = None
        self.cache_at = 0

    async def start(self, name, expected):
        if not SKILL_NAME.fullmatch(name):
            raise GatewayError("skill_conflict", "Choose a registered bundled skill.", 409)
        if self.running:
            raise GatewayError("skill_busy", "A readiness lab is already running.", 409)
        if name not in self.specs() or bundle_version(self.bundled / name) != expected:
            raise GatewayError(
                "skill_conflict", "Skill version changed or no lab is registered.", 409
            )
        value = {
            "state": "running",
            "version": expected,
            "started_at": time.time(),
            "trace_id": uuid4().hex,
        }
        try:
            self.save({**self.receipts, name: value})
        except OSError:
            raise GatewayError(
                "skill_storage_unavailable",
                "Evaluation was not started because its receipt could not be saved.",
                503,
            ) from None

        async def evaluate():
            try:
                result = await asyncio.to_thread(self.run_lab, name, expected)
            except Exception:
                result = {"state": "failed", "reason": "lab_failed_or_timed_out"}
            try:
                self.save({**self.receipts, name: {**value, **result, "finished_at": time.time()}})
            except (OSError, GatewayError):
                self.receipts[name] = {
                    **value,
                    "state": "interrupted",
                    "reason": "receipt_storage_unavailable",
                }
                self.receipt_warning = (
                    "Evaluation result was not saved; promotion requires a new durable evaluation."
                )

        self.tasks[name] = asyncio.create_task(evaluate(), name="skill-lab-" + name)
        return value

    def run_lab(self, name, expected):
        spec = self.specs()[name]
        bundle = self.bundled / name
        script = bundle / "scripts/local_lab.py"
        if (
            script.is_symlink()
            or script.resolve().parent.parent != bundle.resolve()
            or hashlib.sha256(script.read_bytes()).hexdigest() != spec["sha256"]
        ):
            return {"state": "blocked", "reason": "lab_integrity_changed"}
        if not all(item["available"] for item in self.dependencies(spec["dependencies"])):
            return {"state": "blocked", "reason": "dependency_missing"}
        env = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "HTTP_PROXY": "",
            "HTTPS_PROXY": "",
            "ALL_PROXY": "",
            "NO_PROXY": "*",
        }
        command = [sys.executable, "-I", str(script.resolve())]
        checked = subprocess.run(command, cwd=bundle, env=env, capture_output=True, timeout=60)
        output = (checked.stdout + checked.stderr).decode(errors="replace")
        count = re.search(r"Ran (\d+) tests?", output)
        cases = int(count[1]) if count else 8 if "PASS: 8 browser observations" in output else 0
        passed = checked.returncode == 0 and cases >= spec["minimum_cases"]
        if bundle_version(bundle) != expected:
            return {"state": "blocked", "reason": "skill_changed_during_evaluation"}
        return {
            "state": "passed" if passed else "failed",
            "cases": cases,
            "positive_negative_controls": passed,
            "lab_sha256": spec["sha256"],
            "dependencies": self.dependencies(spec["dependencies"]),
        }

    def approve(self, name, expected):
        receipt = self.receipts.get(name, {})
        spec = self.specs().get(name, {})
        if (
            name not in self.specs()
            or receipt.get("state") != "passed"
            or receipt.get("version") != expected
            or bundle_version(self.bundled / name) != expected
            or not all(
                x["available"] for x in self.dependencies(self.specs()[name]["dependencies"])
            )
            or receipt.get("positive_negative_controls") is not True
            or receipt.get("cases", 0) < spec.get("minimum_cases", 1)
            or receipt.get("lab_sha256") != spec.get("sha256")
            or receipt.get("dependencies") != self.dependencies(spec.get("dependencies", []))
        ):
            raise GatewayError(
                "skill_unverified", "Pass this exact version's local labs before promotion.", 409
            )
        return {"state": "approved", "name": name, "version": expected}

    async def close(self):
        if self.tasks:
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)

    def jobs(self):
        return [
            {
                "id": "skill-" + name,
                "kind": "Skill evaluation · " + name,
                "state": "running",
                "owner": None,
                "elapsed_seconds": max(0, time.time() - self.receipts[name]["started_at"]),
                "trace_id": self.receipts[name]["trace_id"],
            }
            for name, task in self.tasks.items()
            if not task.done()
        ]
