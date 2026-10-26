import json

import pytest

from app.conversations.hybrid import HybridConversations
from app.errors import GatewayError
from app.protocol.schemas import Message
from tests.unit.test_context_transfer_browser import configure
from tests.unit.test_hybrid import continuation, request, run
from tests.unit.test_hybrid_browser import browser_service as _browser_service

browser_service = _browser_service
pytestmark = pytest.mark.browser


@pytest.mark.parametrize("folded", [False, True])
async def test_restored_fingerprint_verifies_unicode_rows_before_continuation(
    browser_service, tmp_path, folded
):
    service, worker, page = await configure(browser_service, tmp_path)
    service.settings.ui_message_max_chars = 48000
    checkpoint = tmp_path / "metadata/continuity.json"
    service.hybrid = HybridConversations(service.settings, checkpoint)
    first = request([Message(role="user", content="PRIVATE_NATIVE_CONTEXT_汉🙂 " * 100)])
    await run(service, first)
    data = json.loads(checkpoint.read_text())
    assert data["version"] == 2 and data["records"][0]["native_tail"]
    assert "PRIVATE_NATIVE_CONTEXT" not in checkpoint.read_text()
    url = page.url
    service.hybrid = HybridConversations(service.settings, checkpoint)
    await page.evaluate("delete window.__gatewayCompletedTurn")
    if folded:
        await page.locator('[data-role="user"]').last.evaluate(
            "el=>el.textContent=Array.from(el.textContent.replace(/\\s+/g,' ').trim())"
            ".slice(0,200).join('')"
        )
    count = len(await page.evaluate("sentPrompts"))
    await run(service, request(continuation(first)))
    prompts = await page.evaluate("sentPrompts")
    assert len(prompts) == count + 1 and "PRIVATE_NATIVE_CONTEXT" not in prompts[-1]
    assert page.url == url and await page.evaluate("chats") == 1
    assert service.metrics.samples[-1]["restart_chat_verification"] == "matched"


async def test_wrong_restored_content_never_sends_or_creates_a_replacement(
    browser_service, tmp_path
):
    service, worker, page = await configure(browser_service, tmp_path)
    checkpoint = tmp_path / "metadata/continuity.json"
    service.hybrid = HybridConversations(service.settings, checkpoint)
    first = request()
    await run(service, first)
    service.hybrid = HybridConversations(service.settings, checkpoint)
    await page.locator('[data-role="assistant"]').last.evaluate(
        "el=>el.textContent='Different conversation content'"
    )
    count = len(await page.evaluate("sentPrompts"))
    with pytest.raises(GatewayError) as error:
        await run(service, request(continuation(first)))
    assert error.value.kind == "continuity_verification_pending"
    assert len(await page.evaluate("sentPrompts")) == count
    assert await page.evaluate("chats") == 1
    assert service.hybrid.data["agent-a"].restore_required


@pytest.mark.parametrize("owned_pending", [False, True])
async def test_restart_checks_latest_pair_and_only_adopts_an_owned_pending_turn(
    browser_service, tmp_path, owned_pending
):
    service, worker, page = await configure(browser_service, tmp_path)
    checkpoint = tmp_path / "metadata/continuity.json"
    service.hybrid = HybridConversations(service.settings, checkpoint)
    first = request()
    await run(service, first)
    pending = request(continuation(first))
    pending.messages[-1].content = "OWNED_UNFINISHED_INPUT_42"
    if owned_pending:
        service.hybrid.mark_pending("agent-a", pending, "OWNED_UNFINISHED_INPUT_42", page.url)
    await page.evaluate("""() => {
      const rows=[['user','OWNED_UNFINISHED_INPUT_42'],['assistant','Late completed answer']];
      for (const [role,text] of rows) {
        const row=document.createElement('div');row.dataset.role=role;row.textContent=text;
        document.querySelector('#messages').append(row);
      }
    }""")
    count = len(await page.evaluate("sentPrompts"))
    service.hybrid = HybridConversations(service.settings, checkpoint)
    job = request(
        [*pending.messages, Message(role="user", content="Proceed from preserved progress.")]
    )
    if owned_pending:
        await run(service, job)
        prompts = await page.evaluate("sentPrompts")
        assert len(prompts) == count + 1
        assert "OWNED_UNFINISHED_INPUT_42" not in prompts[-1]
        assert service.metrics.samples[-1]["restart_chat_verification"] == "pending_completed"
    else:
        with pytest.raises(GatewayError) as error:
            await run(service, job)
        assert error.value.kind == "continuity_verification_pending"
        assert len(await page.evaluate("sentPrompts")) == count
