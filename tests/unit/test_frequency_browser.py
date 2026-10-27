import asyncio

import pytest
from playwright.async_api import async_playwright

from app.browser.states import SubmissionState
from app.browser.worker import BrowserWorker
from app.config import Settings
from app.errors import GatewayError

HTML = """<button aria-label="New chat"
onclick="document.querySelector('#messages').innerHTML=''">New chat</button>
<button class="ds-toggle-button" aria-pressed="true" onclick="this.setAttribute('aria-pressed',
this.getAttribute('aria-pressed')==='true'?'false':'true')">DeepThink</button>
<textarea id="composer"></textarea>
<button aria-label="Send" id="send" onclick="start()">Send</button>
<button aria-label="Stop" id="stop" style="display:none">Stop</button><div id="messages"></div>
<script>
let submits = 0, retries = 0, edits = 0, original = '', action = 'retry';
function start() {
  submits++; original = document.querySelector('#composer').value;
  const user = document.createElement('div');
  user.className = 'ds-message'; user.dataset.role = 'user';
  const text = document.createElement('div'); text.textContent = original; user.append(text);
  const edit = document.createElement('button'); edit.textContent = 'Edit'; edit.onclick = () => {
    edits++;
    const input = document.createElement('textarea'); input.value = original;
    const send = document.createElement('button'); send.textContent = 'Send';
    send.onclick = () => { if(input.value !== original) throw Error('Prompt changed'); accept(); };
    user.replaceChildren(input, send);
  }; user.append(edit);
  const error = document.createElement('div');
  error.className = 'ds-message'; error.id = 'rejection';
  error.innerHTML = '<span>Messages too frequent. Try again later.</span>';
  if(action === 'retry') {
    const retry = document.createElement('button'); retry.textContent = 'Retry';
    retry.onclick = () => { retries++; accept(); }; error.append(retry);
  }
  document.querySelector('#messages').replaceChildren(user, error);
}
function accept() {
  document.querySelector('#rejection').remove();
  // Native Edit -> Send replaces the editing textarea with the submitted user
  // message. Keep the fixture faithful so exact response association is tested.
  const user=document.querySelector('[data-role="user"]');
  if(user.querySelector('textarea'))user.textContent=original;
  document.querySelector('#send').disabled = true;
  document.querySelector('#stop').style.display='block';
  document.querySelector('#messages').insertAdjacentHTML('beforeend',
    '<div data-role="assistant">PONG</div>');
  setTimeout(() => { document.querySelector('#send').disabled = false;
    document.querySelector('#stop').style.display = 'none'; }, 100);
}
</script>"""


@pytest.fixture
async def page():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", chromium_sandbox=True)
        page = await browser.new_page()
        await page.set_content(HTML)
        yield page
        await browser.close()


@pytest.mark.browser
@pytest.mark.parametrize("action", ["retry", "edit"])
async def test_old_chat_answers_and_thinking_do_not_block_output_free_rejection_resend(
    page, action
):
    await page.evaluate("value => action = value", action)
    worker = BrowserWorker("frequency", page, Settings(_env_file=None, response_stable_ms=5))
    await worker.adapter.observer.bind()
    worker.submission = SubmissionState.REJECTED
    await page.locator("#composer").fill("Unchanged new prompt")
    await page.locator("#send").click()
    await page.locator("#messages").evaluate("""el => el.insertAdjacentHTML('afterbegin',
      '<div data-role="assistant">Earlier successful answer</div>'+
      '<div data-role="reasoning">Earlier thinking</div>')""")
    pieces = [part async for part in worker.generate("Unchanged new prompt", resend_rejected=True)]
    assert "".join(pieces) == "PONG"
    assert worker.submission == SubmissionState.COMPLETED


@pytest.mark.browser
@pytest.mark.parametrize("action", ["retry", "edit"])
async def test_native_rejection_recovers_with_retry_or_unchanged_edit_send(page, action):
    await page.evaluate("value => action = value", action)
    config = Settings(_env_file=None, response_stable_ms=5)
    worker = BrowserWorker("frequency", page, config)
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    prompt = "[User] ORIGINAL\nCOMPLETE PROMPT"
    with pytest.raises(GatewayError) as error:
        async for _ in worker.generate(prompt):
            pass
    assert error.value.kind == "message_frequency_rejected"
    assert worker.submission == SubmissionState.REJECTED and worker.block_reason is None

    async def recover():
        return [text async for text in worker.generate(prompt, resend_rejected=True)]

    assert await asyncio.wait_for(recover(), 10) == ["PONG"]
    assert worker.submission == SubmissionState.COMPLETED
    counts = await page.evaluate("({submits,retries,edits,original})")
    assert counts == {
        "submits": 1,
        "retries": int(action == "retry"),
        "edits": int(action == "edit"),
        "original": prompt,
    }


