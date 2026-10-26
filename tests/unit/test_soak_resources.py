import copy
from types import SimpleNamespace

import pytest

from scripts.soak_resources import Resources


def idle_sample():
    return {
        "elapsed_seconds": 180,
        "orphaned_owned_processes": 0,
        "request_owners": 0,
        "service_owners": 0,
        "pending": 0,
        "retiring_targets": 0,
        "tasks": 12,
        "gateway_handles": 160,
        "gateway_rss": 100 * 1024**2,
        "browser_processes": 20,
        "browser_rss": 1200 * 1024**2,
        "harness": {
            "handles": 28,
            "heapUsed": 50 * 1024**2,
            "rss": 180 * 1024**2,
            "activeAgents": 1,
        },
    }


@pytest.mark.parametrize(
    "field",
    ["request_owners", "service_owners", "pending", "retiring_targets", "orphaned_owned_processes"],
)
def test_soak_refuses_unsettled_ownership(field):
    resources = Resources()
    baseline = idle_sample()
    resources.check(baseline)
    failed = copy.deepcopy(baseline)
    failed[field] = 1
    with pytest.raises(RuntimeError):
        resources.check(failed)


def test_soak_refuses_agent_and_heap_growth():
    resources = Resources()
    baseline = idle_sample()
    resources.check(baseline)
    for field, value in (("activeAgents", 2), ("heapUsed", 200 * 1024**2)):
        failed = copy.deepcopy(baseline)
        failed["harness"][field] = value
        with pytest.raises(RuntimeError):
            resources.check(failed)


def test_soak_requires_actual_warmup_before_baseline():
    resources = Resources()
    sample = idle_sample()
    sample["elapsed_seconds"] = 179
    resources.check(sample)
    assert resources.baseline is None
    sample["elapsed_seconds"] = 180
    resources.check(sample)
    assert resources.baseline is sample


def test_soak_viewport_bound_does_not_discard_provider_history():
    resources = Resources()
    sample = idle_sample()
    sample.update(provider_mounted_rows=160, provider_history_rows=10000)
    resources.check(sample)
    sample["provider_mounted_rows"] = 161
    with pytest.raises(RuntimeError, match="mounted-row window"):
        resources.check(sample)


def test_soak_does_not_claim_old_children_of_a_reused_parent_pid(monkeypatch):
    import scripts.soak_resources as module

    # Windows preserves the creator PID after that creator exits. A new gateway
    # can receive that same PID while an unrelated older browser stays open.
    table = {
        10: {"parent": 1, "name": "python.exe"},
        20: {"parent": 10, "name": "node.exe"},
        30: {"parent": 20, "name": "chrome.exe"},
        40: {"parent": 10, "name": "chrome.exe"},
    }
    times = {10: 1000, 20: 500, 30: 600, 40: 1100}
    monkeypatch.setattr(module, "process_table", lambda: table)
    monkeypatch.setattr(
        module,
        "metadata",
        lambda pid: {"created": times[pid], "rss": 1, "handles": 1} if pid in times else None,
    )
    resources = Resources()
    sample = resources.sample(SimpleNamespace(pid=10))
    assert sample["browser_processes"] == 1
    assert sample["owned_descendants"] == 1
    assert (20, 500) not in resources.owned
    assert (30, 600) not in resources.owned


def test_soak_still_detects_a_real_orphan_with_its_identity(monkeypatch):
    import scripts.soak_resources as module

    table = {
        10: {"parent": 1, "name": "python.exe"},
        20: {"parent": 10, "name": "chrome.exe"},
    }
    times = {10: 1000, 20: 1100}
    now = [0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(module, "process_table", lambda: table)
    monkeypatch.setattr(
        module,
        "metadata",
        lambda pid: {"created": times[pid], "rss": 1, "handles": 1} if pid in times else None,
    )
    resources = Resources()
    resources.sample(SimpleNamespace(pid=10))
    del table[10], times[10]
    table[11], times[11] = {"parent": 1, "name": "python.exe"}, 2000
    now[0] = 31
    sample = resources.sample(SimpleNamespace(pid=11))
    assert sample["orphaned_owned_processes"] == 1
    assert sample["orphaned_processes"][0]["pid"] == 20
    assert sample["orphaned_processes"][0]["created"] == 1100
    with pytest.raises(RuntimeError, match="outlived restart cleanup"):
        resources.check(sample)
