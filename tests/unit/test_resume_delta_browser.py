import pytest

from app.browser.states import WorkerState
from app.conversations.hybrid import HybridConversations
from app.errors import GatewayError
from app.protocol.schemas import Message
from tests.unit.test_context_transfer_browser import configure
from tests.unit.test_hybrid import continuation, request, run
from tests.unit.test_hybrid_browser import browser_service as _browser_service

browser_service = _browser_service
pytestmark = pytest.mark.browser


@pytest.mark.parametrize("restart", [False, True])
async def test_chromium_timeout_then_continue_sends_delta_without_replaying_dossier(
    browser_service, tmp_path, restart
):
    service, worker, page = await configure(browser_service, tmp_path)
    checkpoint = tmp_path / "metadata/continuity.json"
    service.hybrid = HybridConversations(service.settings, checkpoint)
    first = request([Message(role="user", content="ALREADY_INGESTED_RESEARCH_42\n" * 400)])
    await run(service, first)
    url = page.url
    failed = request(continuation(first))
    failed.messages[-1].content = "PENDING_TOOL_RESULT_42"
    await page.evaluate("""() => {
      window.delayReply=true;
      const schedule=window.setTimeout;
      window.setTimeout=(fn,ms,...args)=>{
        const id=schedule(fn,ms===50 && window.delayReply ? 10000 : ms,...args);
        if(ms===50 && window.delayReply)window.delayedReply=id;
        return id;
      };
      document.querySelector('#stop').onclick=()=>{
        clearTimeout(window.delayedReply);
        document.querySelector('#stop').style.display='none';
        document.querySelector('#send').disabled=false;
      };
    }""")
    service.settings.first_content_timeout_seconds = 0.15
    service.settings.network_response_grace_seconds = 0
    with pytest.raises(GatewayError) as error:
        await run(service, failed)
    assert error.value.kind == "first_content_timeout"
    assert worker.timings["observer_at_failure"]["anchor_established"] is True
    assert service.hybrid.data["agent-a"].interrupted
    assert service.hybrid.data["agent-a"].history
    count = len(await page.evaluate("sentPrompts"))
    if restart:
        service.hybrid = HybridConversations(service.settings, checkpoint)
        await page.evaluate("delete window.__gatewayCompletedTurn")
    await page.evaluate("window.delayReply=false")
    service.settings.first_content_timeout_seconds = 10
    worker.state = WorkerState.READY
    service.scheduler.pool.available.put_nowait(worker)
    resumed = request([*failed.messages, Message(role="user", content="Continue research now")])
    await run(service, resumed)
    prompts = await page.evaluate("sentPrompts")
    assert len(prompts) == count + 1
    assert "Continue research now" in prompts[-1]
    assert "ALREADY_INGESTED_RESEARCH_42" not in prompts[-1]
    assert "PENDING_TOOL_RESULT_42" not in prompts[-1]
    assert not prompts[-1].startswith("[SeekBridge multipart")
    assert page.url == url and await page.evaluate("chats") == 1
    assert resumed._harness_response["tool_calls"][0]["function"]["name"] == "read"
