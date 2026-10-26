"""Regression cases promoted from the stability audit."""

import asyncio
import json

import httpx
import pytest

from app.browser.states import SubmissionState, WorkerState
from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.requests import RequestLifecycle
from tests.fakes import fake_lifespan
from tests.unit.test_hybrid import request, run, setup


def scope():
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/chat/completions",
        "raw_path": b"/v1/chat/completions",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 8000),
    }


async def body_queue(stream=False):
    incoming = asyncio.Queue()
    await incoming.put(
        {
            "type": "http.request",
            "more_body": False,
            "body": json.dumps(
                {"messages": [{"role": "user", "content": "Synthetic input"}], "stream": stream}
            ).encode(),
        }
    )
    return incoming


@pytest.mark.parametrize("stream", [False, True])
async def test_disconnect_during_readiness_never_submits_after_recovery(stream):
    settings = Settings(_env_file=None, submission_interval_seconds=0)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        manager, pool = app.state.manager, app.state.pool
        worker = pool.available.get_nowait()
        manager.alive, manager.error = False, "network_unavailable"
        watchdog = asyncio.create_task(asyncio.Event().wait())
        manager.task = watchdog
        incoming = await body_queue(stream)
        sent = []

        async def send(message):
            sent.append(message)

        task = asyncio.create_task(app(scope(), incoming.get, send))
        try:
            await asyncio.wait_for(pool.recovery_needed.wait(), 2)
            await incoming.put({"type": "http.disconnect"})
            await asyncio.wait_for(task, 2)
            manager.alive, manager.error = True, None
            pool.available.put_nowait(worker)
            await asyncio.sleep(0)
            assert not worker.prompts and not worker.prepared
            assert app.state.scheduler.outstanding == 0
            assert not app.state.service.tasks and not sent
        finally:
            task.cancel()
            watchdog.cancel()
            await asyncio.gather(task, watchdog, return_exceptions=True)


async def test_already_queued_disconnect_wins_before_endpoint_dispatch():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        incoming = await body_queue()
        await incoming.put({"type": "http.disconnect"})

        async def send(message):
            pytest.fail("Disconnected caller received a response")

        await asyncio.wait_for(app(scope(), incoming.get, send), 2)
        assert not app.state.pool.workers[0].prompts
        assert app.state.metrics.total == 0


@pytest.mark.parametrize("phase", ["acquisition", "pacing"])
async def test_disconnect_before_send_releases_pending_work(phase):
    settings = Settings(_env_file=None, submission_interval_seconds=0)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        waiting = asyncio.Event()
        if phase == "acquisition":
            app.state.pool.available.get_nowait()
            acquire = app.state.scheduler.acquire

            async def blocked():
                waiting.set()
                return await acquire()

            app.state.scheduler.acquire = blocked
        else:
            original = app.state.service.throttle.wait

            async def paced(deadline, *, reserve=False):
                if reserve:
                    waiting.set()
                    await asyncio.Event().wait()
                await original(deadline, reserve=reserve)

            app.state.service.throttle.wait = paced
        incoming = await body_queue()

        async def send(message):
            return None

        task = asyncio.create_task(app(scope(), incoming.get, send))
        try:
            await asyncio.wait_for(waiting.wait(), 2)
            await incoming.put({"type": "http.disconnect"})
            await asyncio.wait_for(task, 2)
            assert not worker.prompts
            assert app.state.scheduler.outstanding == 0
            assert not app.state.scheduler.locks.entries
            assert not app.state.service.tasks
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def test_failed_request_keeps_lease_until_abort_and_checkpoint_cleanup_finish():
    service, worker = setup()
    entered, finish = asyncio.Event(), asyncio.Event()
    events = []
    release = service.scheduler.pool.release

    def observed_release(value):
        assert events[-1] == "abort_finished"
        events.append("released")
        release(value)

    service.scheduler.pool.release = observed_release

    async def generate(*args, **kwargs):
        worker.submission = SubmissionState.SUBMITTED
        raise GatewayError("generation_timeout", "Synthetic stall", 504)
        yield

    async def abort():
        events.append("abort_started")
        entered.set()
        await finish.wait()
        events.append("abort_finished")

    worker.generate, worker.abort = generate, abort
    task = asyncio.create_task(run(service, request()))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        assert worker.lease_active is True
        assert service.scheduler.active == 1
        assert service.scheduler.pool.available.empty()
        assert service.scheduler.locks.entries
        assert events == ["abort_started"]
        finish.set()
        with pytest.raises(GatewayError):
            await task
        assert events == ["abort_started", "abort_finished", "released"]
        assert not worker.lease_active
        assert worker.state == WorkerState.RECOVERING
        assert not service.scheduler.locks.entries and service.scheduler.outstanding == 0
    finally:
        finish.set()
        await asyncio.gather(task, return_exceptions=True)


