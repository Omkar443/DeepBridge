"""One bounded batch at a time; target dispatch uses existing durable receipts."""

import asyncio
import json

from app.errors import GatewayError
from app.target_audit import fail
from app.web_audit.queue import WorkQueue
from app.web_audit.recon import permitted, seed
from app.web_audit.surface import observe


class AuditRunner:
    def __init__(self, browser, sid, *, search=None):
        self.browser, self.sid, self.search = browser, sid, search
        self.queue = WorkQueue(browser.audit, sid, browser.session(sid))

    async def step(self, limit=1):
        from app.web_audit.recipes import compile_plan

        compile_plan(self.queue)
        results = []
        for _ in range(limit):
            task = self.queue.next()
            if task is None:
                break
            task = self.queue.claim(task["id"], lease_seconds=1000)
            value, token = task["value"], task["value"]["token"]
            try:
                result = await self.execute(task)
                results.append(
                    self.queue.finish(
                        task["id"],
                        token,
                        result.pop("state", "reviewed"),
                        evidence_ids=result.pop("evidence_ids", []),
                        reason=result.pop("reason", ""),
                        result=result,
                    )
                )
            except asyncio.CancelledError:
                self.queue.finish(
                    task["id"], token, "uncertain", reason="caller_disconnected; inspect receipts"
                )
                raise
            except GatewayError as exc:
                current = self.queue.audit.read(self.sid, "web_task", task["id"])["value"]
                locators = [
                    *current.get("dispatches", []),
                    {"session_id": self.sid, "action_id": token},
                ]
                receipts = [
                    self.queue.audit.action_result(r["session_id"], r["action_id"])
                    for r in locators
                ]
                uncertain = any(
                    r
                    and (
                        r["state"] in {"uncertain", "running"}
                        or r.get("target_request_dispatched") is True
                    )
                    for r in receipts
                )
                results.append(
                    self.queue.finish(
                        task["id"],
                        token,
                        "uncertain" if uncertain else "blocked",
                        reason=exc.kind,
                        result={"error_code": exc.kind, "receipt_id": token},
                    )
                )
            except Exception:
                # A transport/parser failure is not evidence that nothing was sent.
                results.append(
                    self.queue.finish(
                        task["id"],
                        token,
                        "uncertain",
                        reason="executor_interrupted; inspect durable receipts",
                        result={"receipt_id": token},
                    )
                )
            if value["kind"] == "search":
                break  # Each provider generation retains its own absolute timeout budget.
        status = self.queue.status()
        plan = compile_plan(self.queue)
        return {
            "results": results,
            "progress": {
                "counts": status["counts"],
                "expired_leases": status["expired_leases"],
                "budgets": status["run"]["value"]["budgets"],
                "used": status["run"]["value"]["used"],
            },
            "next": self.queue.next(),
            "analysis_task": self.queue.analysis_next(),
            "plan": {
                "required_checks": len(plan["required_task_ids"]),
                "skills_to_load": plan["skills_to_load"],
            },
        }

    async def execute(self, task):
        value = task["value"]
        if value["kind"] == "object-matrix":
            from app.web_audit.procedures import object_matrix

            return await object_matrix(self, task)
        if value["kind"] == "verify-object":
            from app.web_audit.verification import verify_object

            return await verify_object(self, task)
        if value["kind"] == "recipe":
            from app.web_audit.procedures import run_recipe

            return await run_recipe(self, task)
        if value["kind"] == "render":
            actor = self.queue.run()["value"]["identities"][value["identity"]]
            self.queue.consume("page_budget")
            self.queue.consume("request_budget")
            await self.queue.pace()
            response = await self.browser.action(
                actor["session_id"],
                "page",
                value["path"],
                identity="authenticated",
                action_id=value["token"],
            )
            eid = response.get("evidence_id")
            if not eid:
                raise GatewayError(
                    "audit_receipt_unresolved", "Inspect the rendered-page receipt.", 409
                )
            captured = self.queue.audit.evidence(actor["session_id"], eid)["response"]
            rendered = captured.get("page_available") is not False and not captured.get("fallback")
            return {
                "state": "reviewed" if rendered else "blocked",
                "reason": "" if rendered else "rendering_fallback_requires_browser_validation",
                "evidence_ids": [eid] if actor["session_id"] == self.sid else [],
                "mapping": observe(self.queue, eid, actor["session_id"]),
                "source_session_id": actor["session_id"],
                "source_evidence_id": eid,
            }
        if value["kind"] == "search":
            if self.search is None:
                raise GatewayError("search_unavailable", "Search capability is unavailable.", 503)
            self.queue.consume("query_budget")
            response = await self.search(value["path"])
            if (
                not isinstance(response, dict)
                or not isinstance(response.get("sources"), list)
                or not response["sources"]
            ):
                raise GatewayError("search_unverified", "No observable search citations.", 503)
            sources = [
                {"url": r.get("url") or r.get("href", ""), "kind": "link"}
                for r in response["sources"][:10]
                if isinstance(r, dict)
            ]
            sanitized = await self.browser._sanitize(
                self.queue.session,
                json.dumps(
                    {
                        "body": response.get("content", ""),
                        "truncated": bool(response.get("truncated")),
                        "complete": not bool(response.get("truncated")),
                        "links": [{"href": r["url"]} for r in sources],
                        "provider": response.get("provider", "unknown"),
                    }
                ),
                browser_optional=True,
            )
            eid = self.queue.audit.capture(
                self.sid,
                {
                    "operation": "web_search",
                    "path": "/",
                    "query": value["path"],
                    "response": json.loads(sanitized),
                },
            )
            observe(self.queue, eid)
            return {"evidence_ids": [eid], "sources": len(sources)}
        if value["kind"] not in {"document", "http"}:
            return {
                "state": "needs_analysis",
                "reason": "reasoning_or_capability_required",
                "procedure": value.get("details", {}),
            }
        path = value["path"]
        url = path if "://" in path else self.queue.session.origin + path
        if not permitted(
            self.queue.session, url, "script" if url.split("?")[0].endswith(".js") else "link"
        )[0]:
            raise GatewayError(
                "audit_scope_blocked", "Discovery does not authorize this request.", 403
            )
        self.queue.consume("request_budget")
        await self.queue.pace()
        response = await self.browser.action(
            self.sid, "get", path, identity="anonymous", action_id=value["token"]
        )
        eid = response.get("evidence_id")
        if not eid:
            raise GatewayError("audit_receipt_unresolved", "Inspect this request's receipt.", 409)
        discovered = observe(self.queue, eid)
        if value["kind"] == "document":
            seed(self.queue)
        return {"evidence_ids": [eid], "discovery": discovered}

    def reconcile(self, task_id):
        task = self.queue.audit.read(self.sid, "web_task", task_id)
        if not task or not task_id.startswith(self.queue.run()["value"]["run_id"] + ":"):
            fail("Unknown audit task.", 404)
        value = task["value"]
        receipt = self.queue.audit.action_result(self.sid, value.get("token", ""))
        if value["state"] == "running" and receipt and receipt["state"] == "completed":
            eid = receipt.get("result", {}).get("evidence_id")
            if eid:
                observe(self.queue, eid)
                return self.queue.finish(
                    task_id,
                    value["token"],
                    "reviewed",
                    evidence_ids=[eid],
                    reason="recovered_from_receipt",
                )
        return {
            "task": task,
            "child_receipts": [
                {
                    **r,
                    "state": (
                        self.queue.audit.action_result(r["session_id"], r["action_id"]) or {}
                    ).get("state", "unknown"),
                }
                for r in value.get("dispatches", [])
            ],
            "receipt_state": receipt["state"] if receipt else "unknown",
            "replayed": False,
        }
