import re
from contextlib import aclosing
from time import perf_counter

import pytest

from app.protocol.events import RetryNotice
from app.protocol.schemas import Message
from tests.unit.test_hybrid import continuation, request, run
from tests.unit.test_hybrid_browser import browser_service as _browser_service

browser_service = _browser_service

SEND = r"""() => {
  window.sentPrompts=[];
  window.send = () => {
    sends++;
    const value=document.querySelector('textarea').value;
    window.sentPrompts.push(value);
    const user=document.createElement('div');
    user.className='ds-message';user.dataset.role='user';user.textContent=value;
    const answer=document.createElement('div');
    answer.className='ds-message';answer.dataset.role='assistant';answer.style.whiteSpace='pre-wrap';
    document.querySelector('#messages').append(user,answer);
    document.querySelector('textarea').value='';
    document.querySelector('#stop').style.display='block';
    document.querySelector('#send').disabled=true;
    setTimeout(()=> {
      const ack=/^SEEKBRIDGE_ACK .+$/m.exec(value)?.[0];
      answer.textContent=ack || '```json\n'+JSON.stringify({content:'Evidence checked.',
        tool_calls:[{name:'read',arguments:{}}]})+'\n```';
      document.querySelector('#stop').style.display='none';
      document.querySelector('#send').disabled=false;
    }, 50);
  };
}"""


async def configure(browser_service, tmp_path):
    service, worker, page = browser_service
    service.settings.context_transfer_dir = tmp_path
    service.settings.ui_message_max_chars = 4096
    service.settings.ui_message_max_bytes = 8192
    service.settings.hybrid_chat_reuse_until_failure = True
    service.settings.response_completion_confirm_ms = 250
    await page.evaluate(SEND)
    return service, worker, page


@pytest.mark.browser
async def test_no_tool_multipart_preserves_plain_requested_json(browser_service, tmp_path):
    service, _, page = await configure(browser_service, tmp_path)
    await page.evaluate(r"""() => {
      window.send = () => {
        const value=document.querySelector('textarea').value;
        const user=document.createElement('div');user.dataset.role='user';user.textContent=value;
        const answer=document.createElement('div');answer.dataset.role='assistant';
        document.querySelector('#messages').append(user,answer);
        document.querySelector('textarea').value='';
        document.querySelector('#send').disabled=true;
        document.querySelector('#stop').style.display='block';
        setTimeout(()=> {
          answer.textContent=/^SEEKBRIDGE_ACK .+$/m.exec(value)?.[0] || '{"decision":"ok"}';
          document.querySelector('#send').disabled=false;
          document.querySelector('#stop').style.display='none';
        },30);
      };
    }""")
    job = request(
        [
            Message(
                role="user",
                content="Exact evidence. " * 500 + 'Return only JSON with decision="ok".',
            )
        ],
        tools=None,
    )
    items = await run(service, job)
    assert "".join(item for item in items if isinstance(item, str)) == '{"decision":"ok"}'


@pytest.mark.browser
async def test_chromium_receipts_then_final_contract_and_small_continuation(
    browser_service, tmp_path
):
    service, _, page = await configure(browser_service, tmp_path)
    job = request([Message(role="user", content="All findings 汉🙂 counterevidence.\n" * 220)])
    await run(service, job)
    assert job._harness_response["content"] == "Evidence checked."
    prompts = await page.evaluate("sentPrompts")
    assert len(prompts) > 3
    assert all(len(p) <= 4096 and len(p.encode()) <= 8192 for p in prompts)
    assert prompts[-1].startswith("[SeekBridge ACTIVATE")
    assert await page.evaluate("chats") == 1
    await run(service, request(continuation(job)))
    assert len(await page.evaluate("sentPrompts")) == len(prompts) + 1
    assert await page.evaluate("chats") == 1
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"


@pytest.mark.browser
async def test_chromium_silent_clipping_is_split_before_any_truncated_send(
    browser_service, tmp_path
):
    service, _, page = await configure(browser_service, tmp_path)
    service.settings.ui_message_max_chars = 8000
    await page.locator("textarea").evaluate("""el=>el.addEventListener('input',()=>{
      if(el.value.length>3200)el.value=el.value.slice(0,3200);
    })""")
    job = request([Message(role="user", content="Completed actions and pending task.\n" * 130)])
    await run(service, job)
    prompts = await page.evaluate("sentPrompts")
    assert len(prompts) > 2
    assert all(len(p) <= 3200 for p in prompts)
    assert all(p.startswith("[SeekBridge multipart") for p in prompts[:-1])
    assert service.metrics.samples[-1]["context_transfer_limit_adjustments"] == 1