async def test_watchdog_cannot_replace_a_worker_still_owned_by_cleanup():
    from app.browser.manager import BrowserManager

    service, worker = setup()
    worker.state, worker.lease_active = WorkerState.RECOVERING, True
    service.scheduler.pool.available.get_nowait()
    manager = BrowserManager(service.settings, service.scheduler.pool, service.metrics)
    manager.alive = True
    repairs = []

    async def replace(name):
        repairs.append(name)
        return worker

    manager.make_worker = replace
    task = asyncio.create_task(manager.watchdog())
    try:
        service.scheduler.pool.recovery_needed.set()
        await asyncio.sleep(0.03)
        assert not repairs and worker.lease_active
    finally:
        manager.stopping.set()
        await asyncio.wait_for(task, 2)


async def test_shutdown_awaits_cancelled_request_cleanup_before_returning():
    service, _ = setup(shutdown_timeout_seconds=0.02)
    entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def operation():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()
            service.tasks.discard(asyncio.current_task())
            service.drained.set()

    task = asyncio.create_task(operation())
    service.tasks.add(task)
    service.drained.clear()
    await entered.wait()
    closing = asyncio.create_task(service.shutdown())
    try:
        await asyncio.wait_for(cleaning.wait(), 2)
        assert not closing.done() and not task.done()
        assert service.scheduler.accepting is False
        release.set()
        await asyncio.wait_for(closing, 2)
        assert task.done() and task.cancelled()
        assert not service.tasks
    finally:
        release.set()
        await asyncio.gather(task, closing, return_exceptions=True)


async def test_http_target_shutdown_tracks_cleanup_and_rejects_new_work():
    settings = Settings(_env_file=None, local_api_key="fixture")
    app = create_app(settings, fake_lifespan(settings))
    entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    cleaned = False

    @app.post("/internal/target-browser/shutdown-fixture")
    async def target_fixture():
        nonlocal cleaned
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()
            cleaned = True

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"Authorization": "Bearer fixture"},
        ) as client:
            request_task = asyncio.create_task(
                client.post("/internal/target-browser/shutdown-fixture")
            )
            await asyncio.wait_for(entered.wait(), 2)
            closing = asyncio.create_task(app.state.requests.shutdown(0.02))
            try:
                await asyncio.wait_for(cleaning.wait(), 2)
                assert not closing.done() and not cleaned
                response = await client.post("/internal/target-browser/shutdown-fixture")
                assert response.status_code == 503
                assert response.json()["error"]["code"] == "server_stopping"
                release.set()
                await asyncio.wait_for(closing, 2)
                await asyncio.gather(request_task, return_exceptions=True)
                assert cleaned and not app.state.requests.tasks
            finally:
                release.set()
                await asyncio.gather(request_task, closing, return_exceptions=True)


async def test_shutdown_does_not_cancel_already_running_cancellation_cleanup_twice():
    lifecycle = RequestLifecycle()
    entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def operation():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()

    task = asyncio.create_task(lifecycle.run(operation))
    await entered.wait()
    task.cancel()
    await cleaning.wait()
    closing = asyncio.create_task(lifecycle.shutdown(0.02))
    try:
        await asyncio.sleep(0.04)
        assert not task.done() and task.cancelling() == 1
        assert not closing.done()
        release.set()
        await asyncio.wait_for(closing, 2)
        assert task.done() and not lifecycle.tasks
    finally:
        release.set()
        await asyncio.gather(task, closing, return_exceptions=True)


async def test_unsettled_shutdown_reports_failure_without_closing_owned_dependencies():
    lifecycle = RequestLifecycle()
    entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def operation():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()

    dependencies_closed = False

    async def close_in_order():
        nonlocal dependencies_closed
        await lifecycle.shutdown(0.01)
        dependencies_closed = True

    task = asyncio.create_task(lifecycle.run(operation))
    await entered.wait()
    try:
        with pytest.raises(RuntimeError, match="dependencies remain owned"):
            await asyncio.wait_for(close_in_order(), 3)
        assert cleaning.is_set() and not dependencies_closed
        assert task in lifecycle.tasks and not task.done()
        assert task.cancelling() == 1 and not lifecycle.accepting
        release.set()
        await asyncio.gather(task, return_exceptions=True)
        await lifecycle.shutdown(0.01)
        assert not lifecycle.tasks
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)
