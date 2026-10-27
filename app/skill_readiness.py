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
        self.cache, self.cache_at = None, 0
        path = self.directory / "receipts.json"
        if path.exists() and not path.is_symlink() and path.stat().st_size < 262144:
            try:
                values = json.loads(path.read_text())
                self.receipts = {
                    name: value
                    for name, value in values.items()
                    if SKILL_NAME.fullmatch(name) and isinstance(value, dict)
                }
                for value in self.receipts.values():
                    if value.get("state") == "running":
                        value["state"] = "interrupted"
            except (OSError, ValueError, TypeError):
                self.receipts = {}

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
        return {"items": result, "running": self.running, "automatic_execution": False}

    def save(self):
        write_text(self.directory / "receipts.json", json.dumps(self.receipts))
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
        self.receipts[name] = value
        self.save()

        async def evaluate():
            try:
                result = await asyncio.to_thread(self.run_lab, name, expected)
            except Exception:
                result = {"state": "failed", "reason": "lab_failed_or_timed_out"}
            self.receipts[name] = {**value, **result, "finished_at": time.time()}
            self.save()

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
