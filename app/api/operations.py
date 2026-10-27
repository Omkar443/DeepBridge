import asyncio

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app import recovery_workbench
from app.errors import GatewayError
from app.updates import gateway_idle

router = APIRouter()


@router.get("/internal/operations/status")
async def status(request: Request):
    return request.app.state.activity.snapshot(request.app)


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.get("/internal/operations/updates")
async def updates(request: Request):
    state = await asyncio.to_thread(request.app.state.updates.status)
    state["idle"] = gateway_idle(request.app)
    return state


@router.post("/internal/operations/updates/stage")
async def stage(request: Request):
    return await request.app.state.updates.stage()


@router.post("/internal/operations/updates/drain")
async def drain(body: Candidate, request: Request):
    app = request.app
    try:
        app.state.updates.releases.approved(body.candidate)
    except (OSError, ValueError):
        raise GatewayError(
            "update_unverified", "Stage and validate the current source first.", 409
        ) from None
    if not gateway_idle(app):
        return {"state": "waiting_for_idle"}
    try:
        app.state.updates.transition({"state": "draining", "candidate": body.candidate})
    except OSError:
        raise GatewayError(
            "update_storage_unavailable",
            "Update state could not be saved; gateway admission remains open.",
            503,
        ) from None
    app.state.scheduler.accepting = False
    app.state.requests.accepting = False
    return {"state": "drained", "running": app.state.updates.releases.running}


class RecoveryAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: str = Field(max_length=32)
    target: str | None = Field(default=None, pattern=r"^[a-f0-9]{16}$")
    action_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    login_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


@router.get("/internal/operations/recovery")
async def recovery(request: Request):
    return recovery_workbench.snapshot(request.app)


@router.post("/internal/operations/recovery/action")
async def recover(body: RecoveryAction, request: Request):
    if not request.app.state.requests.accepting:
        raise GatewayError("server_stopping", "An update is reconnecting the gateway.", 503)
    return await request.app.state.requests.run(
        lambda: recovery_workbench.act(request.app, **body.model_dump())
    )


class SkillSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)
    version: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.get("/internal/operations/skills")
async def skills(request: Request):
    return await asyncio.to_thread(request.app.state.skill_readiness.snapshot)


@router.post("/internal/operations/skills/evaluate")
async def evaluate_skill(body: SkillSelection, request: Request):
    if not request.app.state.requests.accepting:
        raise GatewayError("server_stopping", "A gateway update is reconnecting.", 503)
    return await request.app.state.skill_readiness.start(body.name, body.version)


@router.post("/internal/operations/skills/promote")
async def approve_skill(body: SkillSelection, request: Request):
    if not request.app.state.requests.accepting:
        raise GatewayError("server_stopping", "A gateway update is reconnecting.", 503)
    return await asyncio.to_thread(
        request.app.state.skill_readiness.approve, body.name, body.version
    )
