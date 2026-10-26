import json

import pytest

from app.config import Settings
from tests.unit.test_browser_pipeline import page as _page

page = _page


def test_selector_profile_is_strict_and_explicit_settings_win(tmp_path):
    path = tmp_path / "ui.json"
    path.write_text(json.dumps({"schema_version": 1, "selectors": {"input_selector": "#chat"}}))
    assert Settings(_env_file=None, ui_selector_profile=path).input_selector == "#chat"
    assert (
        Settings(_env_file=None, ui_selector_profile=path, input_selector="#pin").input_selector
        == "#pin"
    )
    for selectors in ({"host": "evil"}, {"input_selector": ""}, {"input_selector": 123}):
        path.write_text(json.dumps({"schema_version": 1, "selectors": selectors}))
        with pytest.raises(ValueError):
            Settings(_env_file=None, ui_selector_profile=path)


def test_profile_blank_and_unreadable_values_are_safe(tmp_path):
    assert Settings(_env_file=None, ui_selector_profile="").ui_selector_profile is None
    for path in (tmp_path, tmp_path / "missing.json"):
        with pytest.raises(ValueError, match="readable JSON"):
            Settings(_env_file=None, ui_selector_profile=path)
    path = tmp_path / "bad.json"
    for raw in (b"x" * 32769, b"\xff", b"not-json", b'{"schema_version":true,"selectors":{}}'):
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            Settings(_env_file=None, ui_selector_profile=path)


@pytest.mark.browser
async def test_passive_diagnostics_and_relocated_input():
    from playwright.async_api import async_playwright

    from app.deepseek.adapter import DeepSeekUIAdapter
    from app.deepseek.diagnostics import inspect_ui
    from app.errors import GatewayError

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chromium")
        try:
            page = await browser.new_page()
            await page.set_content('<input id="composer"><div data-role="user">PRIVATE</div>')
            settings = Settings(_env_file=None, input_selector="#composer")
            adapter = DeepSeekUIAdapter(page, settings)
            await adapter.ensure_ready()
            assert await (await adapter.input()).count() == 1
            report = await inspect_ui(page, settings)
            assert report["state"] == "controls_detected"
            assert "PRIVATE" not in json.dumps(report)
            settings.assistant_selector = "body"
            assert (await inspect_ui(page, settings))["state"] == "unsafe_answer_selector"
            with pytest.raises(GatewayError, match="safety checks"):
                await adapter.fill_prompt("MUST NOT BE ENTERED")
            assert await page.locator("#composer").input_value() == ""
            settings.assistant_selector = "["
            assert (await inspect_ui(page, settings))["state"] == "invalid_selector"
            await page.set_content("<textarea></textarea><textarea></textarea>")
            settings.input_selector = "textarea"
            with pytest.raises(GatewayError, match="exactly one"):
                await adapter.input()
            assert not await page.locator("textarea").first.input_value()
        finally:
            await browser.close()


@pytest.mark.browser
async def test_diagnostic_routes_require_key_and_strip_page_supplied_fields(page):
    import httpx

    from app.deepseek.adapter import DeepSeekUIAdapter
    from app.main import create_app
    from tests.fakes import fake_lifespan

    settings = Settings(_env_file=None, local_api_key="FAKE-LOCAL-KEY")
    app = create_app(settings, fake_lifespan(settings))
    await page.evaluate("""() => {
        window.__gatewayObserver={status:()=>({active:false,content_chars:0,secret:'PRIVATE'})};
        window.__gatewayTranscriptScan={secret:'PRIVATE'};
        document.querySelector('#messages').innerHTML=
            '<div data-role="assistant" class="PRIVATE">PRIVATE</div>';
    }""")
    async with app.router.lifespan_context(app):
        worker = app.state.pool.workers[0]
        worker.page = page
        worker.adapter = DeepSeekUIAdapter(page, settings)
        from types import SimpleNamespace

        app.state.target_browser = SimpleNamespace(sessions={})
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            for route in ("/internal/diagnostics", "/internal/target-browser/diagnostics"):
                assert (await client.get(route)).status_code == 401
                response = await client.get(
                    route, headers={"Authorization": "Bearer FAKE-LOCAL-KEY"}
                )
                assert response.status_code == 200
                assert "PRIVATE" not in response.text
                assert response.json()["schema_version"] in (1, 2)
            assert worker.prompts == []
