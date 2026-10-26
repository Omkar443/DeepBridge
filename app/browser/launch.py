from pathlib import Path

from playwright.async_api import Playwright


def launch_options(pw: Playwright, channel: str = "chromium") -> dict:
    """Use the matching project-local Chromium when the normal cache is missing."""
    if channel in {"chrome", "msedge"}:
        # Official Playwright channels. An unavailable browser must fail clearly,
        # rather than falling back to a different browser and losing its session.
        return {"channel": channel}
    if channel != "chromium":
        raise ValueError("Unsupported browser channel")
    default = Path(pw.chromium.executable_path)
    if default.is_file():
        return {}
    local = Path(".data/browsers") / default.parent.parent.name / default.parent.name / default.name
    if local.is_file():
        return {"executable_path": str(local.resolve())}
    return {}
