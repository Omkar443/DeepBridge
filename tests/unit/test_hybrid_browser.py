import asyncio

import pytest
from playwright.async_api import async_playwright

from app.browser.pool import WorkerPool
from app.browser.states import WorkerState
from app.browser.worker import BrowserWorker
from app.config import Settings
from app.conversations.store import ConversationStore
from app.errors import GatewayError
from app.observability.metrics import Metrics
from app.protocol.schemas import Message
from app.scheduler.scheduler import EmbeddedScheduler
from app.service import ChatService
from tests.unit.test_hybrid import continuation, request, run

HTML = """<button aria-label="New chat" onclick="fresh()">New chat</button>
<button class="ds-toggle-button" aria-pressed="true" onclick="this.setAttribute('aria-pressed',
this.getAttribute('aria-pressed')==='true'?'false':'true')">DeepThink</button>
<textarea></textarea><button id="send" aria-label="Send" onclick="send()">Send</button>
<button id="stop" aria-label="Stop" style="display:none">Stop</button><div id="messages"></div>
<script>
let chats=0, sends=0;
function fresh() {
  chats++; document.querySelector('#messages').replaceChildren();
  document.querySelector('textarea').value='';
  history.replaceState({},'', '/a/fixture-'+chats);
}
function send() {
  sends++;
  const user = document.createElement('div'); user.className='ds-message'; user.dataset.role='user';
  user.textContent = document.querySelector('textarea').value;
  document.querySelector('textarea').value='';
  const answer = document.createElement('div');
  answer.className='ds-message'; answer.dataset.role='assistant';
  answer.style.whiteSpace='pre-wrap';
  document.querySelector('#messages').append(user,answer);
  document.querySelector('#stop').style.display='block';
  document.querySelector('#send').disabled=true;
  setTimeout(() => {
    answer.textContent = '```json\\n'+JSON.stringify({content:'Evidence checked.',
      tool_calls:[{name:'read',arguments:{}}]})+'\\n```';
    document.querySelector('#stop').style.display='none';
    document.querySelector('#send').disabled=false;
  }, 80);
}
</script>"""


@pytest.fixture
async def browser_service():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        page = await browser.new_page()
        await page.route("https://chat.deepseek.com/**", lambda route: route.fulfill(body=HTML))
        await page.goto("https://chat.deepseek.com/")
        settings = Settings(
            _env_file=None,
            response_stable_ms=5,
            submission_interval_seconds=0,
            submission_burst_size=0,
            hybrid_chat_reuse_until_failure=False,
        )
        worker = BrowserWorker("fixture", page, settings)
        await worker.adapter.observer.bind()
        worker.state = WorkerState.READY
        pool = WorkerPool()
        pool.add(worker)
        service = ChatService(
            settings, EmbeddedScheduler(pool, settings), ConversationStore(10), Metrics()
        )
        yield service, worker, page
        await browser.close()


@pytest.mark.browser
async def test_real_browser_multi_round_capture_isolates_old_answers_and_reuses_chat(
    browser_service,
):
    service, worker, page = browser_service
    job = request([Message(role="user", content="Complete synthetic source " * 500)])
    for _ in range(6):
        await asyncio.wait_for(run(service, job), 15)
        assert job._harness_response["content"] == "Evidence checked."
        job = request(continuation(job))
    assert await page.evaluate("chats") == 1
    assert await page.evaluate("sends") == 6
    assert await page.locator('[data-role="assistant"]').count() == 6
    assert service.hybrid.data["agent-a"].turns == 6
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"
    assert len(worker.timings) > 0


@pytest.mark.browser
async def test_manual_native_edit_forces_fresh_reconstruction(browser_service):
    service, _, page = browser_service
    first = request()
    await asyncio.wait_for(run(service, first), 15)
    await page.locator('[data-role="user"]').evaluate("el => el.textContent = 'Manual edit'")
    await asyncio.wait_for(run(service, request(continuation(first))), 15)
    assert await page.evaluate("chats") == 2
    assert service.metrics.samples[-1]["hybrid_reason"] == "browser_changed"
    assert "Audit the complete original source." in (
        await page.locator('[data-role="user"]').inner_text()
    )


