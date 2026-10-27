import asyncio

import pytest

from app.errors import GatewayError
from app.protocol.schemas import Message
from tests.unit.test_context_transfer_browser import SEND, configure
from tests.unit.test_hybrid import continuation, request, run
from tests.unit.test_hybrid_browser import browser_service as _browser_service

browser_service = _browser_service
pytestmark = pytest.mark.browser


async def test_virtual_history_probe_failure_never_repeats_old_source_on_working_chat(
    browser_service, tmp_path, monkeypatch
):
    service, worker, page = await configure(browser_service, tmp_path)
    job = request([Message(role="user", content="ALREADY_REVIEWED_SOURCE_42\n" * 400)])
    await run(service, job)
    assert service.hybrid.data["agent-a"].receipt
    count = len(await page.evaluate("sentPrompts"))

    async def unavailable(**kwargs):
        raise AssertionError("A working completed-turn receipt must avoid full virtual-list scans")

    monkeypatch.setattr(worker.adapter, "conversation_signature", unavailable)
    for turn in range(3):
        messages = continuation(job)
        messages[-1].content = "NEW_EXACT_TOOL_EVIDENCE_" + str(turn) + "\n" + "detail " * 1500
        job = request(messages, epoch="handoff" if turn else "0")
        await run(service, job)
        prompts = await page.evaluate("sentPrompts")
        assert len(prompts) == count + 1
        assert "NEW_EXACT_TOOL_EVIDENCE_" + str(turn) in prompts[-1]
        assert "ALREADY_REVIEWED_SOURCE_42" not in prompts[-1]
        assert not prompts[-1].startswith("[SeekBridge multipart")
        assert service.metrics.samples[-1]["hybrid_sync"] == "native_tail_receipt"
        assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"
        count += 1
    assert await page.evaluate("chats") == 1


async def test_compacted_working_context_sends_only_novel_updates_and_current_tool_results(
    browser_service, tmp_path
):
    service, _, page = await configure(browser_service, tmp_path)
    first = request([Message(role="user", content="ORIGINAL_LARGE_DOSSIER\n" * 400)])
    await run(service, first)
    second = request(continuation(first))
    await run(service, second)
    current = continuation(second)
    compacted = [
        Message(role="system", content="New decision: retain counterevidence and check 42."),
        current[-2],
        current[-1],
        Message(role="user", content="Continue pending check 42."),
    ]
    before = len(await page.evaluate("sentPrompts"))
    await run(service, request(compacted, epoch="after-compaction"))
    prompts = await page.evaluate("sentPrompts")
    assert len(prompts) == before + 1
    assert "New decision: retain counterevidence" in prompts[-1]
    assert "Continue pending check 42" in prompts[-1]
    assert "Exact source evidence, including counterevidence" in prompts[-1]
    assert "ORIGINAL_LARGE_DOSSIER" not in prompts[-1]
    assert await page.evaluate("chats") == 1


async def test_restored_document_verifies_cached_native_tail_without_bulk_history_replay(
    browser_service, tmp_path
):
    service, worker, page = await configure(browser_service, tmp_path)
    first = request([Message(role="user", content="PRESERVED_NATIVE_WORK_42\n" * 300)])
    await run(service, first)
    receipt = service.hybrid.data["agent-a"].receipt
    source = await page.content()
    await page.route(page.url, lambda route: route.fulfill(body=source))
    await page.reload(wait_until="domcontentloaded")
    await page.evaluate(SEND)
    assert not await page.evaluate("Boolean(window.__gatewayCompletedTurn)")
    assert await worker.adapter.conversation_receipt(receipt) == receipt
    await run(service, request(continuation(first)))
    prompts = await page.evaluate("sentPrompts")
    assert len(prompts) == 1 and "PRESERVED_NATIVE_WORK_42" not in prompts[0]
    assert service.metrics.samples[-1]["hybrid_mode"] == "reuse"


async def malformed_next_answer(page):
    await page.evaluate("""() => {
      const nativeSend=send, invalidSend=sends+1;
      window.send=()=>{
        nativeSend();
        if(sends===invalidSend) setTimeout(()=>{
          document.querySelector('[data-role="assistant"]:last-child').textContent='{invalid';
        },65);
      };
    }""")


async def test_format_correction_uses_completed_pair_after_old_rows_unmount(
    browser_service, tmp_path, monkeypatch
):
    service, worker, page = await configure(browser_service, tmp_path)
    first = request([Message(role="user", content="Owned original canary source.")])
    await run(service, first)
    await malformed_next_answer(page)
    original_fill = worker.adapter.fill_prompt
    unmounted = False

    async def fill(prompt):
        nonlocal unmounted
        await original_fill(prompt)
        if prompt.startswith("[SeekBridge response format correction]"):
            await page.evaluate("""() => {
              document.querySelector('[data-role="user"]').remove();
              document.querySelector('[data-role="assistant"]').remove();
            }""")
            unmounted = True

    monkeypatch.setattr(worker.adapter, "fill_prompt", fill)
    job = request(continuation(first))
    await asyncio.wait_for(run(service, job), 15)
    prompts = await page.evaluate("sentPrompts")
    assert unmounted and len(prompts) == 3
    assert prompts[-1].startswith("[SeekBridge response format correction]")
    assert "Owned original canary source." not in prompts[-1]
    assert await page.evaluate("chats") == 1
    assert job._harness_response["content"] == "Evidence checked."
    assert service.metrics.samples[-1]["response_repair_verification"] == "completed_turn_receipt"


@pytest.mark.parametrize("changed", ["answer", "prompt", "extra_turn", "chat_url"])
async def test_format_correction_refuses_actual_native_changes_before_send(
    browser_service, tmp_path, monkeypatch, changed
):
    service, worker, page = await configure(browser_service, tmp_path)
    await malformed_next_answer(page)
    original_fill = worker.adapter.fill_prompt

    async def fill(prompt):
        await original_fill(prompt)
        if prompt.startswith("[SeekBridge response format correction]"):
            await page.evaluate(
                """changed => {
              if(changed==='chat_url') history.replaceState({},'', '/a/unrelated');
              else if(changed==='extra_turn') {
                const user=document.createElement('div'), answer=document.createElement('div');
                user.dataset.role='user';user.textContent='Manual extra prompt';
                answer.dataset.role='assistant';answer.textContent='Manual extra answer';
                document.querySelector('#messages').append(user,answer);
              } else [...document.querySelectorAll('[data-role="'+
                (changed==='prompt'?'user':'assistant')+'"]')].at(-1).textContent='Manual edit';
            }""",
                changed,
            )

    monkeypatch.setattr(worker.adapter, "fill_prompt", fill)
    job = request()
    with pytest.raises(GatewayError) as error:
        await asyncio.wait_for(run(service, job), 15)
    assert error.value.kind == "browser_context_changed"
    assert len(await page.evaluate("sentPrompts")) == 1
    assert await page.evaluate("chats") == 1
    assert job._harness_response is None
