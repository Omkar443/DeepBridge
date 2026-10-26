import asyncio
from time import perf_counter

import pytest
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from app.browser.worker import BrowserWorker
from app.config import Settings
from app.deepseek.adapter import DeepSeekUIAdapter
from app.errors import GatewayError
from app.protocol.events import RetryNotice
from tests.unit.test_browser_pipeline import HTML
from tests.unit.test_browser_pipeline import page as _page
from tests.unit.test_hybrid import continuation, request, run
from tests.unit.test_hybrid_browser import browser_service as _browser_service

page = _page
browser_service = _browser_service
pytestmark = pytest.mark.browser


async def worker_for(page, **options):
    settings = Settings(
        _env_file=None,
        network_retry_delay_seconds=0,
        response_stable_ms=0,
        response_completion_confirm_ms=250,
        observer_reconcile_interval_seconds=0.03,
        first_content_timeout_seconds=0.2,
        generation_idle_timeout_seconds=0.2,
        generation_timeout_seconds=4,
        network_response_grace_seconds=1,
        **options,
    )
    worker = BrowserWorker("network-check", page, settings)
    await worker.adapter.observer.bind()
    await page.evaluate("""()=>{
      window.sends=0;
      window.start=()=>{
        sends++;
        const user=document.createElement('div');user.dataset.role='user';
        user.textContent=document.querySelector('textarea').value;
        const answer=document.createElement('div');answer.dataset.role='assistant';
        document.querySelector('#messages').append(user,answer);
        document.querySelector('textarea').value='';
        document.querySelector('#send').disabled=true;
        document.querySelector('#stop').style.display='block';
        if(window.partial) answer.textContent='P';
        if(window.delay!=null)setTimeout(finish,window.delay);
      };
    }""")
    return worker


@pytest.mark.parametrize("failure", ["offline", "upstream"])
async def test_restore_retries_transient_loads_without_creating_another_chat(page, failure):
    visits = []

    async def route(request):
        visits.append(request.request.url)
        if "/a/saved" in request.request.url and visits.count(request.request.url) < 3:
            if failure == "offline":
                await request.abort("internetdisconnected")
            else:
                await request.fulfill(status=503, body="Temporarily unavailable")
        else:
            await request.fulfill(body=HTML)

    await page.route("https://chat.deepseek.com/**", route)
    await page.goto("https://chat.deepseek.com/")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None, network_retry_delay_seconds=0))
    assert await adapter.restore_chat("https://chat.deepseek.com/a/saved")
    assert visits == ["https://chat.deepseek.com/", *["https://chat.deepseek.com/a/saved"] * 3]
    assert page.url == "https://chat.deepseek.com/a/saved"


async def test_loading_shell_recovers_same_page_before_send(page):
    visits = 0

    async def route(request):
        nonlocal visits
        visits += 1
        await request.fulfill(body="<p>Loading</p>" if visits == 1 else HTML)

    await page.route("https://chat.deepseek.com/**", route)
    await page.goto("https://chat.deepseek.com/a/same-chat")
    adapter = DeepSeekUIAdapter(
        page,
        Settings(_env_file=None, page_ready_timeout_seconds=0.1, network_retry_delay_seconds=0),
    )
    await adapter.ensure_ready()
    assert visits == 2 and page.url == "https://chat.deepseek.com/a/same-chat"
    assert not await page.locator('[data-role="assistant"]').count()


async def test_disabled_send_recovers_before_one_real_click(page, monkeypatch):
    worker = await worker_for(page)
    original_wait = page.wait_for_function
    attempts = 0

    async def first_send_wait_times_out(expression, **kwargs):
        nonlocal attempts
        if "aria-disabled" in expression:
            attempts += 1
            if attempts == 1:
                # Inject the pre-click readiness failure only. A global 120ms
                # timeout can fail an unrelated editor lookup on a busy runner.
                await page.evaluate("document.querySelector('#send').disabled=false")
                raise PlaywrightTimeoutError("Injected Send readiness timeout")
        return await original_wait(expression, **kwargs)

    monkeypatch.setattr(page, "wait_for_function", first_send_wait_times_out)
    await page.evaluate("""()=>{
      document.querySelector('#send').disabled=true;
      window.delay=50;
    }""")
    result = [item async for item in worker.generate("EXACT ONCE", buffer_content=True)]
    assert "".join(item for item in result if isinstance(item, str)) == "PONG"
    assert await page.evaluate("sends") == 1
    assert attempts == 2


async def test_real_click_timeout_observes_existing_answer_without_second_send(page, monkeypatch):
    worker = await worker_for(page)
    await page.evaluate("window.delay=300")
    send = worker.adapter.send_prompt

    async def uncertain():
        await send()
        raise GatewayError("prompt_submission_timeout", "Synthetic uncertain click", 504)

    monkeypatch.setattr(worker.adapter, "send_prompt", uncertain)
    result = [item async for item in worker.generate("SENT ONCE", buffer_content=True)]
    assert "".join(item for item in result if isinstance(item, str)) == "PONG"
    assert await page.evaluate("sends") == 1
    assert worker.timings["submission_recovery"] == "observe_uncertain_send"


