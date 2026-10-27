import asyncio
import json

import pytest
from playwright.async_api import async_playwright

from app.browser.manager import BrowserManager
from app.browser.pool import WorkerPool
from app.browser.worker import BrowserWorker
from app.cli.login import manual_login
from app.config import Settings
from app.deepseek.adapter import DeepSeekUIAdapter
from app.deepseek.challenges import check_controls
from app.deepseek.observer import ResponseObserver
from app.errors import GatewayError
from app.observability.metrics import Metrics
from app.protocol.events import ReasoningDelta

HTML = """<!doctype html><html><body>
<button class="ds-toggle-button" aria-pressed="true" onclick="this.setAttribute('aria-pressed',
  this.getAttribute('aria-pressed')==='true'?'false':'true')">DeepThink</button>
<button aria-label="New chat"
  onclick="document.querySelector('#messages').innerHTML=''">New chat</button>
<textarea></textarea>
<button aria-label="Send" id="send" onclick="start()">Send</button>
<button aria-label="Stop" id="stop" style="display:none" onclick="finish()">Stop</button>
<div id="messages"></div>
<script>
function start() {
  document.querySelector('#send').disabled=true;
  document.querySelector('#stop').style.display='block';
  document.querySelector('#messages').innerHTML='<div data-role="assistant">P</div>';
}
function finish() {
  document.querySelector('[data-role="assistant"]').textContent='PONG';
  document.querySelector('#send').disabled=false;
  document.querySelector('#stop').style.display='none';
}
</script></body></html>"""

# Functional deadline, not a latency assertion. CI/WSL startup can be slow.
UI_TEST_TIMEOUT = 15


@pytest.mark.browser
async def test_large_input_is_filled_before_observation_and_fast_reply_is_captured(
    page, monkeypatch
):
    await page.evaluate(
        """() => { window.start = () => {
          document.querySelector('#stop').style.display='block';
          document.querySelector('#send').disabled=true;
          document.querySelector('#messages').innerHTML='<div data-role=assistant>PONG</div>';
          setTimeout(finish, 100);
        }; }"""
    )
    worker = BrowserWorker("order", page, Settings(_env_file=None, response_stable_ms=5))
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    events = []
    fill, observe, send = (
        worker.adapter.fill_prompt,
        worker.adapter.observer.start,
        worker.adapter.send_prompt,
    )

    async def filled(prompt):
        events.append("fill")
        await fill(prompt)

    async def observed(**kwargs):
        events.append("observe")
        assert await page.locator("textarea").input_value() == "COMPLETE_INPUT" * 6000
        await observe(**kwargs)

    async def sent():
        events.append("send")
        await send()

    monkeypatch.setattr(worker.adapter, "fill_prompt", filled)
    monkeypatch.setattr(worker.adapter.observer, "start", observed)
    monkeypatch.setattr(worker.adapter, "send_prompt", sent)
    pieces = [piece async for piece in worker.generate("COMPLETE_INPUT" * 6000)]
    assert "".join(pieces) == "PONG"
    assert events == ["fill", "observe", "send"]


@pytest.mark.browser
async def test_submitted_user_anchor_survives_panel_unmounting_and_old_answer_remount(page):
    await page.locator("#messages").evaluate("""el => el.innerHTML =
      '<div data-role="assistant">OLD ANSWER ONE</div>'+
      '<div data-role="reasoning">OLD THOUGHT ONE</div>'+
      '<div data-role="assistant">OLD ANSWER TWO</div>'+
      '<div data-role="reasoning">OLD THOUGHT TWO</div>'""")
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=5))
    await observer.bind()
    await observer.start(submitted_prompt="NEW EXACT PROMPT")
    await page.evaluate("""() => {
      document.querySelector('#messages').innerHTML =
        '<div data-role="assistant">REMOUNTED OLD ANSWER</div>'+
        '<div class="ds-message" data-role="user">NEW EXACT PROMPT</div>'+
        '<div data-role="reasoning">Fresh actual thinking</div>'+
        '<div data-role="assistant">PONG</div>';
      document.querySelector('#stop').style.display='block';
    }""")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    if not event["text"]:
        event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["text"] == "PONG" and event["reasoning"] == "Fresh actual thinking"
    status = await page.evaluate("window.__gatewayObserver.status()")
    assert status["has_user_anchor"]
    assert status["assistant_candidates"] == status["assistant_baseline"]
    await observer.close()


@pytest.mark.browser
async def test_large_prompt_fill_budget_is_independent_of_small_action_timeout(page):
    page.set_default_timeout(500)
    await page.evaluate("""() => {
      const input = document.querySelector('textarea');
      input.readOnly = true;
      setTimeout(() => input.readOnly = false, 1000);
    }""")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None, prompt_fill_timeout_seconds=5))
    await adapter.submit_prompt("Synthetic large input " * 4000)
    assert adapter.submission_stage == "submitted"
    assert await page.locator('[data-role="assistant"]').count() == 1


