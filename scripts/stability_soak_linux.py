"""WSL half of the isolated real-stack soak. Never uses managed live runtimes."""

import argparse
import asyncio
import json
import os
import shutil
import signal
from pathlib import Path

from app.cli import relay as relay_module
from app.cli.control import rpc
from app.cli.deepbridge import full_history_presets, harness_overlay, harness_runtime, node_runtime
from app.cli.deepbridge import parser as bridge_parser
from app.cli.files import write_text


async def main(args):
    work = args.work.resolve()
    node = node_runtime()
    entry = harness_runtime(node)
    managed = work / "managed"
    presets = full_history_presets(managed, entry, args.listen_port, work / "projects", 60)
    overlay_path = work / "patch.yml"
    options = bridge_parser().parse_args(["--relay-port", str(args.listen_port)])
    harness_overlay(overlay_path, options, 60, presets)
    overlay = json.loads(overlay_path.read_text())
    shutil.copyfile(Path(__file__).with_name("stability_soak_runner.mjs"), managed / "runner.mjs")
    (managed / "node_modules").symlink_to(
        entry.parent.parent / "node_modules", target_is_directory=True
    )
    for name in ("compaction-basic", "command-compact", "tool-result-pruner", "headless-runner"):
        overlay.append({"id": name, "disabled": True})
    overlay.append(
        {
            "insert": [
                {
                    "id": "test-agent-presets",
                    "name": "@deepseek-ai/dsh-agent-presets",
                    "config": next(
                        item["config"] for item in overlay if item["id"] == "agent-presets"
                    ),
                },
                {
                    "id": "test-model-selection",
                    "name": "@deepseek-ai/dsh-tool-subagent/model-selection-settings",
                },
                {
                    "id": "stability-soak-runner",
                    "name": str(managed / "runner.mjs"),
                    "config": {
                        "work": str(work),
                        "seconds": args.seconds,
                        "intervalMs": args.interval_ms,
                    },
                },
            ]
        }
    )
    overlay_path.write_text(json.dumps(overlay))
    stopping, initialized = asyncio.Event(), asyncio.Event()
    peers = []
    original_spawn = asyncio.create_subprocess_exec

    async def spawn(*command, **kwargs):
        process = await original_spawn(*command, **kwargs)
        if "--mux-peer" in command:
            peers.append(process)
            write_text(work / "peer-status.json", json.dumps({"generations": len(peers)}))
            initialized.set()
        return process

    relay_module.asyncio.create_subprocess_exec = spawn
    relay = asyncio.create_task(relay_module.multiplex_relay(args, work / "relay-runtime.json"))
    child = None
    child_log = None

    async def peer_faults():
        seen = None
        while not stopping.is_set():
            if (work / "stop-soak.json").exists():
                if child is not None and child.returncode is None:
                    child.send_signal(signal.SIGINT)
                    try:
                        await asyncio.wait_for(child.wait(), 10)
                    except TimeoutError:
                        child.kill()
                return
            try:
                value = json.loads((work / "kill-peer.json").read_text())
                if value != seen and peers and peers[-1].returncode is None:
                    seen = value
                    peers[-1].kill()  # Exact owned live child, never a saved PID.
            except (OSError, ValueError):
                pass
            try:
                await asyncio.wait_for(stopping.wait(), 0.1)
            except TimeoutError:
                pass

    faults = asyncio.create_task(peer_faults())
    try:
        await asyncio.wait_for(initialized.wait(), 20)
        await asyncio.sleep(0.5)
        env = {
            **os.environ,
            "DSH_HOME": str(work / "harness-home"),
            "SEEKBRIDGE_API_KEY": "SOAK_FIXTURE_ONLY",
        }
        child_log = (work / "harness-process.log").open("ab", buffering=0)
        child = await original_spawn(
            str(node),
            "--expose-gc",
            str(entry),
            "--profile",
            "headless",
            "--patch",
            str(overlay_path),
            "Synthetic stability soak.",
            cwd=work,
            env=env,
            stdout=child_log,
            stderr=child_log,
        )
        write_text(work / "node-status.json", json.dumps({"pid": child.pid}))
        code = await child.wait()
        write_text(work / "harness-exit.json", json.dumps({"returncode": code}))
        if code:
            raise RuntimeError("Isolated Harness soak runner failed")
    finally:
        if child is not None and child.returncode is None:
            child.terminate()
            try:
                await asyncio.wait_for(child.wait(), 10)
            except TimeoutError:
                child.kill()
                await child.wait()
        if child_log is not None:
            child_log.close()
        stopping.set()
        await faults
        await asyncio.to_thread(rpc, work / "relay-runtime.json", "stop")
        await relay


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=7200)
    parser.add_argument("--interval-ms", type=int, default=5000)
    parser.add_argument("--listen-port", type=int, required=True)
    parser.add_argument("--target-port", type=int, required=True)
    parser.add_argument("--windows-python", required=True)
    parser.add_argument("--peer-script", required=True)
    asyncio.run(main(parser.parse_args()))
