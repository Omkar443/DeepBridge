# Reliability and recovery

The gateway buffers Harness answers and validates all tool calls before releasing
them. Function names, argument schemas, tool choice, duplicate JSON keys and
call limits stay enforced. Complete `input` or `parameters` argument aliases are
normalized only when unambiguous; conflicting/missing arguments, malformed JSON,
unknown functions and DSML remain invalid. The gateway never executes tools.

A completed invalid answer can receive at most two format corrections under the
original deadline. The first can use its verified browser chat; the final attempt
reconstructs the full original request in a fresh chat so a repeated formatting
mistake does not keep using the same failing conversation. Validation categories
are recorded without prompts, arguments or page text. Failed or uncertain browser
submissions, and tools already executed by Harness, are not replayed by this path.

Managed Harness sessions keep the same native DeepSeek chat by default, including
working-context handoffs and contract changes. Verified history permits incremental
messages; changed or unverified history causes a full authoritative rebase in that
same chat. Accumulated character/byte estimates and turn/idle counters do not rotate
it. An unavailable chat, an explicit output-free native conversation-length rejection,
or two completed invalid answers can trigger replacement. Exhaustion recovery is
bounded to one reconstruction under the original deadline. After uncertain failure,
only the owned chat locator is retained for a later full user-request rebase.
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

Short intention-only answers such as “Let me compose carefully” or “I'll inspect
the files” cannot complete a tool turn by themselves. They trigger the same bounded
correction path. Real final answers and explicit blockers remain terminal. This
check addresses one early-completion failure mode; it is not a general semantic
judge of whether every possible task is complete.

Managed transport requires a valid terminal choice and `[DONE]`. Thinking alone,
truncated streams, missing tools and changed tool identities cannot silently
succeed. A data-idle watchdog cancels a stream that stops producing data even if
heartbeat comments keep arriving. The overall request deadline follows the
configured gateway deadline plus a margin; queueing before the first response is
not treated as model inactivity. Cancellation releases readers, worker leases and
request tracking. Provider retries remain disabled.

Authentication expiry, website verification, rate limits, network loss and model
format failures can still occur. They must resolve normally or surface as explicit
failures; the system does not bypass verification or promise indefinite error-free
sessions. Durable project archives retain original tool evidence across handoffs.

## Validation commands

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