@pytest.mark.browser
async def test_large_textarea_entry_preserves_complete_unicode_and_input_event(page):
    await page.evaluate("""() => {
      window.inputEvents = 0;
      document.querySelector('textarea').addEventListener('input', () => inputEvents++);
    }""")
    prompt = ("Exact source α 🙂 漢字\n" * 15000) + "FINAL_EVIDENCE_MARKER"
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None, prompt_fill_timeout_seconds=5))
    await adapter.fill_prompt(prompt)
    assert await page.locator("textarea").input_value() == prompt
    assert await page.evaluate("window.inputEvents") == 1
    assert adapter.submission_stage == "filled"
    assert await page.locator('[data-role="assistant"]').count() == 0


@pytest.mark.browser
async def test_clipped_editor_never_submits_a_partial_prompt(page):
    await page.evaluate("""() => {
      const editor = document.querySelector('textarea');
      editor.addEventListener('input', () => {
        setTimeout(() => editor.value = editor.value.slice(0,100), 10);
      });
    }""")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None, prompt_fill_timeout_seconds=5))
    with pytest.raises(GatewayError) as caught:
        await adapter.submit_prompt("PRIVATE_FULL_SOURCE\n" * 15000)
    assert caught.value.kind == "prompt_input_mismatch"
    assert "PRIVATE_FULL_SOURCE" not in caught.value.message
    assert adapter.submission_stage == "fill"
    assert await page.locator('[data-role="assistant"]').count() == 0


@pytest.mark.browser
@pytest.mark.parametrize("search", [False, True])
async def test_prompt_entry_recovers_once_before_send_and_keeps_search_mode(page, search):
    loads = 0
    body = HTML.replace("<textarea>", "<textarea id='composer'>").replace(
        '<div id="messages">',
        '<button aria-pressed="false" onclick="this.setAttribute(\'aria-pressed\', '
        "this.getAttribute('aria-pressed')==='true'?'false':'true')\">"
        'Search</button><div id="messages">',
    )

    async def routed(route):
        nonlocal loads
        loads += 1
        await route.fulfill(body=body)

    await page.route("https://chat.deepseek.com/**", routed)
    await page.goto("https://chat.deepseek.com/a/retained-chat")
    settings = Settings(
        _env_file=None,
        prompt_fill_timeout_seconds=0.3,
        response_stable_ms=5,
        response_completion_confirm_ms=250,
    )
    worker = BrowserWorker("entry-recovery", page, settings)
    await worker.adapter.observer.bind()
    await worker.prepare(None, True)
    await worker.adapter.configure_search(search)
    await page.evaluate("document.querySelector('textarea').readOnly=true")
    await page.add_init_script("setTimeout(() => { if (window.finish) finish(); }, 700)")
    pieces = [
        item async for item in worker.generate("Exact retained source", search_enabled=search)
    ]
    assert "".join(pieces) == "PONG"
    assert loads == 2
    assert page.url == "https://chat.deepseek.com/a/retained-chat"
    assert worker.timings["prompt_entry_recovery"] == "reload_before_send"
    assert (
        await page.get_by_role("button", name="Search", exact=True).get_attribute("aria-pressed")
        == str(search).lower()
    )


@pytest.mark.browser
async def test_persistent_entry_failure_stops_after_one_reload_without_send(page):
    loads = 0

    async def routed(route):
        nonlocal loads
        loads += 1
        await route.fulfill(
            body=HTML
            + "<script>document.querySelector('textarea').addEventListener('input', "
            + "event => setTimeout(() => event.target.value = 'clipped', 10));</script>"
        )

    await page.route("https://chat.deepseek.com/**", routed)
    await page.goto("https://chat.deepseek.com/a/retained-chat")
    worker = BrowserWorker(
        "entry-bounded", page, Settings(_env_file=None, prompt_fill_timeout_seconds=0.2)
    )
    await worker.adapter.observer.bind()
    await worker.prepare(None, True)
    with pytest.raises(GatewayError) as caught:
        _ = [item async for item in worker.generate("PRIVATE_UNSUBMITTED_SOURCE")]
    assert caught.value.kind == "prompt_input_mismatch"
    assert "PRIVATE_UNSUBMITTED_SOURCE" not in caught.value.message
    assert loads == 2
    assert worker.submission.value == "pre_submit"
    assert await page.locator('[data-role="assistant"]').count() == 0


