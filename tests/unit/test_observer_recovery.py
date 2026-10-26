import asyncio

import pytest

from app.browser.worker import BrowserWorker
from app.config import Settings
from app.deepseek.observer import ResponseObserver
from app.errors import GatewayError
from tests.unit.test_browser_pipeline import page as _page

page = _page


@pytest.mark.browser
@pytest.mark.parametrize("recycled_anchor", [False, True])
async def test_virtual_rows_reused_for_current_prompt_do_not_hide_current_answer(
    page, recycled_anchor
):
    await page.locator("#messages").evaluate("""el=>el.innerHTML=
      '<div id="old-user" data-role="user">Earlier prompt</div>'+
      '<div data-role="assistant">OLDER ANSWER ONE</div>'+
      '<div data-role="assistant">OLDER ANSWER TWO</div>'""")
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
    await observer.bind()
    await observer.start(submitted_prompt="CURRENT EXACT PROMPT")
    if recycled_anchor:
        await page.locator("#messages").evaluate("""el=>{
          el.insertAdjacentHTML('beforeend',
            '<div id="new-user" data-role="user">CURRENT EXACT PROMPT</div>');
          document.querySelector('#stop').style.display='block';
        }""")
        await asyncio.sleep(0.05)
    await page.evaluate(
        """recycled=>{
      const old=document.querySelector('#old-user');
      old.textContent='CURRENT EXACT PROMPT';
      const holder=document.querySelector('#messages');
      const stale=recycled ? document.querySelector('#new-user') : null;
      if(stale)stale.textContent='Recycled row for a historical prompt';
      holder.replaceChildren(old);
      holder.insertAdjacentHTML('beforeend','<div data-role="assistant">CURRENT ANSWER</div>');
      if(stale)holder.append(stale);
      document.querySelector('#stop').style.display='block';
    }""",
        recycled_anchor,
    )
    event = await asyncio.wait_for(observer.queue.get(), 0.8)
    assert event["text"] == "CURRENT ANSWER"
    await observer.close()


async def recovery_worker(page):
    worker = BrowserWorker(
        "response-recovery",
        page,
        Settings(
            _env_file=None,
            response_stable_ms=0,
            response_completion_confirm_ms=250,
            first_content_timeout_seconds=2,
            generation_timeout_seconds=5,
            generation_idle_timeout_seconds=1,
            network_response_grace_seconds=0,
            observer_reconcile_interval_seconds=0.05,
            observer_reconcile_timeout_seconds=0.2,
        ),
    )
    await worker.adapter.observer.bind()
    await worker.prepare(None, False)
    return worker


START = r"""() => {
  window.sends=0;
  window.start=()=>{
    sends++;
    const prompt=document.querySelector('textarea').value;
    document.querySelector('#messages').replaceChildren();
    const user=document.createElement('div');user.dataset.role='user';user.textContent=prompt;
    const answer=document.createElement('div');
    answer.dataset.role='assistant';answer.textContent='PO';
    document.querySelector('#messages').append(user,answer);
    document.querySelector('#stop').style.display='block';
    document.querySelector('#send').disabled=true;
    document.querySelector('textarea').value='';
    setTimeout(finish,80);
  };
}"""


@pytest.mark.browser
@pytest.mark.parametrize("callback_failure", ["rejected", "never-resolves"])
async def test_existing_completed_response_is_recovered_when_snapshot_delivery_fails(
    page, callback_failure
):
    worker = await recovery_worker(page)
    await page.evaluate(START)
    await page.evaluate(
        """failure=>{
      window.gatewaySnapshot=()=>failure==='rejected' ?
        Promise.reject(new Error('fixture lost callback')) : new Promise(()=>{});
    }""",
        callback_failure,
    )
    result = [piece async for piece in worker.generate("EXACT CURRENT PROMPT", buffer_content=True)]
    assert result == ["PONG"]
    assert await page.evaluate("sends") == 1
    assert worker.timings["observer_recovered_events"] >= 1
    assert worker.submission.value == "completed"


@pytest.mark.browser
async def test_replacement_of_document_body_does_not_detach_observation(page):
    worker = await recovery_worker(page)
    await page.evaluate(START)
    await page.evaluate("""()=>{
      const original=start;
      window.start=()=>{
        original();
        document.body.replaceWith(document.body.cloneNode(true));
      };
    }""")
    result = [piece async for piece in worker.generate("EXACT CURRENT PROMPT", buffer_content=True)]
    assert result == ["PONG"]
    assert await page.evaluate("sends") == 1


