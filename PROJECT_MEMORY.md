# DeepBridge project memory

The default policy is now verbatim. Original required context is restored before
preflight, and capacity errors stop before sending instead of replacing evidence.
See [REASONING_INTEGRITY.md](REASONING_INTEGRITY.md) for manifest/source tools and
benchmarks. Archive handoffs described below require explicit archive mode.

Run from the project directory in WSL:

```sh
deepbridge
deepbridge --think
deepbridge --restart-harness --think
deepbridge --memory-status
deepbridge --memory-status --project /mnt/d/Security
```

Use the managed **Standard** agent preset and the **DeepBridge** provider.
Normal mode and DeepThink share the same context policy. DeepThink remains an
explicit option; this feature does not change the model or reduce its answer
budget. No separate PowerShell launch is necessary.

## Architecture

```mermaid
flowchart LR
  U[User and project] --> H[WSL Harness]
  H <--> M[Project memory: original events, checkpoints, coverage]
  H --> B[Authenticated request preflight]
  B --> E{Working context fits?}
  E -->|History pressure| C[Durable handoff at balanced tool boundary]
  C --> H
  E -->|Fits| G[Windows verified hybrid browser gateway]
  G <--> D[Normal authenticated DeepSeek website]
  D --> S[Actual reasoning and answer stream]
  S --> H
```

The stable project identity is SHA-256 of its canonical workspace path. One
project can have multiple Harness chats; each has an independent checkpoint,
while evidence, coverage and finding records belong to the workspace. Moving a
workspace to another canonical path creates a different identity. Symlinked
paths resolving to the same directory share an identity.

Working-context epochs replace opening fresh visible chats automatically.
Harness's append-only V3 session log remains the conversation's source of
truth. In explicit archive mode, a handoff replaces a span of the active **surface**, not its original
events. The original transcript remains archived, and recent complete tool
exchanges remain model-visible. The engine uses the official compaction marker
and surface-replacement protocol, including tool-pair balance and token-meter
accounting. It does not call another model to summarize source code.

The gateway continues to receive complete chat-completion requests containing
the full selected working context. Managed Harness sessions can reuse their
browser chat only after exact history, contract and DOM checks. Context revisions
preserve the native chat and communicate ordered updates. Clients without
the private hybrid headers remain stateless. The evidence archive is still the
durable memory source; browser retention is a disposable optimization. See
[HYBRID.md](HYBRID.md). The browser transport remains prompt-emulated and cannot
match every native DeepSeek API capability.

## Request budget and handoff

The authenticated `/internal/context-budget` endpoint validates a ChatRequest
and uses the **same Python serializer** as browser submission. It counts Unicode
codepoints, including system instructions, tool schemas and the Harness response
protocol. Its response contains counts only; it neither logs research content
nor accesses the browser. Authentication, request-byte admission and body
deadlines also apply to preflight.

The plugin projects Harness's supported text/tool vocabulary into that request
format before each model call. Final browser submission independently validates
the actual adapter payload. An adapter-only formatting difference causing a
real context rejection can select one bounded handoff retry; it cannot bypass
the gateway limit.

The current limit is 900,000 characters and independently 900,000 UTF-8 bytes.
The following handoff rules apply only to explicit `CONTEXT_POLICY=archive`:

- Memory policy is background context. No automatic user-role checkpoint request
  is appended: the human's research objective must remain the task. Checkpoints
  track substantive milestones, not other checkpoint writes.
- On archive-mode overflow, preflight stops before sending a browser prompt when older
  history can be safely reduced. Fitting histories retain their current epoch.
- The engine archives original events transactionally and flushes Harness
  persistence before replacing an older balanced prefix.
- The replacement carries verbatim original user instruction blocks, the
  current model-authored checkpoint, current decision/counterevidence records,
  recent verbatim assistant progress, completed-tool receipts and archive locators.
  It retains the newest messages and expands the boundary to preserve complete
  tool-call/result pairs. It refuses a replacement that cannot shrink the
  working context or cannot fit the hard limit.
- Already retained human requests are not duplicated in the handoff. If a full
  checkpoint makes a replacement exceed the hard limit, its exact durable record
  stays intact and the replacement carries a retrieval locator. Original human
  instructions stay verbatim. Event ranges use a compact index; original events
  and the complete replacement membership remain in the archive.
- If the advisory threshold cannot yield a smaller span, one preflight retry
  can proceed while the hard limit still fits. This prevents futile handoff loops;
  an oversized request still cannot reach the browser.
- The same pending model step is rebuilt against the new surface. No already
  executed tool action is replayed by the bridge. Only one handoff retry is
  allowed for a particular turn/step.
