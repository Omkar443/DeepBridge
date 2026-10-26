"""Bounded background-service output; never rotate evidence or browser data."""

import os
import sys
import threading
from pathlib import Path


class RotatingOutput:
    encoding = "utf-8"

    def __init__(self, path, max_bytes=4 * 1024 * 1024, backups=3):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_bytes, self.backups = max_bytes, backups
        self.lock = threading.RLock()
        self.dropped_bytes = 0

    def isatty(self):
        return False

    def flush(self):
        pass  # Each write owns and closes its file handle.

    def write(self, value):
        data = str(value).encode("utf-8", errors="replace")
        if len(data) > self.max_bytes:
            data = b"[oversized runtime log entry omitted]\n"[: self.max_bytes]
        with self.lock:
            try:
                if self.path.is_symlink():
                    raise OSError("Managed log is a symlink")
                if self.path.exists() and self.path.stat().st_size + len(data) > self.max_bytes:
                    for index in range(self.backups, 0, -1):
                        destination = self.path.with_name(self.path.name + f".{index}")
                        source = (
                            self.path
                            if index == 1
                            else self.path.with_name(self.path.name + f".{index - 1}")
                        )
                        if source.is_symlink() or destination.is_symlink():
                            raise OSError("Managed log rotation includes a symlink")
                        if source.exists():
                            source.replace(destination)
                with self.path.open("ab") as stream:
                    stream.write(data)
            except OSError:
                self.dropped_bytes += len(data)  # A full log disk cannot crash active requests.
        return len(value)


def install_runtime_output():
    target = os.environ.get("SEEKBRIDGE_RUNTIME_LOG")
    if not target:
        return
    output = RotatingOutput(target)
    # Release inherited append handles so Windows can rotate this owned log.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.close()
        except OSError:
            pass
    sys.stdout = sys.stderr = output
