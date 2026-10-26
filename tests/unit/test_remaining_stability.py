import asyncio
import json
from types import SimpleNamespace

import pytest

from app.cli.files import write_text
from app.cli.runtime_logs import RotatingOutput
from app.config import Settings
from app.conversations.hybrid import HybridConversations, new_messages
from app.errors import GatewayError
from app.protocol.schemas import Message
from app.scheduler.throttle import SubmissionThrottle
from app.storage_budget import require_budget
from app.target_browser import TargetBrowserManager, TargetSession
from app.target_login import TargetLogin
from tests.unit.test_hybrid import request


@pytest.mark.parametrize("late", [False, True])
async def test_canceled_registration_closes_owned_context_even_when_launch_finishes_late(
    tmp_path, late
):
    manager = TargetBrowserManager(tmp_path / "targets")
    manager.close_timeout = 0.02
    entered, release, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def close():
        closed.set()

    context = SimpleNamespace(close=close)

    async def launch(_sid):
        if late:
            entered.set()
            await release.wait()
        return context, SimpleNamespace()

    async def install(_session):
        entered.set()
        await release.wait()

    manager._launch_target, manager._install_target_controls = launch, install
    task = asyncio.create_task(manager.register("https://example.com/"))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 1)
    assert not manager.sessions and not manager.opening
    if late:
        assert manager.retiring and not closed.is_set()
    else:
        assert closed.is_set()
    release.set()
    await asyncio.wait_for(closed.wait(), 1)
    await asyncio.sleep(0)
    await asyncio.gather(*manager.retiring.values(), return_exceptions=True)
    await asyncio.sleep(0)
    assert not manager.retiring
    manager.audit.close()


def seed_checkpoint(cache, key):
    cache.commit(
        key,
        "0",
        request(),
        Message(role="assistant", content="Synthetic answer"),
        "https://chat.deepseek.com/a/" + key,
        None,
        100,
        1,
    )


def test_fragment_receipt_cannot_confirm_delivery_of_the_entire_input(tmp_path):
    cache = HybridConversations(Settings(_env_file=None), tmp_path / "continuity.json")
    seed_checkpoint(cache, "one")
    original = cache.data["one"].history
    job = request([Message(role="user", content="Not yet completely delivered source. " * 500)])
    cache.mark_pending("one", job, "Only fragment one.", cache.data["one"].url, transport_part=True)
    cache.resolve_pending("one", None)
    assert cache.data["one"].history == original
    assert new_messages(job.messages, cache.data["one"], ledger=True) == job.messages


def test_damaged_record_is_quarantined_without_losing_valid_or_inactive_associations(tmp_path):
    path = tmp_path / "continuity.json"
    settings = Settings(_env_file=None, hybrid_chat_cache_size=1)
    cache = HybridConversations(settings, path)
    for key in ("valid", "damaged", "inactive"):
        seed_checkpoint(cache, key)
    raw = json.loads(path.read_text())
    raw["records"][1]["contract"] = "invalid"
    original = json.dumps(raw)
    path.write_text(original)
    restored = HybridConversations(settings, path)
    assert restored.checkpoint_error
    assert restored.get("valid").url.endswith("/valid")
    seed_checkpoint(restored, "new")
    assert {row["key"] for row in json.loads(path.read_text())["records"]} == {
        "valid",
        "inactive",
        "new",
    }
    quarantined = list(tmp_path.glob("*.corrupt-*"))
    assert len(quarantined) == 1 and quarantined[0].read_text() == original
    again = HybridConversations(settings, path)
    assert again.get("inactive").url.endswith("/inactive")
    with pytest.raises(GatewayError, match="Saved continuity"):
        again.candidate("damaged", "0", request())


def test_unrecoverable_checkpoint_never_overwrites_original_or_silently_creates_chat(tmp_path):
    path = tmp_path / "continuity.json"
    path.write_text("{broken-json")
    cache = HybridConversations(Settings(_env_file=None), path)
    seed_checkpoint(cache, "new")
    assert path.read_text() == "{broken-json"
    with pytest.raises(GatewayError):
        cache.candidate("unknown", "0", request())


async def test_repeated_login_polls_and_cancellation_leave_no_waiters():
    session = SimpleNamespace(
        origin="https://example.com",
        login_id="probe",
        login_state="pending",
        manual=True,
        context_closed=False,
        page_crashed=False,
        page=SimpleNamespace(is_closed=lambda: False),
        login_event=asyncio.Event(),
    )

    class Login(TargetLogin):
        def session(self, sid):
            return session

    login = Login()
    before = set(asyncio.all_tasks())
    for _ in range(100):
        await login.wait_login("probe", "probe", 0.001)
    pending = asyncio.create_task(login.wait_login("probe", "probe", 100))
    await asyncio.sleep(0)
    pending.cancel()
    await asyncio.gather(pending, return_exceptions=True)
    assert not (set(asyncio.all_tasks()) - before)


