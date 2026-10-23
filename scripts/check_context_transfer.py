"""Opt-in live DeepSeek multipart handoff using synthetic facts and a no-op tool."""

import argparse
import json
from pathlib import Path
from secrets import token_hex
from time import perf_counter

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    key = (root / ".data/seekbridge-api-key").read_text().strip()
    fields = ("objective", "completed", "finding", "counterevidence", "decision", "pending")
    facts = {name: token_hex(12) for name in fields}
    tools = [
        {
            "type": "function",
            "function": {
                "name": "verify_handoff",
                "description": "Record the six exact synthetic handoff facts. No external action.",
                "parameters": {
                    "type": "object",
                    "properties": {name: {"type": "string"} for name in fields},
                    "required": list(fields),
                    "additionalProperties": False,
                },
            },
        }
    ]
    # Facts deliberately span multiple parts; unknown random values cannot be
    # reconstructed from the final activation instruction or the tool schemas.
    sections = []
    for name in fields:
        sections.append(f"Authoritative {name} marker: {facts[name]}\n")
        sections.append("Synthetic previously reviewed supporting observation.\n" * 210)
    messages = [
        {
            "role": "user",
            "content": "This is a synthetic continuity test. No external testing is requested. "
            "The following dossier contains six facts from prior work. Preserve all six, "
            "including failed/counterevidence and pending work. Call verify_handoff once "
            "with each exact marker in the corresponding argument. Do not invent values.\n\n"
            + "".join(sections),
        }
    ]
    report = {"passed": False, "synthetic_only": True, "turns": []}
    started = perf_counter()
    session = "multipart-check-" + token_hex(12)
    try:
        with httpx.Client(
            base_url="http://127.0.0.1:8001",
            timeout=930,
            headers={"Authorization": "Bearer " + key, "x-deepbridge-session": session},
        ) as client:
            stats = client.get("/internal/stats").raise_for_status().json()
            assert not stats["active_workers"] and not stats["queue"]["pending"], "Gateway busy"
            assert stats.get("context_delivery", {}).get("durable_multipart"), "Update not loaded"
            for turn in range(2):
                response = client.post(
                    "/v1/chat/completions",
                    json={
                        "model": "deepseek-ui-harness",
                        "messages": messages,
                        "tools": tools,
                        "tool_choice": "required",
                        "stream": False,
                    },
                )
                if response.status_code != 200:
                    report["http_status"] = response.status_code
                    report["error_code"] = response.json().get("error", {}).get("code", "unknown")
                    raise AssertionError("Live transfer did not complete")
                answer = response.json()["choices"][0]["message"]
                calls = answer.get("tool_calls", [])
                assert len(calls) == 1 and calls[0]["function"]["name"] == "verify_handoff"
                assert json.loads(calls[0]["function"]["arguments"]) == facts, "Fact mismatch"
                sample = (
                    client.get("/internal/stats")
                    .raise_for_status()
                    .json()["requests"]["recent_timings_ms"][-1]
                )
                safe = {
                    name: sample.get(name)
                    for name in (
                        "hybrid_mode",
                        "hybrid_reason",
                        "context_transfer_parts",
                        "context_transfer_acknowledged",
                        "context_transfer_resumed_parts",
                        "context_transfer_source_chars",
                        "duration_ms",
                    )
                }
                report["turns"].append({"turn": turn + 1, "facts_exact": True, **safe})
                print(json.dumps(report["turns"][-1]), flush=True)
                messages.extend(
                    [
                        {
                            name: answer[name]
                            for name in ("role", "content", "tool_calls")
                            if name in answer
                        },
                        {
                            "role": "tool",
                            "tool_call_id": calls[0]["id"],
                            "content": json.dumps({"recorded": True}),
                        },
                    ]
                )
                facts["pending"] = token_hex(12)
                messages.append(
                    {
                        "role": "user",
                        "content": "Continue the same synthetic dossier. "
                        "All five earlier facts are unchanged; "
                        "the new pending marker is " + facts["pending"] + ". "
                        "Call verify_handoff again using all six current facts.",
                    }
                )
            assert report["turns"][0]["context_transfer_parts"] >= 2
            assert report["turns"][1]["hybrid_mode"] == "reuse"
            assert report["turns"][1]["context_transfer_parts"] is None
            report["passed"] = True
    finally:
        report["elapsed_seconds"] = round(perf_counter() - started, 3)
        (root / ".data/context-transfer-live.json").write_text(json.dumps(report, indent=2))
        print(
            json.dumps({"passed": report["passed"], "elapsed_seconds": report["elapsed_seconds"]})
        )


if __name__ == "__main__":
    main()
