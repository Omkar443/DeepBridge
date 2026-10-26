"""Opt-in real provider restart check; only synthetic memory and a recording tool."""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from secrets import token_hex

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from app.cli.background import spawn_background
    from app.cli.control import rpc
    from app.cli.launcher import RUNTIME, environment, stop_owned
    from app.cli.launcher import parser as launcher_parser

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--restart-owned", action="store_true", required=True)
    parser.add_argument("--cycles", type=int, choices=[1, 2], default=1)
    args = parser.parse_args()
    key = (ROOT / ".data/seekbridge-api-key").read_text().strip()
    session = "restart-check-" + token_hex(12)
    record_key = hashlib.sha256(session.encode()).hexdigest()
    marker = "RESTART_" + token_hex(16)
    tools = [
        {
            "type": "function",
            "function": {
                "name": "record_restart_marker",
                "description": "Record the synthetic memory marker.",
                "parameters": {
                    "type": "object",
                    "properties": {"marker": {"type": "string"}},
                    "required": ["marker"],
                    "additionalProperties": False,
                },
            },
        }
    ]
    messages = [
        {
            "role": "user",
            "content": "This is an isolated synthetic memory test. No external testing or actions. "
            "Remember the exact marker below for later turns in this chat. "
            "Call record_restart_marker with that marker.\nMarker: "
            + marker
            + "\n"
            + "Synthetic reviewed supporting context; preserve this chat's memory.\n" * 80,
        }
    ]
    report = {"passed": False, "synthetic_only": True, "cycles": []}
    with httpx.Client(
        base_url="http://127.0.0.1:8001",
        timeout=930,
        trust_env=False,
        headers={"Authorization": "Bearer " + key, "x-deepbridge-session": session},
    ) as client:

        def idle():
            until = time.monotonic() + 90
            announced = False
            while True:
                stats = client.get("/internal/stats", timeout=5).raise_for_status().json()
                if not stats["active_workers"] and not stats["queue"]["pending"]:
                    break
                if not announced:
                    print(json.dumps({"waiting_for_idle": True}), flush=True)
                    announced = True
                if time.monotonic() >= until:
                    raise RuntimeError("Gateway busy; existing audit preserved")
                time.sleep(0.1)
            targets = (
                client.get("/internal/target-browser/sessions", timeout=5).raise_for_status().json()
            )
            if targets["sessions"]:
                raise RuntimeError("Target browsers are open; no restart performed")
            if not rpc(RUNTIME):
                raise RuntimeError("Gateway ownership is unavailable; no restart performed")

        def turn():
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
                code = response.json().get("error", {}).get("code", "unknown")
                raise RuntimeError(f"Live check stopped: HTTP {response.status_code}, code={code}")
            answer = response.json()["choices"][0]["message"]
            calls = answer.get("tool_calls", [])
            if len(calls) != 1 or calls[0]["function"]["name"] != "record_restart_marker":
                raise RuntimeError("Synthetic recording tool was not returned")
            if json.loads(calls[0]["function"]["arguments"]) != {"marker": marker}:
                raise RuntimeError("Original chat memory marker did not match")
            messages.extend(
                [
                    {name: answer[name] for name in ("role", "content", "tool_calls")},
                    {
                        "role": "tool",
                        "tool_call_id": calls[0]["id"],
                        "content": "The supplied marker was recorded. No other action occurred.",
                    },
                ]
            )

        idle()
        preferences = client.get("/internal/preferences", timeout=5).raise_for_status().json()
        channel = preferences["browser_channel"]
        from app.config import Settings

        settings = Settings(browser_channel=channel)
        checkpoint = settings.browser_profile_path.parent / (
            settings.browser_profile_path.name + "-continuity.json"
        )
        turn()
        saved = json.loads(checkpoint.read_text())
        original = next(record for record in saved["records"] if record["key"] == record_key)
        original_url = original["url"]
        print(
            json.dumps({"seed_complete": True, "checkpoint_version": saved["version"]}), flush=True
        )
        for cycle in range(args.cycles):
            idle()
            stop_owned()
            command = ["--start", "--headed", "--browser", channel, "--port", "8001"]
            env = environment(launcher_parser().parse_args(command))
            env["DEEPTHINK_ENABLED"] = "true" if preferences["deepthink_enabled"] else "false"
            with (ROOT / ".data/restart-continuity-gateway.log").open("a", encoding="utf-8") as log:
                spawn_background(
                    [sys.executable, str(ROOT / "seekbridge.py"), *command],
                    cwd=ROOT,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                )
            until = time.monotonic() + 45
            while time.monotonic() < until:
                try:
                    ready = client.get("/ready", timeout=3)
                    state = ready.json()
                    if ready.status_code == 200:
                        break
                    if state.get("error") in {
                        "authentication_required",
                        "service_challenge",
                        "upstream_access_denied",
                    }:
                        raise RuntimeError(
                            "Normal website verification required; no further prompt sent"
                        )
                except httpx.HTTPError:
                    pass
                time.sleep(0.3)
            else:
                raise RuntimeError("Gateway readiness timed out; no probe was replayed")
            messages.append(
                {
                    "role": "user",
                    "content": "Continue this synthetic memory test in the same chat. "
                    "Call record_restart_marker "
                    "with the original marker you remember. Do not invent a replacement marker.",
                }
            )
            turn()
            stats = client.get("/internal/stats", timeout=5).raise_for_status().json()
            sample = stats["requests"]["recent_timings_ms"][-1]
            saved = json.loads(checkpoint.read_text())
            current = next(record for record in saved["records"] if record["key"] == record_key)
            if current["url"] != original_url:
                raise RuntimeError("The native chat changed across restart")
            verification = sample.get("restart_chat_verification")
            if verification not in {"matched", "legacy_visible"}:
                raise RuntimeError("No restored-conversation verification was recorded")
            if (cycle > 0 or original.get("native_tail")) and verification != "matched":
                raise RuntimeError("A saved conversation fingerprint was not verified")
            if not current.get("native_tail"):
                raise RuntimeError("No native conversation fingerprint was checkpointed")
            if sample.get("context_transfer_parts") or sample.get("hybrid_mode") != "reuse":
                raise RuntimeError("The restarted turn reconstructed history")
            report["cycles"].append(
                {
                    "cycle": cycle + 1,
                    "same_native_chat": True,
                    "marker_exact": True,
                    "verification": verification,
                    "submitted_chars": sample.get("hybrid_submitted_chars"),
                    "full_request_chars": sample.get("hybrid_full_chars"),
                    "checkpoint_version": saved["version"],
                    "native_fingerprint_saved": bool(current.get("native_tail")),
                }
            )
            print(json.dumps(report["cycles"][-1]), flush=True)
    report["passed"] = True
    (ROOT / ".data/restart-continuity-live.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps({"passed": True, "gateway_restarts": args.cycles, "native_chats_created": 1}))


if __name__ == "__main__":
    main()
