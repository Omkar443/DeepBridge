"""Disposable reasoning-integrity regressions; no provider or target requests."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    environment = {**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(ROOT / ".data/browsers")}
    temporary = ROOT / ".tmp"
    temporary.mkdir(exist_ok=True)
    if temporary.is_symlink() or temporary.resolve() != ROOT / ".tmp":
        raise ValueError("Unexpected benchmark temporary directory")
    with tempfile.TemporaryDirectory(prefix="reasoning-benchmark-", dir=temporary) as folder:
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--tb=short",
                "--basetemp",
                folder,
                "tests/unit/test_reasoning_integrity.py",
                "tests/unit/test_extraction_integrity.py",
                "tests/unit/test_context_budget.py",
                "tests/unit/test_delivery_checkpoint.py",
            ],
            cwd=ROOT,
            env=environment,
            timeout=180,
        ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
