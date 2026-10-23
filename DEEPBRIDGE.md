# DeepBridge: one command from WSL

## Completed format and input recovery (2026-10-23)

Completed malformed Harness tool envelopes get up to two bounded correction
attempts under the original request deadline. No rejected tool call reaches
Harness. Invalid arguments remain invalid; the gateway never guesses JSON or
executes a tool. An unclassified missing website composer is checked on the
same page and may receive one normal page reload when idle. Login, human
verification and website access blocks continue to require normal resolution.
Neither path replays an uncertain submitted message. A failed turn ends the
Harness turn; it does not by itself stop the Harness service. Use
`deepbridge --status` to distinguish a failed turn from a stopped process.

## Prompt entry recovery (0.4.10)

Large prompts are entered through the public textarea with one normal input
event, then checked for complete readback before Send. An entry timeout or
rewritten value can reload that same page once and try again within the existing
deadline, while preserving Search/DeepThink mode and verifying chat history.
This happens only before submission. A submitted request is never automatically
replayed by this recovery path. If the browser closes before Send, the error
now identifies that phase explicitly. Normal website verification still needs
to be completed in the visible Chromium window.

## Context capacity correction (0.4.9)

The former 100,000-character local guard was too small for full Harness tool
schemas, instructions, evidence and checkpoints. A reconstructed request could
already occupy 80,000–95,000 characters, leading to another handoff within a few
steps. The new defaults are `MAX_PROMPT_CHARS=900000`,
`HYBRID_CHAT_MAX_CHARS=900000`, `CONTEXT_BUDGET_BYTES=900000`, and
`MAX_REQUEST_BYTES=8388608`. Explicit user settings remain authoritative.

Both working requests and accumulated browser submissions/answers/displayed
thinking must fit the byte guard. UTF-8 accounting prevents multibyte text from
being treated as one byte per character. A known completed answer can finish
past the remaining budget; the next request reconstructs instead of truncating it.
Full source and evidence are preserved. There is no request-count or idle rotation.

