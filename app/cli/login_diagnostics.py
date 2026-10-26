"""Passive, bounded login transport metadata; never credentials or challenge data."""

import asyncio
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from app.cli.files import write_text

METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
NETWORK_ERRORS = frozenset(
    {
        "net::ERR_ABORTED",
        "net::ERR_FAILED",
        "net::ERR_BLOCKED_BY_CLIENT",
        "net::ERR_BLOCKED_BY_RESPONSE",
        "net::ERR_CONNECTION_RESET",
        "net::ERR_CONNECTION_REFUSED",
        "net::ERR_NAME_NOT_RESOLVED",
        "net::ERR_TIMED_OUT",
        "net::ERR_INTERNET_DISCONNECTED",
        "net::ERR_CERT_AUTHORITY_INVALID",
        "net::ERR_HTTP_RESPONSE_CODE_FAILURE",
    }
)
HCAPTCHA_ERRORS = frozenset(
    {
        "rate-limited",
        "network-error",
        "invalid-data",
        "challenge-error",
        "challenge-closed",
        "challenge-expired",
        "missing-captcha",
        "invalid-captcha-id",
        "internal-error",
        "script-error",
        "missing-input-secret",
        "invalid-input-secret",
        "missing-input-response",
        "invalid-input-response",
        "expired-input-response",
        "already-seen-response",
        "bad-request",
        "invalid-or-already-seen-response",
        "not-using-dummy-passcode",
        "sitekey-secret-mismatch",
    }
)