@pytest.mark.browser
async def test_native_virtual_viewport_recovers_current_rows_without_submitting_again(page):
    worker = await recovery_worker(page)
    await page.evaluate("""()=>{
      window.sends=0;
      const scroll=document.createElement('div');scroll.style='height:80px;overflow-y:auto';
      const host=document.querySelector('#messages');
      host.className='ds-virtual-list-visible-items';host.style.height='1200px';
      host.replaceWith(scroll);scroll.append(host);
      window.start=()=>{
        sends++;
        const prompt=document.querySelector('textarea').value;
        host.innerHTML='<div data-role="user">Earlier unrelated prompt</div>'+
          '<div data-role="assistant">OLD ANSWER MUST NOT LEAK</div>';
        document.querySelector('#stop').style.display='block';
        document.querySelector('#send').disabled=true;
        scroll.addEventListener('scroll',()=>{
          if(scroll.scrollTop<500)return;
          const user=document.createElement('div');user.dataset.role='user';user.textContent=prompt;
          const answer=document.createElement('div');
          answer.dataset.role='assistant';answer.textContent='PONG';
          host.replaceChildren(user,answer);
          document.querySelector('#stop').style.display='none';
          document.querySelector('#send').disabled=false;
        });
      };
    }""")
    # An exact earlier user proves that global mounted-row counts are unsafe.
    await page.locator("#messages").evaluate("""el=>el.innerHTML=
      '<div data-role="user">Earlier unrelated prompt</div>'+
      '<div data-role="assistant">OLD ANSWER MUST NOT LEAK</div>'""")
    result = [piece async for piece in worker.generate("CURRENT EXACT PROMPT", buffer_content=True)]
    assert result == ["PONG"]
    assert await page.evaluate("sends") == 1
    assert worker.timings["observer_last_probe"]["recovery_scrolls"] == 1


@pytest.mark.browser
async def test_lost_anchor_never_falls_back_to_remounted_historical_answers(page):
    observer = ResponseObserver(page, Settings(_env_file=None))
    await observer.bind()
    await observer.start(submitted_prompt="CURRENT EXACT PROMPT")
    await page.locator("#messages").evaluate("""el=>el.innerHTML=
      '<div data-role="user">CURRENT EXACT PROMPT</div>'+
      '<div data-role="assistant">CURRENT PARTIAL</div>'""")
    event = await asyncio.wait_for(observer.queue.get(), 2)
    assert event["text"] == "CURRENT PARTIAL"
    await page.locator("#messages").evaluate("""el=>el.innerHTML=
      '<div data-role="user">Earlier unrelated prompt</div>'+
      '<div data-role="assistant">OLD ANSWER MUST NOT LEAK</div>'""")
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(observer.queue.get(), 0.1)
    state, recovered = await observer.reconcile()
    assert not recovered and not state["has_valid_user_anchor"]
    assert state["current_assistant_candidates"] == 0
    await observer.close()


@pytest.mark.browser
async def test_busy_controls_and_repeated_probes_cannot_extend_a_real_stall(page):
    worker = await recovery_worker(page)
    worker.settings.first_content_timeout_seconds = 0.2
    await page.evaluate("""()=>{
      window.sends=0;
      window.start=()=>{
        sends++;
        document.querySelector('textarea').value='';
        document.querySelector('#stop').style.display='block';
        document.querySelector('#send').disabled=true;
      };
    }""")
    with pytest.raises(GatewayError) as caught:
        async for _ in worker.generate("CURRENT EXACT PROMPT"):
            pass
    assert caught.value.kind == "first_content_timeout"
    assert "not automatically replayed" in caught.value.message
    assert "No new answer or visible thinking" in caught.value.message
    assert worker.timings["timeout_generation_seconds"] < 1
    assert await page.evaluate("sends") == 1
    assert worker.timings["observer_reconciliations"] >= 1
    # A later ordinary request works; the failed prompt was not retried.
    await page.evaluate("""()=>{
      document.querySelector('#stop').style.display='none';
      document.querySelector('#send').disabled=false;
    }""")
    await worker.prepare(None, False)
    worker.settings.first_content_timeout_seconds = 2
    await page.evaluate(START)
    assert [x async for x in worker.generate("A NEW EXPLICIT PROMPT", buffer_content=True)] == [
        "PONG"
    ]


@pytest.mark.browser
async def test_reconciliation_deduplicates_receipts_and_ignores_other_run(page):
    observer = ResponseObserver(page, Settings(_env_file=None))
    await observer.bind()
    await observer.start()
    event = {
        "type": "text",
        "text": "PONG",
        "reasoning": "",
        "sequence": 1,
        "run_id": observer.run_id,
    }
    assert observer.receive(event)
    assert not observer.receive(event)
    assert not observer.receive({**event, "sequence": 2, "run_id": "other-run"})
    assert observer.queue.qsize() == 1
    await observer.close()


@pytest.mark.browser
async def test_closed_observer_releases_unmounted_history_rows(page):
    await page.locator("#messages").evaluate("""holder=>{
      const old=document.createElement('div');old.dataset.role='user';
      old.id='memory-old-user';old.textContent='OLD_HISTORY '.repeat(10000);
      holder.append(old);window.detachedHistory=new WeakRef(old);
    }""")
    observer = ResponseObserver(page, Settings(_env_file=None, response_stable_ms=0))
    await observer.bind()
    await observer.start(submitted_prompt="NEW_UNSENT_PROMPT")
    await page.evaluate("document.querySelector('#memory-old-user').remove()")
    await observer.close()
    cdp = await page.context.new_cdp_session(page)
    try:
        for _ in range(3):
            await cdp.send("HeapProfiler.collectGarbage")
        assert not await page.evaluate("!!window.detachedHistory.deref()")
    finally:
        await cdp.detach()
