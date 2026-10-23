"""Own a WSL loopback relay; stop it through authenticated control, never by a stale PID."""

import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path


def wsl_command() -> list[str]:
    command = ["wsl.exe"]
    for variable, option in (
        ("SEEKBRIDGE_WSL_DISTRO", "--distribution"),
        ("SEEKBRIDGE_WSL_USER", "--user"),
    ):
        if os.environ.get(variable):
            command += [option, os.environ[variable]]
    return command


def linux_path(path: Path) -> str:
    return subprocess.run(
        [*wsl_command(), "--exec", "wslpath", "-u", str(path)],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    ).stdout.strip()


class WSLRelay:
    def __init__(self, root: Path, api_port: int, listen_port: int, on_failure=None):
        self.on_failure = on_failure
        self.closing = False
        self.failed = False
        self.script = root / "scripts" / "wsl_bridge.py"
        self.linux_script = linux_path(self.script)
        self.command = [
            *wsl_command(),
            "--exec",
            "python3",
            self.linux_script,
            "--multiplex",
            "--windows-python",
            linux_path(Path(sys.executable)),
            "--peer-script",
            str(self.script),
            "--target-port",
            str(api_port),
            "--listen-port",
            str(listen_port),
        ]
        self.process = None

    def __enter__(self):
        self.process = subprocess.Popen(
            self.command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        lines = queue.Queue(maxsize=1)
        threading.Thread(
            target=lambda: lines.put(self.process.stdout.readline()), daemon=True
        ).start()
        try:
            ready = json.loads(lines.get(timeout=20))
            if ready.get("ready") is not True:
                raise ValueError("Relay unavailable")
        except (ValueError, queue.Empty):
            self.__exit__()
            raise RuntimeError(
                "WSL relay cannot start. Check python3 and --wsl-port availability."
            ) from None
        print(f"WSL Harness API: {ready['url']} (local interop relay)", flush=True)

        def drain(stream):
            # Recovery metadata must never fill the subprocess pipes and block
            # the relay. Do not copy arbitrary stderr or request bytes to logs.
            for line in stream:
                try:
                    item = json.loads(line)
                    if isinstance(item, dict) and isinstance(item.get("event"), str):
                        print(
                            json.dumps(
                                {
                                    key: item[key]
                                    for key in ("event", "error_type", "active_channels")
                                    if key in item
                                }
                            ),
                            flush=True,
                        )
                except (ValueError, OSError):
                    pass

        for stream in (self.process.stdout, self.process.stderr):
            threading.Thread(
                target=drain, args=(stream,), name="relay-log-drain", daemon=True
            ).start()

        def monitor():
            self.process.wait()
            if not self.closing and self.on_failure:
                self.failed = True
                print(
                    "WSL relay exited unexpectedly; notifying its lifecycle owner.",
                    file=sys.stderr,
                )
                self.on_failure()

        threading.Thread(target=monitor, name="relay-monitor", daemon=True).start()
        return self

    def __exit__(self, *_args):
        self.closing = True
        if self.process is not None and self.process.poll() is None:
            try:
                subprocess.run(
                    [*wsl_command(), "--exec", "python3", self.linux_script, "--stop"],
                    capture_output=True,
                    timeout=10,
                )
                self.process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                self.process.terminate()
                self.process.wait(timeout=5)
        if self.process is not None:
            self.process.stdout.close()
            self.process.stderr.close()