@pytest.mark.browser
async def test_sticky_handoff_and_contract_change_keep_one_native_chat(browser_service):
    service, _, page = browser_service
    service.settings.hybrid_chat_reuse_until_failure = True
    service.settings.hybrid_chat_max_turns = 1
    service.settings.hybrid_chat_max_chars = 1024
    first = request()
    await run(service, first)
    second = request(continuation(first), epoch="compacted")
    second.tools[0].function.description = "Updated read contract"
    await run(service, second)
    assert await page.evaluate("chats") == 1
    assert await page.evaluate("sends") == 2
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"
    assert "Updated read contract" in await page.locator('[data-role="user"]').last.inner_text()
    await run(service, request(continuation(second), epoch="compacted"))
    assert await page.evaluate("chats") == 1


@pytest.mark.browser
@pytest.mark.parametrize("during_fill", [False, True])
async def test_sticky_manual_edit_preserves_chat_without_sending_or_replaying_history(
    browser_service, during_fill
):
    service, worker, page = browser_service
    service.settings.hybrid_chat_reuse_until_failure = True
    first = request()
    await run(service, first)
    original_fill = worker.adapter.fill_prompt
    changed = False

    async def edit():
        await page.locator('[data-role="user"]').first.evaluate(
            "el => el.textContent = 'Manual edited history'"
        )

    async def fill(prompt):
        nonlocal changed
        await original_fill(prompt)
        if not changed:
            changed = True
            await edit()

    if during_fill:
        worker.adapter.fill_prompt = fill
    else:
        await edit()
    with pytest.raises(GatewayError) as error:
        await run(service, request(continuation(first)))
    assert error.value.kind == "browser_context_changed"
    assert await page.evaluate("chats") == 1
    assert await page.evaluate("sends") == 1


@pytest.mark.browser
async def test_sticky_explicit_exhaustion_switches_once_in_real_browser(browser_service):
    service, _, page = browser_service
    service.settings.hybrid_chat_reuse_until_failure = True
    first = request()
    await run(service, first)
    await page.evaluate("""() => {
      const nativeSend=send, nativeFresh=fresh;
      window.exhaustedOnce=false;
      window.fresh=() => { document.querySelector('#limit')?.remove(); nativeFresh(); };
      window.send=() => {
        if (window.exhaustedOnce) { nativeSend(); return; }
        window.exhaustedOnce=true; sends++;
        const user=document.createElement('div'); user.className='ds-message';
        user.dataset.role='user'; user.textContent=document.querySelector('textarea').value;
        document.querySelector('#messages').append(user);
        document.querySelector('textarea').value='';
        const limit=document.createElement('div'); limit.id='limit'; limit.role='alert';
        limit.textContent='This conversation has reached its maximum length.';
        document.body.append(limit);
      };
    }""")
    second = request(continuation(first))
    await run(service, second)
    assert await page.evaluate("chats") == 2
    assert await page.evaluate("sends") == 3
    assert second._harness_response["content"] == "Evidence checked."
    assert service.metrics.samples[-1]["chat_recovery_count"] == 1
    assert "Audit the complete original source." in (
        await page.locator('[data-role="user"]').inner_text()
    )


@pytest.mark.browser
async def test_chat_length_words_inside_page_evidence_cannot_trigger_rotation(browser_service):
    from app.deepseek.challenges import check_controls

    service, _, page = browser_service
    service.settings.hybrid_chat_reuse_until_failure = True
    await page.evaluate("""()=>{
      const nativeSend=send;
      window.send=()=>{
        nativeSend();
        setTimeout(()=>{
          const answer=document.querySelector('[data-role="assistant"]:last-child');
          answer.innerHTML='<pre><code></code></pre><div role="alert">'+
            'This conversation has reached its maximum length.</div>';
          answer.querySelector('code').textContent=JSON.stringify({content:'Evidence checked.',
            tool_calls:[{name:'read',arguments:{}}]});
        },95);
      };
    }""")
    first = request()
    await run(service, first)
    await check_controls(page)
    await run(service, request(continuation(first)))
    assert await page.evaluate("chats") == 1


@pytest.mark.browser
async def test_untrusted_restore_origin_is_never_navigated(browser_service):
    _, worker, page = browser_service
    original = page.url
    for url in [
        "https://evil.example/a/x",
        "http://chat.deepseek.com/a/x",
        "https://chat.deepseek.com@evil.example/a/x",
        "https://chat.deepseek.com/a/x?token=private",
    ]:
        assert not await worker.adapter.restore_conversation(url, "signature")
        assert page.url == original


