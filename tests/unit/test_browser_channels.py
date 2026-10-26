import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.browser.launch import launch_options
from app.browser.manager import BrowserManager
from app.browser.pool import WorkerPool
from app.cli import deepbridge, launcher
from app.config import Settings
from app.observability.metrics import Metrics


def test_channels_keep_distinct_profiles_and_preserve_legacy_path(tmp_path):
    base = tmp_path / "browser-profile"
    paths = {
        channel: Settings(
            _env_file=None, browser_profile_dir=base, browser_channel=channel
        ).browser_profile_path
        for channel in ("chromium", "chrome", "msedge")
    }
    assert paths["chromium"] == base
    assert len(set(paths.values())) == 3
    with pytest.raises(ValidationError):
        Settings(_env_file=None, browser_channel="firefox")


@pytest.mark.parametrize("channel", ["chrome", "msedge"])
def test_installed_channel_does_not_fall_back_to_bundled_browser(channel):
    assert launch_options(None, channel) == {"channel": channel}
    args = launcher.parser().parse_args(["--start", "--browser", channel])
    assert launcher.environment(args)["BROWSER_CHANNEL"] == channel


def test_browser_choice_reaches_windows_process_without_changing_other_actions(monkeypatch):
    args = deepbridge.parser().parse_args(["--browser", "chrome", "--login", "--think"])
    monkeypatch.setenv("WSL_DISTRO_NAME", "test")
    monkeypatch.setattr(deepbridge, "windows_python", lambda _: ["python.exe"])
    monkeypatch.setattr(deepbridge, "windows_path", str)
    observed = []

    def run(command, **_kwargs):
        observed.append(command)
        return SimpleNamespace(returncode=0, stdout='{"spawned":true}')

    monkeypatch.setattr(deepbridge.subprocess, "run", run)
    deepbridge.windows_helper(args, "ensure")
    assert observed[0][-2:] == ["--browser", "chrome"]
    assert "--login" in observed[0] and "--think" in observed[0]
    deepbridge.windows_helper(args, "open", {"url": "http://127.0.0.1:3081/"})
    assert "--browser" not in observed[1]


def test_browser_mismatch_does_not_silently_reuse_or_restart_running_gateway(monkeypatch):
    def http(_port, path, **_kwargs):
        return 200, {"alive": True, "browser_channel": "chromium"}

    monkeypatch.setattr(deepbridge, "http_json", http)
    monkeypatch.setattr(
        deepbridge, "windows_helper", lambda *_: pytest.fail("Must preserve the running API")
    )
    with pytest.raises(RuntimeError, match="--browser chrome --login"):
        deepbridge.ensure_gateway(deepbridge.parser().parse_args(["--browser", "chrome"]))


@pytest.mark.browser
@pytest.mark.parametrize("channel", ["chrome", "msedge"])
async def test_installed_browser_preserves_its_own_local_session_after_restart(tmp_path, channel):
    # Only synthetic local state. No DeepSeek request, account, or personal profile.
    executable = {
        "chrome": Path(os.environ.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe",
        "msedge": Path(os.environ.get("PROGRAMFILES(X86)", ""))
        / "Microsoft/Edge/Application/msedge.exe",
    }[channel]
    if os.name != "nt" or not executable.is_file():
        pytest.skip("Selected installed Windows browser is unavailable")
    settings = Settings(
        _env_file=None,
        browser_channel=channel,
        browser_profile_dir=tmp_path / "login",
        browser_headless=True,
    )
    for first in (True, False):
        manager = BrowserManager(settings, WorkerPool(), Metrics())
        try:
            await manager.start_context()
            await manager.context.route(
                "**/*", lambda route: route.fulfill(body="<textarea></textarea>")
            )
            page = manager.bootstrap_page
            await page.goto("https://fixture.test/")
            if first:
                await page.evaluate("localStorage.setItem('synthetic-login', 'retained')")
                await manager.context.add_cookies(
                    [
                        {
                            "name": "synthetic-session",
                            "value": channel,
                            "url": "https://fixture.test/",
                            "expires": 2000000000,
                        }
                    ]
                )
            else:
                assert await page.evaluate("localStorage.getItem('synthetic-login')") == "retained"
                cookies = await manager.context.cookies("https://fixture.test/")
                assert any(
                    c["name"] == "synthetic-session" and c["value"] == channel for c in cookies
                )
        finally:
            await manager.close()
    assert settings.browser_profile_path.is_dir()
    assert not settings.browser_profile_dir.exists()
