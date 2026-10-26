"""Cross-platform, read-only support entry point; self-tests use disposable data."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from app.maintenance.catalog import AREAS, area, test_paths
from app.maintenance.report import collect, diagnose

ROOT = Path(__file__).resolve().parents[2]


def self_test(root, selected):
    paths = list(dict.fromkeys(p for index in selected for p in test_paths(root, index)))
    paths.append(str(root / "tests/unit/test_maintenance.py"))
    temporary = root / ".tmp"
    if temporary.is_symlink() or temporary.resolve() != root.resolve() / ".tmp":
        raise ValueError("Unsafe temporary root; no tests were run")
    temporary.mkdir(exist_ok=True)
    environment = os.environ.copy()
    # Existing tests require the full matching Chromium, never a persistent profile.
    environment.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(root / ".data/browsers"))
    with tempfile.TemporaryDirectory(prefix="maintenance-test-", dir=temporary) as folder:
        command = [
            sys.executable,
            "-m",
            "pytest",
            *paths,
            "-q",
            "--tb=short",
            "-m",
            "not integration",
            "--basetemp=" + str(Path(folder) / "pytest"),
        ]
        try:
            return subprocess.run(command, cwd=root, env=environment, timeout=900).returncode
        except subprocess.TimeoutExpired:
            print(
                "Maintenance test deadline reached. No live gateway was restarted.", file=sys.stderr
            )
            return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--doctor", nargs="?", const="all", metavar="1..12")
    actions.add_argument("--manual", type=area, metavar="1..12")
    actions.add_argument("--self-test", type=area, metavar="1..12")
    parser.add_argument("--support-report", type=Path, help="Save allowlisted diagnostic JSON only")
    parser.add_argument("--port", type=int, default=8001, help="Loopback gateway/relay port")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    if args.support_report and args.doctor is None:
        parser.error("--support-report requires --doctor")
    try:
        if args.manual:
            print((ROOT / "maintenance" / AREAS[args.manual][2]).read_text(encoding="utf-8"))
            return 0
        if args.self_test:
            return self_test(ROOT, [args.self_test])
        selected = list(AREAS) if args.doctor == "all" else [area(args.doctor)]
        from app.cli.deepbridge import http_json

        snapshot = collect(lambda path: http_json(args.port, path, timeout=3))
        if 9 in selected:
            snapshot["targets"] = http_json(
                args.port, "/internal/target-browser/diagnostics", timeout=3
            )
        report = diagnose(ROOT, selected, snapshot)
        output = json.dumps(report, indent=2, allow_nan=False) + "\n"
        if args.support_report:
            from app.cli.files import write_text

            destination = args.support_report.expanduser().resolve()
            # Never overwrite operational state/configuration with a support report.
            if destination.exists() or destination.suffix.lower() != ".json":
                raise ValueError("Support reports need a new .json file")
            if not write_text(destination, output, replace=False):
                raise ValueError("Support report destination already exists")
        print(output, end="")
        return 0
    except (OSError, ValueError, TypeError, RuntimeError):
        # No exception text: paths/configuration/library errors can contain private data.
        print(
            "Maintenance operation failed; inspect its runbook and local installation. "
            "No repair, restart, or provider prompt was attempted.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
