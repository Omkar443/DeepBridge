# DeepBridge hybrid conversation architecture

## Recovery and rotation control

Completed tool responses are validated before any executable call reaches Harness.
A format failure gets at most the configured bounded retry. When the native
transcript is verified, this asks for a corrected envelope in the
same chat, explicitly stating that no tools from the rejected response ran.
It preserves the original deadline and counts both generations against the
browser accounting. Cancellation and uncertain submission never trigger this repair.
Both permitted corrections remain in the same chat in the default sticky mode.
Exhausted corrections report the failure without replacing that chat.
Legacy budget rotation remains available as an explicit opt-out from sticky reuse.
Both compact and native function envelopes retain full name, schema and tool-choice
validation; known ID/type metadata does not become executable arguments.

An advisory handoff must save at least 10% of the configured character limit
(90,000 characters with the 0.4.9 default), measured by the gateway serializer. Replacing a
large checkpoint with an almost identical one no longer forces a handoff. The
hard admission limit still applies, and mandatory handoffs preserve original
evidence in the archive. Working-context handoffs keep the same native browser chat.

Sticky reuse verifies the last locally completed native user/answer pair and an
exact API history prefix, or an unambiguous retained last-answer anchor after
working-context compaction. Missing older virtual rows do not trigger a bulk
history replay. Exact new messages, tool results and authoritative updates are
sent once; changed function contracts are supplied when needed. If the owned
completion receipt or latest API anchor cannot be verified, the confirmed delivery
ledger identifies unseen input without resending known messages. An interrupted
response adds a short notice, not the complete history. Only a genuinely unavailable
or exhausted chat needs a replacement seed. Full-context rebasing into a working
chat is not a timeout/resume recovery path.

Production stores a private `<browser-profile-name>-continuity.json` beside each
managed browser profile. It contains only message hashes, function-contract hashes,
tool-call bindings, counters, owned chat locators and public-conversation fingerprints.
It does not contain source
text, answers, reasoning, cookies or login tokens. Writes are atomic and bounded;
a write failure retains in-memory knowledge, refuses a new Send, and is exposed
through `/internal/stats` as unavailable durable checkpoints. Loaded checkpoints are marked
interrupted and restore the same chat before delivering new information. On restart,
the gateway verifies the restored URL and matches saved hashes against the visible
latest native user/answer pair before allowing Send. An older matching pair
below an untracked manual exchange cannot satisfy restoration. A persisted pending
dispatch hash can reconcile a late owned response without repeating its input. Collapsed long user messages can be
verified by their saved prefix and exact answer hash. If verification fails, the
checkpoint is retained and no new prompt, history replay or replacement chat is
created. Login, verification and account restrictions still require normal resolution.

Version-1 checkpoints migrate automatically without losing their chat associations.
They have no native fingerprints, so their first restoration verifies the owned URL
and visible conversation rows; subsequent successful turns save version-2 fingerprints.
The normal browser login and its profile remain local and separate from these hashes.
A cold
upgrade from a version without checkpoints cannot reconstruct its old in-memory
association automatically; later checkpoints cover subsequent restarts.

The opt-in real-provider restart check is:

```powershell
python scripts/check_restart_continuity.py --live --restart-owned --cycles 2
```

It uses one synthetic memory-test chat, checks the exact remembered marker across
two gateway restarts, and verifies the same chat locator, fingerprint and incremental
delivery. It waits for active work to finish and refuses to restart while target
browsers are open. Normal website verification is never bypassed or automatically
replayed. The metadata-only result is `.data/restart-continuity-live.json`.

The public virtual-list scanner now stitches exact ordered overlaps between
mounted windows rather than treating layout coordinates as message IDs. Native
row-height remeasurement can move those coordinates during an idle scan. Missing
or ambiguous overlaps, incomplete role pairs, edits and scan deadlines still
disable incremental reuse. No website application state or private endpoint is inspected.

## Request flow

```mermaid
flowchart TD
    H[Harness agent: complete current working context] --> M[Managed project-memory preflight]
    M --> A[Exact evidence archive and balanced handoff]
    M --> T[Session-aware loopback SSE transport]
    T --> G[Authenticated Windows gateway via WSL relay]
    G --> L{Owned native chat available?}
    L -->|yes| V{Confirmed delivery ledger available?}
    L -->|no| N[New chat with full authoritative request]
    V -->|yes| D[Send only new messages and tool-result ID bindings]
    V -->|no| E[Preserve chat and transfer receipts; do not replay history]
    D --> P{Selected prompt exceeds per-message limit?}
    N --> P
    P -->|yes| B[Save exact source, deliver ordered parts and verify each ACK]
    B --> X[Activate task after complete transfer]
    P -->|no| W[Ordinary website UI with optional DeepThink]
    X --> W
    W --> R[Actual thinking stream and validated answer or tool calls]
    R --> H
    S[Harness Search tool] --> Q[Reusable search chat for its project and session]
    Q --> C[Observable native source citations]
    C --> H
```

