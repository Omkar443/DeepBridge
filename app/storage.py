"""Check host storage before accepting browser work; never delete user data."""

import shutil
from pathlib import Path

from app.errors import GatewayError


def storage_status(settings) -> dict:
    locations = {Path(__file__).resolve().parents[1], settings.browser_profile_dir.resolve()}
    free = []
    try:
        for location in locations:
            while not location.exists() and location != location.parent:
                location = location.parent
            free.append(shutil.disk_usage(location).free)
    except OSError:
        return {"storage_ready": False, "disk_free_mib": None}
    available = min(free)
    return {
        "storage_ready": available >= settings.min_disk_free_mib * 1024 * 1024,
        "disk_free_mib": available // (1024 * 1024),
    }


def require_storage(settings) -> None:
    status = storage_status(settings)
    if not status["storage_ready"]:
        free = status["disk_free_mib"]
        detail = (
            "Storage is unreadable" if free is None else f"Only {free} MiB of disk space is free"
        )
        raise GatewayError(
            "insufficient_storage",
            f"{detail}; at least {settings.min_disk_free_mib} MiB is required. "
            "Free space on the gateway/profile drive before retrying. "
            "No prompt was submitted to DeepSeek. Check the Harness/WSL drive too.",
            507,
        )
