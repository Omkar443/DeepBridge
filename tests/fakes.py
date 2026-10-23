from contextlib import asynccontextmanager
from types import SimpleNamespace

from app.browser.pool import WorkerPool
from app.browser.states import SubmissionState, WorkerState
from app.conversations.store import ConversationStore
from app.errors import GatewayError
from app.observability.metrics import Metrics
from app.scheduler.scheduler import EmbeddedScheduler
from app.service import ChatService


class FakeWorker:
    def __init__(self, name: str, failure: str | None = None) -> None:
        self.id = name
        self.state = WorkerState.READY
        self.submission = SubmissionState.PRE_SUBMIT
        self.conversation_id = None
        self.timings = {}
        self.page = SimpleNamespace(url="https://chat.deepseek.com/a/fixture")
        self.prepared = []
        self.prompts = []
        self.failure = failure
        self.aborted = False

    async def prepare(self, conversation_id, reuse):
        self.conversation_id = conversation_id
        self.submission = SubmissionState.PRE_SUBMIT
        self.prepared.append((conversation_id, reuse))

    async def generate(
        self,
        prompt,
        *,
        deadline=None,
        json_envelope=False,
        buffer_content=False,
        search_enabled=False,
        resend_rejected=False,
        before_submit=None,
    ):
        if before_submit is not None:
            await before_submit()
        self.prompts.append(prompt)
        self.submission = SubmissionState.SUBMITTED
        if self.failure == "early":
            raise GatewayError("authentication_required", "Login required.", 401)
        self.submission = SubmissionState.STREAMING
        yield "PO"
        if self.failure == "late":
            raise GatewayError("service_challenge", "Manual interaction required.")
        yield "NG"
        self.submission = SubmissionState.COMPLETED

    async def abort(self):
        self.aborted = True
        self.state = WorkerState.RECOVERING
        self.conversation_id = None


def fake_lifespan(settings, failure=None):
    @asynccontextmanager
    async def lifespan(app):
        pool, metrics = WorkerPool(), Metrics()
        for i in range(settings.browser_workers):
            pool.add(FakeWorker(str(i), failure))
        scheduler = EmbeddedScheduler(pool, settings)
        app.state.manager = SimpleNamespace(alive=True, error=None)
        app.state.pool, app.state.metrics, app.state.scheduler = pool, metrics, scheduler
        app.state.service = ChatService(settings, scheduler, ConversationStore(10), metrics)
        yield
        await app.state.service.shutdown()

    return lifespan
