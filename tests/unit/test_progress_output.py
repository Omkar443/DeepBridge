import json

import httpx

from app.browser.states import SubmissionState
from app.config import Settings
from app.main import create_app
from tests.fakes import fake_lifespan
from tests.unit.test_harness import BODY, VALID


async def test_harness_sse_delivers_progress_and_tool_call_together_without_losing_either():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    note = "The owner guard rejects this path. I am checking deployment counterevidence next."
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]

        async def generate(prompt, **kwargs):
            worker.submission = SubmissionState.STREAMING
            yield json.dumps({**VALID, "content": note})
            worker.submission = SubmissionState.COMPLETED

        worker.generate = generate
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post("/v1/chat/completions", json={**BODY, "stream": True})
        assert response.status_code == 200 and response.text.endswith("data: [DONE]\n\n")
        chunks = [
            json.loads(line[6:])["choices"][0]
            for line in response.text.splitlines()
            if line.startswith("data: {")
        ]
        assert "".join(chunk["delta"].get("content", "") for chunk in chunks) == note
        assert len([chunk for chunk in chunks if chunk["delta"].get("tool_calls")]) == 1
        assert chunks[-1]["finish_reason"] == "tool_calls"
