"""Commit small configuration files only after a complete durable write."""

import os
import tempfile
import time
from pathlib import Path


def replace_owned_temp(temporary: Path, destination: Path) -> None:
    """Retry a transient Windows sharing lock on the same complete local write."""
    deadline = time.monotonic() + 2
    delay = 0.01
    while True:
        try:
            temporary.replace(destination)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in {5, 32, 33} or time.monotonic() >= deadline:
                raise
            time.sleep(min(delay, max(0, deadline - time.monotonic())))
            delay = min(0.1, delay * 2)


def write_text(path: Path, content: str, *, replace: bool = True) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary_name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            replace_owned_temp(temporary, path)
        else:
            # Atomic exclusive creation prevents two starts from saving different keys.
            # NTFS, Linux and macOS filesystems support same-directory hard links.
            try:
                os.link(temporary, path)
            except FileExistsError:
                return False
        return True
    finally:
        temporary.unlink(missing_ok=True)
