import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from playwright.async_api import Error

from app.cli.login import manual_login
from app.config import Settings
from app.errors import GatewayError


def setup_browser():
    context, page = MagicMock(), MagicMock()
    callbacks = {}
    context.on.side_effect = lambda event, callback: callbacks.update({event: callback})
    context.expose_binding = AsyncMock()
    context.add_init_script = AsyncMock()
    page.goto = AsyncMock()
    page.evaluate = AsyncMock()
    return context, page, callbacks


async def test_login_ignores_stdin_and_waits_for_browser_close(monkeypatch):
    context, page, callbacks = setup_browser()
    verification = AsyncMock()
    monkeypatch.setattr("app.cli.login.DeepSeekUIAdapter.ensure_ready", verification)
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("Login must not read stdin"))
    initialized = asyncio.Event()
    page.evaluate.side_effect = lambda *_: initialized.set()
    task = asyncio.create_task(manual_login(context, page, Settings(_env_file=None)))
    await initialized.wait()
    assert not task.done()
    binding = context.expose_binding.call_args.args[1]
    await binding({"page": page}, {"ready": True})
    assert not task.done()  # Successful login does not close the user's browser either.
    callbacks["close"]()
    await task
    verification.assert_awaited_once()


async def test_navigation_error_leaves_login_browser_open():
    context, page, callbacks = setup_browser()
    page.goto.side_effect = Error("navigation interrupted")
    initialized = asyncio.Event()

    async def goto(*_, **__):
        initialized.set()
        raise Error("navigation interrupted")

    page.goto.side_effect = goto
    task = asyncio.create_task(manual_login(context, page, Settings(_env_file=None)))
    await initialized.wait()
    assert not task.done()
    callbacks["close"]()
    with pytest.raises(GatewayError, match="before login was verified"):
        await task


async def test_closed_before_login_returns_auth_error():
    context, page, callbacks = setup_browser()
    initialized = asyncio.Event()
    page.evaluate.side_effect = lambda *_: initialized.set()
    task = asyncio.create_task(manual_login(context, page, Settings(_env_file=None)))
    await initialized.wait()
    callbacks["close"]()
    with pytest.raises(GatewayError) as error:
        await task
    assert error.value.kind == "authentication_required"


async def test_launcher_autocloses_only_after_verified_login(monkeypatch):
    context, page, callbacks = setup_browser()
    context.close = AsyncMock(side_effect=lambda: callbacks["close"]())
    initialized = asyncio.Event()
    page.evaluate.side_effect = lambda *_: initialized.set()
    monkeypatch.setattr("app.cli.login.DeepSeekUIAdapter.ensure_ready", AsyncMock())
    task = asyncio.create_task(
        manual_login(
            context,
            page,
            Settings(_env_file=None),
            close_when_verified=True,
        )
    )
    await initialized.wait()
    context.close.assert_not_awaited()
    binding = context.expose_binding.call_args.args[1]
    await binding({"page": page}, {"ready": False})
    context.close.assert_not_awaited()
    await binding({"page": page}, {"ready": True})
    await asyncio.wait_for(task, 1)
    context.close.assert_awaited_once()
