import pytest

from app.deepseek.adapter import DeepSeekUIAdapter
from app.errors import GatewayError
from app.protocol.schemas import Message
from tests.unit.test_browser_pipeline import page as _page
from tests.unit.test_context_transfer import deliver, fixture, manifest
from tests.unit.test_hybrid import request, run
from tests.unit.test_sticky_chat import sticky

page = _page


async def test_failed_thinking_restore_blocks_activation_and_resumes_exact_receipts(tmp_path):
    service, worker = fixture(tmp_path)
    states = []

    async def unavailable(enabled=None):
        states.append(enabled)
        if enabled is None:
            raise RuntimeError("Synthetic missing control")

    worker.adapter.configure_thinking = unavailable
    source = "Original evidence and counterevidence.\n" * 300
    with pytest.raises(GatewayError) as caught:
        await deliver(service, worker, source)
    assert caught.value.kind == "thinking_mode_unavailable"
    assert not any(p.startswith("[SeekBridge ACTIVATE") for p in worker.prompts)
    saved = manifest(tmp_path)
    assert saved["acknowledged"] == saved["total"] and saved["state"] == "staging"
    sent = len(worker.prompts)

    async def restored(enabled=None):
        states.append(enabled)

    worker.adapter.configure_thinking = restored
    await deliver(service, worker, source)
    assert len(worker.prompts) == sent + 1
    assert worker.prompts[-1].startswith("[SeekBridge ACTIVATE")
    assert manifest(tmp_path)["state"] == "completed"


async def test_no_tool_transfer_and_context_revision_preserve_requested_response_format(tmp_path):
    service, worker = fixture(tmp_path)
    await deliver(
        service, worker, "Exact source and JSON answer request.\n" * 300, job=request(tools=None)
    )
    activation = worker.prompts[-1]
    assert "No tools are available" in activation
    assert "function-response contract" not in activation and '"tool_calls"' not in activation

    service, worker = sticky()
    initial = [Message(role="user", content="Return JSON with only decision and evidence_ids.")]
    await run(service, request(initial, tools=None))
    await run(
        service,
        request(
            [Message(role="user", content="Return CSV with only decision.")],
            epoch="revised-format",
            tools=None,
        ),
    )
    assert "Return CSV with only decision" in worker.prompts[-1]
    assert '"tool_calls"' not in worker.prompts[-1]


@pytest.mark.parametrize("revision", ["reorder", "remove"])
async def test_authoritative_revision_preserves_order_and_revokes_removed_policy(revision):
    service, worker = sticky()
    alpha = Message(role="system", content="Current policy ALPHA.")
    beta = Message(role="system", content="Current policy BETA.")
    goal = Message(role="user", content="Apply the current ordered policies.")
    await run(service, request([alpha, beta, goal]))
    current = [beta, alpha, goal] if revision == "reorder" else [beta, goal]
    await run(service, request(current, epoch="revision-2"))
    prompt = worker.prompts[-1]
    assert "authoritative context revision" in prompt
    assert "absent from this revision are revoked" in prompt
    assert goal.content in prompt and beta.content in prompt
    if revision == "reorder":
        assert prompt.index(beta.content) < prompt.index(alpha.content) < prompt.index(goal.content)
    else:
        assert alpha.content not in prompt


@pytest.mark.browser
async def test_editor_mutation_after_fill_cannot_change_submitted_prompt(page):
    from app.config import Settings

    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None))
    await adapter.fill_prompt("Original complete evidence.")
    await page.locator("textarea").fill("Changed after verification.")
    with pytest.raises(GatewayError):
        await adapter.send_prompt()
    assert not await page.locator('[data-role="assistant"]').count()


@pytest.mark.browser
async def test_requested_thinking_cannot_silently_fall_back_to_ordinary_mode(page):
    from app.config import Settings

    await page.get_by_role("button", name="DeepThink", exact=True).evaluate("el => el.remove()")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None))
    with pytest.raises(GatewayError) as caught:
        await adapter.configure_thinking()
    assert caught.value.kind == "thinking_mode_unavailable"
    await adapter.configure_thinking(False)


@pytest.mark.browser
async def test_failed_thinking_toggle_has_typed_failure_and_sends_nothing(page):
    from app.config import Settings

    button = page.get_by_role("button", name="DeepThink", exact=True)
    await button.evaluate("el => {el.setAttribute('aria-pressed','false');el.onclick=()=>{};}")
    adapter = DeepSeekUIAdapter(page, Settings(_env_file=None, page_ready_timeout_seconds=0.05))
    with pytest.raises(GatewayError) as caught:
        await adapter.configure_thinking()
    assert caught.value.kind == "thinking_mode_unavailable"
    assert not await page.locator('[data-role="assistant"]').count()
