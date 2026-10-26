"""Read-only Harness inspection; never install/update a runtime during diagnosis."""

import json
import re
import shutil
from pathlib import Path

HARNESS_VERSION = "0.1.5-rc.3"


def harness_compatibility(entry=None):
    executable = entry or shutil.which("dsh")
    candidates = [Path(executable)] if executable else []
    candidates += [
        Path.home() / ".npm-global/bin/dsh",
        Path.home() / ".local/share/deepbridge/harness/node_modules/.bin/dsh",
    ]
    selected = next((p.resolve() for p in candidates if p.is_file()), None)
    if selected is None:
        return {"state": "not_found", "expected_version": HARNESS_VERSION}
    package = selected.parent.parent
    try:
        manifest = package / "package.json"
        if manifest.stat().st_size > 65536:
            raise ValueError("oversized")
        version = json.loads(manifest.read_text(encoding="utf-8"))["version"]
        if not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z.+-]{1,64}", version):
            raise ValueError("version")
        presets = package / "node_modules/@deepseek-ai/dsh-agent-presets/presets"
        return {
            "state": "compatible"
            if version == HARNESS_VERSION and presets.is_dir()
            else "mismatch",
            "version": version,
            "expected_version": HARNESS_VERSION,
            "preset_layout_found": presets.is_dir(),
        }
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "unreadable_manifest", "expected_version": HARNESS_VERSION}
