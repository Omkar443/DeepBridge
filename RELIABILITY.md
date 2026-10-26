# Reliability and recovery

The gateway buffers Harness answers and validates all tool calls before releasing
them. Function names, argument schemas, tool choice, duplicate JSON keys and
call limits stay enforced. Complete `input` or `parameters` argument aliases are
normalized only when unambiguous; conflicting/missing arguments, malformed JSON,
unknown functions and DSML remain invalid. The gateway never executes tools.

A completed invalid answer can receive at most two format corrections under the
original deadline. In the default sticky-chat mode, both are short correction
messages in the completed answer's original chat. An optional DOM signature
failure does not trigger a new chat or resend the complete dossier. If the chat
changes, correction stops; if the retry budget is exhausted, the error is reported
and the original chat locator is retained for explicit resumption. Repeated format
errors alone never justify replacing that chat. The opt-out legacy mode retains
its reconstruction fallback. Validation categories are recorded without prompts,
arguments or page text. Failed or uncertain browser
submissions, and tools already executed by Harness, are not replayed by this path.

Managed Harness sessions keep the same native DeepSeek chat by default, including
working-context handoffs and contract changes. Verified history permits incremental
messages. A locally observed completion receipt verifies the native tail even
when older rows are virtualized away. API compaction with a retained answer
anchor carries only new messages and authoritative updates. A timeout, unavailable
receipt, or lost latest-answer anchor does not erase the confirmed delivery ledger
or justify bulk history replay. Explicit resumption carries only unseen input and
a short interruption notice; failed assistant output never becomes executed tools.
Atomic private checkpoints persist hashes, tool bindings and owned chat locators
per browser profile, without duplicating transcript text, cookies or login tokens.
Reloaded checkpoints require normal chat restoration and are marked interrupted.
Version-2 checkpoints also verify saved public-conversation fingerprints before
any new prompt is sent. A mismatch preserves the checkpoint and reports a pending
verification rather than replaying history or silently creating a replacement.
Older checkpoints migrate in place and acquire fingerprints after a successful turn.
Accumulated character/byte estimates and turn/idle counters do not rotate the chat.
An unavailable chat or an explicit output-free native conversation-length rejection
can trigger replacement, bounded to one reconstruction under the original deadline.
If an initial uncertain submission has no confirmed ledger, continuation stops
instead of replaying a complete dossier into that chat.
Account login, verification and rate controls never trigger chat rotation as a bypass.
See [HYBRID.md](HYBRID.md) for policy settings and cache/restart limitations.