@pytest.mark.browser
async def test_edit_after_fill_rebuilds_before_send_without_duplicate_submission(
    browser_service, monkeypatch
):
    service, worker, page = browser_service
    first = request()
    await asyncio.wait_for(run(service, first), 15)
    original_fill = worker.adapter.fill_prompt
    changed = False

    async def fill(prompt):
        nonlocal changed
        await original_fill(prompt)
        if prompt.startswith("[SeekBridge verified continuation]") and not changed:
            changed = True
            await page.locator('[data-role="user"]').first.evaluate(
                "el => el.textContent = 'Manual edit during fill'"
            )

    monkeypatch.setattr(worker.adapter, "fill_prompt", fill)
    await asyncio.wait_for(run(service, request(continuation(first))), 15)
    assert await page.evaluate("chats") == 2
    assert await page.evaluate("sends") == 2
    assert service.metrics.samples[-1]["hybrid_reason"] == "browser_changed_before_send"
    assert "Audit the complete original source." in (
        await page.locator('[data-role="user"]').inner_text()
    )


@pytest.mark.browser
async def test_edit_during_generation_is_not_committed_as_reusable_baseline(
    browser_service, monkeypatch
):
    service, worker, page = browser_service
    first = request()
    await asyncio.wait_for(run(service, first), 15)
    original_send = worker.adapter.send_prompt

    async def send():
        await original_send()
        await page.locator('[data-role="user"]').first.evaluate(
            "el => el.textContent = 'Manual edit during generation'"
        )

    monkeypatch.setattr(worker.adapter, "send_prompt", send)
    second = request(continuation(first))
    await asyncio.wait_for(run(service, second), 15)
    assert second._harness_response["content"] == "Evidence checked."
    assert not service.hybrid.data
    assert service.metrics.samples[-1]["hybrid_reason"] == "browser_changed_during_generation"


@pytest.mark.browser
async def test_manual_active_generation_is_not_stopped_or_quarantined(browser_service):
    service, worker, page = browser_service
    first = request()
    await asyncio.wait_for(run(service, first), 15)
    await page.locator("#stop").evaluate("el => el.style.display = 'block'")
    with pytest.raises(GatewayError) as failure:
        await run(service, request(continuation(first)))
    assert failure.value.kind == "browser_busy"
    assert worker.state == WorkerState.READY
    assert service.scheduler.pool.available.qsize() == 1
    assert await page.locator("#stop").is_visible()


@pytest.mark.browser
async def test_send_arrow_is_scoped_to_composer_not_earlier_scroll_circle(browser_service):
    service, worker, page = browser_service
    await page.evaluate("""() => {
      const composer = document.createElement('div'); document.body.append(composer);
      composer.append(document.querySelector('textarea'),document.querySelector('#send'));
      const send = document.querySelector('#send'); send.removeAttribute('aria-label');
      send.textContent=''; send.setAttribute('role','button'); send.className='ds-button--circle';
      const scroll = document.createElement('div'); scroll.setAttribute('role','button');
      scroll.className='ds-button--circle'; scroll.style='width:20px;height:20px';
      window.wrongClicks=0; scroll.onclick = () => window.wrongClicks++;
      document.body.prepend(scroll);
    }""")
    first = request()
    await asyncio.wait_for(run(service, first), 15)
    await asyncio.wait_for(run(service, request(continuation(first))), 15)
    assert await page.evaluate("sends") == 2
    assert await page.evaluate("wrongClicks") == 0


@pytest.mark.browser
async def test_native_assistant_body_without_generic_wrapper_keeps_one_chat(browser_service):
    service, _, page = browser_service
    await page.evaluate("""() => {
      const nativeSend=send;
      window.send=() => {
        nativeSend();
        const answer=document.querySelector('#messages').lastElementChild;
        answer.removeAttribute('data-role'); answer.className='ds-assistant-message-main-content';
      };
    }""")
    job = request()
    for _ in range(6):
        await asyncio.wait_for(run(service, job), 15)
        job = request(continuation(job))
    assert await page.evaluate("chats") == 1
    assert await page.evaluate("sends") == 6
    assert service.hybrid.data["agent-a"].turns == 6
    assert service.metrics.samples[-1]["hybrid_reason"] == "matched"


