"""Real gateway/Chromium with loopback-only synthetic provider and fault controls."""

import argparse
import asyncio
import json
import traceback
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse

import app.main as application
from app.browser import manager as manager_module
from app.browser.manager import BrowserManager
from app.cli import launcher
from app.config import Settings
from app.deepseek.network import navigate
from app.errors import GatewayError
from app.target_browser import TargetBrowserManager


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--fixture-port", type=int, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    original_context = BrowserManager.start_context
    original_app = application.create_app
    original_target_init = TargetBrowserManager.__init__

    def headless_target(self, *rest, **kwargs):
        original_target_init(self, *rest, **{**kwargs, "headless": True})

    TargetBrowserManager.__init__ = headless_target
    manager_module.launch_options = lambda *_: {"channel": "chromium"}

    async def start_context(manager):
        await original_context(manager)

        async def local_only(route):
            request = route.request
            parsed = urlsplit(request.url)
            if parsed.scheme != "https" or parsed.netloc != "chat.deepseek.com":
                await route.abort()
                return
            async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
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

    def create_app(settings, *rest, **kwargs):
        app = original_app(settings, *rest, **kwargs)
        app.state.fixture_preflight_failures = 0

        @app.middleware("http")
        async def preflight_fault(request, call_next):
            if (
                request.url.path == "/internal/context-budget"
                and app.state.fixture_preflight_failures
            ):
                app.state.fixture_preflight_failures -= 1
                return JSONResponse(
                    {
                        "error": {
                            "code": "relay_reconnecting",
                            "message": "Synthetic read-only preflight reconnect",
                        }
                    },
                    status_code=503,
                )
            return await call_next(request)

        import app.conversations.checkpoints as checkpoint

        original_checkpoint_write = checkpoint.write_text

        @app.exception_handler(GatewayError)
        async def fixture_error(request, error):
            # This fixture has synthetic credentials and loopback-only targets.
            # Keep the exact local failure cause in its private diagnostic folder.
            if request.url.path == "/__fixture/control":
                (args.directory / "fixture-control-failure.json").write_text(
                    json.dumps(
                        {
                            "code": error.kind,
                            "message": error.message,
                            "traceback": "".join(traceback.format_exception(error)),
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            return JSONResponse(error.payload(), status_code=error.status)

        @app.post("/__fixture/control")
        async def control(request: Request):
            operation = (await request.json())["operation"]
            manager = app.state.manager
            if operation == "crash_browser":
                await manager.context.close()
            elif operation == "preflight_reconnect":
                app.state.fixture_preflight_failures = 2
            elif operation == "navigate":
                await navigate(
                    manager.pool.workers[0].page, settings, manager.pool.workers[0].page.url
                )
            elif operation == "low_disk":
                settings.min_disk_free_mib = 2**40
            elif operation == "clear_faults":
                settings.min_disk_free_mib = 1
                checkpoint.write_text = original_checkpoint_write
            elif operation == "persistence_failure":

                def fail(*_args, **_kwargs):
                    raise OSError("injected checkpoint write failure")

                checkpoint.write_text = fail

                async def restore():
                    await asyncio.sleep(3)
                    checkpoint.write_text = original_checkpoint_write

                asyncio.create_task(restore())
            elif operation == "sample":
                provider = await manager.pool.workers[0].page.evaluate(
                    """() => ({
                    provider_mounted_rows:document.querySelectorAll('.ds-message').length,
                    provider_history_rows:window.fixtureHistoryRows || 0})"""
                )
                return {
                    **provider,
                    "tasks": len(asyncio.all_tasks()),
                    "request_owners": len(app.state.requests.tasks),
                    "service_owners": len(app.state.service.tasks),
                    "pending": app.state.scheduler.pending,
                    "workers": len(app.state.pool.workers),
                    "target_sessions": len(app.state.target_browser.sessions),
                    "retiring_targets": len(app.state.target_browser.retiring),
                }
            elif operation == "target_probe":
                targets = app.state.target_browser
                origin = f"http://127.0.0.1:{args.fixture_port}"
                sid = (await targets.register(origin + "/target"))["session_id"]
                session = targets.session(sid)
                await session.context.add_cookies(
                    [
                        {
                            "name": "session",
                            "value": "FIXTURE_ACCOUNT_SECRET",
                            "url": origin,
                            "httpOnly": True,
                        }
                    ]
                )
                result = await targets.action(sid, "compare", "/target/private")
                assert result["anonymous"]["status"] == 401
                assert result["authenticated"]["status"] == 200
                return {"anonymous": 401, "authenticated": 200}
            elif operation == "target_close":
                for sid in list(app.state.target_browser.sessions):
                    await app.state.target_browser.close_target(sid)
            else:
                return {"unknown": True}
            return {"applied": operation}

        return app

    BrowserManager.start_context = start_context
    application.create_app = create_app
    launcher.ROOT, launcher.RUNTIME = args.directory, args.directory / "runtime.json"
    settings = Settings(
        _env_file=None,
        port=args.port,
        local_api_key="SOAK_FIXTURE_ONLY",
        browser_profile_dir=args.directory / "profile",
        browser_headless=True,
        target_browser_profile_dir=args.directory / "targets",
        deepthink_enabled=False,
        submission_interval_seconds=0,
        submission_burst_size=0,
        watchdog_interval_seconds=5,
        response_stable_ms=5,
        response_completion_confirm_ms=250,
        page_ready_timeout_seconds=15,
        network_retry_delay_seconds=0.05,
        first_content_timeout_seconds=3,
        generation_idle_timeout_seconds=3,
        generation_timeout_seconds=20,
        network_response_grace_seconds=3,
        request_timeout_seconds=60,
        shutdown_timeout_seconds=3,
        context_budget_bytes=150000,
        max_prompt_chars=150000,
        ui_message_max_chars=6000,
        ui_message_max_bytes=12000,
        context_transfer_dir=args.directory / "transfers",
        min_disk_free_mib=1,
    )
    raise SystemExit(launcher.start(settings))


if __name__ == "__main__":
    main()