@pytest.mark.browser
@pytest.mark.parametrize("phase", ["fill", "send"])
async def test_submission_timeout_identifies_phase_without_exposing_prompt(page, phase):
    if phase == "fill":
        await page.evaluate("document.querySelector('textarea').readOnly = true")
    else:
        await page.evaluate("document.querySelector('#send').disabled = true")
    page.set_default_timeout(200)
    # In the send case, give normal prompt entry enough time to settle so a
    # loaded renderer cannot fail the wrong phase before the disabled Send test.
    adapter = DeepSeekUIAdapter(
        page,
        Settings(
            _env_file=None,
            network_retry_delay_seconds=0,
            prompt_fill_timeout_seconds=0.2 if phase == "fill" else 2,
        ),
    )
    with pytest.raises(GatewayError) as caught:
        await adapter.submit_prompt("PRIVATE_PROMPT_CONTENT")
    assert caught.value.kind == (
        "prompt_fill_timeout" if phase == "fill" else "prompt_send_not_dispatched"
    )
    assert "PRIVATE_PROMPT_CONTENT" not in caught.value.message
    assert adapter.submission_stage == (phase if phase == "fill" else "send_pending")
    assert await page.locator('[data-role="assistant"]').count() == 0


@pytest.mark.browser
async def test_buffered_envelope_survives_renderer_rewrites_and_tracks_progress(page):
    settings = Settings(
        _env_file=None,
        response_stable_ms=5,
        response_completion_confirm_ms=250,
        first_content_timeout_seconds=0.8,
        generation_idle_timeout_seconds=0.8,
    )
    worker = BrowserWorker("buffered", page, settings)
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    source = worker.generate("test", json_envelope=True)
    pending = asyncio.create_task(anext(source))
    try:
        await page.locator('[data-role="assistant"]').wait_for(timeout=UI_TEST_TIMEOUT * 1000)
        # No answer is released while the Markdown renderer replaces its nodes.
        for index in range(5):
            await page.evaluate(
                "text => document.querySelector('[data-role=assistant]').textContent=text",
                f"renderer revision {index}",
            )
            await asyncio.sleep(0.25)
            assert not pending.done()
        await page.evaluate("""() => {
          document.querySelector('[data-role=assistant]').innerHTML=
            '<pre><code>{"content":"PONG","tool_calls":[]}</code></pre>';
          document.querySelector('#send').disabled=false;
          document.querySelector('#stop').style.display='none';
        }""")
        assert await asyncio.wait_for(pending, UI_TEST_TIMEOUT) == (
            '{"content":"PONG","tool_calls":[]}'
        )
        with pytest.raises(StopAsyncIteration):
            await anext(source)
        assert worker.submission.value == "completed"
    finally:
        if not pending.done():
            pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
        await source.aclose()


@pytest.mark.browser
async def test_rewritten_thinking_preserves_real_prefix_and_completes_answer(page):
    await page.evaluate("""() => { window.start = () => {
      document.querySelector('#send').disabled=true;
      document.querySelector('#stop').style.display='block';
      document.querySelector('#messages').innerHTML=
        '<div data-role="reasoning">Original thought.</div>';
    }}""")
    worker = BrowserWorker("rewrite", page, Settings(_env_file=None, response_stable_ms=5))
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    source = worker.generate("test")
    try:
        assert await anext(source) == ReasoningDelta("Original thought.")
        pending = asyncio.create_task(anext(source))
        await page.evaluate("""() => {
          document.querySelector('[data-role=reasoning]').textContent='Replaced thought.';
        }""")
        await asyncio.sleep(0.05)
        await page.evaluate("""() => {
          document.querySelector('#messages').insertAdjacentHTML(
            'beforeend', '<div data-role="assistant">PONG</div>');
          document.querySelector('#send').disabled=false;
          document.querySelector('#stop').style.display='none';
        }""")
        assert await asyncio.wait_for(pending, UI_TEST_TIMEOUT) == "PONG"
        with pytest.raises(StopAsyncIteration):
            await anext(source)
        assert worker.timings["reasoning_rewritten"] == 1
    finally:
        await source.aclose()


@pytest.fixture
async def page():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        page = await browser.new_page()
        await page.set_content(HTML)
        try:
            yield page
        finally:
            await browser.close()


@pytest.mark.browser
async def test_buffered_website_search_survives_native_status_and_citation_rewrites(page):
    await page.evaluate("""() => { window.start = () => {
      document.querySelector('#send').disabled = true;
      document.querySelector('#stop').style.display = 'block';
      document.querySelector('#messages').innerHTML = '<div data-role="assistant">Searching</div>';
      setTimeout(() => document.querySelector('[data-role="assistant"]').textContent =
        'A provisional answer', 50);
      setTimeout(finish, 150);
    }}""")
    worker = BrowserWorker("search-buffer", page, Settings(_env_file=None, response_stable_ms=5))
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    output = []
    async for delta in worker.generate("Synthetic search", buffer_content=True):
        if isinstance(delta, str):
            output.append(delta)
    assert output == ["PONG"]


