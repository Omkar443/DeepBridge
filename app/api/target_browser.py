"""Authenticated local target control and audit operations."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app.errors import GatewayError
from app.target_evidence import MAX_PAGE_CHARS, PREVIEW_CHARS, evidence_page, evidence_search
from app.target_http import MAX_CAPTURE, MAX_CAPTURE_ALLOWED

router = APIRouter()


class RegisterTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    url: str = Field(min_length=10, max_length=2048)
    read_paths: list[str] = Field(default_factory=lambda: ["/"], max_length=32)
    write_paths: list[str] = Field(default_factory=list, max_length=32)
    write_methods: list[str] = Field(default_factory=list, max_length=4)
    require_resume: bool = False
    account_label: str = Field(default="default", pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,31}$")
    role_label: str | None = Field(default=None, max_length=64, pattern=r"^[\w .:-]*$")


class TargetAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    operation: str = Field(pattern=r"^(status|page|get|compare|propose|approval|request|recheck)$")
    path: str = Field(default="/", min_length=1, max_length=2048)
    method: str = Field(default="GET", pattern=r"^(GET|POST|PUT|PATCH|DELETE)$")
    body: str | None = Field(default=None, max_length=8192)
    approval_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    evidence_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    identity: str = Field(default="authenticated", pattern=r"^(authenticated|anonymous)$")
    capture_bytes: int = Field(default=MAX_CAPTURE, ge=65536, le=MAX_CAPTURE_ALLOWED)
    action_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


class AuditAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    operation: str = Field(
        pattern=r"^(evidence|search_evidence|finding|coverage|snapshot|plan|report|records)$"
    )
    id: str = Field(default="", max_length=128)
    revision: int = Field(default=0, ge=0)
    record: dict = Field(default_factory=dict)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=PREVIEW_CHARS, ge=1, le=MAX_PAGE_CHARS)
    view: str = Field(default="record", max_length=32)
    query: str = Field(default="", max_length=512)


class LoginAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    login_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    path: str = Field(default="/", min_length=1, max_length=2048)
    wait_seconds: int = Field(default=20, ge=0, le=20)


class ResultAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    action_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class CloseTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(pattern=r"^[a-f0-9]{16}$")


class ApplicationPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    application_access: bool = False
    asset_origins: list[str] = Field(default_factory=list, max_length=64)
    application_origins: list[str] = Field(default_factory=list, max_length=64)


class ApplicationDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    application_access: bool


def manager(request: Request):
    result = getattr(request.app.state, "target_browser", None)
    if result is None:
        raise GatewayError("browser_unavailable", "Target browser service is unavailable.", 503)
    return result


@router.get("/internal/target-browser/diagnostics")
async def target_diagnostics(request: Request):
    from app.maintenance.targets import target_summary

    return target_summary(manager(request))


@router.post("/internal/target-browser/register")
async def register_target(body: RegisterTarget, request: Request):
    return await manager(request).register(
        body.url,
        body.read_paths,
        body.write_paths,
        body.write_methods,
        body.require_resume,
        account_label=body.account_label,
        role_label=body.role_label,
    )


@router.get("/internal/target-browser/sessions")
async def target_sessions(request: Request):
    browser = manager(request)
    return {
        "sessions": [
            browser._public_session(sid, session) for sid, session in browser.sessions.items()
        ]
    }


@router.post("/internal/target-browser/application-policy")
async def application_policy(body: ApplicationPolicy, request: Request):
    # Trusted local administration only; deliberately absent from model tool operations.
    return await manager(request).configure_application(
        body.session_id, body.application_access, body.asset_origins, body.application_origins
    )


@router.post("/internal/target-browser/application-defaults")
async def application_defaults(body: ApplicationDefaults, request: Request):
    return await manager(request).configure_application_defaults(body.application_access)


@router.post("/internal/target-browser/action")
async def target_action(body: TargetAction, request: Request):
    browser = manager(request)
    if body.operation == "propose":
        return await browser.propose(
            body.session_id, body.path, body.method, body.body, body.identity
        )
    if body.operation == "recheck":
        return await browser.recheck(
            body.session_id,
            body.evidence_id,
            action_id=body.action_id,
            capture_bytes=body.capture_bytes,
        )
    return await browser.action(
        body.session_id,
        body.operation,
        body.path,
        body.method,
        body.body,
        body.approval_id,
        body.identity,
        capture_bytes=body.capture_bytes,
        action_id=body.action_id,
    )


@router.post("/internal/target-browser/close")
async def close_target(body: CloseTarget, request: Request):
    return await manager(request).close_target(body.session_id)


@router.post("/internal/target-browser/login")
async def login_target(body: LoginAction, request: Request):
    return await manager(request).begin_login(body.session_id, body.path)


@router.post("/internal/target-browser/result")
async def target_result(body: ResultAction, request: Request):
    browser = manager(request)
    browser.session(body.session_id)
    result = browser.audit.action_result(body.session_id, body.action_id)
    if result is None:
        return {
            "state": "unknown",
            "action_id": body.action_id,
            "message": "No receipt found. This does not prove the request was not sent; "
            "do not replay an uncertain write.",
        }
    return {key: value for key, value in result.items() if key != "fingerprint"}


@router.post("/internal/target-browser/login/wait")
async def wait_target_login(body: LoginAction, request: Request):
    return await manager(request).wait_login(body.session_id, body.login_id, body.wait_seconds)


@router.post("/internal/target-browser/login/resume")
async def resume_target_login(body: LoginAction, request: Request):
    return await manager(request).resume_login(body.session_id, body.login_id)


@router.post("/internal/target-browser/audit")
async def target_audit(body: AuditAction, request: Request):
    browser = manager(request)
    session = browser.session(body.session_id)
    store, sid = browser.audit, body.session_id
    if body.operation == "evidence":
        value = store.evidence(sid, body.id)
        return evidence_page(value, view=body.view, offset=body.offset, limit=body.limit)
    if body.operation == "search_evidence":
        return evidence_search(
            store.evidence(sid, body.id), body.query, view=body.view, offset=body.offset
        )
    if body.operation == "finding":
        return store.finding(sid, body.id, body.revision, body.record)
    if body.operation == "coverage":
        return store.coverage(sid, body.id, body.revision, body.record)
    if body.operation == "snapshot":
        value = {
            **body.record,
            "scope": {
                "origin": session.origin,
                "read_paths": session.read_paths,
                "write_paths": session.write_paths,
                "write_methods": session.write_methods,
                "application_access": session.application_access,
                "application_origins": sorted(session.application_origins),
                "asset_origins": sorted(session.asset_origins),
            },
        }
        return store.snapshot(sid, value)
    if body.operation == "plan":
        return store.plan(sid)
    if body.operation == "report":
        return store.report(sid, body.offset)
    findings, coverage = store.records(sid, "finding"), store.records(sid, "coverage")
    return {
        "findings": findings[body.offset : body.offset + 30],
        "coverage": coverage[body.offset : body.offset + 30],
        "next_offset": body.offset + 30
        if body.offset + 30 < max(len(findings), len(coverage))
        else None,
    }
