import asyncio
from time import perf_counter
from types import SimpleNamespace

import pytest
from playwright.async_api import Error
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from app.config import Settings
from app.deepseek.challenges import check_controls
from app.deepseek.network import navigate, wait_for_transport
from app.errors import GatewayError


class Page:
    def __init__(self, outcomes):
        self.outcomes = iter(outcomes)
        self.calls = []
        self.url = "https://chat.deepseek.com/a/kept"

    async def goto(self, url, **kwargs):
        self.calls.append(url)
        outcome = next(self.outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(status=outcome)

    async def reload(self, **kwargs):
        return await self.goto(self.url, **kwargs)

    def is_closed(self):
        return False

    async def wait_for_event(self, *args, **kwargs):
        return None


@pytest.mark.parametrize(
    "failure", [PlaywrightTimeoutError("slow"), Error("net::ERR_INTERNET_DISCONNECTED"), 503]
)
async def test_transient_navigation_retries_only_same_url(failure):
    page = Page([failure, 200])
    response = await navigate(
        page, Settings(_env_file=None, network_retry_delay_seconds=0), page.url
    )
    assert response.status == 200 and page.calls == [page.url, page.url]


async def test_repeated_network_loss_is_bounded():
    page = Page([503, 503, 503])
    with pytest.raises(GatewayError, match="bounded network retries") as caught:
        await navigate(page, Settings(_env_file=None, network_retry_delay_seconds=0), page.url)
    assert caught.value.kind == "network_unavailable"
    assert len(page.calls) == 3


@pytest.mark.parametrize("status", [401, 403, 404, 410, 429])
async def test_access_and_deleted_chat_responses_are_not_network_retries(status):
    page = Page([status])
    assert (await navigate(page, Settings(_env_file=None), page.url)).status == status
    assert len(page.calls) == 1


async def test_navigation_cancellation_does_not_retry():
    page = Page([asyncio.CancelledError()])

    async def pending(*args, **kwargs):
        await asyncio.Event().wait()

    page.goto = pending
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.02):
            await navigate(page, Settings(_env_file=None), page.url)
    assert not page.calls


async def test_frozen_readiness_evaluation_is_bounded():
    class Frozen:
        async def wait_for_event(self, *args, **kwargs):
            await asyncio.Event().wait()

        async def evaluate(self, *args):
            await asyncio.Event().wait()

    with pytest.raises(GatewayError) as caught:
        await asyncio.wait_for(check_controls(Frozen(), wait_ms=1), 2)
    assert caught.value.kind == "ui_not_ready"


async def test_transport_wait_recovers_without_submitting():
    watchdog = asyncio.create_task(asyncio.Event().wait())
    manager = SimpleNamespace(alive=False, error="network_unavailable", task=watchdog)
    pool = SimpleNamespace(available=asyncio.Queue(), recovery_needed=asyncio.Event(), workers=[])

    async def recover():
        await pool.recovery_needed.wait()
        manager.alive = True
        manager.error = None
        pool.available.put_nowait(object())

    recovery = asyncio.create_task(recover())
    try:
        await wait_for_transport(manager, pool, Settings(_env_file=None), perf_counter() + 1)
        await recovery
        assert manager.alive and pool.available.qsize() == 1
    finally:
        watchdog.cancel()
        await asyncio.gather(watchdog, return_exceptions=True)


@pytest.mark.parametrize("blocked", [False, True])
async def test_transport_wait_stops_at_deadline_or_access_control(blocked):
    watchdog = asyncio.create_task(asyncio.Event().wait())
    manager = SimpleNamespace(
        alive=False, error="service_challenge" if blocked else "network_unavailable", task=watchdog
    )
    pool = SimpleNamespace(available=asyncio.Queue(), recovery_needed=asyncio.Event(), workers=[])
    try:
        with pytest.raises(GatewayError) as caught:
            await wait_for_transport(manager, pool, Settings(_env_file=None), perf_counter() + 0.02)
        assert caught.value.kind == ("service_challenge" if blocked else "network_unavailable")
    finally:
        watchdog.cancel()
        await asyncio.gather(watchdog, return_exceptions=True)
