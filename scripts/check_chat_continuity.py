"""Opt-in ordinary DeepSeek UI check: four synthetic Harness tool turns, one handoff."""

import argparse
import json
from pathlib import Path
from secrets import token_hex

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    key = (root / ".data/seekbridge-api-key").read_text().strip()
    session = "continuity-check-" + token_hex(12)
    tools = [
        {
            "type": "function",
            "function": {
                "name": "record_probe",
                "description": "Record the supplied synthetic marker.",
                "parameters": {
                    "type": "object",
                    "properties": {"marker": {"type": "string"}},
                    "required": ["marker"],
                    "additionalProperties": False,
                },
            },
        }
    ]
    messages, turns = [], []
    with httpx.Client(
        base_url="http://127.0.0.1:8001",
        timeout=930,
        headers={"Authorization": "Bearer " + key, "x-deepbridge-session": session},
    ) as client:
        stats = client.get("/internal/stats").raise_for_status().json()
        assert stats["hybrid"]["reuse_until_failure"], "Sticky native chat policy is not active"
        assert not stats["active_workers"] and not stats["queue"]["pending"], "Gateway is busy"
        for turn in range(4):
            marker = token_hex(12)
            messages.append(
                {
                    "role": "user",
                    "content": "Synthetic continuity test. Call record_probe with marker "
                    + marker
                    + ". Do not copy earlier markers. No external work is requested.",
                }
            )
            response = client.post(
                "/v1/chat/completions",
                headers={
                    "x-deepbridge-epoch": "after-handoff" if turn >= 2 else "before-handoff",
                },
                json={
                    "model": "deepseek-ui-harness",
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "required",
                    "stream": False,
                },
            )
            if response.status_code != 200:
                error = response.json().get("error", {})
                raise RuntimeError(
                    f"Live turn {turn}: HTTP {response.status_code}, "
                    f"code={error.get('code', 'unknown')}"
                )
            answer = response.json()["choices"][0]["message"]
            calls = answer.get("tool_calls", [])
            assert len(calls) == 1 and calls[0]["function"]["name"] == "record_probe"
            assert json.loads(calls[0]["function"]["arguments"]) == {"marker": marker}
            messages.extend(
                [
                    {
                        key: answer[key]
                        for key in ("role", "content", "tool_calls")
                        if key in answer
                    },
                    {
                        "role": "tool",
                        "tool_call_id": calls[0]["id"],
                        "content": json.dumps({"recorded": marker}),
                    },
                ]
            )
            sample = (
                client.get("/internal/stats")
                .raise_for_status()
                .json()["requests"]["recent_timings_ms"][-1]
            )
            turns.append(
                {
                    key: sample.get(key)
                    for key in (
                        "hybrid_mode",
                        "hybrid_reason",
                        "hybrid_initial_reason",
                        "hybrid_browser_chars",
                    )
                }
            )
            print(json.dumps({"turn": turn + 1, **turns[-1]}), flush=True)
        assert turns[0]["hybrid_mode"] == "fresh"
        assert all(turn["hybrid_mode"] in {"reuse", "rebase"} for turn in turns[1:])
        # A handoff with a verified retained answer can send only its delta.
        # Both incremental reuse and a full in-chat rebase preserve continuity.
        assert turns[2]["hybrid_mode"] in {"reuse", "rebase"}
        assert turns[2]["hybrid_initial_reason"] == "rebase_handoff"
        report = {
            "passed": True,
            "turns": turns,
            "handoffs": 1,
            "source": "Ordinary authenticated DeepSeek website; synthetic tool receipts",
        }
        (root / ".data/chat-continuity-live.json").write_text(json.dumps(report, indent=2))
        print(json.dumps({"passed": True, "native_chats_created": 1, "tool_turns": 4}))


if __name__ == "__main__":
    main()
