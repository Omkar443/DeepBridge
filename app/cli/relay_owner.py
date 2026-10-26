"""Windows-owned WSL interop lifetime, independent of a user's terminal."""

import argparse
import json
import os
import threading
from pathlib import Path

from app.cli.control import ControlServer
from app.cli.wsl import WSLRelay

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".data/seekbridge-relay-owner.json"


def main(argv=None):
    from app.cli.runtime_logs import install_runtime_output

    install_runtime_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distro", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--target-port", type=int, required=True)
    parser.add_argument("--listen-port", type=int, required=True)
    args = parser.parse_args(argv)
    if os.name != "nt" or any(not 1 <= p <= 65535 for p in (args.target_port, args.listen_port)):
        parser.error("Requires Windows and valid ports")
    os.environ.update(SEEKBRIDGE_WSL_DISTRO=args.distro, SEEKBRIDGE_WSL_USER=args.user)
    stopping = threading.Event()
    with ControlServer(STATE, stopping.set, f"http://127.0.0.1:{args.listen_port}"):
        delay = 0.5
        while not stopping.is_set():
            failed = threading.Event()
            try:
                with WSLRelay(ROOT, args.target_port, args.listen_port, on_failure=failed.set):
                    delay = 0.5
                    while not stopping.wait(0.25) and not failed.is_set():
                        pass
            except (RuntimeError, OSError) as exc:
                print(
                    json.dumps(
                        {"event": "relay_owner_start_failed", "error_type": type(exc).__name__}
                    ),
                    flush=True,
                )
            if not stopping.is_set():
                print(json.dumps({"event": "relay_owner_reconnecting"}), flush=True)
                stopping.wait(delay)
                delay = min(delay * 2, 8)
    return 0
