from types import SimpleNamespace

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from scripts.benchmark import run, summarize
from tests.fakes import fake_lifespan


def test_percentiles_and_empty_samples():
    assert summarize([]) == {}
    assert summarize([10])["p99"] == 10
    summary = summarize([10, 20, 30])
    assert summary["median"] == 20
    assert summary["mean"] == 20
    assert summary["p90"] == 28


@pytest.mark.parametrize("stream", [False, True])
async def test_benchmark_counts_complete_answers_and_latency(monkeypatch, stream):
    settings = Settings(_env_file=None, browser_workers=2)
    app = create_app(settings, fake_lifespan(settings))
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "scripts.benchmark.httpx.AsyncClient",
        lambda **kwargs: real_client(transport=httpx.ASGITransport(app), **kwargs),
    )
    args = SimpleNamespace(
        concurrency=2,
        requests=4,
        timeout=2,
        stream=stream,
        conversations=False,
        prompt="PONG",
        url="http://fixture",
    )
    async with app.router.lifespan_context(app):
        result = await run(args)
    assert result["successful"] == 4 and result["failed"] == 0
    assert result["latencies_ms"]["total_ms"]["mean"] > 0
    assert bool(result["latencies_ms"]["ttfc_ms"]) == stream
