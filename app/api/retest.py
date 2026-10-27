"""Authenticated, human-reviewed retest workspace over existing evidence."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.target_budgets import manager
from app.errors import GatewayError
from app.retest_workbench import RetestWorkbench

router = APIRouter(prefix="/internal/operations/retest")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ref(Model):
    target: str = Field(pattern=r"^[a-f0-9]{16}$")
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    proof: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    pointer: str = Field(default="", max_length=256)


class Comparison(Model):
    before: Ref
    after: Ref
    mode: Literal["retest", "identity_comparison"] = "retest"


class Review(Comparison):
    outcome: Literal["fixed", "still_reproducible", "blocked", "incomparable"]
    note: str = Field(min_length=1, max_length=2000)
    verified: bool = False
    item: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    revision: int = Field(default=0, ge=0)


class Selection(Model):
    target: str = Field(pattern=r"^[a-f0-9]{16}$")
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    revision: int = Field(ge=1)


class Prepare(Model):
    selections: list[Selection] = Field(min_length=1, max_length=25)
    redactions: list[str] = Field(default_factory=list, max_length=25)


class Export(Model):
    preview_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    reviewed: bool


class Checkpoint(Model):
    target: str = Field(pattern=r"^[a-f0-9]{16}$")


def workbench(request, *, mutation=False):
    if mutation and not request.app.state.requests.accepting:
        raise GatewayError("server_stopping", "A gateway update is reconnecting.", 503)
    return RetestWorkbench(manager(request).audit)


@router.get("")
async def catalog(request: Request):
    browser = manager(request)
    return {
        **workbench(request).catalog(),
        "targets": [
            {"target": sid, "origin": session.origin} for sid, session in browser.sessions.items()
        ],
    }


@router.post("/compare")
async def compare(body: Comparison, request: Request):
    return workbench(request).compare(**body.model_dump())


@router.post("/review")
async def review(body: Review, request: Request):
    return workbench(request, mutation=True).review(**body.model_dump())


@router.post("/prepare")
async def prepare(body: Prepare, request: Request):
    return workbench(request, mutation=True).prepare(**body.model_dump())


@router.post("/export")
async def export(body: Export, request: Request):
    return workbench(request).export(**body.model_dump())


@router.post("/checkpoint")
async def checkpoint(body: Checkpoint, request: Request):
    browser = manager(request)
    session = browser.session(body.target)
    if session.active_action_id or session.lock.locked():
        raise GatewayError("target_busy", "Wait for this target action to finish.", 409)
    # The manager keys sessions by sid; no navigation or source reads occur here.
    return workbench(request, mutation=True).checkpoint(body.target, session)