@pytest.mark.browser
async def test_native_maxlength_is_respected_before_first_fill(browser_service, tmp_path):
    service, _, page = await configure(browser_service, tmp_path)
    await page.locator("textarea").evaluate("el=>el.maxLength=6000")
    await run(service, request([Message(role="user", content="Complete context.\n" * 240)]))
    assert all(len(p) <= 3000 for p in await page.evaluate("sentPrompts"))


@pytest.mark.browser
async def test_new_native_chat_assigns_url_only_after_first_part_is_submitted(
    browser_service, tmp_path
):
    service, _, page = await configure(browser_service, tmp_path)
    await page.evaluate("""()=>{
      const originalFresh=fresh, originalSend=send;
      window.fresh=()=>{ originalFresh(); history.replaceState({},'', '/'); };
      window.send=()=>{
        if(location.pathname==='/')history.replaceState({},'', '/a/lazy-'+chats);
        originalSend();
      };
    }""")
    job = request([Message(role="user", content="All exact prior context\r\n" * 240)])
    await run(service, job)
    assert job._harness_response["content"] == "Evidence checked."
    assert page.url.endswith("/a/lazy-1")
    assert await page.evaluate("chats") == 1


@pytest.mark.browser
async def test_actual_browser_resume_after_confirmed_part_does_not_duplicate_it(
    browser_service, tmp_path
):
    service, worker, page = await configure(browser_service, tmp_path)
    await worker.prepare(None, False)
    source = "Exact previous actions and counterevidence.\n" * 150
    job = request()
    async with aclosing(
        service.generate(worker, source, job, "interrupt", {}, perf_counter() + 40)
    ) as stream:
        assert isinstance(await anext(stream), RetryNotice)
        assert (await anext(stream)).attempt == 2
    before = await page.evaluate("sentPrompts")
    assert len(before) == 1
    result = [
        item
        async for item in service.generate(worker, source, job, "resume", {}, perf_counter() + 40)
    ]
    assert any(isinstance(item, str) and "Evidence checked." in item for item in result)
    after = await page.evaluate("sentPrompts")
    assert after.count(before[0]) == 1
    assert re.search("ACTIVATE", after[-1])


@pytest.mark.browser
async def test_collapsed_native_source_keeps_completed_ack_proof_and_incremental_reuse(
    browser_service,
    tmp_path,
    monkeypatch,
):
    service, worker, page = await configure(browser_service, tmp_path)
    seed = request()
    await run(service, seed)
    original = worker.adapter.conversation_signature

    async def signature(*, previous=False):
        ack = await page.locator('[data-role="assistant"]').last.inner_text()
        if ack.startswith("SEEKBRIDGE_ACK"):
            # Native long-message collapse can leave the ACK mounted while
            # showing only a user-message preview. It did not change submission.
            await page.locator('[data-role="user"]').last.evaluate(
                'el=>el.textContent=el.textContent.slice(0,180)+" [collapsed preview]"'
            )
            return None
        return await original(previous=previous)

    monkeypatch.setattr(worker.adapter, "conversation_signature", signature)
    job = request(
        continuation(seed)
        + [Message(role="user", content="All prior evidence and pending work.\n" * 220)],
        epoch="handoff",
    )
    await run(service, job)
    assert job._harness_response["content"] == "Evidence checked."
    count = len(await page.evaluate("sentPrompts"))
    await run(service, request(continuation(job), epoch="handoff"))
    assert len(await page.evaluate("sentPrompts")) == count + 1
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"


@pytest.mark.browser
async def test_cached_receipt_never_accepts_a_different_native_ack(browser_service, tmp_path):
    service, worker, page = await configure(browser_service, tmp_path)
    await run(service, request([Message(role="user", content="Complete source.\n" * 400)]))
    prompts = await page.evaluate("sentPrompts")
    part = prompts[-2]
    ack = re.search(r"^SEEKBRIDGE_ACK .+$", part, re.M).group()
    # Cache proof still requires the matching last native ACK in this chat.
    await page.locator('[data-role="assistant"]').last.evaluate(
        'el=>el.textContent="SEEKBRIDGE_ACK OTHER_TRANSFER 1/1 WRONG_HASH"'
    )
    assert not await worker.adapter.transfer_receipt(part, ack)