@pytest.mark.browser
async def test_real_browser_first_delta_and_completion(page):
    settings = Settings(_env_file=None, response_stable_ms=5)
    worker = BrowserWorker("one", page, settings)
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    source = worker.generate("Reply only with PONG")
    try:
        assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == "P"
        await page.evaluate("finish()")
        assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == "ONG"
        with pytest.raises(StopAsyncIteration):
            await anext(source)
        assert worker.timings["ttfc_ms"] >= 0
        assert worker.timings["generation_ms"] >= worker.timings["ttfc_ms"]
    finally:
        await source.aclose()


@pytest.mark.browser
async def test_thinking_precedes_answer_and_counts_as_first_activity(page):
    await page.evaluate("""() => { window.start = () => {
      document.querySelector('#send').disabled=true;
      document.querySelector('#stop').style.display='block';
      document.querySelector('#messages').innerHTML=
        '<div class="ds-think-content"><div class="ds-markdown">Consider</div></div>';
    }}""")
    settings = Settings(
        _env_file=None,
        response_stable_ms=5,
        first_content_timeout_seconds=0.5,
        generation_idle_timeout_seconds=5,
    )
    worker = BrowserWorker("thinking", page, settings)
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    source = worker.generate("test")
    try:
        assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == ReasoningDelta("Consider")
        await asyncio.sleep(0.6)  # Thinking already started; the first-content deadline is past.
        await page.evaluate("""() => {
          document.querySelector('.ds-think-content .ds-markdown').firstChild.data += ' the result';
        }""")
        assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == ReasoningDelta(
            " the result"
        )
        await page.evaluate("""() => {
          document.querySelector('.ds-think-content').style.display='none';
          document.querySelector('#messages').insertAdjacentHTML('beforeend',
            '<div data-role="assistant">P</div>');
        }""")
        assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == "P"
        await page.evaluate("finish()")
        assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == "ONG"
        with pytest.raises(StopAsyncIteration):
            await anext(source)
        assert worker.timings["ttfr_ms"] < worker.timings["ttfc_ms"]
    finally:
        await source.aclose()


@pytest.mark.browser
async def test_reasoning_baseline_isolation_and_coalesced_final_snapshot(page):
    await page.evaluate("""() => {
      document.querySelector('#messages').innerHTML =
        '<div data-role="reasoning">OLD PRIVATE THINKING</div>' +
        '<div data-role="user">USER TEXT</div>';
    }""")
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
    await observer.bind()
    await observer.start()
    await page.evaluate("""() => {
      document.querySelector('[data-role="reasoning"]').textContent += ' CHANGED';
      document.querySelector('#messages').insertAdjacentHTML('beforeend',
        '<div data-role="reasoning">Fresh thinking</div><div data-role="assistant">PONG</div>');
      document.querySelector('#stop').style.display='block';
    }""")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    if not event["text"]:
        event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["reasoning"] == "Fresh thinking" and event["text"] == "PONG"
    await page.evaluate("finish()")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    if event["type"] != "done":
        event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["type"] == "done" and event["reasoning"] == "Fresh thinking"
    assert event["text"] == "PONG" and observer.queue.maxsize == 1
    await observer.close()


@pytest.mark.browser
async def test_reasoning_bound_and_ambiguous_answer_isolation(page):
    observer = ResponseObserver(page, Settings(_env_file=None, max_reasoning_chars=5))
    await observer.bind()
    await observer.start()
    await page.evaluate("""() => {
      document.querySelector('#messages').innerHTML =
        '<div data-role="assistant"><div data-role="reasoning">123456</div></div>';
    }""")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["type"] == "error" and event["error"] == "response_too_large"
    assert event["text"] == ""
    await observer.close()


@pytest.mark.browser
@pytest.mark.parametrize("enabled", [True, False])
async def test_deepthink_toggle_is_stateful_and_idempotent(page, enabled):
    await page.evaluate("""() => {
      document.querySelector('.ds-toggle-button').remove();
      window.toggleClicks = 0;
      document.body.insertAdjacentHTML('beforeend',
        '<div class="ds-toggle-button" aria-pressed="false" tabindex="0">DeepThink</div>');
      const toggle = document.querySelector('.ds-toggle-button');
      toggle.onclick = () => {
        window.toggleClicks++;
        const state = toggle.getAttribute('aria-pressed') === 'true' ? 'false' : 'true';
        toggle.setAttribute('aria-pressed', state);
      };
    }""")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None, deepthink_enabled=enabled))
    await adapter.configure_thinking()
    await adapter.configure_thinking()
    assert (
        await page.locator(".ds-toggle-button").get_attribute("aria-pressed")
        == str(enabled).lower()
    )
    assert await page.evaluate("toggleClicks") == int(enabled)