## Identity and synchronization

### Oversized individual messages

The per-message browser budget is separate from total working-context admission.
Initial/replacement-chat seeds exceeding `UI_MESSAGE_MAX_CHARS` (48,000 by default) or
`UI_MESSAGE_MAX_BYTES` (64,000 UTF-8 bytes) are transferred as ordered parts.
An observable native `maxlength` can reduce the limit; detected strict-prefix
clipping before Send can also reduce it, with at most two bounded adaptations.
No clipped prompt is knowingly submitted. These limits do not expand the native
conversation's total context capacity or bypass service/account controls.

Verified incremental messages contain only new information and first use the
native editor's declared limit, bounded by the total admission budget. Their
complete value is verified before Send. A proven clipping limit can still split
that NEW message safely; this never justifies repeating the old dossier. Large
new tool results are not silently summarized or discarded to avoid transfer parts.

Before delivery, the gateway saves the exact authoritative serialized prompt as
`.data/context-transfers/<transfer-id>.md`. This includes current messages, their
role boundaries, supplied historical results, archive references and the current
function contract. The saved source preserves every Unicode character and original
line ending; the browser editor uses its normal newline normalization. There is
no model-generated summary in this transport. Earlier research
which already lives in the project archive remains accessible through its locators;
multipart delivery does not silently load every archived event into active context.

Each part has a random transfer ID, sequence, total count and SHA-256. The model
must return its exact ACK before the next part is submitted. ACKs and their thinking
remain internal; only progress metadata crosses the API. The final activation
message permits task continuation only after every part is acknowledged. Its
answer/tool calls receive the existing full contract validation before Harness
can execute them. ACKs verify observed delivery, not comprehension or perfect recall.

Private atomic receipts persist confirmed progress. An interrupted transfer can
resume in the same owned native chat after verifying the exact last user/ACK pair
or retained local proof of that completed submission plus the matching last native
ACK. This tolerates native source-message collapse while retaining the exact chat,
transfer, sequence and hash checks. A restart loses the in-memory proof, so a
resumption then needs the exact native pair. When available, the saved full
transcript signature is also checked. An ACK observed in the browser after
a lost completion signal can reconcile the pending receipt without repeating that
part. Unproven delivery is never blindly treated as accepted or unsent.

If ingestion is unusable before activation, a managed session can reconstruct the
complete source once in a replacement chat under the original request deadline.
The old source and receipts remain saved. Once activation delivery is uncertain,
automatic reconstruction/replay is blocked. Authentication, verification and rate
controls continue through their existing normal handling. Every part uses the
shared account pacing and the original overall request deadline.

No new command is needed: `deepbridge --think` stages large fresh/replacement chat
seeds automatically. Working chats receive only verified new messages. Native
input clipping can trigger bounded splitting of a new message when necessary.
The opt-in synthetic live check is:

```powershell
.venv\Scripts\python.exe scripts/check_context_transfer.py --live
# Incompatible API handoff: seed a replacement, then incremental continuation:
.venv\Scripts\python.exe scripts/check_context_transfer.py --live --rebase --supporting-repeats 1200
# Initial seed, a large NEW update in one checked message, then small continuation:
.venv\Scripts\python.exe scripts/check_context_transfer.py --live --large-update
```

It checks random facts distributed across multiple parts and then an incremental
continuation in the same chat. Its credential-free report is
`.data/context-transfer-live.json`. Saved prompt sources are private local data,
may contain sensitive research, and remain excluded from portable source exports.

The managed plugin computes a SHA-256 identity over the canonical project identity
and Harness session ID. Different agents, child sessions and projects receive
different lanes. It supplies that identity and the latest committed compaction
generation through `x-deepbridge-session` and `x-deepbridge-epoch` headers. The
gateway hashes the identity again before using it internally; IDs and browser URLs
are not logged. Headers do not grant authorization: the local bearer key is still
required. Do not use these headers to merge unrelated clients into one lane.

Every incoming JSON request still contains its complete working history. There
is no new client requirement to send only a suffix. Clients without these headers
retain the existing stateless path. The legacy `conversation_id` extension is
separate and cannot be combined with hybrid headers.

