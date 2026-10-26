"""Explicit managed-storage quotas. Research artifacts are never auto-deleted."""

import os
from pathlib import Path

from app.errors import GatewayError


def tree_bytes(root):
    total = 0
    if not Path(root).exists():
        return total
    pending = [Path(root)]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    total += entry.stat(follow_symlinks=False).st_size
    return total


def require_budget(root, limit, *, additional=0, label="Managed evidence"):
    try:
        used = tree_bytes(root)
    except OSError:
        raise GatewayError(
            "insufficient_storage", "Managed storage could not be inspected.", 507
        ) from None
    if used + additional > limit:
        raise GatewayError(
            "storage_quota_exceeded",
            f"{label} reached its storage budget. Export and explicitly retire inactive data "
            "before more work. Existing evidence and uncertain receipts were preserved.",
            507,
        )
    return used