@pytest.mark.browser
async def test_old_thinking_panel_rerender_does_not_invalidate_answer_history(browser_service):
    service, worker, page = browser_service
    first = request()
    await asyncio.wait_for(run(service, first), 15)
    # Explicit assistant wrappers can include a lazily rendered thinking panel.
    # Its collapse/expansion does not change the submitted message or final answer.
    await page.locator('[data-role="assistant"]').evaluate("""el => {
      const thought=document.createElement('div'); thought.dataset.role='reasoning';
      thought.textContent='Earlier thinking'; el.prepend(thought);
    }""")
    original_send = worker.adapter.send_prompt

    async def send():
        await original_send()
        await page.locator('[data-role="reasoning"]').evaluate(
            "el => el.textContent = 'Earlier thinking rendered differently'"
        )

    worker.adapter.send_prompt = send
    await asyncio.wait_for(run(service, request(continuation(first))), 15)
    assert await page.evaluate("chats") == 1
    assert service.hybrid.data["agent-a"].turns == 2
    assert service.metrics.samples[-1]["hybrid_reason"] == "matched"


@pytest.mark.browser
@pytest.mark.parametrize("remeasure", [False, True, "tall"])
async def test_virtualized_public_transcript_reuses_and_detects_offscreen_edit(
    browser_service, remeasure
):
    service, worker, page = browser_service
    await page.evaluate(
        """value => {
      window.remeasureRows=!!value;
      window.rowHeight=value==='tall'?5000:100;
    }""",
        remeasure,
    )
    await page.evaluate("""() => {
      const host=document.querySelector('#messages');
      host.className='ds-virtual-list-visible-items';
      host.style='position:absolute;top:0;left:0;width:100%';
      const scroll=document.createElement('div'); scroll.id='virtual-scroll';
      scroll.style='position:relative;height:250px;overflow-y:auto;width:700px';
      const spacer=document.createElement('div'); spacer.id='virtual-spacer';
      host.before(scroll); scroll.append(spacer,host);
      window.rows=[];
      window.render=() => {
        host.replaceChildren(); spacer.style.height=(rows.length*rowHeight)+'px';
        const start=Math.max(0,Math.floor(scroll.scrollTop/rowHeight)-1);
        for(let i=start;i<Math.min(rows.length,start+5);i++) {
          const slot=document.createElement('div');
          const shift=window.remeasureRows ? Math.floor(scroll.scrollTop/125)%3 : 0;
          slot.style='position:absolute;left:0;top:'+(i*rowHeight+shift)+'px;height:'+rowHeight+'px;width:100%;overflow:hidden';
          slot.append(rows[i]); host.append(slot);
        }
      };
      scroll.addEventListener('scroll',render);
      const nativeFresh=fresh, nativeSend=send;
      window.fresh=() => {nativeFresh(); rows=[]; scroll.scrollTop=0; render();};
      window.send=() => {
        nativeSend(); rows.push(...[...host.children].slice(-2));
        spacer.style.height=(rows.length*rowHeight)+'px'; scroll.scrollTop=scroll.scrollHeight;
        render();
      };
    }""")
    job = request()
    for _ in range(6):
        await asyncio.wait_for(run(service, job), 15)
        job = request(continuation(job))
    assert await page.evaluate("chats") == 1
    assert service.hybrid.data["agent-a"].turns == 6
    assert await page.locator('[data-role="assistant"]').count() < 6
    await page.evaluate("""() => {
      document.querySelector('#virtual-scroll').scrollTop=0; render();
    }""")
    await page.locator('[data-role="user"]').first.evaluate(
        "el => el.textContent = 'Manual edit to an earlier virtualized message'"
    )
    await asyncio.wait_for(run(service, job), 15)
    assert await page.evaluate("chats") == 2
    assert service.metrics.samples[-1]["hybrid_reason"] == "browser_changed"

    # Identical repeated windows cannot establish a unique overlap. Never
    # deduplicate these and pretend that the complete history was verified.
    await page.evaluate("""() => {
      rows=Array.from({length:12},(_,i) => {
        const el=document.createElement('div');
        el.dataset.role=i%2?'assistant':'user';
        el.textContent=i%2?'Identical answer':'Identical question';
        return el;
      });
      document.querySelector('#virtual-scroll').scrollTop=0;
      render();
    }""")
    assert await worker.adapter.conversation_signature() is None
    metadata = await worker.adapter.conversation_metadata()
    assert metadata["transcript_scan"]["reason"] == "ambiguous_overlap"
