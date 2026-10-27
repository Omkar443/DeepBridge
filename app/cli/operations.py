"""Authenticated idle admission for the managed native update coordinator."""

import json
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from app.cli.files import write_text


def native_request(directory, port, body):
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *_args):
            return None

    directory = Path(directory)
    owner = json.loads((directory / "runtime.json").read_text())
    browser = json.loads((directory / "browser.json").read_text())
    launch = urlsplit(browser["url"])
    if (
        owner["instance"] != browser["instance"]
        or launch.scheme != "http"
        or launch.hostname != "127.0.0.1"
        or launch.port != port
    ):
        raise ValueError("Native owner changed")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        opener.open(browser["url"], timeout=5).close()
        raise ValueError("Normal native authentication is unavailable")
    except HTTPError as response:
        if response.code != 303 or response.headers.get("Location") != "/":
            raise ValueError("Native authentication was rejected") from None
        cookie = response.headers.get("Set-Cookie", "").split(";", 1)[0]
        response.close()
    origin = f"http://127.0.0.1:{port}"
    request = Request(
        origin + "/api/deepbridge-operations",
        data=json.dumps(body).encode(),
        headers={"Origin": origin, "Cookie": cookie, "Content-Type": "application/json"},
    )
    with opener.open(request, timeout=8) as response:
        return json.loads(response.read(1024 * 1024))


def update_ready(directory, port):
    root = Path(directory) / "operations-state"
    pending = root / "update-request.json"
    if not pending.exists():
        # Only the managed parent's loop calls this while its native child is alive.
        # A marker with no request cannot represent an activation still in progress.
        try:
            (root / "draining").unlink(missing_ok=True)
        except OSError:
            pass
        return None
    try:
        value = json.loads(pending.read_text())
        candidate = value["candidate"]
        if not re.fullmatch(r"[a-f0-9]{64}", candidate):
            raise ValueError("Invalid release")
        receipt = root / "update-result.json"
        if receipt.exists():
            previous = json.loads(receipt.read_text())
            if previous.get("candidate") == candidate and previous.get("state") == "running":
                write_text(
                    receipt,
                    json.dumps(
                        {
                            "state": "recovery_required",
                            "candidate": candidate,
                            "reason": "activation_interrupted_no_replay",
                        }
                    ),
                )
                pending.unlink()
                (root / "draining").unlink(missing_ok=True)
                return None
        if not native_request(
            directory, port, {"op": "update_admission", "candidate": candidate}
        ).get("idle"):
            return None
        write_text(receipt, json.dumps({"state": "running", "candidate": candidate}))
        return value
    except (OSError, ValueError, KeyError, TypeError):
        # A failed probe cannot stop native work or authorize a reload.
        return None


def finish_update(directory, result):
    root = Path(directory) / "operations-state"
    if result.get("state") == "completed":
        result = {**result, "state": "gateway_verified_native_pending"}
    write_text(root / "update-result.json", json.dumps(result))
    (root / "update-request.json").unlink(missing_ok=True)
    (root / "draining").unlink(missing_ok=True)
