import json

import pytest

from app.conversations.hybrid import HybridConversations
from app.errors import GatewayError
from tests.unit.test_hybrid import continuation, request, run
from tests.unit.test_sticky_chat import sticky


async def saved_session(tmp_path):
    service, worker = sticky()
    path = tmp_path / "continuity.json"
    service.hybrid = HybridConversations(service.settings, path)
    job = request()
    await run(service, job)
    service.hybrid = HybridConversations(service.settings, path)
    return service, worker, job, path


async def test_restored_session_is_verified_before_any_new_prompt(tmp_path):
    service, worker, first, path = await saved_session(tmp_path)
    events = []
    original = worker.prepare

    async def verify(expected):
        events.append("verify")
        return "legacy_visible"

    async def prepare(*args):
        events.append("prepare")
        await original(*args)

    worker.adapter.verify_checkpoint = verify
    worker.prepare = prepare
    url = worker.page.url
    await run(service, request(continuation(first)))
    assert events == ["verify", "prepare"]
    assert worker.page.url == url
    assert "Audit the complete original source" not in worker.prompts[-1]
    assert service.metrics.samples[-1]["restart_chat_verification"] == "legacy_visible"
    assert json.loads(path.read_text())["version"] == 2


async def test_unverified_restored_chat_keeps_checkpoint_without_send_or_replacement(tmp_path):
    service, worker, first, path = await saved_session(tmp_path)

    async def missing(expected):
        return None

    worker.adapter.verify_checkpoint = missing
    url = worker.page.url
    with pytest.raises(GatewayError) as error:
        await run(service, request(continuation(first)))
    assert error.value.kind == "continuity_verification_pending"
    assert worker.page.url == url
    assert len(worker.prompts) == 1 and len(worker.prepared) == 1
    assert service.hybrid.data["agent-a"].restore_required
    assert json.loads(path.read_text())["records"][0]["url"] == url


async def test_changed_tab_during_restart_verification_is_not_used(tmp_path):
    service, worker, first, _ = await saved_session(tmp_path)

    async def changed(expected):
        worker.page.url = "https://chat.deepseek.com/a/unrelated"
        return "matched"

    worker.adapter.verify_checkpoint = changed
    with pytest.raises(GatewayError) as error:
        await run(service, request(continuation(first)))
    assert error.value.kind == "continuity_verification_pending"
    assert len(worker.prompts) == 1
    assert service.hybrid.data["agent-a"].url != worker.page.url


def test_legacy_checkpoint_migrates_without_losing_association(tmp_path):
    service, _ = sticky()
    path = tmp_path / "continuity.json"
    cache = HybridConversations(service.settings, path)
    cache.retain_locator(
        "agent-a", "0", request(), "https://chat.deepseek.com/a/test", delivered=True
    )
    data = json.loads(path.read_text())
    data["version"] = 1
    data["records"][0].pop("native_tail")
    path.write_text(json.dumps(data))
    restored = HybridConversations(service.settings, path)
    assert not restored.checkpoint_error
    assert restored.data["agent-a"].restore_required
    assert restored.data["agent-a"].native_tail is None
    restored.save()
    assert json.loads(path.read_text())["version"] == 2


def test_fingerprint_storage_rejects_raw_text_or_unknown_fields(tmp_path):
    service, _ = sticky()
    path = tmp_path / "continuity.json"
    cache = HybridConversations(service.settings, path)
    cache.retain_locator(
        "agent-a", "0", request(), "https://chat.deepseek.com/a/test", delivered=True
    )
    data = json.loads(path.read_text())
    data["records"][0]["native_tail"] = {"prompt": "FORBIDDEN_PRIVATE_TEXT"}
    path.write_text(json.dumps(data))
    restored = HybridConversations(service.settings, path)
    assert restored.checkpoint_error and not restored.data
