"""Detach owned Windows services from a short-lived launcher's process job."""

import subprocess


def spawn_background(command, **kwargs):
    flags = (
        subprocess.DETACHED_PROCESS
        | subprocess.CREATE_NEW_PROCESS_GROUP
        | subprocess.CREATE_NO_WINDOW
    )
    try:
        return subprocess.Popen(
            command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kwargs
        )
    except OSError as exc:
        # Some hosts prohibit job breakaway. Ordinary interactive Windows shells
        # do not need it; retry process creation only, never an API request.
        if getattr(exc, "winerror", None) != 5:
            raise
        return subprocess.Popen(command, creationflags=flags, **kwargs)