@pytest.mark.browser
async def test_edit_changed_by_user_is_never_sent(page):
    await page.evaluate("action = 'edit'")
    worker = BrowserWorker("changed", page, Settings(_env_file=None))
    await worker.adapter.fill_prompt("ORIGINAL")
    await worker.adapter.send_prompt()
    await worker.adapter.prepare_rejected_resend("ORIGINAL")
    await page.locator('[data-role="user"] textarea').fill("CHANGED")
    with pytest.raises(GatewayError, match="Edited text changed"):
        await worker.adapter.resend_prompt("ORIGINAL")
    assert await page.locator('[data-role="assistant"]').count() == 0


@pytest.mark.browser
@pytest.mark.parametrize("part", ["assistant", "reasoning"])
async def test_late_output_or_manual_completion_after_rejection_prevents_resend(page, part):
    worker = BrowserWorker("late", page, Settings(_env_file=None))
    await worker.adapter.fill_prompt("ORIGINAL")
    await worker.adapter.send_prompt()
    await page.evaluate(
        """role => document.querySelector('#messages').insertAdjacentHTML('beforeend',
      '<div data-role="' + role + '">Already working</div>')""",
        part,
    )
    with pytest.raises(GatewayError, match="appeared after rejection"):
        await worker.adapter.prepare_rejected_resend("ORIGINAL")
    assert await page.evaluate("retries + edits") == 0


@pytest.mark.browser
async def test_account_gate_runs_after_fill_and_cancelled_wait_never_sends(page):
    worker = BrowserWorker("paced", page, Settings(_env_file=None))
    await worker.adapter.observer.bind()
    reached = asyncio.Event()
    hold = asyncio.Event()
    prompt = "UNCHANGED LARGE DATA " * 1000

    async def gate():
        assert await page.locator("#composer").input_value() == prompt
        assert worker.adapter.observer.active
        assert await page.evaluate("submits") == 0
        reached.set()
        await hold.wait()

    source = worker.generate(prompt, before_submit=gate)
    pending = asyncio.create_task(anext(source))
    await asyncio.wait_for(reached.wait(), 10)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    await source.aclose()
    assert worker.submission == SubmissionState.PRE_SUBMIT
    assert await page.evaluate("submits") == 0
    assert not worker.adapter.observer.active


@pytest.mark.browser
async def test_frequency_phrase_in_user_or_assistant_prose_is_not_a_native_rejection(page):
    await page.evaluate("""() => {window.start = () => {
      document.querySelector('#messages').innerHTML =
        '<div class="ds-message" data-role="user"><span>' +
        'Messages too frequent. Try again later.</span></div>' +
        '<div class="ds-message"><div data-role="assistant" class="ds-markdown">' +
        'Messages too frequent. Try again later.</div></div>';
      document.querySelector('#stop').style.display='block';
      document.querySelector('#send').disabled=true;
      setTimeout(() => { document.querySelector('#stop').style.display='none';
        document.querySelector('#send').disabled=false; }, 100);
    }}""")
    worker = BrowserWorker("prose", page, Settings(_env_file=None, response_stable_ms=5))
    await worker.adapter.observer.bind()
    assert [text async for text in worker.generate("Explain that warning")] == [
        "Messages too frequent. Try again later."
    ]


@pytest.mark.browser
async def test_rejection_warning_after_real_thinking_is_not_confirmed_retryable(page):
    await page.evaluate("""() => {window.start = () => {
      document.querySelector('#messages').innerHTML =
        '<div data-role="reasoning">Thinking started.</div>';
      setTimeout(() => document.querySelector('#messages').insertAdjacentHTML('beforeend',
        '<div role="alert">Messages too frequent. Try again later.</div>'), 150);
    }}""")
    worker = BrowserWorker("started", page, Settings(_env_file=None))
    await worker.adapter.observer.bind()
    with pytest.raises(GatewayError) as error:
        async for _ in worker.generate("Original prompt"):
            pass
    assert error.value.kind == "rate_limited"
    assert worker.submission != SubmissionState.REJECTED
