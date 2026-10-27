"""Local-only rehearsal operations; no arbitrary HAR, script or URL execution."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import Field, model_validator

from app.api.retest import Model
from app.errors import GatewayError
from app.retest_workbench import RetestWorkbench

router = APIRouter(prefix="/internal/operations/rehearsals")


class Source(Model):
    kind: Literal["example", "evidence", "action"] = "example"
    target: str | None = Field(default=None, pattern=r"^[a-f0-9]{16}$")
    id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")

    @model_validator(mode="after")
    def captured_ref(self):
        if self.kind != "example" and (not self.target or not self.id):
            raise ValueError("Captured sources require a target and receipt/evidence id.")
        return self


class Create(Model):
    case: Literal["malformed_response", "disconnect", "delayed_reply", "browser_race"]
    source: Source


class Fixture(Model):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")


class Run(Fixture):
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def service(request, *, mutation=False):
    if mutation and not request.app.state.requests.accepting:
        raise GatewayError("server_stopping", "A gateway update is reconnecting.", 503)
    return request.app.state.rehearsals


def audit(request):
    return getattr(getattr(request.app.state, "target_browser", None), "audit", None)


@router.get("")
async def catalog(request: Request):
    store = audit(request)
    return {
        **service(request).catalog(store),
        "evidence": RetestWorkbench(store).catalog()["evidence"] if store else [],
    }


@router.post("/create")
async def create(body: Create, request: Request):
    return service(request, mutation=True).create(
        body.case, body.source.model_dump(), audit(request)
    )


@router.post("/preview")
async def preview(body: Fixture, request: Request):
    from app.target_audit import digest

    value = service(request).load(body.id)
    return {"id": body.id, "sha256": digest(value), "fixture": value}


@router.post("/run")
async def run(body: Run, request: Request):
    return await service(request, mutation=True).start(body.id, body.sha256)


@router.post("/remove")
async def remove(body: Run, request: Request):
    return service(request, mutation=True).remove(body.id, body.sha256)
