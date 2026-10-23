"""Commit small configuration files only after a complete durable write."""

import os
import tempfile
from pathlib import Path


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
            temporary.replace(path)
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
