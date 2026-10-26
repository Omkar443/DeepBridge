# Deep web-audit workflow

DeepBridge 0.7.0 adds a persistent `web_audit` tool for a human-requested web/API
security audit on an existing declared target. It does not activate during
ordinary coding, standalone reverse engineering, mobile or unrelated work.

## Eight implemented stages

| Stage | Owner | Behavior |
|---|---|---|
| 1. Orchestration | `app/web_audit/queue.py`, `app/api/web_audit.py` | Durable CAS tasks, scoped run, deduplication, budgets, leases, receipts and resumable progress |
| 2. Reconnaissance | `recon.py`, `runner.py` | Anonymous documents, allowed robots/sitemaps, crawling, JavaScript literals, observed APIs and reusable cited search/dork queries |
| 3. Application map | `surface.py` | Methods, routes, parameters, forms, JSON field/object clues, identities and provenance; discoveries are distinct from verified availability/ownership |
| 4. Skill selection | `recipes.py`, `recipes.json` | Fifteen feature-specific recipe packs, native skills loaded on demand and reviewed JSON extensions |
| 5. Workflow testing | `identities.py`, `procedures.py` | Account subject proof, distinct-account enforcement, private owned-object matrices, authenticated rendering and guided stateful procedures |
| 6. Verification | `verification.py` | Independent rechecks, ownership/visibility and missing-route controls, existing finding gate and evidence-backed guided assessments |
| 7. Coverage | `coverage.py` | Obligations derived from discovered surfaces, explicit unmapped/untested/uncertain/stale gaps and preserved budgets/history |
| 8. Benchmarks | `benchmark.py`, `scripts/benchmark_web_audit.py` | Real browser/HTTP local secure, vulnerable, public, shell, transient and closed-tab recovery scenarios |

## Run from Harness

Ask for an authorized web/API audit and declare the target. The web skills route
to `web-audit-orchestration`. Open/reuse the target with `target_browser`, then:

1. `web_audit` command `start`, its exact `session_id`, optional JSON-string
   `record` containing request_budget/query_budget/page_budget/seconds and optional
   mode: multi-account (default), authenticated, or anonymous. The report retains
   the requested account-coverage obligation until verified accounts are bound.
2. `run` with limit 1..5. Each call returns new results and compact progress,
   next automatic work and an analysis_task. It does not reinsert the whole dossier.
3. Load selected native skills. `needs_analysis` means perform the selected
   guided procedure using existing tools and permissions, then `assess` the
   real evidence. It is not a request for another approval or task completion.
4. Use `inventory`, `plan` and `status` for focused inspection. Use `ingest` for
   evidence captured outside the automatic runner. Follow pagination.
5. Bind actual account/object proof when the workflow needs it; see the
   `web-workflow-testing` skill for exact record examples. Normal human login
   uses the existing target_browser flow; profile labels/cookie names are not proof.
6. Use `report` before finishing. Resolve or explain actual gaps. Passing observed
   coverage does not guarantee every possible feature or vulnerability was found.

For a genuinely new engagement on the same target, use `start` with
`record='{"new_run":true}'`. This explicitly archives the previous queue and map,
preserves captured evidence and findings, and starts fresh budgets. Resolve any
running or uncertain receipts first. `status` with `record='{"history":true}'`
lists earlier runs. Ordinary `start` resumes the current run; a fresh run must
never be used to hide coverage gaps or reset a live audit's limits.

The engine automatically executes scoped reads, route controls, response-policy
observations and a specific evidence-proven private-object isolation procedure.
Context-dependent XSS/CORS/CSRF, business logic, uploads, payments, OAuth, passkeys,
GraphQL, cache and other procedures are performed by the model with the selected
native skills and tools. They are not silently marked tested by a generic scanner.
Writes retain the existing target action policy and durable uncertainty rules.

## Commands and contracts

`record` is a JSON STRING in the native tool and a JSON object at the local API.
Supported commands: start, status, next, run, inventory, ingest, plan,
bind_account, bind_object, assess, reconcile, report, rescope, extend.
The authenticated local route is `POST /internal/target-browser/workflow`.
Unknown fields/commands, invalid sessions and excessive batch sizes are refused.

