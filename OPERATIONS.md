# Harness operations

The DeepBridge-owned Settings sections share a native-theme interface: consistent
buttons and fields, responsive layouts, readable status notices, and expandable
technical details. The built-in Harness sections retain their native appearance.
Chat cleanup includes searchable archived chats, aligned size columns, a selected
chat summary and a separate review step. Its explicit confirmation stays beside
the permanent deletion action; file and protected-folder details remain available.

Presentation primitives live in `harness/operations/ui.mjs`; their shared style
source is `styles.mjs`. The client builders embed those styles in both owned
clients, so no external assets or runtime stylesheet requests are required.
After presentation changes, rebuild both clients and run the installed-SDK
browser check. It exercises custom controls and captures desktop, narrow,
light and dark layouts using only disposable data.

Open native **Settings → DeepBridge** in Harness for Activity, Updates and
Recovery. Skills & labs, Target budgets, Retest & reports, Offline rehearsal
and Chat cleanup have their own settings sections. Controls inherit the native
theme and poll only while mounted. They use the normal native session cookie and
same-origin checks; its gateway routes require the configured local API key.

If the native UI is available but its Windows gateway has stopped, panels show
that connection as unavailable. Read-only polling reconnects automatically once
the normal DeepBridge launcher restores the gateway. It never replays a submitted
change. Retest and rehearsal stop showing an initial loading message after a
failed load; their polling and action errors remain separate.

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

The owned JSONL adapter classifies only validated presentation-only DeepBridge
recovery records. Existing logs are interpreted in memory without rewriting bytes;
new records carry the supported ignorable envelope. Other unknown required events
still fail closed. This adapter is pinned to the validated SDK's persistence
layout and is supplied through the managed DeepBridge composition.

## Verification and maintenance

Use registered maintenance areas 4, 6, 7, 8, 9, 11 and 12 for these changes. Run
`node --test tests/*.test.mjs` with the validated WSL Node runtime. The disposable
`scripts/check_chat_cleanup_ui.py` check loads the installed native SDK and checks
all settings sections, including skill evaluation/promotion, shared policy,
reviewed report download and local fixture controls. It uses synthetic services
and no model requests. Real Chromium tests independently replay all four HAR
scenarios and verify unmatched traffic never reaches a loopback server.
The update unit tests exercise busy admission, health failure,
rollback, interrupted activation and source-integrity refusal.

## Skills and local evaluations

**Skills & labs** distinguishes bundled, personal Windows/WSL and project entries.
Select workspace discovery or a loaded session to inspect actual availability.
Same-named skills can take precedence; the panel shows the effective version.
Legacy versions fingerprint the definition; evaluated versions cover the entire
bundle. Dependency presence and runtime versions are displayed.

Malformed evaluation receipts show a warning instead of stopping gateway startup.
Their original bytes are quarantined before a new explicit evaluation replaces
them. Promotion transactions preserve a verified previous bundle across process
interruption. Ambiguous or locally edited transactions remain for inspection;
startup does not overwrite user edits to force recovery.

The seven added web skills ship as candidates, bringing the bundled total to 122.
Startup and `--skills-sync` exclude them from automatic copying and preserve
existing promotions. **Evaluate** runs only the registered bundled lab with its
pinned script hash and local positive/negative controls. Discovery never executes
personal scripts. **Promote** requires passing controls for the exact bundle and
current dependencies, verifies the copy and preserves local/unowned edits.
The native filesystem provider discovers promoted bundles. Labs validate local
controls, not arbitrary target or model behavior. Receipts remain private under
`.data/operations/skill-evaluations/`. Activity and the update idle gate include labs.

## Shared target budgets

Declare a target, then enable limits under **Target budgets**. Managed target-tool
callers across accounts, agents and background jobs share a per-origin ledger:
request count, one-second rate, concurrency, response-body bytes and optional
estimated spending. Allowances appear in Settings, target status and action
receipts. Limits default off. Saving requires the current policy revision and no
active transfers; usage is retained. Requests/cost estimates are charged before
dispatch and byte reservations settle on completion. Restarts conservatively
charge interrupted transfers. In-flight browser transfers may exceed reservations;
measured excess stays charged and blocks subsequent dispatch. Manual login and
independent shell/network programs are outside this managed-tool ledger.
Spending uses your configured estimate per request, not a provider invoice.

## Retest and reviewed reports

**Retest & reports** compares captured observations without sending requests.
It checks immutable evidence hashes, snapshots, scope, exact method/path,
request bodies and captured noncredential headers, completeness and current
context. Retests require the same proven actor; identity
comparisons require distinct actors and cannot establish a fix. Authenticated
observations need complete account GET proof in the same snapshot and within
five minutes, using a JSON pointer to a stable subject. Labels alone do not prove identity.

Select **fixed**, **still reproducible**, **blocked** or **incomparable**, enter a
review note and confirm verified conditions. Changed responses never automatically
establish a fix. Incomplete, lossy or 5xx evidence cannot support fixed/reproducible
verdicts. Snapshot changes mark historical reviews stale and block current export.
Lists show the latest 100 observations and 50 reviews. **Capture checkpoint** creates
a new context and invalidates coverage, carrying source hashes/check mappings
forward; refresh source hashes through the audit snapshot tools after code changes.

Select current reviews, supply extra redaction terms and **Prepare redacted bundle**.
The full preview contains metadata, hashes and scrubbed notes, excluding raw traffic,
origins, paths, account subjects and request bodies. Inspect and confirm the preview
before downloading JSON. Export rechecks evidence, revisions and snapshots and
expires after 15 minutes. Reviews/previews stay in the private audit database.
This supplements existing finding-verification gates; it does not invent findings.

## Offline failure rehearsal

**Offline rehearsal** accepts captured responses, failed/uncertain target-action
receipts or labelled built-in examples. Choose malformed response, disconnect,
delayed reply or browser race. Create and inspect the sanitized fixture before
running. Captured JSON becomes a bounded type skeleton: keys, strings, numbers,
URLs and credentials are removed; non-JSON becomes a placeholder. Failure behavior
is injected locally. Source locators/hashes preserve provenance. This is a structural
reproduction, not a byte-for-byte recording or certification of a live fix.

Fresh nonpersistent Chromium uses no signed-in profile. Only owned static HTML
and sanitized responses are served through
`route_from_har(not_found='abort', update=False)`. The context stays offline,
service workers are blocked, WebSockets are closed and unmatched requests cannot
fall back to the network. See [Playwright's HAR API](https://playwright.dev/python/docs/api/class-browsercontext#browser-context-route-from-har).
Receipts record observed behavior, attempt count, isolation checks, browser version
and trace ID. Runs are bounded to 30 seconds, visible in Activity and included in
the update idle gate. Restarted runs become interrupted without automatic replay.
Hash-bound fixtures remain private under `.data/operations/rehearsals/`, limited
to 100 and a 32 MiB budget. **Remove local fixture** preserves original evidence.

Corrupt or incomplete fixtures can be inspected through a metadata-only retirement
preview. Its hashes bind removal to the current owned files. Corrupt content never
runs; Windows junctions, linked paths and unrecognized files are retained for
manual review. A failed receipt save cannot report a durable pass or a running
task that was never created. Storage warnings remain visible for inspection.
