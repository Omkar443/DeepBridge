"""Human settings for target-wide limits; agents cannot edit policies through tools."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app.errors import GatewayError
from app.shared_budgets import DEFAULT_POLICY

router = APIRouter()


def manager(request):
    value = getattr(request.app.state, "target_browser", None)
    if value is None:
        raise GatewayError("target_unavailable", "The target browser service is unavailable.", 503)
    return value


class BudgetPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool = DEFAULT_POLICY["enabled"]
    window_seconds: int = Field(default=3600, ge=60, le=86400)
    requests: int = Field(default=1000, ge=1, le=1_000_000)
    concurrency: int = Field(default=4, ge=1, le=32)
    requests_per_second: int = Field(default=10, ge=1, le=100)
    download_bytes: int = Field(default=64 * 1024**2, ge=65536, le=10 * 1024**3)
    response_reservation_bytes: int = Field(default=1024**2, ge=65536, le=16 * 1024**2)
    spend_limit_microusd: int = Field(default=0, ge=0, le=1_000_000_000)
    estimated_request_microusd: int = Field(default=0, ge=0, le=1_000_000_000)


class BudgetChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str = Field(pattern=r"^[a-f0-9]{16}$")
    revision: int = Field(ge=0)
    policy: BudgetPolicy


@router.get("/internal/operations/budgets")
async def budgets(request: Request):
    browser = manager(request)
    groups = {}
    for sid, session in browser.sessions.items():
        group = groups.setdefault(
            session.origin, {"target": sid, "origin": session.origin, "accounts": 0}
        )
        group["accounts"] += 1
    return {
        "targets": [
            {**group, "budget": browser.budgets.snapshot(origin)}
            for origin, group in groups.items()
        ]
    }


@router.post("/internal/operations/budgets/policy")
async def change_budget(body: BudgetChange, request: Request):
    if not request.app.state.requests.accepting:
        raise GatewayError("server_stopping", "A gateway update is reconnecting.", 503)
    browser = manager(request)
    session = browser.session(body.target)
    value = browser.budgets.configure(session.origin, body.policy.model_dump(), body.revision)
    return {"state": "saved", "budget": value}
