import asyncio
from unittest.mock import MagicMock

import pytest

from app.browser.pool import WorkerPool
from app.browser.states import WorkerState
from app.config import Settings
from app.conversations.locks import ConversationLocks
from app.conversations.store import Conversation, ConversationStore
from app.errors import GatewayError
from app.scheduler.scheduler import EmbeddedScheduler


def worker(name="one"):
    result = MagicMock()
    result.id, result.state = name, WorkerState.READY
    return result


async def test_pool_lease_and_queue_limit():
    pool = WorkerPool()
    pool.add(worker())
    scheduler = EmbeddedScheduler(pool, Settings(_env_file=None, max_pending_requests=0))
    async with scheduler.lease("a", {}) as borrowed:
        assert borrowed.state == WorkerState.BUSY
        with pytest.raises(GatewayError, match="No worker|queue is full"):
            async with scheduler.lease("b", {}):
                pass
    assert pool.available.qsize() == 1
    assert scheduler.outstanding == 0


async def test_same_conversation_serialized_others_parallel():
    pool = WorkerPool()
    pool.add(worker("one"))
    pool.add(worker("two"))
    scheduler = EmbeddedScheduler(pool, Settings(_env_file=None, browser_workers=2))
    entered = asyncio.Event()
    release = asyncio.Event()
    order = []

    async def second():
        entered.set()
        async with scheduler.lease("same", {}):
            order.append("second")
            await release.wait()

    async with scheduler.lease("same", {}):
        task = asyncio.create_task(second())
        await entered.wait()
        async with scheduler.lease("other", {}):
            assert order == []
        release.set()
    await task
    assert order == ["second"]
    assert scheduler.locks.entries == {}


async def test_cancel_waiter_cleans_lock_and_counts():
    pool = WorkerPool()
    pool.add(worker())
    scheduler = EmbeddedScheduler(pool, Settings(_env_file=None))
    entered = asyncio.Event()

    async def pending():
        entered.set()
        async with scheduler.lease("same", {}):
            pytest.fail("cancelled waiter acquired worker")

    async with scheduler.lease("same", {}):
        task = asyncio.create_task(pending())
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert scheduler.outstanding == 1
    assert scheduler.locks.entries == {}


async def test_failed_lease_not_reissued():
    pool = WorkerPool()
    pool.add(worker())
    scheduler = EmbeddedScheduler(pool, Settings(_env_file=None))
    with pytest.raises(RuntimeError):
        async with scheduler.lease(None, {}) as borrowed:
            raise RuntimeError("failure")
    assert borrowed.state == WorkerState.RECOVERING
    assert pool.available.empty()


async def test_acquisition_timeout():
    scheduler = EmbeddedScheduler(
        WorkerPool(), Settings(_env_file=None, worker_acquire_timeout_seconds=0.01)
    )
    with pytest.raises(GatewayError) as error:
        async with scheduler.lease("a", {}):
            pass
    assert error.value.kind == "worker_acquire_timeout"
    assert scheduler.outstanding == 0
    assert scheduler.locks.entries == {}


async def test_lock_cancel_reference_cleanup():
    locks = ConversationLocks()
    async with locks.hold(None):
        assert not locks.entries
    async with locks.hold("a"):
        assert len(locks.entries) == 1
    assert not locks.entries


def test_store_lru_bound():
    store = ConversationStore(1)
    store.put("a", Conversation([], "one", "url"))
    store.put("b", Conversation([], "two", "url"))
    assert store.get("a") is None
    assert store.get("b").worker_id == "two"
