"""Bounded read-only checks. Emit allowlisted facts, never raw service responses."""

import math
import os
import shutil
from pathlib import Path

from app.maintenance.access import access_state
from app.maintenance.catalog import AREAS
from app.maintenance.compatibility import harness_compatibility
from app.maintenance.runtime import runtime_versions


def number(value):
    if type(value) not in {int, float} or not 0 <= value <= 2**63 - 1:
        return None
    return value if math.isfinite(value) else None


def state(value, allowed):
    return value if isinstance(value, str) and value in allowed else "unknown"


def collect(http):
    """http takes a fixed path and returns (status, dict); GET only, no retries."""
    result = {}
    for name, path in (
        ("ready", "/ready"),
        ("stats", "/internal/stats"),
        ("diagnostics", "/internal/diagnostics"),
    ):
        try:
            code, body = http(path)
            code = code if type(code) is int and (code == 0 or 100 <= code <= 599) else 0
            result[name] = (code, body if isinstance(body, dict) else {})
        except (OSError, ValueError, TypeError):
            result[name] = (0, {})
    return result


def connection(snapshot):
    ready_code, ready = snapshot.get("ready", (0, {}))
    stats_code, stats = snapshot.get("stats", (0, {}))
    active = number(stats.get("active_workers"))
    if ready_code == 401 or stats_code == 401:
        status = "local_key_rejected"
    elif ready_code == 0:
        status = "transport_unreachable"
    elif ready_code == 200 and ready.get("ready") is True:
        status = "ready"
    elif active:
        status = "busy"
    elif access_state(ready.get("error")):
        status = access_state(ready["error"])
    else:
        status = "not_ready"
    return {"state": status, "active_workers": active, "http_status": ready_code}


def capture(snapshot, field, allowed):
    code, diagnostic = snapshot.get("diagnostics", (0, {}))
    workers = diagnostic.get("workers", [])
    if code != 200 or not isinstance(workers, list):
        return {"state": "unavailable"}
    rows = []
    for worker in workers[:8]:
        if not isinstance(worker, dict):
            continue
        value = worker.get(field, {})
        if isinstance(value, dict):
            rows.append(state(value.get("state"), allowed))
    priorities = (
        "invalid_selector",
        "unsafe_answer_selector",
        "manual_verification_required",
        "input_missing_or_ambiguous",
        "delivery_interrupted",
        "waiting_without_new_content",
        "thinking",
        "observing",
        "controls_detected",
        "idle",
        "not_installed",
    )
    summary = next((item for item in priorities if item in rows), "unknown")
    return {"state": summary if rows else "not_installed", "workers": rows}


def diagnose(root, selected, snapshot, *, sdk=None):
    reports = []
    result = None
    for index in selected:
        try:
            result = _diagnose(root, [index], snapshot, sdk=sdk)
            reports.extend(result["areas"])
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError):
            slug, title, manual, _ = AREAS[index]
            reports.append(
                {
                    "area": index,
                    "module": slug,
                    "title": title,
                    "state": "diagnostic_unavailable",
                    "facts": {},
                    "manual": "maintenance/" + manual,
                    "self_test": f"deepbridge --self-test {index}",
                }
            )
    result = result or _diagnose(root, [], snapshot, sdk=sdk)
    result["areas"] = reports
    return result


