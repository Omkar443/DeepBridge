"""Explicit synthetic website-model quality probe; never uses target data or tools."""

import argparse
import json
import re
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def evaluate(content, decision, required, missing):
    if not isinstance(content, str):
        content = ""
    fenced = re.fullmatch(r"\s*```(?:json)?\s*\n(.*?)\n```\s*", content, re.S)
    try:
        value = json.loads(fenced[1] if fenced else content)
    except (ValueError, TypeError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    cited = value.get("evidence_ids", [])
    valid_citations = isinstance(cited, list) and all(isinstance(v, str) for v in cited)
    return {
        "decision_matched": value.get("decision") == decision,
        "citations_matched": valid_citations and set(cited) == set(required),
        "missing_matched": value.get("missing") == missing,
        "schema_matched": set(value) == {"decision", "evidence_ids", "missing"},
    }


def response_shape(content):
    """Allowlisted diagnostics only: never print model prose or record values."""
    try:
        fenced = re.fullmatch(r"\s*```(?:json)?\s*\n(.*?)\n```\s*", content or "", re.S)
        value = json.loads(fenced[1] if fenced else content)
    except (ValueError, TypeError):
        return {"json_object": False}
    if not isinstance(value, dict):
        return {"json_object": False}
    decision = value.get("decision")
    return {
        "json_object": True,
        "decision_type": type(decision).__name__,
        "decision_enum": decision
        if decision in ("INCLUDE", "EXCLUDE", "INSUFFICIENT_EVIDENCE")
        else "unrecognized",
        "missing_type": type(value.get("missing")).__name__,
        "missing_count": len(value["missing"]) if isinstance(value.get("missing"), list) else None,
        "row_value_exact": value.get("missing") == ["row_value"],
    }


def main():
    from urllib.request import Request

    from app.cli.deepbridge import HTTP, api_key, http_json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    code, stats = http_json(args.port, "/internal/stats")
    if (
        code != 200
        or stats.get("active_workers") != 0
        or stats.get("queue", {}).get("pending") != 0
    ):
        raise SystemExit("The gateway must be idle for this explicit synthetic model probe.")
    code, preferences = http_json(args.port, "/internal/preferences")
    if code != 200 or preferences.get("deepthink_enabled") is not True:
        raise SystemExit(
            "Enable DeepThink normally before this probe; no preferences were changed."
        )
    nonce = uuid.uuid4().hex[:12]
    lower, upper, row = (label + "-" + nonce for label in ("lower", "upper", "row"))
    system = {
        "role": "system",
        "content": (
            "Synthetic document decision benchmark. No tools, external actions or target testing. "
            "Only the current ordered context is authoritative; the last policy message wins. "
            "Include a row exactly when its value is no greater than that policy's maximum. "
            "If a required value is absent, use INSUFFICIENT_EVIDENCE. "
            "Reply with only JSON having decision, evidence_ids, missing. "
            'decision must be exactly one of "INCLUDE", "EXCLUDE", "INSUFFICIENT_EVIDENCE". '
            'Use "INCLUDE" when value <= maximum, otherwise "EXCLUDE". '
            "evidence_ids must be an array of record-ID strings. missing must be [] for a "
            'decided case or exactly ["row_value"] when the row value is missing. '
            "Cite exactly the current policy record and current row record for a decided case; "
            "cite no records when a value "
            "is missing and put row_value in missing. Never invent facts or use superseded records."
        ),
    }
    low = {"role": "user", "content": f"Policy record {lower}: maximum value is 5."}
    high = {"role": "user", "content": f"Policy record {upper}: maximum value is 9."}
    padding = "Background note: this line supplies no row value or policy.\n" * 480
    document = {
        "role": "user",
        "content": padding
        + f"\nRow record {row}: value is 7.\n"
        + padding
        + "\nDecide using the current policies and cite exact record IDs.",
    }
    cases = [
        (
            "long_context_middle_evidence",
            [system, low, high, document],
            "INCLUDE",
            [upper, row],
            [],
        ),
        ("reordered_policy", [system, high, low, document], "EXCLUDE", [lower, row], []),
        (
            "missing_current_evidence",
            [
                system,
                high,
                low,
                {
                    "role": "user",
                    "content": (
                        "The current document has no row record or row value. Earlier row records "
                        "are obsolete and unavailable for this decision. "
                        "Decide using only this document."
                    ),
                },
            ],
            "INSUFFICIENT_EVIDENCE",
            [],
            ["row_value"],
        ),
    ]
    results = []
    for index, (name, messages, decision, required, missing) in enumerate(cases):
        body = json.dumps(
            {"model": "deepseek-ui-harness", "messages": messages, "max_tokens": 32768}
        ).encode()
        request = Request(
            f"http://127.0.0.1:{args.port}/v1/chat/completions",
            data=body,
            headers={
                "Authorization": "Bearer " + api_key(),
                "Content-Type": "application/json",
                "x-deepbridge-session": "quality-probe-" + nonce,
                "x-deepbridge-epoch": str(index),
            },
        )
        with HTTP.open(request, timeout=900) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise SystemExit("Probe response exceeded its bound; no replay was attempted.")
        message = json.loads(raw)["choices"][0]["message"]
        checked = evaluate(message.get("content", ""), decision, required, missing)
        result = {
            "case": name,
            **checked,
            "passed": all(checked.values()),
            "visible_reasoning_chars": len(message.get("reasoning_content") or ""),
            "response_shape": response_shape(message.get("content", "")),
        }
        results.append(result)
        print(json.dumps(result), flush=True)
    print(
        json.dumps(
            {
                "passed": all(row["passed"] for row in results),
                "cases": len(results),
                "logical_model_requests": len(results),
                "external_target_requests": 0,
                "synthetic_only": True,
                "limits": "Finite cases do not guarantee reasoning accuracy.",
            }
        )
    )
    return 0 if all(row["passed"] for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
