---
name: web-coverage-and-recovery
description: Record hypotheses, declared coverage, reproducible evidence and safe resumption during an active web/API security audit. Not a general reverse-engineering or coding workflow.
metadata:
  domain: web
---

# Web audit records and recovery

Apply only to a human-requested web/API audit. Use `target_browser` operations
as actually exposed; `record` is a JSON STRING, not a nested tool argument object.

## Declare before testing

Use snapshot with concrete stable check IDs, actual routes/permissions, source
files when available and dependencies on other declared IDs. Web-only checks use
`files:[]`; local source hashing is performed by the plugin. Example record:

```json
{"files":[],"checks":[{"id":"profile-access","files":[],"routes":["/account"],"permissions":["anonymous","authenticated"],"depends_on":[]}]}
```

This is a schema example: substitute observed routes. Call plan, keep its exact
`snapshot_id` and check IDs, then collect evidence under that snapshot. If you add
checks, preserve the full intended check list in the new snapshot; do not erase
prior coverage by replacing the plan with only the newest hypothesis.

## Preserve observations and conclusions separately

Each hypothesis should have expected behavior, exact request identity/object,
baseline, controlled variation, evidence IDs, counterevidence, impact and next
step. Coverage allows only `in_progress`, `blocked` or `reviewed`. Use `blocked`
with a reason for an uncompleted prerequisite/capability; do not send invented
`passed`, `not_applicable` or `failed` states to this schema. Keep applicability
decisions in project notes. Reviewed requires complete, fresh evidence from the
current snapshot, even for a negative result.

Finding states are `hypothesis`, `reproduced`, `verified`, `rejected`, `blocked`.
Read records for their current revision before updating; use zero only for new
IDs. Preserve evidence on a record-contract rejection and repair the requested
fields rather than reissuing network tests.

Reproduction requires complete evidence, concrete `impact`, reproducible `poc`
and an `oracle` containing only expected HTTP `status` and/or exact body `contains`:

```json
{"status":200,"contains":"OWNED_TEST_OBJECT_MARKER"}
```

All IDs in `evidence_ids` must satisfy that oracle. Keep denied baselines and
conflicting observations in `counterevidence_ids`/assessment, not the positive
oracle list. Verified additionally requires original plus service-recorded recheck,
counterevidence assessment and the current snapshot. `recheck` supports only a
captured GET from operation `get`; it cannot independently verify arbitrary writes,
page execution or a redacted request path. Preserve those limitations explicitly.

## Recover without repeating uncertain actions

Use a returned `action_id` with result, and inspect captured evidence before any
new network action. Running/uncertain/blocked receipts do not prove nothing ran.
Never automatically repeat a write after transport loss. Correct a bad schema
locally; use bounded supported recovery for a known pre-dispatch browser failure.
Do not loop unchanged calls or repeatedly poll login. Continue independent checks
while a prerequisite is pending and record the exact resumption condition.

Checkpoint current scope/account session IDs, snapshot/check IDs, observed
routes/object ownership, active hypotheses, evidence references, negative controls,
uncertain receipts, blocked prerequisites and next steps in project memory.
Do not resend the historical dossier into an established native chat. Existing
project memory and gateway continuity handle chat replacement/restoration.

When source/app state changes, snapshot and plan again; revisit affected
dependencies and stale findings. Finish with report, follow pagination and state
the remaining coverage gaps/unresolved findings. A completed declared-check report
is scoped bookkeeping, not evidence of exhaustive security or permission to submit.