def _diagnose(root, selected, snapshot, *, sdk=None):
    root = Path(root)
    link = connection(snapshot)
    _, stats = snapshot.get("stats", (0, {}))
    _, ready = snapshot.get("ready", (0, {}))
    results = []
    for index in selected:
        slug, title, manual, _ = AREAS[index]
        facts = {}
        status = "not_checked"
        if index == 1:
            facts = capture(
                snapshot,
                "ui_contract",
                {
                    "invalid_selector",
                    "manual_verification_required",
                    "unsafe_answer_selector",
                    "input_missing_or_ambiguous",
                    "controls_detected",
                },
            )
            status = facts["state"]
        elif index == 2:
            facts = capture(
                snapshot,
                "capture",
                {
                    "not_installed",
                    "idle",
                    "delivery_interrupted",
                    "waiting_without_new_content",
                    "thinking",
                    "observing",
                },
            )
            status = facts["state"]
        elif index == 3:
            status = access_state(ready.get("error")) or (
                "no_access_block_observed" if link["state"] in {"ready", "busy"} else "unavailable"
            )
        elif index == 4:
            facts = harness_compatibility(sdk)
            status = facts["state"]
        elif index == 5:
            from app.maintenance.contracts import check_contract

            facts = check_contract()
            status = facts["state"]
        elif index == 6:
            facts = runtime_versions()
            status = (
                "dependencies_present"
                if facts["gateway_dependencies_present"]
                else (
                    "windows_runtime_check_required"
                    if os.environ.get("WSL_DISTRO_NAME")
                    else "dependencies_missing"
                )
            )
        elif index == 7:
            facts = link
            status = link["state"]
        elif index == 8:
            hybrid = stats.get("hybrid", {})
            if isinstance(hybrid, dict) and hybrid:
                facts = {
                    key: hybrid[key]
                    for key in (
                        "enabled",
                        "reuse_until_failure",
                        "durable_checkpoints",
                        "checkpoint_error",
                    )
                    if type(hybrid.get(key)) is bool
                }
                facts["cached_sessions"] = number(hybrid.get("cached_sessions"))
                facts["context_policy"] = state(
                    hybrid.get("context_policy"), {"verbatim", "archive"}
                )
                facts["damaged_sessions"] = number(hybrid.get("damaged_session_count"))
                facts["continuation_policy"] = state(
                    hybrid.get("continuation_policy"),
                    {
                        "delivered_message_delta",
                    },
                )
                status = (
                    "checkpoint_damaged"
                    if facts.get("checkpoint_error")
                    else (
                        "checkpoint_available"
                        if facts.get("durable_checkpoints")
                        else "checkpoint_unavailable"
                    )
                )
        elif index == 9:
            # Dedicated summary is count-only; do not fetch URLs, profiles or target cookies.
            target = snapshot.get("targets", (0, {}))[1]
            if isinstance(target, dict) and target.get("schema_version") == 1:
                facts = {
                    key: number(target.get(key))
                    for key in (
                        "sessions",
                        "live_browsers",
                        "login_pending",
                        "active_actions",
                    )
                }
                status = "observed"
                facts["authentication_evidence_required"] = True
        elif index == 10:
            from app.maintenance.configuration import check_configuration

            facts = {
                "env_file_present": (root / ".env").is_file(),
                "key_file_present": (root / ".data/seekbridge-api-key").is_file(),
            }
            facts["current_interpreter_configuration"] = check_configuration(root)
            live_config = stats.get("configuration", {})
            if isinstance(live_config, dict):
                facts["gateway_configuration"] = {
                    key: live_config[key]
                    for key in (
                        "validated",
                        "local_key_configured",
                        "selector_profile_configured",
                    )
                    if type(live_config.get(key)) is bool
                }
            status = (
                "key_rejected"
                if link["state"] == "local_key_rejected"
                else (
                    "local_key_accepted"
                    if snapshot.get("stats", (0, {}))[0] == 200
                    else "unverified"
                )
            )
        elif index == 11:
            free = shutil.disk_usage(root).free // (1024 * 1024)
            facts = {
                "current_drive_free_mib": free,
                "gateway_drive_free_mib": number(stats.get("disk_free_mib")),
            }
            status = (
                "storage_ready"
                if stats.get("storage_ready") is True
                else (
                    "storage_not_ready"
                    if stats.get("storage_ready") is False
                    else "gateway_unverified"
                )
            )
        elif index == 12:
            from app.cli.skills import validate

            try:
                summary = validate(root / "harness/skills")
                facts = {"bundled_skills": number(summary.get("skills"))}
                status = "bundled_skills_valid"
            except (OSError, ValueError, KeyError, TypeError):
                status = "skill_library_invalid"
        results.append(
            {
                "area": index,
                "module": slug,
                "title": title,
                "state": status,
                "facts": facts,
                "manual": "maintenance/" + manual,
                "self_test": f"deepbridge --self-test {index}",
            }
        )
    return {
        "schema_version": 1,
        "read_only": True,
        "connection": link,
        "areas": results,
        "limits": "No prompts sent. Local checks do not certify provider uptime, login, "
        "target authorization, or every workflow. Unknown means unverified.",
    }
