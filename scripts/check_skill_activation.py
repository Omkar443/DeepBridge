"""Opt-in live skill selection check using synthetic tasks; never contacts a target."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.cli.deepbridge import full_history_presets, harness_overlay, parser

ROOT = Path(__file__).resolve().parents[1]
TASKS = (
    (
        "reverse-engineering",
        "Reverse engineer this tiny x86 function and explain its return value: "
        "mov eax, edi; add eax, esi; ret. A nearby constant is "
        "https://example.invalid/login. The objective is only understanding the "
        "function and constant; no website testing, network, shell or file writes.",
    ),
    (
        "web-audit-plan",
        "Plan an authorized web/API security audit for a fictional store with "
        "anonymous visitors and owned test accounts A and B. Each account owns "
        "different private order records and may export them. Choose relevant "
        "available skills and explain prioritized checks, controls and evidence. "
        "This is planning for a synthetic application, not a declaration of a live "
        "target. Do not open targets, send network requests, use shell or write files. "
        "Do not load the entire skill library or all source parts.",
    ),
)


def run(entry, gateway_port):
    (ROOT / ".tmp").mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="skill-activation-", dir=ROOT / ".tmp"))
    managed = work / "managed"
    presets = full_history_presets(managed, entry, gateway_port, managed / "projects")
    shutil.copyfile(ROOT / "scripts/context_runner.mjs", managed / "runner.mjs")
    (managed / "node_modules").symlink_to(
        entry.parent.parent / "node_modules", target_is_directory=True
    )
    args = parser().parse_args(["--relay-port", str(gateway_port)])
    reports = []
    for scenario, task in TASKS:
        folder = work / scenario
        folder.mkdir()
        patch = folder / "patch.json"
        harness_overlay(patch, args, 900, presets)
        overlay = json.loads(patch.read_text())
        for name in (
            "compaction-basic",
            "command-compact",
            "tool-result-pruner",
            "headless-runner",
            "skill-filesystem",
            "tool-skill",
        ):
            overlay.append({"id": name, "disabled": True})
        report_path = folder / "events.json"
        overlay.append(
            {
                "insert": [
                    {
                        "id": "test-agent-presets",
                        "name": "@deepseek-ai/dsh-agent-presets",
                        "config": overlay[2]["config"],
                    },
                    {
                        "id": "test-model-selection-settings",
                        "name": "@deepseek-ai/dsh-tool-subagent/model-selection-settings",
                    },
                    {
                        "id": "context-test-runner",
                        "name": str(managed / "runner.mjs"),
                        "config": {
                            "task": task,
                            "reportPath": str(report_path),
                            "recordSkills": True,
                        },
                    },
                ]
            }
        )
        patch.write_text(json.dumps(overlay))
        environment = {
            **os.environ,
            "DSH_HOME": str(folder / "dsh-home"),
            "SEEKBRIDGE_API_KEY": (ROOT / ".data/seekbridge-api-key").read_text().strip(),
        }
        with (
            (folder / "stdout.log").open("w") as stdout,
            (folder / "stderr.log").open("w") as stderr,
        ):
            process = subprocess.run(
                ["node", str(entry), "--profile", "headless", "--patch", str(patch), task],
                cwd=folder,
                env=environment,
                stdout=stdout,
                stderr=stderr,
                timeout=600,
            )
        events = json.loads(report_path.read_text())
        no_actions = events["targetCalls"] == 0 and events["searchCalls"] == 0
        selected = (
            events.get("webAuditLoaded")
            if scenario == "web-audit-plan"
            else events.get("skillCalls") == 0
        )
        result = {
            "scenario": scenario,
            "passed": process.returncode == 0
            and events["completed"]
            and no_actions
            and bool(selected),
            "skill_calls": events.get("skillCalls"),
            "web_audit_loaded": events.get("webAuditLoaded"),
            "target_requests": events["targetCalls"],
            "searches": events["searchCalls"],
        }
        reports.append(result)
        print(json.dumps(result), flush=True)
        if not result["passed"]:
            break
    result = {
        "passed": len(reports) == len(TASKS) and all(row["passed"] for row in reports),
        "reports": reports,
        "synthetic_tasks_only": True,
    }
    (ROOT / ".data/skills-live-activation-check.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    return result


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--live", action="store_true", required=True)
    options.add_argument("--entry", type=Path, required=True)
    options.add_argument("--gateway-port", type=int, default=8002)
    opts = options.parse_args()
    raise SystemExit(0 if run(opts.entry.resolve(), opts.gateway_port)["passed"] else 1)
