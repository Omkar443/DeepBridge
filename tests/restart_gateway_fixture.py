"""Isolated real gateway process backed exclusively by a loopback UI fixture."""

import argparse
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.browser import manager as manager_module
from app.browser.manager import BrowserManager
from app.cli import launcher
from app.config import Settings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--fixture-port", type=int, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    original = BrowserManager.start_context
    # The project installs full Chromium; its optional headless-shell download
    # is not required for this isolated test process.
    manager_module.launch_options = lambda _pw, _channel: {"channel": "chromium"}

    async def start_context(manager):
        await original(manager)

        async def local_only(route):
            request = route.request
            parsed = urlsplit(request.url)
            if parsed.scheme != "https" or parsed.netloc != "chat.deepseek.com":
                await route.abort()
                return
            async with httpx.AsyncClient(trust_env=False, timeout=5) as client:
                base = f"http://127.0.0.1:{args.fixture_port}"
                response = (
                    await client.post(base + "/send", json=request.post_data_json)
                    if parsed.path == "/__fixture/send" and request.method == "POST"
                    else await client.get(base + "/document", params={"path": parsed.path})
                )
            await route.fulfill(
                status=response.status_code,
                body=response.content,
                content_type=response.headers.get("content-type", "text/html"),
            )

        await manager.context.route("**/*", local_only)

    BrowserManager.start_context = start_context
    launcher.ROOT = args.directory
    launcher.RUNTIME = args.directory / "runtime.json"
    settings = Settings(
        _env_file=None,
        port=args.port,
        local_api_key="RESTART_FIXTURE",
        browser_profile_dir=args.directory / "profile",
        browser_headless=True,
        target_browser_profile_dir=args.directory / "targets",
        deepthink_enabled=False,
        submission_interval_seconds=0,
        submission_burst_size=0,
        response_stable_ms=5,
        response_completion_confirm_ms=250,
        page_ready_timeout_seconds=5,
        context_transfer_dir=args.directory / "transfers",
    )
    raise SystemExit(launcher.start(settings))


if __name__ == "__main__":
    main()