- If a just-completed parallel tool batch makes the request exceed the hard
  limit, the engine can also archive that entire balanced exchange. The new
  surface carries exact first pages of its original result events, source tool
  names, SHA-256 locators and continuation offsets. The agent retrieves further
  original pages with `project_memory.read`; the completed tools are not replayed.
  Open or incomplete exchanges are never removed this way. This fallback does
  not generate an evidence summary or modify the archived results.

`CONTEXT_HANDOFF_FRACTION` configures the watermark (0.5–1; default
1, overflow only). Lower values opt into advisory handoffs. The default 900,000-character
and 900,000-UTF-8-byte hard request limits still apply independently before
browser submission. In archive mode a completed batch that crosses it uses the balanced archive
fallback above. This permits more useful work between handoffs without raising
the accepted request size.

Current coverage/finding records carry exact stored values when they fit an
8,000-character selection budget. Other records carry explicit locators; metadata
is paginated at 30 entries. Recent assistant notes are copied whole within a
4,000-character selection budget, with locators for oversized/older notes. Notes
are navigation aids, not proof. Nothing is clipped or paraphrased. Up to eight
completed-tool receipts identify the original result event and error status, so
the agent can retrieve evidence rather than repeat actions after a handoff.
These selections do not delete any original archive event or decision record.

The progress policy asks for a conclusion at each bounded review unit:
supported, rejected, blocked, or explicitly unfinished. Missing external source
or behavior must be reported as a limitation rather than prompting endless
expansion to force a positive finding. The agent still follows Harness's goal
lifecycle and must not declare an unachieved task complete.

The threshold is a history-management policy, not extra model capacity. A
single user input, pinned instruction set, tool schema envelope or incomplete
tool exchange exceeding the hard limit cannot be made to fit losslessly. The
request stops with `CONTEXT_WINDOW_EXCEEDED`. Read a large file in explicit ranges or divide the
task into review units, saving exact evidence and coverage. Do not simply raise
the limit beyond what the website can accept.

## Evidence and project records

Private Linux archives are under:

```text
~/.local/share/deepbridge/projects/<workspace-sha256>/project.sqlite
```

Native Linux storage provides private directory modes and SQLite WAL locking.
Harness's own sessions continue under its existing `DSH_HOME`; the launcher
does not delete or move them. The project database keeps original event JSON,
SHA-256 hashes, per-session archive cursors and revisioned records. Tool results
are preserved exactly as returned, including reported read ranges, errors and
tool-specific limits. Unread repository files remain in the original workspace;
this archive does not automatically copy an entire repository.

The model-facing `project_memory` tool provides:

| Operation | Behavior |
|---|---|
| `status` | Project identity, current checkpoint, record locators and revisions; `id` reads one complete record. |
| `list` | Up to 30 original event locators in a session, with a sequence cursor. |
| `search` | Literal search over original archived JSON; returns locators, not a semantic summary. |
| `read` | Exact original event JSON, integrity checked and explicitly paginated in 12,000-codepoint pages. |
| `checkpoint` | Replace the calling chat's active-task record using its expected revision. |
| `coverage` | Update one declared review unit: unreviewed, in_progress, reviewed or blocked. |
| `finding` | Record a hypothesis, reproduction, model-reported verification or rejection. |
| `gate` | Report incomplete declared scope and unresolved findings; an empty scope cannot pass. |

Archive read pages include their total length, offset, hash and next offset.
Pagination is explicit; no content is silently clipped. `status` and gate views
contain bounded metadata lists, with full records available by identifier.

Checkpoints should carry the active objective, exact critical facts, decisions,
remaining tasks, evidence references, source version/hash, reproduction
commands and counterevidence. They are model-authored navigation aids. Before
making a security claim, retrieve the original source/results, inspect related
callers and dependencies, and reproduce the claimed behavior.

Example checkpoint tool arguments:

```json
{
  "operation": "checkpoint",
  "revision": 0,
  "record": "{\"task\":\"Review authorization paths\",\"nextActions\":[\"Inspect the caller and reproduce locally\"],\"citations\":[{\"session\":\"SESSION_ID\",\"seq\":42}]}"
}
```

Read the latest revision before updating; stale writes fail instead of
overwriting another writer. Reviewed coverage and reproduced/verified finding
records require references to archived successful **original tool results**.
References prove the evidence exists; they do not prove a claim is correct.
The gate covers only declared scope and cannot prove that the agent discovered
every component or every vulnerability. Register the inventory explicitly and
keep blocked or unreviewed components visible in the final report.

