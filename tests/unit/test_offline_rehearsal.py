import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import httpx
import pytest

from app.config import Settings
from app.errors import GatewayError
from app.main import create_app
from app.offline_rehearsal import CASES, OfflineRehearsals
from app.target_audit import AuditStore, digest
from tests.fakes import fake_lifespan


def test_windows_junction_cannot_read_or_remove_another_stores_fixture(tmp_path):
    if os.name != "nt":
        pytest.skip("NTFS junction regression")
    outside = OfflineRehearsals(tmp_path / "outside")
    saved = outside.create("disconnect", {"kind": "example"})
    inside = OfflineRehearsals(tmp_path / "inside")
    inside.directory.mkdir()
    link = inside.directory / saved["id"]
    target = outside.directory / saved["id"]
    subprocess.run(
        ["cmd.exe", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True
    )
    try:
        for operation in (
            lambda: inside.load(saved["id"]),
            lambda: inside.remove(saved["id"], saved["sha256"]),
        ):
            with pytest.raises(GatewayError, match="Linked|ownership"):
                operation()
        assert (target / "fixture.json").is_file() and (target / "record.har").is_file()
    finally:
        link.rmdir()  # Remove the junction entry itself; never recurse through it.


def test_capture_sanitization_preserves_only_structure_and_receipt_provenance(tmp_path):
    audit = AuditStore(tmp_path / "audit")
    service = OfflineRehearsals(tmp_path / "rehearsals")
    try:
        identity = audit.capture(
            "a" * 16,
            {
                "response": {
                    "status": 403,
                    "body": '{"token":"PRIVATE_TOKEN","email":"private@example.com","url":"https://private.invalid","id":12345}',
                }
            },
        )
        fixture = service.create(
            "malformed_response", {"kind": "evidence", "target": "a" * 16, "id": identity}, audit
        )
        serialized = json.dumps(fixture)
        assert all(
            term not in serialized
            for term in ("PRIVATE_TOKEN", "private@example", "private.invalid", "12345", '"token"')
        )
        assert (
            fixture["fixture"]["source"]["sha256"] == audit.evidence("a" * 16, identity)["sha256"]
        )
        assert fixture["fixture"]["status"] == 403
        action = "b" * 32
        audit.begin_action("a" * 16, action, "c" * 64)
        audit.finish_action("a" * 16, action, "uncertain", {"secret": "KEEP_PRIVATE"})
        captured = service.create(
            "disconnect", {"kind": "action", "target": "a" * 16, "id": action}, audit
        )
        assert "KEEP_PRIVATE" not in json.dumps(captured)
    finally:
        audit.close()


def test_fixture_integrity_and_interrupted_receipts_never_auto_replay(tmp_path):
    service = OfflineRehearsals(tmp_path / "rehearsals")
    fixture = service.create("disconnect", {"kind": "example"})
    service.receipts[fixture["id"]] = {"state": "running", "trace_id": "a" * 32}
    service.save()
    resumed = OfflineRehearsals(service.directory)
    assert resumed.receipts[fixture["id"]]["state"] == "interrupted" and not resumed.running
    path = service.directory / fixture["id"] / "record.har"
    path.write_text(path.read_text().replace("Offline rehearsal", "Changed page"))
    with pytest.raises(GatewayError, match="integrity"):
        service.load(fixture["id"])


@pytest.mark.parametrize("damage", ["invalid_json", "missing_har", "missing_metadata"])
def test_corrupt_fixture_can_be_previewed_and_retired_without_running(tmp_path, damage):
    service = OfflineRehearsals(tmp_path / "rehearsals")
    fixture = service.create("disconnect", {"kind": "example"})
    root = service.directory / fixture["id"]
    if damage == "invalid_json":
        (root / "record.har").write_text("{broken")
    else:
        (root / ("record.har" if damage == "missing_har" else "fixture.json")).unlink()
    assert service.catalog()["fixtures"][0]["state"] == "integrity_failed"
    preview = service.preview(fixture["id"])
    assert preview["recovery"] and preview["fixture"]["files"]
    with pytest.raises(GatewayError):
        service.remove(fixture["id"], fixture["sha256"])
    assert service.remove(fixture["id"], preview["sha256"])["state"] == "removed"
    assert not root.exists()


def test_retirement_preview_retains_unrecognized_files(tmp_path):
    service = OfflineRehearsals(tmp_path / "rehearsals")
    fixture = service.create("disconnect", {"kind": "example"})
    path = service.directory / fixture["id"] / "authored.txt"
    path.write_text("preserve")
    with pytest.raises(GatewayError, match="Unrecognized"):
        service.remove(fixture["id"], fixture["sha256"])
    assert path.read_text() == "preserve"


@pytest.mark.parametrize("failed_write", [1, 2])
async def test_receipt_write_failure_never_claims_phantom_work_or_undurable_pass(
    tmp_path, monkeypatch, failed_write
):
    import app.offline_rehearsal as module

    service = OfflineRehearsals(tmp_path / "rehearsals")
    fixture = service.create("disconnect", {"kind": "example"})

    async def local_replay(_):
        return {"state": "passed"}

    monkeypatch.setattr(service, "replay", local_replay)
    real_write, writes = module.write_text, 0

    def fail_once(*args, **kwargs):
        nonlocal writes
        writes += 1
        if writes == failed_write:
            raise OSError("Synthetic receipt failure")
        return real_write(*args, **kwargs)

    monkeypatch.setattr(module, "write_text", fail_once)
    if failed_write == 1:
        with pytest.raises(GatewayError) as error:
            await service.start(fixture["id"], fixture["sha256"])
        assert error.value.status == 503
        assert service.receipts == {} and not service.running and not service.jobs()
    else:
        await service.start(fixture["id"], fixture["sha256"])
        await service.close()
        assert service.receipts[fixture["id"]]["state"] == "interrupted"
        assert service.storage_warning and not service.running
        assert (
            OfflineRehearsals(service.directory).receipts[fixture["id"]]["state"] == "interrupted"
        )
    await service.start(fixture["id"], fixture["sha256"])
    await service.close()
    assert service.receipts[fixture["id"]]["state"] == "passed"
    assert OfflineRehearsals(service.directory).receipts[fixture["id"]]["state"] == "passed"


@pytest.mark.browser
@pytest.mark.parametrize("case", CASES)
async def test_real_har_replay_blocks_unmatched_http_and_websockets(tmp_path, case):
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    service = OfflineRehearsals(tmp_path / "rehearsals")
    fixture = service.create(case, {"kind": "example"})
    try:
        result = await service.replay(
            fixture["id"], unmatched_url=f"http://127.0.0.1:{server.server_port}/must-not-arrive"
        )
        assert result["state"] == "passed", result
        assert result["unmatched_http_blocked"] and result["websocket_blocked"]
        assert not hits
        assert result["response_attempts"] == (0 if case == "browser_race" else 1)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.browser
async def test_run_is_hash_bound_visible_and_durable(tmp_path):
    service = OfflineRehearsals(tmp_path / "rehearsals")
    fixture = service.create("malformed_response", {"kind": "example"})
    with pytest.raises(GatewayError, match="changed"):
        await service.start(fixture["id"], "0" * 64)
    receipt = await service.start(fixture["id"], fixture["sha256"])
    assert service.running and service.jobs()[0]["trace_id"] == receipt["trace_id"]
    with pytest.raises(GatewayError, match="running"):
        service.remove(fixture["id"], fixture["sha256"])
    await service.close()
    assert not service.running and service.receipts[fixture["id"]]["state"] == "passed"
    assert OfflineRehearsals(service.directory).receipts[fixture["id"]]["state"] == "passed"
    assert service.remove(fixture["id"], fixture["sha256"])["state"] == "removed"


async def test_api_auth_and_fixed_source_schema(tmp_path):
    settings = Settings(_env_file=None, local_api_key="synthetic")
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        app.state.rehearsals = OfflineRehearsals(tmp_path / "rehearsals")
        app.state.target_browser = SimpleNamespace(audit=None)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            assert (await client.get("/internal/operations/rehearsals")).status_code == 401
            client.headers["Authorization"] = "Bearer synthetic"
            created = await client.post(
                "/internal/operations/rehearsals/create",
                json={"case": "disconnect", "source": {"kind": "example"}},
            )
            assert (
                created.status_code == 200
                and created.json()["fixture"]["source"]["kind"] == "example"
            )
            bad = await client.post(
                "/internal/operations/rehearsals/create",
                json={
                    "case": "disconnect",
                    "source": {"kind": "example", "har": "/private/input.har"},
                },
            )
            assert bad.status_code == 400
            assert digest(created.json()["fixture"]) == created.json()["sha256"]
