import json
from types import SimpleNamespace

import httpx

from app.config import Settings
from app.main import create_app
from app.operations import Activity
from tests.fakes import fake_lifespan


def test_activity_is_bounded_and_restores_crashed_requests_without_payloads(tmp_path):
    path = tmp_path / "activity.json"
    activity = Activity(path, clock=lambda: 100)
    trace = activity.begin(
        "synthetic",
        {
            b"x-deepbridge-trace": b"a" * 32,
            b"x-deepbridge-session": b"PRIVATE_SESSION",
            b"authorization": b"PRIVATE_KEY",
        },
    )
    activity.bind("synthetic", {"worker_id": "worker-1", "prompt": "PRIVATE_PROMPT"})
    assert trace == "a" * 32
    saved = path.read_text()
    assert all(
        secret not in saved for secret in ("PRIVATE_SESSION", "PRIVATE_KEY", "PRIVATE_PROMPT")
    )
    restored = Activity(path, clock=lambda: 120)
    assert restored.rows["synthetic"]["state"] == "interrupted"
    for i in range(150):
        activity.begin(str(i), {})
        activity.finish(str(i), 200)
    assert len(activity.rows) <= 100


async def test_activity_tracks_actual_http_lifecycle_and_trace_header():
    settings = Settings(_env_file=None, local_api_key="synthetic")
    app = create_app(settings, lifespan=fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"Authorization": "Bearer synthetic"},
        ) as client:
            response = await client.post(
                "/v1/chat/completions",
                headers={"x-deepbridge-trace": "b" * 32},
                json={"messages": [{"role": "user", "content": "PRIVATE_PROMPT"}]},
            )
            assert response.status_code == 200
            assert response.headers["x-deepbridge-trace"] == "b" * 32
            status = (await client.get("/internal/operations/status")).json()
            assert status["requests"][-1]["state"] == "completed"
            assert status["requests"][-1]["trace_id"] == "b" * 32
            assert "PRIVATE_PROMPT" not in json.dumps(status)


def test_invalid_trace_is_replaced_and_missing_runtime_is_unknown():
    activity = Activity()
    trace = activity.begin("synthetic", {b"x-deepbridge-trace": b"untrusted data"})
    assert len(trace) == 32 and trace != "untrusted data"
    snapshot = activity.snapshot(SimpleNamespace(state=SimpleNamespace()))
    assert snapshot["active_workers"] is None
    assert snapshot["provider_state"] == "unavailable"
