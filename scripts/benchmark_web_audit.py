"""Run controlled local benchmarks without using user profiles or remote targets."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".data/browsers"))


async def main():
    from app.web_audit.benchmark import CASES, run_case

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[*CASES, "all"], default="all")
    args = parser.parse_args()
    temporary = ROOT / ".tmp"
    if temporary.resolve() != ROOT / ".tmp" or temporary.is_symlink():
        raise ValueError("Unsafe temporary directory")
    temporary.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="web-benchmark-", dir=temporary) as folder:
        results = []
        for case in CASES if args.case == "all" else [args.case]:
            result = await asyncio.wait_for(run_case(Path(folder), case), timeout=180)
            results.append(result)
            print(json.dumps(result), flush=True)
        return 0 if all(row["passed"] and row["queue_drained"] for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
