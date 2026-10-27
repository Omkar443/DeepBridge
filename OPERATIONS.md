# Harness operations

Open **Operations** in the native Harness sidebar footer. The panel has three
views and polls only while open. It uses the normal native session cookie and
same-origin checks; its gateway routes require the configured local API key.

## Live activity

Activity shows loaded parent/child sessions, queued prompts, owned and unowned
background jobs, browser workers, request durations and observed wait reasons.
Unavailable gateway data is shown as unavailable rather than idle. Native tool
results link to their session/sequence receipt. A 32-character trace ID joins the
native turn, its tools, gateway request and recovery notices. Background jobs
inherit the owner's turn trace where that association can be established.

The request journal retains at most 100 completed/interrupted entries; native
lists and event scans are bounded. Journal data contains IDs, hashes, states and
timings. Prompt text, tool arguments/results, cookies and target traffic are not
copied into it. Existing project archives remain the source of original receipts.
This provides local trace correlation; it does not install an OTLP collector or
export telemetry to an external service.

## Safe updates

The update view displays the gateway's boot code fingerprint, the files on disk,
and the native plugins' boot fingerprint. These fingerprints cover owned code
and regression tests, not the installed SDK, skill reference library or private
runtime data. Disk comparisons refresh within five seconds.

1. **Stage and validate** copies an immutable, hashed source snapshot and runs
   Python parsing and the registered release regressions in that snapshot.
2. **Activate when idle** additionally parses staged JavaScript without executing
   it, then queues activation. **Cancel pending update** works before activation
   begins.
3. The managed launcher waits for every agent, parent/child background job,
   prompt queue, gateway request, worker, target action and pending target
   approval/startup to finish. Failed status probes never authorize shutdown.
4. The launcher gracefully closes native Harness, drains the owned gateway,
   reloads it, checks readiness and the loaded fingerprint, then reconnects
   native Harness with the same project/profile/port. The UI confirms the native
   fingerprint before recording completion. Refresh the browser after reconnect
   if it has not reconnected automatically.

If gateway health fails, the coordinator restores its saved code baseline and
checks the restored gateway. Runtime data, credentials, browser profiles and
project archives are excluded from source replacement. A failed rollback or an
interrupted activation leaves a recovery-required receipt and never repeats a
model/target submission. Baseline failure blocks staging while allowing normal
gateway use. Staging requires 512 MiB free, has a 48 MiB code-inventory limit and
a 192 MiB release-storage budget. Release retirement is explicit; user data is
never deleted to make room. Do not edit source during validation/activation.

The coordinator is for owned application code. SDK/dependency upgrades still use
the compatibility runbook. It requires the managed DeepBridge parent launcher;
an independently started native SDK does not have that coordinator.

## Recovery workbench

The workbench shows continuity checkpoints, pending submissions, interrupted
gateway requests, original confirmed tool receipts, target action receipts and
pending target login sessions.

- **Inspect chat** opens the original chat for review and explicit continuation.
  It does not send a prompt.
- **Inspect receipt** reads metadata for the exact target/action. An uncertain
  action directs the user to existing evidence; it has no resend button.
- **Recheck confirmed GET** requires a separate checkbox and the inspected receipt's
  exact fingerprint. Existing target scope, identity, login and consequential-GET
  restrictions still apply. Writes and uncertain actions cannot be rechecked.
- **Show provider login window** focuses the existing provider browser.
  **I completed target login** requires explicit confirmation and the current
  login-flow ID; it does not claim that authentication has been verified.

Damaged/unreadable checkpoint and archive states remain visible for inspection.
Nothing in the workbench automatically resends an interrupted submission.

## Verification and maintenance

Use registered maintenance areas 4, 7, 8 and 11 for these changes. Run
`node --test tests/*.test.mjs` with the validated WSL Node runtime. The disposable
`scripts/check_chat_cleanup_ui.py` check loads the installed native SDK and checks
all three Operations views plus chat cleanup, using synthetic local services and
no model requests. The update unit tests exercise busy admission, health failure,
rollback, interrupted activation and source-integrity refusal.
