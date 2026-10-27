"""Bounded, isolated HAR rehearsals from private evidence structure or failure receipts."""

import asyncio
import hashlib
import json
import re
import time
from pathlib import Path
from uuid import uuid4

from app.cli.files import write_text
from app.errors import GatewayError
from app.storage_budget import require_budget
from app.target_audit import digest, fail

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://rehearsal.invalid"
CASES = ("malformed_response", "disconnect", "delayed_reply", "browser_race")
PAGE = (
    "<!doctype html><title>Offline rehearsal</title>"
    '<button id="confirm" data-revision="1">Continue</button>'
    '<script>window.actions=0;document.querySelector("button").onclick=()=>window.actions++;</script>'
)


def structural_body(response):
    """Preserve bounded JSON types only; never carry a captured string or key into HAR."""
    raw = response.get("body", "")
    if not isinstance(raw, str) or len(raw) > 65536:
        return '{"sanitized":"response omitted"}'

    def shape(value, depth=0):
        if depth > 8:
            return "[depth limit]"
        if isinstance(value, dict):
            return {
                "field_" + str(i): shape(v, depth + 1)
                for i, v in enumerate(list(value.values())[:20])
            }
        if isinstance(value, list):
            return [shape(v, depth + 1) for v in value[:10]]
        if isinstance(value, str):
            return "[sanitized string]"
        if type(value) in {int, float}:
            return 0
        return value if value is None or isinstance(value, bool) else "[sanitized]"

    try:
        return json.dumps(shape(json.loads(raw)), allow_nan=False)[:16384]
    except (ValueError, RecursionError):
        return '{"sanitized":"non-JSON response"}'


def make_har(body, status=200):
    entries = []
    for path, text, mime in (("/", PAGE, "text/html"), ("/response", body, "application/json")):
        entries.append(
            {
                "startedDateTime": "2026-01-01T00:00:00.000Z",
                "time": 0,
                "request": {
                    "method": "GET",
                    "url": ORIGIN + path,
                    "httpVersion": "HTTP/1.1",
                    "headers": [],
                    "queryString": [],
                    "cookies": [],
                    "headersSize": -1,
                    "bodySize": 0,
                },
                "response": {
                    "status": 200 if path == "/" else status,
                    "statusText": "Recorded",
                    "httpVersion": "HTTP/1.1",
                    "headers": [{"name": "content-type", "value": mime}],
                    "cookies": [],
                    "content": {"size": len(text.encode()), "mimeType": mime, "text": text},
                    "redirectURL": "",
                    "headersSize": -1,
                    "bodySize": len(text.encode()),
                },
                "cache": {},
                "timings": {"send": 0, "wait": 0, "receive": 0},
            }
        )
    return {
        "log": {
            "version": "1.2",
            "creator": {"name": "DeepBridge sanitized rehearsal", "version": "1"},
            "entries": entries,
        }
    }