Oversized individual Harness messages use exact, locally archived multipart
delivery. Each part must receive its matching transfer/sequence/hash ACK before
the next one; task activation happens only after all receipts. Interrupted delivery
can resume from confirmed native receipts. An unusable pre-activation transfer
can reconstruct once; uncertain final activation cannot automatically replay.
The per-message limits are independent of the total context budget. See
[multipart delivery](HYBRID.md#oversized-individual-messages) for configuration,
private source files, boundaries and the opt-in live probe.

Native virtual rows can be reused for different messages or disappear from the
viewport. The response observer revalidates the exact submitted user prompt on
each scan and does not adopt historical answers after losing that association.
A bounded pull of the existing observer recovers snapshots when callback delivery
fails and can restore the latest native viewport. It never sends another prompt.
`OBSERVER_RECONCILE_INTERVAL_SECONDS` defaults to 10;
`OBSERVER_RECONCILE_TIMEOUT_SECONDS` defaults to 2. Real content/thinking revisions
advance the idle deadline; busy controls and repeated snapshots do not. Timeout
diagnostics distinguish first content, idle and overall deadlines using safe
counts and flags, without recording prompt or response text.

Temporary page-load network failures and HTTP 5xx responses retry the same URL
with bounded exponential backoff. A missing composer can refresh that same page
before Send; login, challenges, access denials and rate limits remain distinct.
An unavailable owned browser transport wakes the watchdog and waits for recovery
before rejecting a new request. `NETWORK_RECOVERY_ATTEMPTS` defaults to 2 retries
and `NETWORK_RETRY_DELAY_SECONDS` to 2 seconds (then 4 seconds).

Send actionability checks run without dispatching a click and can retry while a
disabled or loading control becomes ready. The original tab and prompt are checked
again before dispatch. If an actual click times out, the existing response observer
continues; the prompt is never blindly sent again. A first-content or idle stall
gets one additional observation window, `NETWORK_RESPONSE_GRACE_SECONDS` (120 by
default), shared across the entire turn. Polling and busy controls cannot reset it;
the overall generation/request deadline still wins. Cancellation closes observers,
and a persistent outage ends with an explicit error and retained chat checkpoint.
These limits provide automatic recovery from temporary faults without claiming
that a remote website or an uncertain request can be made failure-proof.

Multipart receipt guards retain locally observed completed proof when the native
UI collapses the submitted source. They still require the exact last visible ACK
and the owned chat URL. Full transcript scans run after the final part instead of
every intermediate ACK. A proven pre-Send activation failure can reconstruct once;
an uncertain submitted activation cannot replay. A multipart rebase replaces the
old transcript signature, including when the new full signature is unavailable,
so our own ingestion turns are not mistaken for an external history edit.

Anonymous scoped HTTP GETs do not require an open Chromium tab or a live browser
context. Browser-dependent operations repair closed/crashed tabs before dispatch,
adopting a suitable surviving tab or opening a new one in the same context. A
destroyed context reopens the same persistent profile and preserves target scope,
session identity and evidence. That rebuild revokes pending approvals, discards
stale captured auth headers and opens the human readiness prerequisite. Active
login waits restore lost tabs internally and receive a new wait locator if the
profile was destroyed. Repair is serialized per target and bounded by existing
action deadlines, with a 15-second cooldown after a failed launch. Target request
failures are not mislabeled as missing browser tabs. Receipts distinguish proven
pre-dispatch blocks from dispatched outcomes; writes/uncertain requests never replay.

The signed-in human window is separate from the scoped testing context. Native
Chromium fetches use an in-memory, approved-origin auth fork, leaving the human
document and cookies untouched. Closed/crashed testing tabs rebuild before target
dispatch; navigation failures in the human window restore its native login page
with a cooldown. Fetch and driver waits are bounded. Missing header observations
or opaque redirect bodies retain their evidence gap; cleanup failures do not
discard captured responses. Unknown authentication is reported as null, never
as proof that a signed-in user is logged out. Audit record validation refusals
include exact schemas and repair steps while preserving finding/coverage gates.

Short intention-only answers such as “Let me compose carefully” or “I'll inspect
the files” cannot complete a tool turn by themselves. They trigger the same bounded
correction path. Real final answers and explicit blockers remain terminal. This
check addresses one early-completion failure mode; it is not a general semantic
judge of whether every possible task is complete.

Managed transport requires a valid terminal choice and `[DONE]`. Thinking alone,
truncated streams, missing tools and changed tool identities cannot silently
succeed. Managed transport derives both its request and data-idle deadlines from
the gateway's advertised request budget plus 30 seconds, with a 240-second floor.
It also honors a longer saved client budget. An older short client idle setting
cannot cut off the gateway's recovery window. Heartbeats alone cannot extend the
absolute deadline. Standalone transport callers can still choose a shorter idle
deadline explicitly. Provider retries remain disabled.

One ASGI disconnect observer owns cancellation from readiness through response
delivery. An already received disconnect wins before endpoint dispatch, and the
submission boundary checks cancellation again after account pacing. Worker leases
and conversation locks remain owned through observer teardown, checkpoint
preservation and bounded generation abort. The browser watchdog skips those
workers until cleanup releases ownership.

Shutdown stops admission and tracks complete HTTP operations, including target
actions and streaming responses. After the initial drain budget, it cancels work
once and awaits cleanup before closing target/browser dependencies. An operation
already cleaning up is not canceled a second time. Cleanup receives two shutdown
budgets plus two seconds; if that bound expires, shutdown reports incomplete
cleanup instead of declaring that it closed dependencies safely.

The managed WSL bridge uses a bounded four-frame upload window per channel and
independent socket owners, with at most 16 concurrent channel owners. Network
connects and writes never run in the shared frame dispatcher. A blocked socket
write has a 10-second deadline; quiet response reads remain permitted. Response
frames are scheduled round-robin across bounded channel queues. Physical output
pipe stalls also have a 10-second deadline and cause peer replacement. Existing
connections fail explicitly after peer loss; their bytes are never replayed into
the replacement. A remote close cancels an upload still waiting for credit.

Authentication expiry, website verification, rate limits, network loss and model
format failures can still occur. They must resolve normally or surface as explicit
failures; the system does not bypass verification or promise indefinite error-free
sessions. Durable project archives retain original tool evidence across handoffs.

## Validation commands

Managed background gateway/relay logs rotate while running (4 MiB per file,
three prior files). A failed log write increments a dropped-byte counter on the
output owner rather than interrupting active requests. Research evidence is never
rotated or automatically deleted. Default admission budgets are 512 MiB for
multipart sources/receipts, 1 GiB for target evidence (new actions pause at 90%),
and 2 GiB per Harness project archive. SQLite/WAL/SHM sizes count toward archive
budgets. Receipt completion has headroom when new work pauses; uncertain receipts
must remain available. A quota refusal preserves existing data and surfaces an
explicit storage error. Free-disk guards remain independently enforced.

Inspect a specific evidence root or explicitly export it to a new directory:

```powershell
python scripts/storage_maintenance.py status --root PATH
python scripts/storage_maintenance.py export --root PATH --destination NEW_DIRECTORY
```

The same commands work in WSL for its native project archives. SQLite exports use
online backup and integrity checks, and a hash manifest verifies copied artifacts.
Exports retain their sources. After verification, operators can explicitly retire
inactive artifacts; active sources and pending/uncertain receipts must not be
removed. No export or evidence deletion runs automatically.

From Windows PowerShell in the project:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH=(Resolve-Path .data/browsers).Path
.venv\Scripts\python.exe -m pytest -q --basetemp=.tmp/my-validation
node --test tests/*.test.mjs
.venv\Scripts\python.exe -m ruff check app tests
```

With Chromium normally verified and the gateway ready, the opt-in native chat
probe checks four synthetic tool turns across one context handoff:

```powershell
.venv\Scripts\python.exe scripts/check_chat_continuity.py --live
```

It writes safe policy/turn metadata to `.data/chat-continuity-live.json`.

Use a new basetemp directory when running concurrently. Browser fixtures require
process-launch permission and the matching installed Chromium. Default tests do
not submit remote model requests. Fault tests include a 120-turn service run and
300 sequential transport exchanges.

With installed WSL Harness, run the offline end-to-end check:

```bash
SEEKBRIDGE_DSH_ENTRY=/path/to/@deepseek-ai/dsh/lib/bin.js \
  node scripts/check_harness_offline.mjs
```

This runs the real Harness, filesystem tools, archive and context handoff against
a synthetic loopback model source, followed by reasoning-only and truncated-stream
failure cases. It is not a live DeepSeek test. The separate live check uses only
disposable synthetic files and needs normal DeepSeek login/verification:

```bash
SEEKBRIDGE_DSH_ENTRY=/path/to/@deepseek-ai/dsh/lib/bin.js \
  node scripts/check_harness_session.mjs
```

After code changes, restart the owned gateway when idle, then run
`deepbridge --restart-harness --think` from the project folder to reload managed
plugins while retaining saved chats. This does not repair expired site login.

See [target audit controls](TARGET_AUDITS.md) for scope, approvals, evidence gates
and change-aware testing. These controls do not sandbox unrestricted shell tools.

## Target login and recoverable tool operations

A direct human message such as `Test example.com authenticated and unauthenticated`
can authorize opening that exact origin from chat. Model arguments, page content,
quoted documents and subagent messages cannot grant another origin. Chat opening
uses read-only scope; consequential requests still need configured write scope
and an exact human approval.

The target login tool waits locally for the human Resume control, for up to twenty
minutes, without spending model turns on polling. Anonymous reads do not navigate
or interrupt the human login page. If the desktop dialog is unavailable, a direct
human `Login complete` message permits resumption. Readiness is a human signal;
an actual authenticated/anonymous comparison establishes observed access.

Target tool validation, login cancellation and service failures produce structured
blocked or waiting results with recovery guidance. The model can retain progress
and continue independent work. Read-only local metadata gets at most one bounded
transport retry. Target requests never receive an automatic transport replay:
durable action receipts recover completed results, while uncertain delivery remains
explicitly uncertain. Restarted in-flight receipts cannot imply a request was unsent.

Evidence includes public HTML, visible text, form/link/script metadata, scoped
network summaries, HTTP bodies, duplicate/custom headers and request metadata.
Credentials stay local and sensitive values are redacted. Initial text previews
are 48,000 characters; exact evidence paging and literal search expose the full
captured record. HTTP capture defaults to 1 MiB and can explicitly increase to
16 MiB. Truncation, decoding loss and collection limits remain visible and block
verified findings or reviewed coverage until the missing evidence is resolved.

The installed Harness target workflow checks use a disposable loopback site and
an actual Chromium profile. Its human signal is simulated for that local account;
neither command automates a real site's verification:

```bash
SEEKBRIDGE_DSH_ENTRY=/path/to/@deepseek-ai/dsh/lib/bin.js \
  node scripts/check_target_harness.mjs
SEEKBRIDGE_DSH_ENTRY=/path/to/@deepseek-ai/dsh/lib/bin.js \
  node scripts/check_target_harness.mjs --live
```

The second command sends synthetic prompts through the normally authenticated
DeepSeek website. Safe reports are `.data/target-harness-offline.json` and
`.data/target-harness-live.json`. Service outages, account verification and unknown
upstream changes can still pause work; these controls do not guarantee indefinite
uptime or turn an uncertain write into a safely repeatable operation.


## Staged stability and account-isolation release

S06–S15 repairs and features 2–4 are implemented in this source candidate. See
WORK_PLAN.md and STABILITY_AUDIT.md for implementation, regression checks,
sustained validation and production activation status. A short or interrupted
soak never satisfies the measured two-hour S16 gate.

Continuity mappings outlive the active cache. Corrupt entries are quarantined
and independently salvageable; damaged session keys cannot silently create new
chats. Pending dispatch hashes and latest-tail checks distinguish owned late
responses from manual website turns. Checkpoint write failure refuses a new Send
while preserving original evidence. Durable pacing conservatively survives restart
and clock movement.

Target registration and teardown retain ownership across cancellation. A stalled
close cannot hold the global registry lock or release its profile for unsafe reuse.
Login polls leave no shielded orphan waiters. DOM capture reads credential state
once before pure recursive redaction. Managed agent, metadata and database owners
are bounded; database leases stay pinned across asynchronous work.

Search keys derive from the owning project and Harness session, separately from
working chats. Reuse sends only the current query; latest-response native citations
are required. Search without an owner stays stateless. Uncertain submissions are
never automatically replayed.

Recovery uses a validated control event and durable log-only UI notice. Notices
never enter model messages, dispatch tools or extend deadlines. UI presentation
failure cannot crash an otherwise valid stream. Installed Harness UI rendering
and history reload are covered by the integration check.

Each target/account label receives a separate profile. The origin-only ID stays
compatible through `default`. Role labels are explicitly unverified. Account-specific
login confirmation, scope, evidence and receipts use the exact session ID.

Run the isolated real-stack soak (local fixture only, no production accounts):

```powershell
.venv\Scripts\python.exe scripts/check_stability_soak.py --seconds 7200
```

It uses installed WSL Harness, the real multiplex relay, gateway and Chromium.
Thirteen scenarios exercise slow loads, malformed output, browser/relay crashes,
restart, cancellation, interrupted multipart and storage failure. It checks unique
tool dispatch, receipt hashes, target isolation and process/handle/memory bounds.
Child logs are private fixture diagnostics. A missing completion receipt fails
the run even if the process exits zero.
