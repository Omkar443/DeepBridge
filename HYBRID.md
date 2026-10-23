# DeepBridge hybrid conversation architecture

## Recovery and rotation control

Completed tool responses are validated before any executable call reaches Harness.
A format failure gets at most the configured bounded retry. When the native
transcript is verified, this asks for a corrected envelope in the
same chat, explicitly stating that no tools from the rejected response ran.
It preserves the original deadline and counts both generations against the
browser accounting. Cancellation and uncertain submission never trigger this repair.
A second completed invalid response permits full reconstruction in a new chat.
Legacy budget rotation remains available as an explicit opt-out from sticky reuse.
Both compact and native function envelopes retain full name, schema and tool-choice
validation; known ID/type metadata does not become executable arguments.

An advisory handoff must save at least 10% of the configured character limit
(90,000 characters with the 0.4.9 default), measured by the gateway serializer. Replacing a
large checkpoint with an almost identical one no longer forces a handoff. The
hard admission limit still applies, and mandatory handoffs preserve original
evidence in the archive. Working-context handoffs keep the same native browser chat.

A transcript mismatch gets brief settling checks before invalidating reuse.
When the website's virtual list omits a row and exposes an incomplete role
sequence, the gateway reloads that same chat URL once and verifies the original
history again. A persistent mismatch or unverifiable transcript requires sending
the complete authoritative current request into the same native chat. The reload
is a normal UI navigation, not a new chat or a
request replay.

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
    L -->|yes| V{History, contract, epoch and browser match?}
    L -->|no| N[New chat with full authoritative request]
    V -->|yes| D[Send only new messages and tool-result ID bindings]
    V -->|no| F[Same chat with full authoritative current request]
    D --> P{Selected prompt exceeds per-message limit?}
    F --> P
    N --> P
    P -->|yes| B[Save exact source, deliver ordered parts and verify each ACK]
    B --> X[Activate task after complete transfer]
    P -->|no| W[Ordinary website UI with optional DeepThink]
    X --> W
    W --> R[Actual thinking stream and validated answer or tool calls]
    R --> H
    S[Harness Search tool] --> Q[Separate browser chat with Search enabled]
    Q --> C[Observable native source citations]
    C --> H
```

## Identity and synchronization

### Oversized individual messages

The per-message browser budget is separate from total working-context admission.
Harness prompts exceeding `UI_MESSAGE_MAX_CHARS` (48,000 by default) or
`UI_MESSAGE_MAX_BYTES` (64,000 UTF-8 bytes) are transferred as ordered parts.
An observable native `maxlength` can reduce the limit; detected strict-prefix
clipping before Send can also reduce it, with at most two bounded adaptations.
No clipped prompt is knowingly submitted. These limits do not expand the native
conversation's total context capacity or bypass service/account controls.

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
and, when available, its transcript signature. An ACK observed in the browser after
a lost completion signal can reconcile the pending receipt without repeating that
part. Unproven delivery is never blindly treated as accepted or unsent.

If ingestion is unusable before activation, a managed session can reconstruct the
complete source once in a replacement chat under the original request deadline.
The old source and receipts remain saved. Once activation delivery is uncertain,
automatic reconstruction/replay is blocked. Authentication, verification and rate
controls continue through their existing normal handling. Every part uses the
shared account pacing and the original overall request deadline.

No new command is needed: `deepbridge --think` uses this path for fresh chats,
same-chat rebases and exhausted-chat recovery whenever the selected prompt exceeds
the per-message limit. Subsequent small verified continuations remain incremental.
The opt-in synthetic live check is:

```powershell
.venv\Scripts\python.exe scripts/check_context_transfer.py --live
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
plus the exact validated assistant answer. Message roles, content, names, tool
calls, arguments and assigned tool-call IDs participate. Replayed thinking does
not participate because the existing browser serializer does not insert it into
the prompt; actual thinking remains a separate live output channel. Tools, tool
choice, model, output budget, other supported request settings and selected
DeepThink mode must also match.

