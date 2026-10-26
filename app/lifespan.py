from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.browser.manager import BrowserManager
from app.browser.pool import WorkerPool
from app.config import Settings
from app.conversations.store import ConversationStore
from app.observability.logging import configure
from app.observability.metrics import Metrics
from app.scheduler.scheduler import EmbeddedScheduler
from app.service import ChatService
from app.target_browser import TargetBrowserManager


def make_lifespan(settings: Settings):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure(settings.log_level)
        pool, metrics = WorkerPool(), Metrics()
        manager = BrowserManager(settings, pool, metrics)
        scheduler = EmbeddedScheduler(pool, settings)
        service = ChatService(
            settings,
            scheduler,
            ConversationStore(settings.conversation_cache_size),
            metrics,
            hybrid_checkpoint_path=settings.browser_profile_path.parent
            / (settings.browser_profile_path.name + "-continuity.json"),
        )
        app.state.manager, app.state.service = manager, service
        app.state.pool, app.state.metrics, app.state.scheduler = pool, metrics, scheduler
        target_browser = TargetBrowserManager(settings.target_browser_profile_dir)
        app.state.target_browser = target_browser
        try:
            await manager.start()
            yield
        finally:
            scheduler.accepting = False
            await app.state.requests.shutdown(settings.shutdown_timeout_seconds)
            await service.shutdown()
            await target_browser.close()
            await manager.close()

    return lifespan
