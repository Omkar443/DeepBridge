import asyncio
import sys

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool

from app.protocol.prompt import serialized_prompt
from app.protocol.schemas import ChatRequest
from app.protocol.timeouts import transport_timeout_ms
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
    manager = request.app.state.manager
    recovery = {
        "authentication_required": "waiting_login",
        "service_challenge": "waiting_verification",
        "rate_limited": "account_cooldown",
        "concurrency_limited": "account_cooldown",
    }.get(manager.error)
    if recovery is None and not manager.alive:
        recovery = "waiting_transport"
    if recovery is None and request.app.state.service.throttle.snapshot()["wait_seconds"] > 0:
        recovery = "account_cooldown"
    return {
        "recovery_reason": recovery,
        "serialized_chars": size,
        "limit_chars": limit,
        "handoff_chars": max(1, int(limit * request.app.state.settings.context_handoff_fraction)),
        "remaining_chars": max(0, limit - size),
        "serialized_bytes": byte_size,
        "limit_bytes": byte_limit,
        "fits": size <= limit and byte_size <= byte_limit,
        "context_policy": request.app.state.settings.context_policy,
        "transport_timeout_ms": transport_timeout_ms(
            request.app.state.settings.request_timeout_seconds
        ),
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
                    raw_observer = await worker.page.evaluate(
                        "window.__gatewayObserver?.status?.() || null"
                    )
                    from app.deepseek.diagnostics import inspect_ui, observer_health
                    from app.deepseek.observer import status_metadata

                    item["observer"] = status_metadata(raw_observer)
                    item["capture"] = observer_health(
                        raw_observer, request.app.state.settings.generation_idle_timeout_seconds
                    )
                    layout = await adapter.conversation_metadata()
                    item["transcript_layout"] = {
                        key: layout[key]
                        for key in (
                            "assistant_count",
                            "generic_message_count",
                            "explicit_user_count",
                        )
                        if type(layout.get(key)) is int and 0 <= layout[key] <= 2**31
                    }
                    item["ui_contract"] = await inspect_ui(worker.page, request.app.state.settings)
            except Exception:
                item["observer_error"] = "page_unavailable"
        result.append(item)
    # Only control/count metadata; never prompt, answer, thought text or cookies.
    return {
        "schema_version": 2,
        "deepthink_enabled": request.app.state.settings.deepthink_enabled,
        "workers": result,
    }


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deepthink_enabled: StrictBool


@router.get("/internal/preferences")
async def preferences(request: Request):
    settings = request.app.state.settings
    return {
        "deepthink_enabled": settings.deepthink_enabled,
        "browser_channel": settings.browser_channel,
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
            "browser_channel": request.app.state.settings.browser_channel,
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
        "configuration": {
            "validated": True,
            "local_key_configured": bool(
                request.app.state.settings.local_api_key.get_secret_value()
            ),
            "selector_profile_configured": request.app.state.settings.ui_selector_profile
            is not None,
        },
        "worker_utilization": scheduler.active / request.app.state.settings.browser_workers,
        "requests": request.app.state.metrics.snapshot(),
        "pacing": request.app.state.service.throttle.snapshot(),
        "runtime_logging": {"dropped_bytes": getattr(sys.stdout, "dropped_bytes", 0)},
        "network_recovery": {
            "navigation_retries": request.app.state.settings.network_recovery_attempts,
            "retry_delay_seconds": request.app.state.settings.network_retry_delay_seconds,
            "response_grace_seconds": request.app.state.settings.network_response_grace_seconds,
            "uncertain_send_policy": "observe_without_replay",
            "bounded_by_request_deadline": True,
        },
        "context_delivery": {
            "message_limit_chars": request.app.state.settings.ui_message_max_chars,
            "message_limit_bytes": request.app.state.settings.ui_message_max_bytes,
            "durable_multipart": True,
        },
        "hybrid": {
            "context_policy": request.app.state.settings.context_policy,
            "enabled": request.app.state.settings.hybrid_chat_enabled,
            "reuse_until_failure": request.app.state.settings.hybrid_chat_reuse_until_failure,
            "response_repair_policy": (
                "same_chat_bounded"
                if request.app.state.settings.hybrid_chat_reuse_until_failure
                else "legacy_fallback"
            ),
            "cached_sessions": len(request.app.state.service.hybrid.data),
            "continuation_policy": "delivered_message_delta",
            "durable_checkpoints": bool(
                request.app.state.service.hybrid.checkpoint_path
                and not request.app.state.service.hybrid.checkpoint_error
            ),
            "checkpoint_error": bool(request.app.state.service.hybrid.checkpoint_error),
            "damaged_session_count": len(request.app.state.service.hybrid.damaged_keys),
            "restart_verification": "public_conversation_fingerprint",
            "max_chars": request.app.state.settings.hybrid_chat_max_chars,
            "max_bytes": request.app.state.settings.context_budget_bytes,
            "max_turns": request.app.state.settings.hybrid_chat_max_turns,
            "idle_seconds": request.app.state.settings.hybrid_chat_idle_seconds,
            "handoff_fraction": request.app.state.settings.context_handoff_fraction,
        },
    }