async def test_large_page_redaction_uses_one_consistent_cookie_snapshot(tmp_path):
    manager = TargetBrowserManager(tmp_path / "targets")
    calls = []

    async def human_cookies():
        calls.append("human")
        return [{"value": "HUMAN_COOKIE_SECRET"}]

    async def research_cookies():
        calls.append("research")
        return [{"value": "RESEARCH_COOKIE_SECRET"}]

    session = TargetSession(
        "https://example.com",
        SimpleNamespace(cookies=human_cookies),
        SimpleNamespace(),
        asyncio.Lock(),
        ("/",),
        (),
        (),
    )
    session.research_context = SimpleNamespace(cookies=research_cookies)
    session.auth_headers["authorization"] = "Bearer HEADER_CREDENTIAL_SECRET"
    page = {
        "links": [
            {
                "href": "/item?session=HUMAN_COOKIE_SECRET",
                "text": "RESEARCH_COOKIE_SECRET HEADER_CREDENTIAL_SECRET",
            }
            for _ in range(1000)
        ]
    }
    sanitized = await manager._page_details(session, page)
    assert calls == ["human", "research"]
    assert "COOKIE_SECRET" not in json.dumps(sanitized)
    assert "HEADER_CREDENTIAL_SECRET" not in json.dumps(sanitized)
    manager.audit.close()


@pytest.mark.parametrize("wall_jump", [-10000, 10000])
def test_account_cooldown_survives_restart_and_wall_clock_changes(tmp_path, monkeypatch, wall_jump):
    import app.scheduler.throttle as module

    clock = {"mono": 1000.0, "wall": 2000.0}
    monkeypatch.setattr(module, "perf_counter", lambda: clock["mono"])
    monkeypatch.setattr(module, "time", lambda: clock["wall"])
    settings = Settings(_env_file=None)
    path = tmp_path / "pacing.json"
    original = SubmissionThrottle(settings, path)
    delay = original.rejected()
    clock["mono"] += 2
    clock["wall"] += wall_jump
    restored = SubmissionThrottle(settings, path)
    assert restored.snapshot()["wait_seconds"] >= delay - 2
    assert (
        restored.snapshot()["recovery_seconds_remaining"]
        >= settings.submission_recovery_seconds - 2
    )
    assert restored.rejections == original.rejections


def test_runtime_log_rotation_is_bounded_and_disk_failure_cannot_crash_request(
    tmp_path, monkeypatch
):
    from pathlib import Path

    output = RotatingOutput(tmp_path / "service.log", max_bytes=100, backups=2)
    for _ in range(100):
        output.write("0123456789" * 4)
    files = list(tmp_path.iterdir())
    assert len(files) == 3 and all(file.stat().st_size <= 100 for file in files)

    def fail(*_args, **_kwargs):
        raise OSError("injected full disk")

    monkeypatch.setattr(Path, "open", fail)
    assert output.write("still bounded") == len("still bounded")
    assert output.dropped_bytes > 0


def test_storage_quota_preserves_existing_evidence_and_uncertain_receipts(tmp_path):
    evidence, receipt = tmp_path / "source.md", tmp_path / "pending.receipt"
    evidence.write_text("original research")
    receipt.write_text('{"state":"activation_pending"}')
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    with pytest.raises(GatewayError) as caught:
        require_budget(tmp_path, 1, additional=500)
    assert caught.value.kind == "storage_quota_exceeded"
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before


def test_atomic_local_write_recovers_from_transient_windows_sharing_lock(tmp_path, monkeypatch):
    from pathlib import Path

    replace = Path.replace
    attempts = []

    def locked_twice(source, destination):
        attempts.append(source)
        if len(attempts) <= 2:
            error = PermissionError("injected Windows sharing lock")
            error.winerror = 32
            raise error
        return replace(source, destination)

    monkeypatch.setattr(Path, "replace", locked_twice)
    target = tmp_path / "continuity.json"
    write_text(target, "complete metadata")
    assert target.read_text() == "complete metadata"
    assert len(attempts) == 3 and len(set(attempts)) == 1
    assert list(tmp_path.iterdir()) == [target]


async def test_stalled_close_releases_registry_and_tracks_cleanup_without_blocking_other_target(
    tmp_path,
):
    manager = TargetBrowserManager(tmp_path / "targets")
    manager.close_timeout = 0.02
    started, release = asyncio.Event(), asyncio.Event()

    async def close():
        started.set()
        await release.wait()

    session = TargetSession(
        "https://example.com",
        SimpleNamespace(close=close),
        SimpleNamespace(),
        asyncio.Lock(),
        ("/",),
        (),
        (),
    )
    manager.sessions["original"] = session
    closing = asyncio.create_task(manager.close_target("original"))
    await started.wait()
    assert not manager._guard.locked() and "original" not in manager.sessions
    assert manager.retiring and session.closing
    result = await asyncio.wait_for(closing, 1)
    assert not result["closed"] and result["state"] == "closing"
    # Registry operations for other origins can proceed while teardown is pending.
    async with asyncio.timeout(0.1):
        async with manager._guard:
            manager.sessions["other"] = SimpleNamespace()
    release.set()
    await asyncio.gather(*manager.retiring.values())
    await asyncio.sleep(0)
    assert not manager.retiring
    manager.sessions.clear()
    manager.audit.close()


async def test_failed_target_launch_releases_reserved_profile(tmp_path):
    manager = TargetBrowserManager(tmp_path / "targets")

    async def launch(_sid):
        raise OSError("fixture launch failure")

    manager._launch_target = launch
    from app.errors import GatewayError

    with pytest.raises(GatewayError):
        await manager.register("https://example.com/")
    await asyncio.sleep(0)
    assert not manager.opening and not manager.retiring and not manager.sessions
    manager.audit.close()
