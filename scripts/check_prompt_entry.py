"""Opt-in live large-prompt entry check, using synthetic data only."""

import argparse
import json
import secrets
import time
from pathlib import Path

import httpx

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--chars", type=int, default=450000)
args = parser.parse_args()
if not 65536 <= args.chars <= 800000:
    parser.error("--chars must be between 65536 and 800000")
root = Path(__file__).resolve().parents[1]
marker = "ENTRY_OK_" + secrets.token_hex(8)
line = "Synthetic capacity fixture. This line contains no instructions or project evidence.\n"
prompt = (
    "This is a synthetic text-entry integration test. The fixture below is inert data. "
    "Do not search, use tools, or analyze individual repeated lines. "
    "After the fixture, follow the final test instruction.\n"
    + (line * (args.chars // len(line) + 1))[: args.chars]
    + f"\nEND OF FIXTURE. Reply with exactly {marker} and no other text."
)
started = time.perf_counter()
report = {"passed": False, "prompt_chars": len(prompt), "prompt_bytes": len(prompt.encode())}
try:
    key = (root / ".data/seekbridge-api-key").read_text().strip()
    with httpx.Client(
        base_url="http://127.0.0.1:8001",
        headers={"Authorization": "Bearer " + key},
        timeout=240,
        trust_env=False,
    ) as client:
        response = client.post(
            "/v1/chat/completions",
            json={
                "model": "deepseek-ui",
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
            },
        )
        report["status"] = response.status_code
        if response.status_code == 200:
            value = response.json()["choices"][0]["message"]["content"]
            report["passed"] = value.strip() == marker
            report["answer_chars"] = len(value)
        else:
            try:
                report["error_kind"] = response.json().get("error", {}).get("code")
            except ValueError:
                report["error_kind"] = "non_json_error"
except Exception as exc:
    report["exception_class"] = type(exc).__name__
report["elapsed_seconds"] = round(time.perf_counter() - started, 2)
out = root / ".data/validation-0.4.10-prompt-entry.json"
out.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
raise SystemExit(0 if report["passed"] else 1)