@pytest.mark.browser
async def test_thinking_cannot_keep_a_stalled_generation_alive(page):
    await page.evaluate("""() => { window.start = () => {
      document.querySelector('#stop').style.display='block';
      document.querySelector('#messages').innerHTML='<div data-role="reasoning">Thinking</div>';
    }}""")
    worker = BrowserWorker(
        "stalled",
        page,
        Settings(
            _env_file=None,
            generation_idle_timeout_seconds=0.1,
            generation_timeout_seconds=5,
            network_response_grace_seconds=0,
        ),
    )
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    source = worker.generate("test")
    try:
        assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == ReasoningDelta("Thinking")
        with pytest.raises(GatewayError) as error:
            await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT)
        assert error.value.kind == "generation_idle_timeout"
    finally:
        await source.aclose()


@pytest.mark.browser
async def test_replaced_node_and_slow_consumer_coalescing(page):
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=5))
    await observer.bind()
    await observer.start()
    await page.evaluate("start()")
    first = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert first["text"] == "P"
    await page.evaluate("""() => {
      const old = document.querySelector('[data-role="assistant"]');
      const replacement = old.cloneNode(true); replacement.textContent='PON';
      old.replaceWith(replacement);
    }""")
    middle = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert middle["text"] == "PON"
    await page.evaluate("finish()")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    if event["type"] != "done":
        event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["type"] == "done" and event["text"] == "PONG"
    assert observer.queue.maxsize == 1
    await observer.close()


@pytest.mark.browser
async def test_no_completion_when_ui_still_busy(page):
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
    await observer.bind()
    await observer.start()
    await page.evaluate("start()")
    assert (await observer.queue.get())["type"] == "text"
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(observer.queue.get(), 0.03)
    await observer.close()


@pytest.mark.browser
async def test_streaming_json_copy_toolbar_is_never_a_completion_signal(page):
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=5))
    await observer.bind()
    await observer.start(json_envelope=True, buffer_content=True)
    await page.evaluate("""() => {
      document.querySelector('#messages').innerHTML=
        '<div data-role="assistant"><button>Copy</button><pre>{"content":"partial</pre></div>';
    }""")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["type"] == "text" and event["text"] == ""
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(observer.queue.get(), 0.1)
    # Even a disabled code-copy control must not finish an unobserved generation.
    await page.evaluate("document.querySelector('#stop').style.display='block'")
    await asyncio.sleep(0.03)
    await page.evaluate("""() => {
      document.querySelector('[data-role=assistant] pre').textContent=
        '{"content":"PONG","tool_calls":[]}';
      document.querySelector('#stop').style.display='none';
    }""")
    while True:
        event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
        if event["type"] == "done":
            break
    assert event["text"] == '{"content":"PONG","tool_calls":[]}'
    await observer.close()


@pytest.mark.browser
async def test_icon_only_composer_completion_with_empty_disabled_input(page):
    await page.set_content("""<textarea></textarea>
      <div class="ds-markdown">User PONG must not be streamed</div>
      <div role="button" class="ds-button--circle">
        <svg><path d="M2 4.88 square"></path></svg></div>""")
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
    await observer.bind()
    await observer.start()
    await page.evaluate("""() => {
      const answer = document.createElement('div');
      answer.className='ds-assistant-message-main-content'; answer.innerText='P';
      document.body.append(answer);
    }""")
    assert (await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT))["text"] == "P"
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(observer.queue.get(), 0.03)
    await page.evaluate("""() => {
      document.querySelector('.ds-assistant-message-main-content').innerText='PONG';
      const composer=document.querySelector('[role="button"]');
      composer.classList.add('ds-button--disabled');
      composer.querySelector('path').setAttribute('d', 'M8.3125 arrow');
    }""")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    if event["type"] != "done":
        event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["type"] == "done" and event["text"] == "PONG"
    await observer.close()


@pytest.mark.browser
@pytest.mark.parametrize(
    "markup,kind",
    [
        ('<input type="password">', "authentication_required"),
        ('<div role="alert">Too many requests</div>', "rate_limited"),
        ('<div role="alert">Concurrent generations not allowed</div>', "concurrency_limited"),
        ('<div id="captcha">Verify you are human</div>', "service_challenge"),
    ],
)
async def test_visible_service_controls(page, markup, kind):
    await page.set_content(markup)
    with pytest.raises(GatewayError) as exc:
        await check_controls(page)
    assert exc.value.kind == kind


@pytest.mark.browser
async def test_prompt_text_does_not_trigger_rate_limit(page):
    await page.set_content(
        '<div data-role="assistant">Explain rate limits and login security</div>'
    )
    await check_controls(page)