DeepSeek advertises a 1M-token V4 context, including availability on its website:
[official release](https://api-docs.deepseek.com/news/news260424/).
Our byte guard reserves conservative headroom and is NOT an exact native token
meter or proof of the selected website model's effective capacity. A native
website limit and genuine history/contract changes can still require recovery.

Transcript scans traverse complete mounted message bodies and jump over tall
already-inspected rows while retaining exact overlap. This prevents large prompts
or old thinking panels from exhausting the scan merely through repeated viewport
steps. If the website temporarily omits an older virtual row, DeepBridge reloads
the same chat once and verifies the prior transcript before continuing. A true
history change still triggers reconstruction. An unready browser page is retained
and checked for normal readiness;
the watchdog does not repeatedly replace it while the website UI is unavailable.

## Longer verified sessions and coherent work passes (0.4.8)

Managed sessions keep their verified browser chat until the configured accumulated
context capacity or a correctness change requires reconstruction. The default
request-count cap and idle expiry are disabled; an idle chat is still checked before
reuse. Per-request context handoffs now occur on overflow rather than at the old
90% watermark. Compaction, branching, edited history, changed tools/instructions,
changed thinking mode and uncertain state still require a fresh reconstruction.
Search remains separate. A gateway restart loses its disposable reuse cache.

The model is instructed to batch independent checks and implement related changes
in coherent passes, then verify actual results and finish with a supported conclusion.
Dependent tool actions still wait for results. This guidance reduces unnecessary
requests without removing source, counterevidence, tests or user requirements;
it cannot guarantee a specific number of calls or stronger model reasoning.
Raw native DSML tool markup is rejected as malformed tool output and uses the
existing bounded correction in the verified chat; it cannot masquerade as a final answer.
Transcript verification uses exact ordered text overlap while scrolling the native
virtual list, avoiding resets caused solely by row-height remeasurement. Ambiguous
or edited history still requires reconstruction.

Keep using `deepbridge` or `deepbridge --think`. Defaults are
`CONTEXT_HANDOFF_FRACTION=1`, `HYBRID_CHAT_MAX_TURNS=0` and
`HYBRID_CHAT_IDLE_SECONDS=0`. Explicit positive turn/idle limits and a lower
handoff fraction remain available. Capacity is a conservative local character
budget, not a measured native token limit; every archived byte is not simultaneously
in the model's working context. Original evidence is preserved and retrievable.

## Website submission pacing (0.4.7)

All agents, Search requests and safe correction/retry attempts share one account
submission clock. By default it permits six submissions with at least one second
between sends, then reserves a 45-second rest measured from the sixth Send.
Time spent generating that answer counts toward the rest. The next group begins
only after that interval; completing a response never resets the group early.

An explicit frequency rejection keeps the existing bounded native retry flow
and exponential 15/30/60/120-second account cooldown. After a rejection, minimum
spacing stays at ten seconds for five minutes from the latest rejection, including
after a successful retry. Repeated rejection therefore does not immediately return
to fast mode. Waiting respects cancellation and the original request deadline.

Configure `SUBMISSION_BURST_SIZE`, `SUBMISSION_BURST_PAUSE_SECONDS`,
`SUBMISSION_RECOVERY_INTERVAL_SECONDS` and `SUBMISSION_RECOVERY_SECONDS` in `.env`.
Authenticated `/internal/stats` exposes safe pacing counts and remaining waits.
These are conservative local settings, not published DeepSeek quotas or a promise
that blocks will stop. Login, verification and access denials still require normal
website resolution. Pacing does not alter prompts, evidence or DeepThink mode.

Run `deepbridge` in your WSL project folder. It starts or reuses the Windows
Chromium gateway, starts the WSL loopback relay, starts DeepSeek Harness with
your project as its working directory, and opens Harness in your Windows browser.
You do not need a separate PowerShell command.

```sh
deepbridge                 # ordinary chat, durable project memory
deepbridge --think         # DeepThink, with actual thinking streamed live
deepbridge --restart-harness --think  # reload plugins; keep browser/API warm
deepbridge --login         # normal Windows login, then start both programs
deepbridge --status        # authenticated readiness and managed Harness status
deepbridge --memory-status # project archive counts; no model request
deepbridge --stop          # gracefully stop the managed stack
deepbridge --help
```

`--think` changes the setting for subsequent requests; an active generation is
allowed to finish. Both modes use the same working context and the same
browser service. Default mode turns off DeepThink, as requested. For a deep
security review, choose `--think`. Fast mode does not reduce input or tool data.

The gateway stays warm when you press Ctrl+C to close Harness. Running
`deepbridge` again reuses it. If the managed Harness is already open, the command
reopens its tab. Other manually launched Harness instances are preserved; an
available port is chosen if 3081 is occupied. Use `--port 3081` to require that
specific port. `--project /path/to/project` overrides the current directory.
An explicit `--restart-harness` interrupts its current turn and reloads only
the owned Harness, preserving saved chats and archives. Reopen the updated tab
if its authentication token changed.

## Hybrid browser conversations (0.4.6)

Small advisory handoffs no longer create a new website chat: they must recover
at least 10,000 characters with the default budget. A completed malformed tool
response can receive one bounded format correction in the verified current chat
before a failure reaches Harness. Original tool evidence remains in the archive.

The commands stay the same. Managed shipped presets opt into one logical browser
conversation per project and Harness agent/session. Every API request still
supplies the complete current working context. The gateway sends only new
messages/tool results into the browser when the exact prior history, function
schemas, request settings, DeepThink mode and visible browser transcript match.
Validated tool-call IDs are explicitly bound to the preceding website answer.

On compaction/handoff, edited history, changed tools/instructions/mode, expired
idle time or accumulated context budget, it opens a fresh chat and submits the
complete current request. Ordinary API clients without the private session header
continue to use stateless reconstruction. Website searches use separate chats;
the audit chat can be restored through its normal website URL and verified before
reuse. Browser restart or lost cache falls back to complete reconstruction.

Defaults: 900,000 accumulated UTF-8 bytes and at most 900,000 visible characters (submitted text, final browser
answers and displayed thinking), no request-count or idle expiry, and 64 cached
session records. These are conservative local
policies, not measured website token capacities. No input is silently shortened.
The existing per-request input limit and exact evidence handoffs still apply.
Set `HYBRID_CHAT_ENABLED=false` to use fresh chats for every request.
See [HYBRID.md](HYBRID.md) for the full synchronization and recovery design.

## Progress and message-frequency recovery

During multi-step work, Harness can show brief progress notes alongside tool
calls: what actual evidence established, whether it supports or weakens the
hypothesis, what remains unproven, and the next check. The response protocol now
allows these notes in `content` with pending `tool_calls`. They are validated
model output, not heartbeat text or invented findings. Long individual tools
can still remain silent until they return; this does not stream unseen results.

For an explicit native “Messages too frequent. Try again later.” rejection before
any answer/thinking starts, DeepBridge waits 15 seconds, then uses the website's
Retry control. If that control is unavailable, it can use Edit → Send with the
exact unchanged prompt. A second rejection waits 30 seconds before the last
automatic retry. Repeated rejection returns HTTP 429 with `Retry-After`; the
account cooldown also applies to other queued requests in this gateway. Source
data, model settings and the original request deadline are unchanged. Requests
are paced with a one-second minimum submission interval.

Unknown submission outcomes, output already started, manual prompt changes,
stateful `conversation_id` requests, missing native controls, and login/security
challenges are not automatically resubmitted. This respects website rate limits;
it does not eliminate upstream throttling. Configure the bounded policy with
`MESSAGE_FREQUENCY_RETRIES`, `MESSAGE_FREQUENCY_COOLDOWN_SECONDS`,
`MESSAGE_FREQUENCY_MAX_COOLDOWN_SECONDS`, and `SUBMISSION_INTERVAL_SECONDS`.

## Project context and evidence

DeepBridge copies the installed Harness's shipped presets into its own directory,
preserving their tools and preset ids. In those copies, the stock summarizer is
replaced by a durable project-memory engine. The compaction tool-result pruner
is disabled. Installed Harness files, your personal presets,
projects, saved sessions, and existing provider settings are preserved.
Authored user presets retain their own policies; choose a shipped preset such as
Standard for managed project memory. Existing summaries in older
sessions cannot restore the original model context automatically; start a new
session for a fresh audit.

The gateway never shortens oversized prompts or cuts a successful response to
fit a budget. It returns an explicit error instead. The current configured
browser input budget is 900,000 UTF-8 bytes and at most 900,000 characters, including system instructions,
history, tool schemas, and results. The upstream website also has its own limits.
When the next request exceeds that budget, older working history is replaced at a
balanced tool boundary by a checkpoint and archive references. Original events
remain intact in Harness persistence and a hashed project archive. The visible
Harness chat continues; a handoff rotates the associated browser chat. This manages
history growth without downgrading the model or generating a lossy summary of
source evidence. Original user instructions stay in working context. Normally,
recent complete tool exchanges also stay visible; when a completed parallel
batch cannot fit, its exact first evidence pages and archive locators replace
that batch. The model retrieves further original pages as needed. Already
executed tools are not replayed during this handoff.
Read large repositories by file or focused sections. A repository
can be much larger than any model's active context. Tool-specific file reading,
output limits, and spill-to-file policies still apply; read the saved output
when a tool reports a limit. Those tools do not inject an entire repository.

`project_memory` gives the agent checkpoint, evidence retrieval, declared audit
coverage and finding records. Project identity is the canonical workspace path;
new chats in the same workspace can retrieve previous checkpoints. Private
archives live in WSL at `~/.local/share/deepbridge/projects/`, using SQLite WAL
transactions, SHA-256 event hashes and revision checks. They contain research
data: preserve them during cache cleanup. See [PROJECT_MEMORY.md](PROJECT_MEMORY.md)
for the full architecture, record format, limits and recovery behavior.

The model's Harness output planning budget is 32,768 tokens rather than the
previous 2,048. This is an advisory browser prompt budget, not an enforced native
API token cap. Harness's 32,768-token context metadata is a planning estimate,
not a verified claim about the website's actual model capacity. Actual admission
uses the complete serialized prompt's character count. No model-quality or
accuracy guarantee is possible; validate findings against code and reproducible
tests. Tool calls are prompt-emulated, then schema-validated before execution by
Harness. The gateway cannot select API-only models or reproduce a paid native
API's speed and behavior exactly.

## Authenticated target browser (priority 2)

Run `deepbridge --target https://your-authorized-target.example` in WSL. The
Windows gateway opens a **separate visible Chromium profile** for that exact
origin. Sign in yourself in that window, including any normal MFA or SSO. The
DeepSeek chat browser profile is never shared with this target browser. If
Harness was already running, use `deepbridge --restart-harness --target URL`
once to load the new `target_browser` tool; subsequent target opens can reuse
the loaded plugin.

Harness can call `target_browser` with `list` to find a registered session,
`status` to check its visible page, `page` to read visible text at a path, or
`get` to make a same-origin authenticated GET through the browser. Paths must
begin with `/`; cross-origin navigation and redirects from tool actions are
blocked. Results are bounded to 12,000 characters. The tool does not export
browser cookie storage, local storage, request authorization headers, or
Set-Cookie headers. Target page text or API bodies may themselves contain
sensitive data, so review outputs before sharing them. `get` uses only GET;
mutation controls and explicit scope
policy belong to the next priority. The target must be HTTPS, except local
loopback test sites. Treat returned page content as untrusted evidence.

The browser profile persists under `.data/target-browser-profiles`, separate
from the DeepSeek profile. The local gateway key protects the endpoints, but
anyone with that key and local API access can operate the registered browser;
keep the gateway bound to loopback and the key private. This feature does not
turn the bridge into an unrestricted browser automation or a native API.

## Website search

Harness's web search uses the normal DeepSeek website Search feature through
DeepBridge. It needs your authenticated browser session and the local gateway
key, which the launcher supplies automatically; no separate search API key is
needed. Ask Harness to search the web. Search results include the completed
answer and actual links read from DeepSeek's native citation popovers.
Search shares the browser queue with chat. Its answer waits for completion so
temporary search status and citation rerenders cannot corrupt the result.
Ordinary chat and `--think` behavior remain as before. Direct Fetch uses
Harness's normal fetching tool. Login challenges or searches without observable
native citations produce explicit errors.

## Setup on another machine

Keep this source folder on a Windows drive mounted into WSL. Install Windows
Python 3.11+, WSL Python 3.11+, and Linux Node.js 24+; enable Windows interop in
WSL. Then run once inside WSL:

```sh
python3 /mnt/d/Pentest/Deepseek/deepseek-ui-gateway/deepbridge.py --install
deepbridge --login
```

Change the source path for the new machine. `--install` creates
`~/.local/bin/deepbridge`; that directory must be on PATH. The launcher sets up
the Windows virtual environment/browser on first use when absent and reuses
an installed compatible Linux `dsh`. This release validates Harness
`0.1.5-rc.3` and Node 24+. If Harness is absent, it installs that pinned release into its own
`~/.local/share/deepbridge/harness` directory. Windows Chrome remains visible for
normal login and human verification. No credentials are packaged or sent as
process arguments. Moving the source folder requires rerunning `--install`.

Optional flags include `--no-open`, `--gateway-only`, `--profile`,
`--api-port`, `--relay-port`, `--startup-timeout`, and `--windows-python`
(a WSL-mounted Windows Python executable).

The Windows API and relay supervisor detach from the launching terminal's job.
The supervisor retains the WSL interop process; a lost binary peer reconnects
without removing the Linux listener. In-flight failed streams close explicitly
and are never replayed. New requests during reconnect receive a 503. A queued
request can wait within the original 900-second total deadline instead of failing
after the previous 30-second queue budget. This does not extend the total deadline.

Completion requires stable answer text and a continuously idle composer. The
default confirmation window is one second, protecting against the website's
delayed code rendering. Malformed JSON receives an additional rendering grace,
then strict validation applies. Actual thinking streams separately; if rendering
temporarily rewrites its prefix, conflicting text is suppressed and streaming can
resume when that exact prefix returns. No thinking is generated by the bridge.

Troubleshooting logs: `.data/deepbridge-gateway.log` and
`.data/deepbridge-relay-owner.log` (older installs used `deepbridge-relay.log`).
Authenticated `/internal/diagnostics` reports observer/control counts, not message
or thinking text. Runtime/controller files and the local API key are
private: do not paste them into reports. Automatic restarts do not bypass login,
human verification, rate limits, or access blocks. Resolve those normally in the
visible browser. The gateway safely retries only completed invalid tool
responses before publishing an answer; uncertain submissions are not repeated.

Generated release ZIPs and disposable test captures were removed at the user's
request. Regression test source remains in `tests/` for future maintenance.