Incremental reuse requires a strict, longer prefix match against hashes of the last request
plus the exact validated assistant answer, or one unambiguous retained last-answer
anchor after API context changes. Removed or reordered authoritative history is
sent as a complete ordered revision, with absent instructions explicitly revoked.
Ordinary verified appends continue to send only new messages. Message roles, content, names, tool
calls, arguments and assigned tool-call IDs participate. Replayed thinking does
not participate because the existing browser serializer does not insert it into
the prompt; actual thinking remains a separate live output channel. Supported
request settings and DeepThink mode changes are applied normally; changed tool contracts are supplied
with the delta instead of repeating the old source.

On a verified incremental turn, the browser receives new messages only. A compact ID-to-function mapping
binds new tool results to the preceding website answer; the API assigns these
IDs after validating that answer. Existing source text, results, answers and
schemas are not inserted repeatedly. The complete API request is nevertheless
checked against the ordinary input limit before any browser submission.

## Browser state and isolation

A bounded, disposable cache retains message/contract hashes, public chat URL,
public transcript signature/completion receipt, counters and preceding tool ID bindings. It does not
store raw source evidence, answer text, cookies or credentials. The independent
durable project archive continues to preserve original events and evidence.

The legacy full signature hashes public native message text, excluding buttons, SVGs,
tooltips and editable controls. Unknown layouts disable incremental reuse. Before
reuse the gateway checks normal readiness and either verifies the current chat
or opens its stored HTTPS chat URL through ordinary navigation. Only the exact
official hostname, with no URL query/fragment or credentials, is accepted.
An already-running generation is not interrupted to restore a cache entry.

The completion receipt is checked again after prompt fill and account pacing,
immediately before Send. A changed receipt preserves the locator and delivery
ledger and refuses uncertain submission; it cannot authorize bulk history replay. Its local hashes can verify the last public
pair after an ordinary document reload. The explicit non-sticky legacy policy
continues to verify full public transcript signatures. Optional cache-capture
failure does not discard a completed validated answer.

Transcript signatures pair semantic user messages with explicit assistant answer
bodies. They do not assume that both roles have the website's generic message
wrapper. Old thinking panels and toolbar rerenders are excluded from the final
answer signature. This prevents layout changes from falsely invalidating reuse;
edits affecting the verified completion require explicit continuity reconciliation.

The native transcript is virtualized: older rows disappear from the DOM as the
viewport moves. Verification now scrolls that normal public list in overlapping
steps, collects complete semantic message text, and restores the original scroll
position. It does not read website application state or private endpoints.
In the non-sticky mode, unknown layouts, incomplete rows, changing content, or a bounded scan failure
disable incremental reuse. The full-transcript and prior-prefix hashes come from the same
snapshot; only hashes remain cached. Off-screen edits are checked too. A scan
has a seven-second internal bound; successful capture is allowed up to ten
seconds within the existing request deadline. This verification work prioritizes
correct context over removing every millisecond of browser overhead.

Send is scoped to the actual composer. A floating scroll-to-bottom circle in a
long conversation cannot be mistaken for Send. Ambiguous unnamed controls use
ordinary Enter on the exact input. Capture anchors to the newly submitted native
user message and reads only assistant/thinking panels after that anchor. Older
panels being unmounted or remounted cannot make a new response disappear or make
an old answer appear as the response to the new request.

Search uses a separately namespaced reusable chat for each owning Harness project
and session. Reuse appends the current query, restores the same owned locator after
restart, and captures citations only from that response. Ownerless requests stay
stateless. The working chat can be restored afterward. Both use the existing
bounded worker pool, admission, pacing and request deadline; no extra unbounded
tab pool is created. Same-lane requests serialize. Active-cache eviction does not
delete durable chat associations or justify a full history transfer.

## Rotation and recovery

`HYBRID_CHAT_REUSE_UNTIL_FAILURE=true` is the default. Keep the native chat across
committed Harness handoffs with a retained answer anchor, verified instruction/function-contract
updates, mode changes, idle gaps and accumulated byte/character/turn estimates.
An exact prefix or unambiguous retained answer sends only new messages and novel
updates. Unverifiable native/API continuity preserves its locator and confirmed
delivery ledger without automatic replay. Historical calls never become pending work.

A missing/deleted native chat or explicit native conversation-length rejection
permits replacement. An output-free length rejection gets at most one full-context
reconstruction under the original deadline. Started thinking/output or uncertain
submission prevents automatic replay. Login, verification and account-wide rate
controls still pause normally. Separate Harness sessions keep separate native chats.