@pytest.mark.browser
async def test_cloudfront_navigation_denial_is_precise_and_not_prompt_text(page):
    await page.route(
        "https://chat.deepseek.com/",
        lambda route: route.fulfill(
            status=403,
            content_type="text/html",
            body=(
                "<h1>403 ERROR</h1><p>Request blocked.</p>"
                "<p>Generated by cloudfront (CloudFront)</p>"
            ),
        ),
    )
    with pytest.raises(GatewayError) as error:
        await DeepSeekUIAdapter(page, Settings(_env_file=None)).initialize()
    assert error.value.kind == "upstream_access_denied"
    assert error.value.status == 503
    with pytest.raises(GatewayError, match="CloudFront"):
        await check_controls(page, wait_ms=10000)
    # Website errors mentioned inside an ordinary answer must not trigger a block.
    await page.set_content(
        '<textarea></textarea><div data-role="assistant">'
        "<h1>403 ERROR</h1>Generated by cloudfront (CloudFront)</div>"
    )
    await check_controls(page, wait_ms=1000)


@pytest.mark.browser
async def test_readiness_survives_normal_interstitial_navigation_without_reload(page):
    await page.route(
        "https://fixture.test/ready",
        lambda route: route.fulfill(content_type="text/html", body="<textarea></textarea>"),
    )
    await page.set_content("<html><body>Loading normal page</body></html>")
    pending = asyncio.create_task(check_controls(page, wait_ms=10000))
    await page.evaluate("location.href='https://fixture.test/ready'")
    await asyncio.wait_for(pending, UI_TEST_TIMEOUT)


@pytest.mark.browser
async def test_readiness_waits_for_dom_event_and_detects_control_during_wait(page):
    await page.set_content('<div id="root"></div>')
    pending = asyncio.create_task(check_controls(page, wait_ms=10000))
    # evaluate runs after the pending readiness call has installed its observer.
    await page.evaluate("document.querySelector('#root').innerHTML='<textarea></textarea>'")
    await asyncio.wait_for(pending, UI_TEST_TIMEOUT)
    await page.set_content('<div id="root"></div>')
    pending = asyncio.create_task(check_controls(page, wait_ms=10000))
    await page.evaluate(
        "document.querySelector('#root').innerHTML='<div role=alert>Too many requests</div>'"
    )
    with pytest.raises(GatewayError) as error:
        await asyncio.wait_for(pending, UI_TEST_TIMEOUT)
    assert error.value.kind == "rate_limited"


@pytest.mark.browser
async def test_oversized_snapshot_is_rejected_inside_browser(page):
    observer = ResponseObserver(page, Settings(_env_file=None, max_response_chars=2))
    await observer.bind()
    await observer.start()
    await page.evaluate(
        "start(); document.querySelector('[data-role=assistant]').textContent='SECRET' "
    )
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["type"] == "error" and event["error"] == "response_too_large"
    assert event["text"] == ""
    await observer.close()


@pytest.mark.browser
async def test_invisible_zero_size_and_hidden_service_elements_do_not_block(page):
    await page.evaluate("""() => {
      const zero=document.createElement('div'); zero.id='captcha';
      zero.style.cssText='width:0;height:0;overflow:hidden'; document.body.append(zero);
      const hidden=document.createElement('input'); hidden.type='password';
      hidden.style.visibility='hidden'; document.body.append(hidden);
    }""")
    await check_controls(page, wait_ms=1000)
    observer = ResponseObserver(page, Settings(_env_file=None))
    await observer.bind()
    await observer.start()
    await page.evaluate("start()")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["type"] == "text"
    await observer.close()


@pytest.mark.browser
async def test_first_content_timeout(page):
    await page.evaluate("window.start = () => {}")
    worker = BrowserWorker(
        "one",
        page,
        Settings(
            _env_file=None,
            first_content_timeout_seconds=0.02,
            generation_timeout_seconds=1,
            network_response_grace_seconds=0,
        ),
    )
    await worker.adapter.observer.bind()
    with pytest.raises(GatewayError) as exc:
        async for _ in worker.generate("test"):
            pass
    assert exc.value.kind == "first_content_timeout"


