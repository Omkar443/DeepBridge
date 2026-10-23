from types import SimpleNamespace

import httpx
import pytest
from playwright.async_api import async_playwright

from app.config import Settings
from app.deepseek.adapter import DeepSeekUIAdapter
from app.errors import GatewayError
from app.main import create_app
from tests.fakes import fake_lifespan


@pytest.fixture
async def page():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        page = await browser.new_page()
        yield page
        await browser.close()


async def test_search_uses_owned_queue_and_actual_sources_with_auth_and_body_limits():
    settings = Settings(_env_file=None, local_api_key="TEST_LOCAL", max_request_bytes=1024)
    app = create_app(settings, fake_lifespan(settings))
    toggles = []

    async def toggle(value):
        toggles.append(value)

    async def sources():
        return [
            {"url": "https://example.com/a", "title": "A"},
            {"url": "https://example.com/b", "title": "B"},
        ]

    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        worker.adapter = SimpleNamespace(configure_search=toggle, search_sources=sources)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            assert (
                await client.post("/internal/web-search", json={"query": "source"})
            ).status_code == 401
            client.headers["Authorization"] = "Bearer TEST_LOCAL"
            response = await client.post(
                "/internal/web-search", json={"query": "source", "max_results": 1}
            )
            assert response.status_code == 200, response.text
            assert response.json()["sources"] == [{"url": "https://example.com/a", "title": "A"}]
            assert response.json()["content"] == "PONG"
            assert response.json()["truncated"] is True
            assert toggles == [True]
            assert app.state.scheduler.active == 0 and app.state.pool.available.qsize() == 1
            assert (
                await client.post("/internal/web-search", json={"query": "x" * 2000})
            ).status_code == 413
            assert len(worker.prompts) == 1


async def test_completed_search_missing_citations_fails_without_restarting_browser():
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))

    async def toggle(value):
        pass

    async def sources():
        raise GatewayError("website_search_sources_missing", "No native citations", 502)

    async with app.router.lifespan_context(app):
        app.state.pool.workers[0].adapter = SimpleNamespace(
            configure_search=toggle, search_sources=sources
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            assert (
                await client.post("/internal/web-search", json={"query": "fixture"})
            ).status_code == 502
            assert app.state.pool.available.qsize() == 1
            assert (
                await client.post(
                    "/v1/chat/completions",
                    json={"messages": [{"role": "user", "content": "Next chat"}]},
                )
            ).status_code == 200


@pytest.mark.browser
async def test_search_toggle_is_idempotent_and_normal_chat_can_disable_it(page):
    await page.set_content(
        """<button aria-pressed="false" onclick="this.setAttribute('aria-pressed',
        this.getAttribute('aria-pressed')==='true'?'false':'true')">Search</button>"""
    )
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None))
    await adapter.configure_search(True)
    await adapter.configure_search(True)
    assert await page.locator("button").get_attribute("aria-pressed") == "true"
    await adapter.configure_search(False)
    assert await page.locator("button").get_attribute("aria-pressed") == "false"


@pytest.mark.browser
async def test_sources_require_native_citation_provenance_and_isolate_current_response(page):
    await page.set_content("""<div data-role="assistant"><a data-citation href="https://old.example">Old</a></div>
    <div data-role="assistant"><a href="https://invented.example">Model prose link</a>
    <div data-role="search-results"><a href="https://source.example/original">Native source</a>
    <a href="javascript:alert(1)">Unsafe</a><a href="https://user:secret@source.example">Credentials</a></div></div>""")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None))
    assert await adapter.search_sources() == [
        {"url": "https://source.example/original", "title": "Native source"}
    ]
    await page.set_content(
        '<div data-role="assistant"><a href="https://invented.example">No native source</a></div>'
    )
    with pytest.raises(GatewayError, match="observable native source"):
        await adapter.search_sources()


@pytest.mark.browser
async def test_native_citation_hover_captures_reused_popover_and_ignores_other_links(page):
    await page.set_content("""<div data-role="assistant">
      <a href="https://invented.example">Model prose</a>
      <span class="ds-markdown-cite" onmouseover="showSource(1)">1</span>
      <span class="ds-markdown-cite" onmouseover="showSource(2)">2</span>
      <span class="ds-markdown-cite" onmouseover="showSource(1)">1</span>
    </div><div class="ds-tooltip" style="display:none"><a></a></div><script>
      let calls = 0;
      function showSource(id) {
        calls++;
        const panel = document.querySelector('.ds-tooltip');
        panel.style.display = 'block';
        panel.firstChild.href = 'https://source.example/' + id;
        panel.firstChild.textContent = 'Native ' + id;
        document.body.insertAdjacentHTML('beforeend',
          '<a href="https://unrelated.example">Background navigation</a>');
      }
    </script>""")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None))
    assert await adapter.search_sources() == [
        {"url": "https://source.example/1", "title": "Native 1"},
        {"url": "https://source.example/2", "title": "Native 2"},
    ]
    assert await page.evaluate("calls") == 2