class OfflineRehearsals:
    def owned_path(self, *parts):
        """Refuse links/reparse ancestors before touching private fixture storage."""
        root = self.directory.absolute()
        path = root.joinpath(*parts)
        try:
            if (
                root.resolve() != root
                or path.resolve() != path
                or root.is_symlink()
                or path.is_symlink()
                or (hasattr(root, "is_junction") and root.is_junction())
                or (hasattr(path, "is_junction") and path.is_junction())
                or not (path == root or path.is_relative_to(root))
            ):
                fail("Linked or escaped rehearsal storage is retained for review.", 409)
        except (OSError, RuntimeError):
            fail("Rehearsal storage ownership could not be verified.", 409)
        return path

    def __init__(self, directory=None):
        self.directory = Path(directory or ROOT / ".data/operations/rehearsals")
        self.tasks, self.receipts = {}, {}
        self.storage_warning = None
        try:
            path = self.owned_path("receipts.json")
        except GatewayError:
            return  # Keep the gateway available; storage operations refuse this root.
        if path.exists() and not path.is_symlink() and path.stat().st_size < 262144:
            try:
                self.receipts = json.loads(path.read_text())
                for value in self.receipts.values():
                    if value.get("state") == "running":
                        value["state"] = "interrupted"
            except (OSError, ValueError, TypeError, AttributeError):
                self.receipts = {}

    @property
    def running(self):
        return any(not task.done() for task in self.tasks.values())

    def save(self, receipts=None):
        values = self.receipts if receipts is None else receipts
        write_text(self.owned_path("receipts.json"), json.dumps(values))
        self.receipts = values
        self.storage_warning = None

    def catalog(self, audit=None):
        self.owned_path()
        fixtures = []
        for path in sorted(
            self.directory.iterdir() if self.directory.exists() else [], reverse=True
        ):
            if not re.fullmatch(r"[a-f0-9]{32}", path.name):
                continue
            if len(fixtures) >= 100:
                break
            try:
                fixture = self.load(path.name)
                fixtures.append(
                    {
                        "id": path.name,
                        "sha256": digest(fixture),
                        "case": fixture["case"],
                        "source": fixture["source"],
                        "created_at": fixture["created_at"],
                        "receipt": self.receipts.get(path.name),
                    }
                )
            except (OSError, ValueError, GatewayError):
                fixtures.append({"id": path.name, "state": "integrity_failed"})
        failures = []
        if audit:
            failures = [
                dict(row)
                for row in audit.db.execute(
                    "SELECT target,id,state FROM actions WHERE state IN ('uncertain','failed') "
                    "ORDER BY rowid DESC LIMIT 50"
                )
            ]
        return {
            "cases": list(CASES),
            "fixtures": fixtures,
            "failures": failures,
            "running": self.running,
            "automatic_replay": False,
            "storage_warning": self.storage_warning,
        }

    def create(self, case, source, audit=None):
        self.owned_path()
        if case not in CASES:
            fail("Choose a supported offline failure class.")
        if (
            sum(
                bool(re.fullmatch(r"[a-f0-9]{32}", p.name))
                for p in (self.directory.iterdir() if self.directory.exists() else [])
            )
            >= 100
        ):
            fail("Rehearsal storage is unavailable or full; keep at most 100 fixtures.", 409)
        body, status, provenance = '{"sanitized":"local example"}', 200, {"kind": "example"}
        if source["kind"] != "example":
            if audit is None:
                fail("Captured evidence service is unavailable.", 503)
            if source["kind"] == "evidence":
                record = audit.evidence(source["target"], source["id"])
                body = structural_body(record.get("response", {}))
                status = record.get("response", {}).get("status", 200)
                sha = record["sha256"]
            elif source["kind"] == "action":
                record = audit.action_result(source["target"], source["id"])
                if not record or record["state"] not in {"uncertain", "failed"}:
                    fail("Choose a captured failed or uncertain action receipt.")
                sha = digest(record)
            else:
                fail("Unknown fixture source.")
            provenance = {
                "kind": source["kind"],
                "target": source["target"],
                "id": source["id"],
                "sha256": sha,
            }
        if case == "malformed_response":
            body = body[:-1]  # Controlled parser failure over the sanitized JSON structure.
        if not isinstance(status, int) or not 200 <= status <= 599:
            status = 200
        har = make_har(body, status)
        fixture = {
            "format": 1,
            "case": case,
            "source": provenance,
            "created_at": time.time(),
            "har_sha256": digest(har),
            "body": body,
            "status": status,
            "transformation": (
                "Structural surrogate: keys, strings, numbers, URLs and credentials removed. "
                "Failure behavior injected locally."
            ),
        }
        require_budget(self.directory, 32 * 1024**2, additional=262144, label="Offline rehearsals")
        identity = uuid4().hex
        root = self.owned_path(identity)
        root.mkdir(parents=True, mode=0o700)
        write_text(root / "record.har", json.dumps(har))
        write_text(root / "fixture.json", json.dumps(fixture))
        return {"id": identity, "sha256": digest(fixture), "fixture": fixture}

    def load(self, identity):
        if not re.fullmatch(r"[a-f0-9]{32}", identity):
            fail("Unknown rehearsal fixture.")
        self.owned_path(identity)
        values = []
        for name in ("fixture.json", "record.har"):
            path = self.owned_path(identity, name)
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 262144:
                fail("Fixture is missing or exceeds its storage limit.", 409)
            try:
                values.append(json.loads(path.read_text()))
            except (OSError, ValueError, RecursionError):
                fail("Fixture content is unreadable; inspect its retirement preview.", 409)
        fixture, har = values
        if (
            not isinstance(fixture, dict)
            or not isinstance(har, dict)
            or not isinstance(fixture.get("body"), str)
            or len(fixture["body"]) > 16384
            or type(fixture.get("status")) is not int
            or not 200 <= fixture["status"] <= 599
            or not isinstance(fixture.get("source"), dict)
            or not isinstance(fixture.get("created_at"), (float, int))
        ):
            fail("Unsupported fixture metadata.", 409)
        if fixture.get("case") not in CASES or digest(har) != fixture.get("har_sha256"):
            fail("Fixture integrity check failed.", 409)
        # Rebuild the allowed HAR. Edited HTML, requests or attachment paths never execute.
        if har != make_har(fixture["body"], fixture["status"]):
            fail("The rehearsal contains unsupported content.", 409)
        return fixture

    def retirement_manifest(self, identity):
        if not re.fullmatch(r"[a-f0-9]{32}", identity):
            fail("Unknown rehearsal fixture.")
        root = self.owned_path(identity)
        if not root.is_dir():
            fail("Fixture storage is missing.", 404)
        if any(p.name not in {"fixture.json", "record.har"} for p in root.iterdir()):
            fail("Unrecognized fixture files are retained for manual review.", 409)
        files = []
        for name in ("fixture.json", "record.har"):
            path = self.owned_path(identity, name)
            if not path.exists():
                continue
            stat = path.stat()
            if not path.is_file() or stat.st_nlink != 1 or stat.st_size > 32 * 1024**2:
                fail("Unsupported fixture file is retained for manual review.", 409)
            sha = hashlib.sha256()
            with path.open("rb") as handle:
                while block := handle.read(65536):
                    sha.update(block)
            files.append({"name": name, "bytes": stat.st_size, "sha256": sha.hexdigest()})
        return files

    def preview(self, identity):
        try:
            value = self.load(identity)
            return {"id": identity, "sha256": digest(value), "fixture": value}
        except (GatewayError, OSError, ValueError):
            files = self.retirement_manifest(identity)
            return {
                "id": identity,
                "sha256": digest(files),
                "recovery": True,
                "fixture": {
                    "state": "integrity_failed",
                    "files": files,
                    "action": (
                        "Remove only these owned local fixture files. "
                        "Original evidence is preserved."
                    ),
                },
            }

    async def start(self, identity, expected):
        if self.running:
            fail("An offline rehearsal is already running.", 409)
        fixture = self.load(identity)
        if digest(fixture) != expected:
            fail("Fixture changed. Inspect its current preview first.", 409)
        receipt = {
            "state": "running",
            "fixture_sha256": expected,
            "trace_id": uuid4().hex,
            "started_at": time.time(),
            "automatic_replay": False,
        }
        try:
            self.save({**self.receipts, identity: receipt})
        except OSError:
            raise GatewayError(
                "rehearsal_storage_unavailable",
                "Rehearsal was not started because its receipt could not be saved.",
                503,
            ) from None

        async def execute():
            try:
                async with asyncio.timeout(30):
                    result = await self.replay(identity)
                    if digest(self.load(identity)) != expected:
                        result = {"state": "failed", "reason": "fixture_changed_during_rehearsal"}
            except asyncio.CancelledError:
                result = {"state": "interrupted", "reason": "rehearsal_cancelled"}
            except Exception:
                result = {"state": "failed", "reason": "local_browser_or_fixture_unavailable"}
            try:
                self.save(
                    {**self.receipts, identity: {**receipt, **result, "finished_at": time.time()}}
                )
            except (OSError, GatewayError):
                self.receipts[identity] = {
                    **receipt,
                    "state": "interrupted",
                    "reason": "receipt_storage_unavailable",
                    "finished_at": time.time(),
                }
                self.storage_warning = (
                    "Rehearsal result was not saved. "
                    "Inspect storage before another explicit local run."
                )

        self.tasks[identity] = asyncio.create_task(execute(), name="offline-rehearsal-" + identity)
        return receipt

    async def replay(self, identity, *, unmatched_url="https://unmatched.invalid/never"):
        from playwright.async_api import async_playwright

        fixture = self.load(identity)
        attempts, sockets, handlers = [], [], set()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                channel="chromium",
                chromium_sandbox=True,
                args=["--disable-background-networking", "--no-proxy-server"],
            )
            try:
                context = await browser.new_context(service_workers="block", offline=True)
                context.set_default_timeout(5000)
                await context.route_from_har(
                    self.directory / identity / "record.har", not_found="abort", update=False
                )

                async def block_socket(ws):
                    sockets.append(ws.url)
                    await ws.close(code=1000, reason="Offline rehearsal")

                await context.route_web_socket("**", block_socket)

                async def response_route(route):
                    task = asyncio.current_task()
                    handlers.add(task)
                    attempts.append(route.request.url)
                    try:
                        if fixture["case"] == "disconnect":
                            await route.abort("connectionreset")
                        else:
                            if fixture["case"] == "delayed_reply":
                                await asyncio.sleep(0.35)
                            await route.fallback()
                    finally:
                        handlers.discard(task)

                await context.route(ORIGIN + "/response", response_route)
                page = await context.new_page()
                await page.goto(ORIGIN + "/", wait_until="domcontentloaded")
                if fixture["case"] == "browser_race":
                    observed = await page.locator("#confirm").get_attribute("data-revision")
                    await page.locator("#confirm").evaluate("el=>el.dataset.revision='2'")
                    outcome = await page.evaluate(
                        """expected=>{
                            const el=document.querySelector('#confirm');
                            if(el.dataset.revision!==expected)return 'revision_changed';
                            el.click();return 'clicked';
                        }""",
                        observed,
                    )
                    protected = (
                        outcome == "revision_changed" and await page.evaluate("window.actions") == 0
                    )
                else:
                    outcome = await page.evaluate(
                        """async ({url,delayed})=>{
                        try {
                            const signal=AbortSignal.timeout(delayed?80:3000);
                            const response=await fetch(url,{signal});
                            JSON.parse(await response.text());return 'parsed';
                        }
                        catch(error){return error.name;}
                    }""",
                        {
                            "url": ORIGIN + "/response",
                            "delayed": fixture["case"] == "delayed_reply",
                        },
                    )
                    expected = {
                        "malformed_response": {"SyntaxError"},
                        "disconnect": {"TypeError"},
                        "delayed_reply": {"TimeoutError", "AbortError"},
                    }
                    protected = outcome in expected[fixture["case"]] and len(attempts) == 1
                unmatched = await page.evaluate(
                    "async url=>{try{await fetch(url);return false;}catch{return true;}}",
                    unmatched_url,
                )
                websocket = await page.evaluate(
                    """()=>new Promise(resolve=>{const ws=new WebSocket('wss://unmatched.invalid/socket');ws.onclose=()=>resolve(true);ws.onerror=()=>resolve(true);setTimeout(()=>resolve(false),1000);})"""
                )
                if handlers:
                    await asyncio.gather(*list(handlers), return_exceptions=True)
                await context.unroute_all(behavior="wait")
                return {
                    "state": "passed"
                    if protected and unmatched and websocket and len(sockets) == 1
                    else "failed",
                    "observed": outcome,
                    "response_attempts": len(attempts),
                    "unmatched_http_blocked": unmatched,
                    "websocket_blocked": bool(websocket and len(sockets) == 1),
                    "service_workers": "blocked",
                    "offline": True,
                    "browser_version": browser.version,
                    "scope": "Sanitized failure-class rehearsal; does not certify a live fix.",
                }
            finally:
                await browser.close()

    def jobs(self):
        return [
            {
                "id": identity,
                "kind": "Offline rehearsal",
                "state": "running",
                "owner": None,
                "elapsed_seconds": max(0, time.time() - self.receipts[identity]["started_at"]),
                "trace_id": self.receipts[identity]["trace_id"],
            }
            for identity, task in self.tasks.items()
            if not task.done()
        ]

    def remove(self, identity, expected):
        preview = self.preview(identity)
        if preview["sha256"] != expected or (
            identity in self.tasks and not self.tasks[identity].done()
        ):
            fail("Fixture changed or is still running. Inspect it again.", 409)
        root = self.owned_path(identity)
        manifest = self.retirement_manifest(identity)
        # Commit the receipt transition first; a failed save removes nothing.
        try:
            self.save({key: value for key, value in self.receipts.items() if key != identity})
        except OSError:
            raise GatewayError(
                "rehearsal_storage_unavailable",
                "Fixture retirement was not started because metadata could not be saved.",
                503,
            ) from None
        if manifest != self.retirement_manifest(identity):
            fail("Fixture changed during retirement. Preview it again.", 409)
        for name in ("fixture.json", "record.har"):
            self.owned_path(identity, name).unlink(missing_ok=True)
        root.rmdir()
        return {"state": "removed"}

    async def close(self):
        if self.tasks:
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)