@pytest.mark.parametrize("partial", [False, True])
async def test_slow_response_recovers_after_first_or_idle_deadline_without_replay(page, partial):
    worker = await worker_for(page)
    await page.evaluate("partial=>{window.partial=partial;window.delay=450}", partial)
    result = [item async for item in worker.generate("CONTINUE THIS RESPONSE")]
    assert "".join(item for item in result if isinstance(item, str)) == "PONG"
    notices = [item for item in result if isinstance(item, RetryNotice)]
    assert len(notices) == 1 and notices[0].reason == "network_wait_existing_response"
    assert await page.evaluate("sends") == 1 and worker.submission.value == "completed"


@pytest.mark.parametrize("overall", [False, True])
async def test_persistent_stall_exits_and_preserves_uncertain_submission(page, overall):
    worker = await worker_for(page)
    worker.settings.first_content_timeout_seconds = 0.1
    worker.settings.network_response_grace_seconds = 1 if overall else 0.2
    # This case measures the post-Send response cap, not Chromium startup/input
    # latency. A separate case below covers an exhausted absolute request budget.
    if overall:
        worker.settings.generation_timeout_seconds = 0.8
    started = perf_counter()
    notices = []
    with pytest.raises(GatewayError) as caught:
        async for item in worker.generate("DO NOT REPLAY", deadline=started + 15):
            if isinstance(item, RetryNotice):
                notices.append(item)
    assert caught.value.kind == ("generation_timeout" if overall else "first_content_timeout")
    assert len(notices) == 1
    assert perf_counter() - started - worker.timings["submit_ms"] / 1000 < 5
    assert await page.evaluate("sends") == 1
    assert worker.submission.value == "submitted"
    assert "not automatically replayed" in caught.value.message


async def test_budget_exhausted_after_send_never_replays_or_adds_grace(page, monkeypatch):
    from app.browser import worker as worker_module

    worker = await worker_for(page)
    started = perf_counter()
    send = worker.adapter.send_prompt

    async def send_then_exhaust_budget():
        await send()
        monkeypatch.setattr(worker_module, "perf_counter", lambda: started + 30)

    monkeypatch.setattr(worker.adapter, "send_prompt", send_then_exhaust_budget)
    notices = []
    with pytest.raises(GatewayError) as caught:
        async with asyncio.timeout(10):
            async for item in worker.generate("NO REMAINING BUDGET", deadline=started + 15):
                if isinstance(item, RetryNotice):
                    notices.append(item)
    assert caught.value.kind == "generation_timeout"
    assert not notices and await page.evaluate("sends") == 1
    assert worker.submission.value == "submitted"


async def test_prompt_change_while_send_waits_cannot_be_dispatched(page):
    worker = await worker_for(page)
    page.set_default_timeout(120)
    await page.evaluate("""()=>{
      document.querySelector('#send').disabled=true;
      document.querySelector('textarea').addEventListener('input',()=>{
        setTimeout(()=>{
          document.querySelector('textarea').value='MANUAL EDIT';
          document.querySelector('#send').disabled=false;
        },250);
      },{once:true});
    }""")
    with pytest.raises(GatewayError) as caught:
        _ = [item async for item in worker.generate("ORIGINAL")]
    assert caught.value.kind == "browser_context_changed"
    assert await page.evaluate("sends") == 0


async def test_challenge_is_not_treated_as_network_failure(page):
    loads = 0

    async def route(request):
        nonlocal loads
        loads += 1
        await request.fulfill(body='<div id="captcha">Verify you are human</div>')

    await page.route("https://chat.deepseek.com/**", route)
    await page.goto("https://chat.deepseek.com/a/keep")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None, network_retry_delay_seconds=0))
    with pytest.raises(GatewayError) as caught:
        await adapter.ensure_ready()
    assert caught.value.kind == "service_challenge" and loads == 1


async def test_cancel_during_response_recovery_does_not_submit_again(page):
    worker = await worker_for(page)
    source = worker.generate("CANCEL RECOVERY")
    assert isinstance(await anext(source), RetryNotice)
    pending = asyncio.create_task(anext(source))
    await asyncio.sleep(0.02)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    await source.aclose()
    assert await page.evaluate("sends") == 1
    assert not worker.adapter.observer.active


async def test_recovery_notice_reaches_service_without_corrupting_tools_or_replaying_history(
    browser_service,
):
    service, worker, page = browser_service
    service.settings.hybrid_chat_reuse_until_failure = True
    service.settings.first_content_timeout_seconds = 0.2
    service.settings.generation_idle_timeout_seconds = 0.2
    service.settings.network_response_grace_seconds = 2
    service.settings.observer_reconcile_interval_seconds = 0.03
    await page.evaluate("""()=>{
      const schedule=window.setTimeout;
      window.setTimeout=(fn,ms,...args)=>schedule(fn,ms===80 ? 500 : ms,...args);
    }""")
    first = request()
    output = await run(service, first)
    assert any(isinstance(item, RetryNotice) for item in output)
    assert first._harness_response["tool_calls"][0]["function"]["name"] == "read"
    assert len(first._harness_response["tool_calls"]) == 1
    saved_url = page.url
    second = request(continuation(first))
    await run(service, second)
    assert page.url == saved_url and await page.evaluate("chats") == 1
    assert await page.evaluate("sends") == 2
    assert service.metrics.successful == 2
    assert service.scheduler.outstanding == 0 and not service.tasks
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"
