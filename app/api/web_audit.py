"""Authenticated web-audit control; all network actions retain target policy."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.target_browser import manager
from app.target_audit import digest
from app.web_audit.queue import WorkQueue, policy

router = APIRouter()


class WorkflowAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    command: Literal[
        "start",
        "status",
        "next",
        "rescope",
        "run",
        "reconcile",
        "inventory",
        "ingest",
        "plan",
        "bind_account",
        "bind_object",
        "assess",
        "report",
        "extend",
    ]
    record: dict = Field(default_factory=dict)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=1, ge=1, le=5)


@router.post("/internal/target-browser/workflow")
async def workflow(body: WorkflowAction, request: Request):
    browser = manager(request)
    queue = WorkQueue(browser.audit, body.session_id, browser.session(body.session_id))
    if body.command == "start":
        from app.target_audit import fail

        options = dict(body.record)
        fresh = options.pop("new_run", False)
        if type(fresh) is not bool:
            fail("new_run must be a boolean, selected only for an explicit fresh audit.")
        return queue.new_run(options) if fresh else queue.start(options)
    if body.command == "status" and body.record.get("history") is True:
        return queue.history(body.offset)
    if body.command in {"report", "extend"}:
        from app.web_audit.coverage import extend, report

        return (
            report(queue, body.offset) if body.command == "report" else extend(queue, body.record)
        )
    if body.command == "assess":
        from app.web_audit.verification import assess

        return assess(queue, body.record)
    if body.command in {"bind_account", "bind_object"}:
        from app.web_audit.identities import bind_account, bind_object

        return (
            bind_account(queue, browser, body.record)
            if body.command == "bind_account"
            else bind_object(queue, body.record)
        )
    if body.command == "plan":
        from app.web_audit.recipes import compile_plan

        plan = compile_plan(queue)
        ids, gaps = plan["required_task_ids"], plan.get("capacity_gaps", [])
        return {
            **plan,
            "required_task_ids": ids[body.offset : body.offset + 30],
            "capacity_gaps": gaps[body.offset : body.offset + 30],
            "required_checks": len(ids) + len(gaps),
            "next_offset": body.offset + 30
            if body.offset + 30 < max(len(ids), len(gaps))
            else None,
        }
    if body.command in {"inventory", "ingest"}:
        from app.web_audit.surface import inventory, observe

        if body.command == "ingest":
            return observe(
                queue, body.record.get("evidence_id", ""), body.record.get("source_session_id")
            )
        return inventory(queue, body.offset)
    if body.command in {"run", "reconcile"}:
        from time import perf_counter
        from uuid import uuid4

        from app.api.search import SearchRequest, website_search
        from app.web_audit.runner import AuditRunner

        async def search(query):
            scope = {
                **request.scope,
                "state": {
                    **request.scope.get("state", {}),
                    "accepted": perf_counter(),
                    "request_id": uuid4().hex,
                },
                "headers": [
                    (k, v) for k, v in request.scope["headers"] if k != b"x-deepbridge-session"
                ]
                + [
                    (
                        b"x-deepbridge-session",
                        ("web-audit:" + queue.run()["value"]["run_id"]).encode(),
                    )
                ],
            }
            return await website_search(SearchRequest(query=query, max_results=10), Request(scope))

        runner = AuditRunner(browser, body.session_id, search=search)
        if body.command == "reconcile":
            return runner.reconcile(body.record.get("task_id", ""))
        return await runner.step(body.limit)
    if body.command == "rescope":
        run = queue.run()
        queue.save(
            "web_run",
            "current",
            run["revision"],
            {
                **run["value"],
                "scope_hash": digest(policy(queue.session)),
            },
        )
        return queue.status(body.offset)
    if body.command == "next":
        return {
            "task": queue.next(),
            "analysis_task": queue.analysis_next(),
            "dispatch_performed": False,
        }
    return queue.status(body.offset)