- ingest: evidence_id; source_session_id when reading a previously bound account.
- bind_account: name (account-a/account-b/etc.), source_session_id, evidence_id,
  subject_pointer (JSON pointer into a complete successful authenticated account GET).
- bind_object: name, owner, evidence_id, distinctive private test marker,
  owner_pointer and privacy_pointer. Automatic proof supports server JSON
  visibility=private, is_public/public=false or private=true. Other schemas remain
  available to guided testing; do not fabricate a binding.
- assess: task_id, current revision, status (reviewed/not_applicable/blocked),
  evidence_ids and assessment with invariant/test/control/observed/counterevidence.
  Test/control responses must be real, fresh, complete and tied to the route.
  Built-in or uncertain work cannot be manually marked complete.
- reconcile: task_id; reports original and child request receipts without replay.
- rescope: reassesses the run against the target policy already granted externally;
  never adds hosts or grants permission. Changes schedule fresh applicable work.
- extend: positive budget increments. Used counters and prior results are preserved;
  request/page/query/time bounds remain explicit.

Requests use a persisted per-audit interval (default 200 ms, configurable
with interval_ms from 0..30000 to match the target program limits). Budgets and
pacing count explicit engine operations; browser subresources/redirects and
application background traffic also follow the existing target policy. Local
benchmarks explicitly use interval_ms=0 for their disposable server.

Initial budgets: 200 requests, 8 searches, 30 rendered pages, 3600 seconds.
Maximums: 5000 requests, 40 searches, 250 rendered pages, 86400 seconds.
The queue is bounded to 2000 tasks, discovery to 500 extracted items per capture,
records to 32 KiB and output pages to 30 items. Capacity/incomplete capture is a
reported gap; user evidence is never deleted to make room.

Search uses the existing DeepSeek Search provider with a separate reusable lane
per audit. Query operators/results are provider-dependent: it is not a guarantee
of Google-specific indexing. Archived and public-repository discoveries arrive
through cited search; this release does not install direct archive/DNS scanners.
Discovered hosts never become approved targets automatically.

## Add a procedure

Copy `examples/web-audit-recipe.json` into `harness/audit-recipes/NAME.json`.
Choose a unique id, observed feature triggers, available native skill names,
concrete invariant and procedure. JSON supports registered runners only:
manual, routing, headers, object-access. A file cannot introduce a shell runner.
New runner code needs implementation, fixtures and benchmark validation.
Add a matching native skill under `harness/skills/NAME/SKILL.md`, validate with
`deepbridge --skills-check`, then `--skills-sync`. Recipe/backend or plugin code
needs a safe restart; authored skills can hot-sync without restarting Harness.

## Diagnose and test

Use `deepbridge --doctor 9`, `--manual 9`, `--self-test 9` and the focused
`tests/unit/test_web_audit_*.py` suites. Ownership follows these separate modules;
do not repair a parser or recipe by loosening target scope or bypassing evidence.

```bash
deepbridge --audit-benchmark
```

From Windows:

```powershell
.venv\Scripts\python.exe scripts\benchmark_web_audit.py --case all
```

Benchmarks use disposable local HTTP servers, synthetic cookie identities and
separate temporary Chromium profiles. They send zero provider prompts or external
target requests, report expected/verified findings, false positives, misses and
remaining coverage gaps, and clean their own temporary directory. They measure
these controlled cases, not the reasoning quality of the live website model.

## Activation and recovery

The existing SQLite audit store owns evidence and workflow state. Keep it and
browser profiles private. A new runner resumes the same run; expired/uncertain
leases require receipt inspection and cannot blindly redispatch. Cancellation,
transport loss and service restarts preserve outcome uncertainty.

Activate backend/plugin changes through the normal owned launchers after active
requests and real child jobs finish. Harness may have a compatibility-launcher
Node parent and an identical runtime child; that child alone is not a background
audit job. Check the actual runtime's children and application activity before
reloading. Preserve open target profile/scope descriptors through a reload and
complete normal provider verification if the website requests it.
