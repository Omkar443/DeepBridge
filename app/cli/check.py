"""Opt-in live PONG check, then graceful shutdown."""

import asyncio
from contextlib import asynccontextmanager, suppress

import httpx


def attach_check(application, settings) -> None:
    original = application.router.lifespan_context

    async def verify():
        server = application.state.check_server
        try:
            await asyncio.wait_for(application.state.http_started.wait(), 10)
            from app.cli.launcher import api_url

            headers = {
                "Authorization": "Bearer " + (settings.local_api_key.get_secret_value() or "local")
            }
            async with httpx.AsyncClient(
                timeout=settings.request_timeout_seconds + 30, trust_env=False, headers=headers
            ) as client:
                ready = await client.get(api_url(settings) + "/ready")
                ready.raise_for_status()
                response = await client.post(
                    api_url(settings) + "/v1/chat/completions",
                    json={
                        "model": "deepseek-ui",
                        "messages": [{"role": "user", "content": "Reply only with PONG"}],
                    },
                )
                response.raise_for_status()
                text = response.json()["choices"][0]["message"]["content"]
                if text.strip() != "PONG":
                    raise ValueError("Unexpected proof response")
            application.state.check_passed = True
            print("Live check passed: ready + actual HTTP PONG. Stopping cleanly.", flush=True)
        except Exception as exc:
            print(f"Live check failed ({type(exc).__name__}). Run --login or --doctor.", flush=True)
        finally:
            server.should_exit = True

    @asynccontextmanager
    async def lifespan(app):
        async with original(app):
            task = asyncio.create_task(verify(), name="seekbridge-live-check")
            try:
                yield
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    application.router.lifespan_context = lifespan