@pytest.mark.browser
@pytest.mark.parametrize("unready", [False, True])
async def test_normal_verification_resolution_wakes_readiness_without_navigation(
    page, unready, monkeypatch
):
    from app.deepseek.network import navigate

    async def fixture_navigation(page, settings, url, **kwargs):
        # Exercise a short DOM readiness deadline after successful navigation.
        # A 50ms network deadline can fail first on a loaded Windows runner and
        # correctly produces network_unavailable instead of ui_not_ready.
        navigation_settings = settings.model_copy(
            update={"page_ready_timeout_seconds": UI_TEST_TIMEOUT}
        )
        return await navigate(page, navigation_settings, url, **kwargs)

    monkeypatch.setattr("app.deepseek.adapter.navigate", fixture_navigation)
    settings = Settings(
        _env_file=None,
        watchdog_interval_seconds=3600,
        network_recovery_attempts=0,
        page_ready_timeout_seconds=0.05 if unready else 20,
    )
    pool, metrics = WorkerPool(), Metrics()
    manager = BrowserManager(settings, pool, metrics)
    manager.context = page.context
    manager.bootstrap_page = page
    manager.alive = True
    await page.route(
        "https://chat.deepseek.com/",
        lambda route: route.fulfill(
            content_type="text/html",
            body="<div>Loading</div>"
            if unready
            else '<textarea></textarea><div id="captcha">Verify you are human</div>',
        ),
    )
    worker = await manager.make_worker("one")
    pool.add(worker)
    assert worker.block_reason == ("ui_not_ready" if unready else "service_challenge")
    assert pool.available.empty()
    if unready:
        settings.page_ready_timeout_seconds = 2
    task = asyncio.create_task(manager.watchdog())
    try:
        await page.evaluate(
            """unready => {
          if (unready) document.body.innerHTML='<textarea></textarea>';
          else document.querySelector('#captcha').remove();
        }""",
            unready,
        )
        pool.recovery_needed.set()
        recovered = await asyncio.wait_for(pool.available.get(), UI_TEST_TIMEOUT)
        assert recovered is worker and recovered.page is page
        assert worker.block_reason is None and metrics.restarts == 0
        assert not page.is_closed()
    finally:
        manager.stopping.set()
        await task


@pytest.mark.browser
async def test_unclassified_missing_input_refreshes_same_page_once(page):
    settings = Settings(
        _env_file=None,
        watchdog_interval_seconds=3600,
        page_ready_timeout_seconds=1,
        network_recovery_attempts=0,
    )
    pool, metrics = WorkerPool(), Metrics()
    manager = BrowserManager(settings, pool, metrics)
    manager.context = page.context
    manager.bootstrap_page = page
    manager.alive = True
    visits = 0

    async def target(route):
        nonlocal visits
        visits += 1
        await route.fulfill(
            content_type="text/html",
            body="<div>Loading</div>" if visits == 1 else "<textarea></textarea>",
        )

    await page.route("https://chat.deepseek.com/", target)
    worker = await manager.make_worker("one")
    pool.add(worker)
    assert worker.block_reason == "ui_not_ready"
    task = asyncio.create_task(manager.watchdog())
    try:
        pool.recovery_needed.set()
        recovered = await asyncio.wait_for(pool.available.get(), UI_TEST_TIMEOUT)
        assert recovered is worker and visits == 2 and metrics.restarts == 0
        assert worker.block_reason is None
    finally:
        manager.stopping.set()
        await task


@pytest.mark.browser
async def test_missing_input_during_preparation_is_held_for_same_page_recovery(page):
    worker = BrowserWorker(
        "preparation-input",
        page,
        Settings(_env_file=None, page_ready_timeout_seconds=0.05),
    )
    await page.locator("textarea").evaluate("el => el.remove()")
    with pytest.raises(GatewayError) as error:
        await worker.prepare(None, False)
    assert error.value.kind == "ui_not_ready"
    assert worker.block_reason == "ui_not_ready"


@pytest.mark.browser
async def test_tool_json_preserves_code_escapes_and_excludes_toolbar_captions(page):
    raw = json.dumps(
        {
            "content": None,
            "tool_calls": [
                {
                    "name": "write",
                    "arguments": {
                        "path": "C:\\project\\module.py",
                        "content": 'print("hello")\nassert 1 < 2\n',
                    },
                }
            ],
        }
    )
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
    await observer.bind()
    await observer.start(json_envelope=True)
    await page.evaluate(
        """raw => {
      start();
      const answer=document.querySelector('[data-role=assistant]');
      answer.innerHTML='<div>json <button>Copy code</button></div><pre><code>'+
        '<span></span><span></span></code></pre>';
      const spans=answer.querySelectorAll('code span');
      spans[0].textContent=raw.slice(0,30); spans[1].textContent=raw.slice(30);
    }""",
        raw,
    )
    first = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert first["text"] == raw
    await page.evaluate("""() => {
      document.querySelector('#stop').style.display='none';
      document.querySelector('#send').disabled=false;
    }""")
    final = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert final["type"] == "done" and final["text"] == raw
    assert (
        json.loads(final["text"])["tool_calls"][0]["arguments"]["path"] == "C:\\project\\module.py"
    )
    await observer.close()


