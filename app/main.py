from fastapi import FastAPI

from app.api import (
    chat,
    chat_cleanup,
    health,
    models,
    operations,
    rehearsals,
    retest,
    search,
    target_browser,
    target_budgets,
    web_audit,
)
from app.api.errors import install_errors
from app.api.middleware import GatewayMiddleware
from app.config import Settings
from app.lifespan import make_lifespan
from app.offline_rehearsal import OfflineRehearsals
from app.operations import Activity
from app.requests import RequestLifecycle
from app.skill_readiness import SkillReadiness


def create_app(settings: Settings | None = None, lifespan=None) -> FastAPI:
    settings = settings or Settings()
    application = FastAPI(title="DeepSeek UI Gateway", lifespan=lifespan or make_lifespan(settings))
    application.state.settings = settings
    application.state.requests = RequestLifecycle()
    application.state.activity = Activity()
    application.state.skill_readiness = SkillReadiness()
    application.state.rehearsals = OfflineRehearsals()

    application.add_middleware(
        GatewayMiddleware, settings=settings, lifecycle=application.state.requests
    )
    install_errors(application)
    application.include_router(chat.router)
    application.include_router(models.router)
    application.include_router(health.router)
    application.include_router(chat_cleanup.router)
    application.include_router(operations.router)
    application.include_router(target_budgets.router)
    application.include_router(retest.router)
    application.include_router(rehearsals.router)
    application.include_router(search.router)
    application.include_router(target_browser.router)
    application.include_router(web_audit.router)
    return application


app = create_app()