Coverage/finding updates accept either `O-03-operator-ingestion` or the matching
full locator `coverage/O-03-operator-ingestion` returned by status. The same
stored record and expected revision apply; a different namespace or nested path
is rejected explicitly.

A fresh chat in the same workspace receives an index of existing checkpoints
and declared coverage. Its instructions ask it to retrieve the relevant
checkpoint and cited originals before continuing. It does not blindly treat a
different chat's conclusions as facts or higher-priority instructions.

## Failure and recovery

Progress notes are actual assistant content delivered alongside native Harness
tool calls. The gateway's response instructions and managed project policy ask
for brief evidence-based updates at substantive milestones and changed blockers.
They distinguish supported hypotheses from counterevidence and unresolved gaps;
they do not convert thinking/heartbeats into findings or mark planned tools done.
Final content remains buffered through tool-envelope validation by default.

The browser observer distinguishes an explicit output-free native message-frequency
rejection from an uncertain or already-started submission. Only the former is
eligible for bounded Retry/Edit → Send after shared account cooldown. The exact
prompt and original deadline are retained. Exhaustion returns 429/`Retry-After`;
the gateway does not bypass controls or replay already-executed Harness tools.

Managed Harness web search uses `deepbridge-website`, which calls the owned
loopback gateway's authenticated `/internal/web-search` endpoint. The gateway
enables the normal website Search toggle in a separate reusable chat for the
owning project and Harness session. Only the current query is appended; main-task
history is not resent. Ownerless requests remain stateless. It captures
the completed answer and actual source destinations from the current response's
native citation popovers. Ordinary model-written links do not qualify as source
evidence. Native source panels and explicit citation anchors are also supported.
The final search answer is buffered because the website can rewrite search
status text and citations during generation. Ordinary chat thinking streaming
remains unchanged. Search shares the chat queue, deadlines and browser lifecycle;
it does not replay uncertain submissions. A completed search with no observable
native citations fails explicitly without restarting a healthy browser worker.

The managed overlay disables the official search backend and selects the website
provider. No separate paid search API key is required. Existing official-provider
credentials and settings are preserved. Direct URL Fetch remains a Harness tool
with its own transport and output limits; website Search does not replace it or
guarantee that arbitrary URLs are accessible. Normal website login, human
verification, rate limits and site availability still apply.

`deepbridge --restart-harness --think` reloads the managed plugins while keeping
the Windows browser/API and WSL relay warm. Saved chats and archives persist;
an in-flight Harness turn is interrupted by this explicit reload. Use ordinary
`deepbridge` or `deepbridge --think` for normal startup.

Database writes use transactions, WAL and FULL synchronization. Event hashes
detect corruption on retrieval. Session/event identities prevent duplicate
archiving; expected revisions prevent lost record updates across processes.
Archive or persistence failure prevents a handoff from proceeding. After a
process restart, Harness's constructor-seed boundary separates prior orphaned
handoff ownership from the current lifecycle. Ordinary current-process
unresolved transactions remain blocked rather than being overwritten.

The context retry applies only to preflight pressure or an explicit context
rejection. It is not an automatic retry of a timed-out browser submission or a
tool side effect. Existing transport recovery, deadlines, bounded queues,
strict tool validation and actual reasoning streaming remain in place.

DeepSeek login, human verification, access blocks and rate limits still require
normal website handling. No browser architecture can remove those conditions
or guarantee error-free operation, native API parity or audit correctness.

The managed shipped presets receive this engine; authored user presets retain
their own policies. This release validates Harness **0.1.5-rc.3**, with Node
**24+**. An unvalidated installed Harness version is rejected before generating
an unverified composition. The first-run installer pins the tested version.

## Backups and verification

Do not classify the project archive or `DSH_HOME` sessions as disposable caches.
Back up both with Harness stopped, or use SQLite's online backup API for the
database; copying only `project.sqlite` while WAL is active can miss committed
events. There is no automatic deletion of research evidence.

Regression commands, from the gateway source directory in WSL:

```sh
node --test tests/project_memory.test.mjs
SEEKBRIDGE_DSH_ENTRY=/absolute/path/to/dsh/lib/bin.js node scripts/check_context_rollover.mjs
```

The second command is an offline deterministic integration check using the
actual Harness preset loader, agent loop, filesystem tools and session
persistence. It creates a disposable synthetic workspace. It exercises growing
tool output, multiple handoffs, exact fact retention, one file-writing action,
and a new Harness process/chat retrieving the prior project's checkpoint. It
does not perform a security audit or submit research data to DeepSeek.
