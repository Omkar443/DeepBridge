from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app.chat_cleanup import ChatCleanup

router = APIRouter()


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identities: list[str] = Field(min_length=1, max_length=100)
    mode: str


class Commit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=48, max_length=48, pattern=r"^[a-f0-9]+$")
    keep: list[str] = Field(default_factory=list, max_length=10000)


def manager(request):
    if not hasattr(request.app.state, "chat_cleanup"):
        request.app.state.chat_cleanup = ChatCleanup(
            request.app.state.service, request.app.state.scheduler
        )
    return request.app.state.chat_cleanup


@router.post("/internal/chat-cleanup/preview")
async def preview(body: Preview, request: Request):
    return manager(request).preview(body.identities, body.mode)


@router.post("/internal/chat-cleanup/commit")
async def commit(body: Commit, request: Request):
    return manager(request).commit(body.token, body.keep)
