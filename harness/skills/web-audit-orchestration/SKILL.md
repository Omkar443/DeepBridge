---
name: web-audit-orchestration
description: Run the persistent deep web/API audit workflow on an already declared target. Only for an active human-requested web security audit; not ordinary coding, mobile or standalone reverse engineering.
metadata:
  domain: web
---

Use `target_browser open/list` to identify the existing human-declared target and its scope. Call `web_audit` with command `start` and its `session_id`; existing runs resume without resetting receipts or budgets. The default mode is multi-account; authenticated and anonymous modes are available when they match the human objective. Missing requested account coverage remains an explicit report gap. A limited request to open a login page remains limited.

Call `run` with limit 1..5. The engine returns new results, progress, next queued work and `analysis_task`; it does not resend the full dossier. Load the selected native skills with `skill` when their procedures apply. `needs_analysis` means perform the procedure using the existing browser/tools, not ask for another approval or stop the audit. Use permissions already granted to that target.

Use `web-recon-discovery` during discovery, `web-surface-mapping` for map gaps, `web-workflow-testing` for identities/stateful features, `web-evidence-verification` for findings and `web-coverage-gates` before finishing. Continue independent work while login or a service prerequisite is pending. Only missing information or a real capability/permission gap requires human input.

After browser/network interruption inspect `status`, `reconcile` with `{"task_id":"..."}` and the returned child receipts. Expired, running or uncertain work is never proof that nothing ran. Do not reset the audit or replay a write. Budget extension uses `extend` with positive increments and preserves used counters.

Stop the automatic loop when no queued tasks remain; then finish applicable analysis tasks and call `report`. Report unresolved/blocked/stale gaps honestly. A settled queue is not exhaustive security coverage.
