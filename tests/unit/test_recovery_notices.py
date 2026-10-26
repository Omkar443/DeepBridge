import httpx
import pytest

from app.browser.states import SubmissionState
from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.protocol.events import RetryNotice
from tests.fakes import fake_lifespan


@pytest.mark.parametrize("late_failure", [False, True])
async def test_managed_recovery_is_typed_separate_and_errors_never_end_successfully(late_failure):
    settings = Settings(_env_file=None, submission_interval_seconds=0, submission_burst_size=0)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(*args, **kwargs):
            worker.submission = SubmissionState.STREAMING
            yield RetryNotice(1, "network_wait_existing_response")
            if late_failure:
                raise GatewayError("service_challenge", "Manual verification is required.", 503)
            yield "Answer"
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/v1/chat/completions",
                json={"stream": True, "messages": [{"role": "user", "content": "Check"}]},
                headers={"x-deepbridge-session": "fixture"},
            )
            assert response.status_code == 200
            text = response.text
            assert '"object":"seekbridge.recovery"' in text
            assert '"reason":"network_wait_existing_response"' in text
            assert "reasoning_content" not in text
            assert ("[DONE]" in text) is not late_failure
            assert ("Manual verification is required." in text) is late_failure


async def test_budget_reports_safe_verification_state_without_page_content():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        app.state.manager.error = "service_challenge"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/internal/context-budget",
                json={"messages": [{"role": "user", "content": "Private fixture prompt"}]},
            )
            assert response.json()["recovery_reason"] == "waiting_verification"
            assert "Private fixture prompt" not in response.text
