"""Reviewed declarative procedures. JSON cannot introduce executable commands."""

import json
import re
from pathlib import Path

from app.errors import GatewayError
from app.target_audit import digest, fail

ROOT = Path(__file__).resolve().parents[2]
RUNNERS = {"routing", "headers", "object-access", "manual"}


def catalog(extra=None):
    extra = extra or ROOT / "harness/audit-recipes"
    paths = [Path(__file__).with_name("recipes.json"), *sorted(extra.glob("*.json"))]
    result = {}
    for path in paths:
        if path.is_symlink() or path.stat().st_size > 131072:
            fail("Recipe sources must be reviewed bounded local JSON files.")
        value = json.loads(path.read_text(encoding="utf-8"))
        if (
            set(value) != {"schema_version", "recipes"}
            or value["schema_version"] != 1
            or not isinstance(value["recipes"], list)
        ):
            fail("Recipe sources require schema 1 and a recipes array.")
        for recipe in value["recipes"]:
            if not isinstance(recipe, dict) or set(recipe) != {
                "id",
                "features",
                "skills",
                "runner",
                "invariant",
                "procedure",
            }:
                fail("Unknown recipe fields; executable commands are not supported.")
            if (
                not isinstance(recipe["id"], str)
                or not re.fullmatch(r"[a-z][a-z0-9-]{1,63}", recipe["id"])
                or recipe["id"] in result
            ):
                fail("Recipe IDs must be unique stable names.")
            if recipe["runner"] not in RUNNERS:
                fail("Recipe runner must be a registered implementation.")
            for field in ("features", "skills"):
                if (
                    not isinstance(recipe[field], list)
                    or not 1 <= len(recipe[field]) <= 16
                    or any(not isinstance(v, str) or len(v) > 80 for v in recipe[field])
                ):
                    fail("Recipe features/skills must be bounded string lists.")
            for field in ("invariant", "procedure"):
                if not isinstance(recipe[field], str) or not 10 <= len(recipe[field]) <= 4000:
                    fail("Recipes require a concrete invariant and procedure.")
            result[recipe["id"]] = recipe
            if len(result) > 128:
                fail("Too many recipes.")
    return result


def compile_plan(queue):
    registry = catalog()
    required = []
    capacity_gaps = []
    identities = queue.run()["value"]["identities"]
    for surface in queue.audit.records(queue.sid, "web_surface"):
        value = surface["value"]
        fingerprint = digest(
            [
                value["features"],
                value["parameters"],
                sorted(value["fields"]),
                identities,
                [(r["id"], r["revision"]) for r in queue.audit.records(queue.sid, "web_object")],
                queue.run()["value"]["scope_hash"],
            ]
        )[:24]
        for recipe in registry.values():
            if "*" not in recipe["features"] and not set(recipe["features"]) & set(
                value["features"]
            ):
                continue
            try:
                task = queue.add(
                    "testing",
                    "recipe",
                    value["examples"][0],
                    details={
                        "recipe_id": recipe["id"],
                        "surface_id": surface["id"],
                        "fingerprint": digest([fingerprint, recipe])[:24],
                        "skills": recipe["skills"],
                    },
                )
            except GatewayError as exc:
                if exc.kind != "audit_capacity":
                    raise
                capacity_gaps.append(
                    {
                        "state": "capacity",
                        "surface_id": surface["id"],
                        "recipe_id": recipe["id"],
                        "reason": "queue_capacity_reached",
                    }
                )
                continue
            required.append(task["id"])
    active = set(required)
    for task in queue.tasks():
        if (
            task["value"]["kind"] == "recipe"
            and task["id"] not in active
            or task["value"]["kind"] == "object-matrix"
            and task["value"]["details"].get("parent_task_id") not in active
        ) and task["value"]["state"] not in {"running", "uncertain", "superseded"}:
            queue.save(
                "web_task", task["id"], task["revision"], {**task["value"], "state": "superseded"}
            )
    skills = sorted(
        {
            s
            for task in queue.tasks()
            if task["id"] in active
            for s in task["value"]["details"]["skills"]
        }
    )
    return {
        "required_task_ids": required,
        "capacity_gaps": capacity_gaps,
        "skills_to_load": skills,
        "recipe_count": len(registry),
        "instructions": "Load selected native skills on demand. "
        "Manual procedures require real controls/evidence; no skill text grants target scope.",
    }