Harness now keeps all fitting working context by default, with the same hard request
limit. Overflow handoffs include current decision/counterevidence records, recent complete
assistant notes and original completed-tool receipts, with explicit locators for
additional data. See [PROJECT_MEMORY.md](PROJECT_MEMORY.md) for selection budgets.

Each request still has a 900,000-character / 900,000-UTF-8-byte admission limit.
Accumulated native chat counts are diagnostic in the default mode, not rotation
triggers. Response and deadline limits still apply. The bounded in-memory cache
holds 64 active lanes by default. Private backing checkpoints retain up to 4,096
associations within 8 MiB, independently of that LRU. Evicted records reload lazily;
restart validates their latest owned tail before new input. At capacity or on a
write failure, new Send is refused explicitly instead of deleting other mappings.
Corrupt entries are quarantined and salvaged independently; damaged keys remain
marked and cannot silently create new chats. No claim is made about DeepSeek's hidden tokenizer
or how much earlier context its service retains. Set reuse-until-failure to false
to restore the configurable accumulated-character/byte and idle/turn rotation policy.

Before generation, the active success receipt is invalidated and pending dispatch
hashes are saved durably. The confirmed delivery ledger remains available after
cancellation, partial output or validation failure. A fragment ACK confirms only
that fragment, never the complete incoming API history. A late owned completion
can reconcile its pending hash; an unrelated manual turn cannot. Bounded format
corrections use the same chat. Uncertain task activation and already executed
tools are never replayed automatically.

Confirmed output-free native frequency rejection retains the 15/30-second,
two-resend policy, using normal Retry or unchanged Edit→Send. Previous successful
answers/thinking in a reused chat are excluded from rejection checks. Output that
started after the rejected prompt prevents resend. Persistent throttling returns
429 and Retry-After. Pacing state survives restart in private bounded JSON.
Elapsed time is conservative across wall-clock movement; restarting cannot shorten
a known cooldown or recovery spacing. An unavailable pacing write refuses Send.
Login and human checks still need normal manual resolution.

## Transport and observability

The managed plugin owns a narrow loopback-only SSE transport; the installed
Harness SDK is unchanged. It forwards exact supported text/tool projections,
preserves real reasoning and user-visible content, maps tool calls to native
Harness events, and requires a terminal choice plus `[DONE]` before success.
Truncation, malformed tools, stream errors and deadlines return typed failures.
The transport does not retry model calls or fabricate progress/usage.
Title/maintenance calls and other providers retain their existing transport.

Settled subagent reports sometimes contain that child's historical tool-call
blocks inside a Harness user message. The adapter preserves the entire report
and its provenance as quoted JSON data, including its original blocks. Those
calls are not promoted to active parent calls or replayed. This fixes the saved
session's `Context preflight unavailable (400)` failure without editing its
history. Preflight now retains validation/authentication/rate/context/transport
failure codes and the public gateway reason instead of returning `UNKNOWN`.

Authenticated `/internal/stats` exposes the active hybrid policy and cached-session
count, along with safe timing metadata:
`reuse_until_failure`, `hybrid_mode` (`fresh`, `reuse`, `rebase`), `hybrid_reason`,
`hybrid_submitted_chars`, `hybrid_full_chars`, and
`hybrid_browser_chars`. Compare submitted versus full characters to assess actual
reuse benefit. Character savings are not an inference-speed or accuracy benchmark.

Disable reuse with `HYBRID_CHAT_ENABLED=false`. Other controls:
`HYBRID_CHAT_REUSE_UNTIL_FAILURE`, `HYBRID_CHAT_CACHE_SIZE`,
`HYBRID_CHAT_MAX_CHARS`, `HYBRID_CHAT_MAX_TURNS`,
`HYBRID_CHAT_IDLE_SECONDS`. Change gateway settings through its normal restart;
`deepbridge --restart-harness` reloads managed plugins while preserving sessions.

## Practical limits

The website can retain context differently from a stateless native API. DOM
matching verifies our synchronization, not the server's hidden context retention.
Reusing a chat neither increases model capacity nor guarantees more true
vulnerabilities, correct PoCs, constant speed or freedom from upstream blocks.
DeepThink remains optional (`deepbridge --think`); original evidence retrieval,
counterevidence review and independent PoC execution remain necessary. Complete
on-disk preservation is different from having all evidence in active model context.

See [VALIDATION.md](VALIDATION.md) for the release's automated and live checks.
