"""DeepSeek Harness pi-ai provider overlay, verified with dsh 0.1.5-rc.3."""

import json
import os
import shlex
import subprocess
from pathlib import Path

from app.cli.files import write_text


def write_harness_config(
    settings, output: Path, *, wsl: bool = False, wsl_port: int = 8002
) -> None:
    from app.cli.launcher import api_url

    provider = {
        "displayName": "SeekBridge (browser UI)",
        "apiKeyEnv": "SEEKBRIDGE_API_KEY",
        "api": "openai-completions",
        "baseURL": f"http://127.0.0.1:{wsl_port}/v1" if wsl else api_url(settings) + "/v1",
        "timeoutMs": max(240000, int((settings.request_timeout_seconds + 30) * 1000)),
        "streamIdleTimeoutMs": max(
            # The SDK may ignore SSE comments. A validated buffered answer can
            # legitimately follow the last thinking delta near the total deadline.
            240000,
            int((settings.request_timeout_seconds + 30) * 1000),
        ),
        # Only the gateway can distinguish completed invalid envelopes from
        # uncertain submissions. Avoid a second, broader client retry loop.
        "retryPolicy": {"mode": "normal", "maxRetries": 0},
        "compat": {
            "supportsDeveloperRole": False,
            "supportsStore": False,
            "supportsUsageInStreaming": False,
            "supportsReasoningEffort": False,
            "maxTokensField": "max_tokens",
        },
        "models": [
            {
                "id": "deepseek-ui-harness",
                "name": "DeepSeek UI · Harness",
                "contextWindow": 8192,
                "maxTokens": 2048,
                "input": ["text"],
                "reasoningEfforts": False,
            }
        ],
    }
    # JSON is a YAML subset; no additional parser dependency is needed.
    overlay = [
        {"id": "llm-pi-ai", "config": {"providers": {"seekbridge": provider}}},
        {
            "id": "agent-default-model",
            "config": {
                "provider": "seekbridge",
                "model": "deepseek-ui-harness",
            },
        },
    ]
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    write_text(output, json.dumps(overlay, indent=2, ensure_ascii=False) + "\n")
    command_path = str(output)
    key_path = Path(__file__).resolve().parents[2] / ".data" / "seekbridge-api-key"
    cached_key = (
        key_path.is_file()
        and settings.local_api_key.get_secret_value() == key_path.read_text().strip()
    )
    if os.name == "nt" and not wsl:
        credential = (
            f"$env:SEEKBRIDGE_API_KEY = (Get-Content -Raw '{key_path}').Trim()"
            if cached_key
            else "$env:SEEKBRIDGE_API_KEY = 'local' # or your configured LOCAL_API_KEY"
        )
    else:
        credential = (
            f'export SEEKBRIDGE_API_KEY="$(cat {shlex.quote(str(key_path))})"'
            if cached_key
            else "export SEEKBRIDGE_API_KEY=local  # or your configured LOCAL_API_KEY"
        )
    if wsl and os.name == "nt":

        def linux_path(path):
            return subprocess.run(
                ["wsl.exe", "--exec", "wslpath", "-u", str(path)],
                capture_output=True,
                text=True,
                check=True,
                timeout=15,
            ).stdout.strip()

        command_path = linux_path(output)
        if cached_key:
            credential = f'export SEEKBRIDGE_API_KEY="$(cat {shlex.quote(linux_path(key_path))})"'
    print(
        f"Harness overlay saved: {output}\n"
        "Use a dedicated profile to preserve your existing providers. In the dsh shell:\n"
        f"  {credential}\n"
        "  dsh --profile seekbridge --from-default-profile web "
        f"--patch {shlex.quote(command_path)} --port 3081\n"
        "Select provider seekbridge / model deepseek-ui-harness in Settings > Models.\n"
        + (
            "Keep --start --wsl running while Harness uses the WSL relay.\n"
            if wsl
            else "Run Harness where it can reach the configured API loopback address.\n"
        )
        + "See HARNESS.md for tool emulation and output-limit semantics."
    )
