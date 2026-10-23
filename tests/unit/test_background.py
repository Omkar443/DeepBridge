import subprocess

import pytest

from app.cli.background import spawn_background


def test_background_job_detaches_and_does_not_retry_success(monkeypatch):
    calls = []
    for name, value in (
        ("DETACHED_PROCESS", 8),
        ("CREATE_NEW_PROCESS_GROUP", 512),
        ("CREATE_NO_WINDOW", 0x08000000),
        ("CREATE_BREAKAWAY_FROM_JOB", 0x01000000),
    ):
        monkeypatch.setattr(subprocess, name, value, raising=False)
    monkeypatch.setattr(subprocess, "Popen", lambda command, **kw: calls.append((command, kw)))
    spawn_background(["python", "owned-service.py"], stdin=subprocess.DEVNULL)
    assert len(calls) == 1
    assert calls[0][1]["creationflags"] & 0x01000000
    assert calls[0][1]["stdin"] == subprocess.DEVNULL


def test_background_only_falls_back_when_host_prohibits_job_breakaway(monkeypatch):
    calls = []
    for name, value in (
        ("DETACHED_PROCESS", 8),
        ("CREATE_NEW_PROCESS_GROUP", 512),
        ("CREATE_NO_WINDOW", 0x08000000),
        ("CREATE_BREAKAWAY_FROM_JOB", 0x01000000),
    ):
        monkeypatch.setattr(subprocess, name, value, raising=False)

    def spawn(command, **kwargs):
        calls.append(kwargs["creationflags"])
        if len(calls) == 1:
            error = OSError("host prohibits breakaway")
            error.winerror = 5
            raise error
        return "child"

    monkeypatch.setattr(subprocess, "Popen", spawn)
    assert spawn_background(["service"]) == "child"
    assert calls[0] & 0x01000000 and not calls[1] & 0x01000000
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: (_ for _ in ()).throw(OSError()))
    with pytest.raises(OSError):
        spawn_background(["service"])