On a verified incremental turn, the browser receives new messages only. A compact ID-to-function mapping
binds new tool results to the preceding website answer; the API assigns these
IDs after validating that answer. Existing source text, results, answers and
schemas are not inserted repeatedly. The complete API request is nevertheless
checked against the ordinary input limit before any browser submission.

## Browser state and isolation

A bounded, disposable cache retains message/contract hashes, public chat URL,
public transcript signature, counters and preceding tool ID bindings. It does not
store raw source evidence, answer text, cookies or credentials. The independent
durable project archive continues to preserve original events and evidence.

The signature hashes public native message text, excluding buttons, SVGs,
tooltips and editable controls. Unknown layouts disable incremental reuse. Before
reuse the gateway checks normal readiness and either verifies the current chat
or opens its stored HTTPS chat URL through ordinary navigation. Only the exact
official hostname, with no URL query/fragment or credentials, is accepted.
An already-running generation is not interrupted to restore a cache entry.

The signature is checked again after prompt fill and account pacing, immediately
before Send. A change at that point resets the observer and fills the full
request in the same native chat, before any submission occurred. Changes to
older messages during generation prevent committing a reusable baseline. An
optional cache-capture failure does not discard a completed validated answer.

Transcript signatures pair semantic user messages with explicit assistant answer
bodies. They do not assume that both roles have the website's generic message
wrapper. Old thinking panels and toolbar rerenders are excluded from the final
answer signature. This prevents layout changes from falsely invalidating reuse;
edits to actual prompts/answers still cause a full authoritative rebase in that chat.

The native transcript is virtualized: older rows disappear from the DOM as the
viewport moves. Verification now scrolls that normal public list in overlapping
steps, collects complete semantic message text, and restores the original scroll
position. It does not read website application state or private endpoints.
Unknown layouts, incomplete rows, changing content, or a bounded scan failure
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

Search never shares the audit conversation: it submits to a separate fresh chat
with Search enabled and returns actual native citations. An audit conversation
can be restored afterward. This uses the existing leased browser worker pool;
it does not create an unbounded pool of tabs. Same-lane requests are serialized.
Independent lanes remain isolated while sharing bounded admission and account
pacing. Cache eviction may cause reconstruction, never evidence deletion.

## Rotation and recovery

`HYBRID_CHAT_REUSE_UNTIL_FAILURE=true` is the default. Keep the native chat across
committed Harness handoffs, history edits, instruction/function-contract changes,
mode changes, idle gaps and accumulated byte/character/turn estimates. An exact
verified prefix sends only new messages; otherwise send the complete authoritative
current request in the same native chat. That request supersedes older contracts
and archived messages; historical tool calls are never promoted to pending work.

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
holds 64 lanes; eviction or a gateway restart loses the locator and reconstructs
from the next complete request. No claim is made about DeepSeek's hidden tokenizer
or how much earlier context its service retains. Set reuse-until-failure to false
to restore the configurable accumulated-character/byte and idle/turn rotation policy.

The transcript cache entry is invalidated before generation. Cancellation, uncertainty,
parsing errors, partial responses and failed requests cannot leave stale history
eligible for incremental reuse. The default mode retains only an owned chat locator
after failure so a later user request can rebase in that chat. It does not replay
the failed request automatically. One known-completed invalid buffered tool answer may use the
existing bounded regeneration policy, but its fresh-chat retry always receives
the FULL request. Executed tools are never replayed by browser recovery.

Confirmed output-free native frequency rejection retains the 15/30-second,
two-resend policy, using normal Retry or unchanged Edit→Send. Previous successful
answers/thinking in a reused chat are excluded from rejection checks. Output that
started after the rejected prompt prevents resend. Persistent throttling returns
429 and Retry-After. Login and human checks still need normal manual resolution.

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
