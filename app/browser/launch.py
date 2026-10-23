from pathlib import Path

from playwright.async_api import Playwright


def launch_options(pw: Playwright) -> dict:
    """Use the matching project-local Chromium when the normal cache is missing."""
    default = Path(pw.chromium.executable_path)
    if default.is_file():
        return {}
    local = Path(".data/browsers") / default.parent.parent.name / default.parent.name / default.name
    if local.is_file():
        return {"executable_path": str(local.resolve())}
    return {}
