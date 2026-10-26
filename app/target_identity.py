"""Stable target/account profile names; labels are not authentication proof."""

import hashlib
import json
import re
from pathlib import Path

from app.cli.files import write_text
from app.errors import GatewayError


def identity_key(origin, label="default", role=None):
    if not isinstance(label, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,31}", label):
        raise GatewayError(
            "invalid_request_error", "Account labels need 1-32 letters, digits, _, . or -.", 400
        )
    if role is not None and (
        not isinstance(role, str) or not re.fullmatch(r"[\w .:-]{0,64}", role)
    ):
        raise GatewayError("invalid_request_error", "Role labels must be short plain labels.", 400)
    label = label.lower()
    source = origin if label == "default" else json.dumps([origin, label], separators=(",", ":"))
    return label, hashlib.sha256(source.encode()).hexdigest()[:16]


def remember_identity(root: Path, sid, origin, label, role):
    path = root / (sid + ".identity.json")
    previous = None
    try:
        if path.stat().st_size > 2048:
            raise ValueError("Oversized target identity metadata")
        previous = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(previous, dict)
            or set(previous) != {"origin", "account_label", "role_label"}
            or previous["origin"] != origin
            or previous["account_label"] != label
            or not isinstance(previous["role_label"], str)
        ):
            raise ValueError("Mismatched target identity metadata")
        identity_key(origin, label, previous["role_label"])
    except FileNotFoundError:
        pass
    except (OSError, ValueError, GatewayError):
        raise GatewayError(
            "target_identity_unavailable",
            "Target account metadata needs repair; the existing browser profile was preserved.",
            409,
        ) from None
    selected = role if role is not None else previous["role_label"] if previous else ""
    value = {"origin": origin, "account_label": label, "role_label": selected}
    if value != previous:
        try:
            write_text(path, json.dumps(value, ensure_ascii=True))
        except OSError:
            raise GatewayError(
                "target_identity_storage_unavailable",
                "Account metadata could not be saved; no browser was opened.",
                507,
            ) from None
    return selected