@pytest.mark.browser
async def test_manual_login_observer_keeps_browser_open_until_user_closes(page):
    context = page.context
    observed = asyncio.Event()
    authenticated = asyncio.Event()
    expose = context.expose_binding

    async def binding(name, callback):
        async def received(source, state):
            await callback(source, state)
            observed.set()
            if state.get("ready"):
                authenticated.set()

        await expose(name, received)

    context.expose_binding = binding
    await page.route(
        "https://chat.deepseek.com/",
        lambda route: route.fulfill(
            body='<html><body><input type="password"><textarea></textarea></body></html>',
            content_type="text/html",
        ),
    )
    task = asyncio.create_task(manual_login(context, page, Settings(_env_file=None)))
    await asyncio.wait_for(observed.wait(), UI_TEST_TIMEOUT)
    assert not task.done()
    await page.evaluate("document.querySelector('input[type=password]').remove()")
    await asyncio.wait_for(authenticated.wait(), UI_TEST_TIMEOUT)
    assert not task.done()
    await context.close()
    await asyncio.wait_for(task, UI_TEST_TIMEOUT)


@pytest.mark.browser
async def test_json_toolbar_is_not_streamed_before_code_node_appears(page):
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
    await observer.bind()
    await observer.start(json_envelope=True)
    await page.evaluate("""() => {
      start();
      document.querySelector('[data-role=assistant]').innerHTML=
        '<div>json <button>Copy code</button></div>';
    }""")
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(observer.queue.get(), 0.05)
    raw = '{"content":"PONG","tool_calls":[]}'
    await page.evaluate(
        """raw => {
      const block=document.createElement('pre');
      const code=document.createElement('code'); code.textContent=raw;
      block.append(code); document.querySelector('[data-role=assistant]').append(block);
    }""",
        raw,
    )
    assert (await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT))["text"] == raw
    await observer.close()


@pytest.mark.browser
async def test_plain_final_answer_with_code_example_preserves_surrounding_text(page):
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
    await observer.bind()
    await observer.start(json_envelope=True)
    await page.evaluate("""() => {
      start(); document.querySelector('[data-role=assistant]').innerHTML=
        '<p>Example:</p><pre><code>print("PONG")</code></pre><p>That prints PONG.</p>';
    }""")
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert "Example:" in event["text"] and "That prints PONG." in event["text"]
    await observer.close()


@pytest.mark.browser
async def test_idle_composer_waits_for_delayed_json_render_without_truncation(page):
    observer = ResponseObserver(
        page, Settings(_env_file=None, response_stable_ms=0, response_completion_confirm_ms=250)
    )
    await observer.bind()
    await observer.start(json_envelope=True, buffer_content=True)
    await page.evaluate("""() => {
      start(); document.querySelector('[data-role=assistant]').innerHTML=
        '<pre>{"content":null,"tool_calls":[{"name":"read</pre>';
    }""")
    assert (await observer.queue.get())["type"] == "text"
    await page.evaluate("""() => {
      document.querySelector('#stop').style.display='none';
      document.querySelector('#send').disabled=false;
    }""")
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(observer.queue.get(), 0.6)
    raw = '{"content":null,"tool_calls":[{"name":"read","arguments":{"path":"x"}}]}'
    await page.evaluate(
        "raw => document.querySelector('[data-role=assistant] pre').textContent=raw", raw
    )
    event = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert event["type"] == "text" and event["text"] == ""
    final = await asyncio.wait_for(observer.queue.get(), UI_TEST_TIMEOUT)
    assert final["type"] == "done" and final["text"] == raw
    await observer.close()


@pytest.mark.browser
async def test_transient_thinking_rewrite_resumes_only_from_exact_emitted_prefix(page):
    await page.evaluate("""() => { window.start = () => {
      document.querySelector('#stop').style.display='block';
      document.querySelector('#send').disabled=true;
      document.querySelector('#messages').innerHTML=
        '<div data-role=reasoning>Real thought.</div><div data-role=assistant>P</div>';
    }}""")
    worker = BrowserWorker("thinking-recovery", page, Settings(_env_file=None))
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    source = worker.generate("synthetic test")
    assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == ReasoningDelta("Real thought.")
    assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == "P"
    await page.evaluate("""() => {
      document.querySelector('[data-role=reasoning]').textContent='Temporary render';
      document.querySelector('[data-role=assistant]').textContent='PO';
    }""")
    assert await asyncio.wait_for(anext(source), UI_TEST_TIMEOUT) == "O"
    await page.evaluate("""() => {
      document.querySelector('[data-role=reasoning]').textContent='Real thought. Continued.';
      finish();
    }""")
    rest = [event async for event in source]
    assert ReasoningDelta(" Continued.") in rest
    assert "Temporary render" not in str(rest)
    assert worker.timings["reasoning_recovered"] == 1