class LoginDiagnostics:
    def __init__(self, context, path: Path, channel: str):
        self.context, self.path = context, path
        self.data = {
            "version": 4,
            "browser_channel": channel if channel in {"chromium", "chrome", "msedge"} else "other",
            "started_at": datetime.now(UTC).isoformat(),
            "state": "waiting_for_manual_login",
            "events": [],
            "omitted_events": 0,
        }
        self.storage_error = False
        self.tasks = set()

    @staticmethod
    def endpoint(request):
        parsed = urlsplit(request.url)
        words = set(re.split(r"[^a-z0-9]+", parsed.path.lower()))
        if parsed.scheme == "https" and parsed.hostname == "chat.deepseek.com":
            if parsed.path.rstrip("/") == "/api/v0/users/login":
                return "deepseek_login"
            if parsed.path.startswith("/api/"):
                if "otp" in words or (
                    "code" in words and words & {"send", "email", "sms", "verification"}
                ):
                    return "deepseek_otp_named_api"
                if words & {"captcha", "challenge"}:
                    return "verification_named_resource"
                return "deepseek_api"
        host = parsed.hostname or ""
        if parsed.scheme == "https" and (host == "hcaptcha.com" or host.endswith(".hcaptcha.com")):
            if request.method == "POST":
                return "hcaptcha_post"
            return "hcaptcha_resource"
        if host == "awswaf.com" or host.endswith(".awswaf.com"):
            return "aws_waf_resource"
        if words & {"captcha", "challenge"} or re.search(r"captcha|challenge", host, re.I):
            return "verification_named_resource"
        if words & {"collect", "telemetry", "analytics"}:
            return "telemetry_named_resource"
        # Other URLs may embed emails or challenge tokens in any component.
        # Retain only this category, never arbitrary paths, queries or hostnames.
        return "other_resource"

    def save(self):
        try:
            write_text(self.path, json.dumps(self.data, indent=2))
        except OSError:
            if not self.storage_error:
                print(
                    "LOGIN DIAGNOSTICS: metadata file unavailable; login remains open.", flush=True
                )
            self.storage_error = True

    def record(self, request, **metadata):
        item = None
        if len(self.data["events"]) >= 64:
            self.data["omitted_events"] += 1
        else:
            method = request.method if request.method in METHODS else "OTHER"
            item = {"endpoint": self.endpoint(request), "method": method, **metadata}
            self.data["events"].append(item)
            print("LOGIN NETWORK: " + json.dumps(item), flush=True)
        self.save()
        return item

    @staticmethod
    def verification_result(payload):
        if not isinstance(payload, dict):
            return {}
        result = {
            name: payload[name]
            for name in ("pass", "success")
            if isinstance(payload.get(name), bool)
        }
        values = payload.get("error-codes", [])
        values = list(values) if isinstance(values, list) else []
        values += [payload.get("error"), payload.get("error_code")]
        codes = sorted({v for v in values if isinstance(v, str) and v in HCAPTCHA_ERRORS})
        if codes:
            result["error_codes"] = codes
        return result

    async def inspect_verification(self, response, item):
        try:
            # Inspect only this provider's JSON responses, never DeepSeek login
            # responses. No raw body, token, answer, arbitrary code or text escapes.
            size = response.headers.get("content-length", "")
            if size and (not size.isdecimal() or int(size) > 16384):
                item["verification_details"] = "declared_body_limit_exceeded"
            else:
                # HTTP/2/chunked responses need not declare Content-Length.
                # Read only this trusted provider's already-buffered response;
                # enforce the same decoded inspection cap before JSON parsing.
                async with asyncio.timeout(5):
                    body = await response.body()
                if len(body) <= 16384:
                    result = self.verification_result(json.loads(body))
                    item["verification"] = result
                    item["verification_details"] = "captured" if result else "no_recognized_fields"
                    if result:
                        print("LOGIN VERIFICATION: " + json.dumps(result), flush=True)
                else:
                    item["verification_details"] = "body_limit_exceeded"
        except Exception:
            item["verification_details"] = "unavailable"
        self.save()

    def response(self, response):
        try:
            endpoint = self.endpoint(response.request)
            headers = response.headers
            content_type = headers.get("content-type", "").partition(";")[0].strip().lower()
            if response.status < 400 and endpoint not in {
                "deepseek_login",
                "deepseek_api",
                "deepseek_otp_named_api",
                "verification_named_resource",
                "aws_waf_resource",
                "hcaptcha_post",
            }:
                return
            # Successful scripts/images must not crowd actual verification
            # attempts out of the bounded report.
            if (
                response.status == 200
                and response.request.method == "GET"
                and endpoint in {"verification_named_resource", "aws_waf_resource"}
                and content_type != "application/json"
            ):
                return
            allow = sorted(
                {method.strip().upper() for method in headers.get("allow", "").split(",")} & METHODS
            )
            if content_type not in {"application/json", "text/html", "text/plain"}:
                content_type = "other" if content_type else "absent"
            metadata = {"status": response.status, "allow": allow, "content_type": content_type}
            if endpoint == "hcaptcha_post":
                segments = urlsplit(response.request.url).path.lower().split("/")
                # Labels only, never the path's challenge identifiers. A pass
                # while loading a challenge is distinct from a completed check.
                metadata["hcaptcha_phase"] = (
                    "challenge_check"
                    if "checkcaptcha" in segments
                    else "challenge_load"
                    if "getcaptcha" in segments
                    else "other"
                )
            # Non-secret, documented challenge indicator. Never store arbitrary
            # response-header values or infer a successful solve from HTTP 200.
            action = headers.get("x-amzn-waf-action", "").strip().lower()
            if action in {"captcha", "challenge"}:
                metadata["aws_waf_action"] = action
            item = self.record(response.request, **metadata)
            if (
                endpoint == "hcaptcha_post"
                and content_type == "application/json"
                and item is not None
            ):
                if len(self.tasks) < 4:
                    loop = asyncio.get_running_loop()
                    task = loop.create_task(self.inspect_verification(response, item))
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)
        except Exception:
            # Diagnostics must never abort verification or leak an exception's
            # arbitrary URL/body/header contents into the launcher log.
            pass

    def failed(self, request):
        try:
            failure = request.failure
            self.record(request, failure=failure if failure in NETWORK_ERRORS else "request_failed")
        except Exception:
            pass

    def start(self):
        self.context.on("response", self.response)
        self.context.on("requestfailed", self.failed)
        self.save()
        print(f"LOGIN DIAGNOSTICS: passive metadata in {self.path.name}.", flush=True)

    def finish(self, *, verified=False):
        for task in tuple(self.tasks):
            task.cancel()
        self.data["state"] = "verified" if verified else "closed_without_verified_login"
        self.data["finished_at"] = datetime.now(UTC).isoformat()
        self.save()
        for event, listener in (("response", self.response), ("requestfailed", self.failed)):
            try:
                self.context.remove_listener(event, listener)
            except Exception:
                pass
