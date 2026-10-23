import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool

from app.protocol.prompt import serialized_prompt
from app.protocol.schemas import ChatRequest
from app.storage import storage_status

router = APIRouter()


@router.post("/internal/context-budget")
async def context_budget(body: ChatRequest, request: Request):
    # Authenticated, bounded by the same body admission as chat. No browser I/O.
    limit = request.app.state.settings.max_prompt_chars
    prompt = serialized_prompt(body)
    size = len(prompt)
    byte_size = len(prompt.encode("utf-8"))
    byte_limit = request.app.state.settings.context_budget_bytes
    return {
        "serialized_chars": size,
        "limit_chars": limit,
        "handoff_chars": max(1, int(limit * request.app.state.settings.context_handoff_fraction)),
        "remaining_chars": max(0, limit - size),
        "serialized_bytes": byte_size,
        "limit_bytes": byte_limit,
        "fits": size <= limit and byte_size <= byte_limit,
        "message_limit_chars": request.app.state.settings.ui_message_max_chars,
        "message_limit_bytes": request.app.state.settings.ui_message_max_bytes,
        "multipart_required": (
            size > request.app.state.settings.ui_message_max_chars
            or byte_size > request.app.state.settings.ui_message_max_bytes
        ),
    }


@router.get("/internal/diagnostics")
async def diagnostics(request: Request):
    result = []
    for worker in request.app.state.pool.workers:
        item = {"worker_id": worker.id, "state": worker.state.value}
        adapter = getattr(worker, "adapter", None)
        if adapter:
            item["submission_stage"] = adapter.submission_stage
            try:
                async with asyncio.timeout(2):
                    item["observer"] = await worker.page.evaluate(
                        "window.__gatewayObserver?.status?.() || null"
                    )
                    item["transcript_layout"] = await adapter.conversation_metadata()
            except Exception:
                item["observer_error"] = "page_unavailable"
        result.append(item)
    # Only control/count metadata; never prompt, answer, thought text or cookies.
    return {"deepthink_enabled": request.app.state.settings.deepthink_enabled, "workers": result}


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deepthink_enabled: StrictBool


@router.get("/internal/preferences")
async def preferences(request: Request):
    settings = request.app.state.settings
    return {
        "deepthink_enabled": settings.deepthink_enabled,
        "request_timeout_seconds": settings.request_timeout_seconds,
    }


@router.post("/internal/preferences")
async def update_preferences(body: Preferences, request: Request):
    # Shared settings are read at prepare time. Never toggle a busy page or abort
    # its current generation; the next request receives the chosen mode.
    request.app.state.settings.deepthink_enabled = body.deepthink_enabled
    return {"deepthink_enabled": body.deepthink_enabled}


@router.get("/health")
async def health():
    return {"alive": True}


@router.get("/ready")
async def ready(request: Request):
    manager, scheduler = request.app.state.manager, request.app.state.scheduler
    available = request.app.state.pool.available.qsize()
    storage = storage_status(request.app.state.settings)
    result = bool(
        manager.alive
        and scheduler.accepting
        and available >= request.app.state.settings.min_ready_workers
        and storage["storage_ready"]
    )
    return JSONResponse(
        {
            "ready": result,
            "available_workers": available,
            "error": manager.error if storage["storage_ready"] else "insufficient_storage",
            **storage,
        },
        status_code=200 if result else 503,
    )


@router.get("/internal/stats")
async def stats(request: Request):
    pool, scheduler = request.app.state.pool, request.app.state.scheduler
    return {
        **storage_status(request.app.state.settings),
        "workers": {"configured": request.app.state.settings.browser_workers, **pool.counts()},
        "queue": {
            "pending": scheduler.pending,
            "max": request.app.state.settings.max_pending_requests,
        },
        "active_workers": scheduler.active,
        "worker_utilization": scheduler.active / request.app.state.settings.browser_workers,
        "requests": request.app.state.metrics.snapshot(),
        "pacing": request.app.state.service.throttle.snapshot(),
        "context_delivery": {
            "message_limit_chars": request.app.state.settings.ui_message_max_chars,
            "message_limit_bytes": request.app.state.settings.ui_message_max_bytes,
            "durable_multipart": True,
        },
        "hybrid": {
            "enabled": request.app.state.settings.hybrid_chat_enabled,
            "reuse_until_failure": request.app.state.settings.hybrid_chat_reuse_until_failure,
            "cached_sessions": len(request.app.state.service.hybrid.data),
            "max_chars": request.app.state.settings.hybrid_chat_max_chars,
            "max_bytes": request.app.state.settings.context_budget_bytes,
            "max_turns": request.app.state.settings.hybrid_chat_max_turns,
            "idle_seconds": request.app.state.settings.hybrid_chat_idle_seconds,
            "handoff_fraction": request.app.state.settings.context_handoff_fraction,
        },
    }
