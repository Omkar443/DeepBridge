# SeekBridge with DeepSeek Harness

Verified on this system with the installed `dsh` **0.1.5-rc.3**, Node **24.21.0**,
Kali WSL2, and the normally authenticated Windows Chromium profile. An actual headless
harness run issued a `read` tool call, consumed its result, and returned `PONG`.
The gateway is a local provider for the [official DeepSeek Harness](https://www.deepseek.com/en/harness/).

## Your Windows API + WSL dsh setup

Recommended: run **`deepbridge`** from your project folder in WSL, or
**`deepbridge --think`** for live DeepThink. This starts both programs and opens
Harness automatically. It preserves complete history rather than automatically
summarizing it. Read [DEEPBRIDGE.md](DEEPBRIDGE.md) for installation and limits.
The separate-terminal commands below remain available for manual operation.

Archived-chat deletion and temporary-data cleanup are described in
[Chat cleanup](CHAT_CLEANUP.md). The panel previews the exact selection and
protects project files; see its release note for activation status.

In PowerShell:

```powershell
cd D:\Pentest\Deepseek\deepseek-ui-gateway
python seekbridge.py --login --start --wsl
```

Login uses the normal browser UI. If already logged in, it verifies the saved profile
and closes that login window automatically, then starts the API's warm Chromium.
If SeekBridge is already running, this combined command first gracefully drains and
stops that owned instance, including its relay, and waits for the browser profile lock.
Login alone still requires stopping the API first. Run `--wsl` only in Windows
PowerShell; the WSL shell runs `dsh`, not a second gateway with `--wsl`.
Keep this serving terminal and Chromium open. API: Windows `127.0.0.1:8001/v1`.
The managed WSL loopback relay exposes `127.0.0.1:8002/v1` inside WSL. It forwards
binary HTTP/SSE through Windows interop and needs WSL `python3` and enabled interop.
It starts/stops with SeekBridge and leaves firewall and existing harness settings alone.

In another PowerShell terminal:

```powershell
cd D:\Pentest\Deepseek\deepseek-ui-gateway
python seekbridge.py --status
python seekbridge.py --harness-config --wsl
```

Then in the WSL shell where `dsh` works:

```bash
export SEEKBRIDGE_API_KEY="$(cat /mnt/d/Pentest/Deepseek/deepseek-ui-gateway/.data/seekbridge-api-key)"
dsh --profile seekbridge --from-default-profile web \
  --patch /mnt/d/Pentest/Deepseek/deepseek-ui-gateway/seekbridge.dsh.yml --port 3081
```

Use `--from-default-profile web` only the first time that profile is created;
omit it on later launches. `deepbridge` handles that automatically.
This uses a dedicated `seekbridge` profile, borrowing `web` defaults only
when needed, and applies the provider overlay at runtime. It sets the default agent
model to provider **seekbridge**, model **deepseek-ui-harness**. Choose your workspace
in the web interface. You can also select it in Settings > Models. Port **3081** keeps
your existing web interface on **3080** available. The browser URL token printed by
`dsh` is its own UI access token; it is separate from `SEEKBRIDGE_API_KEY`.

`--start` and `--harness-config` generate a private local key when `LOCAL_API_KEY` is empty. The launcher
continues loading that cached key on later starts. If you configure `LOCAL_API_KEY`
yourself, export that value instead; `--harness-config` prints the appropriate shell
instruction without disclosing a key. Generated overlay files contain no credentials.
Regenerate the overlay after changing API/relay ports or moving the project.

To test a complete agent/tool/result round trip from WSL (sends real prompts):

```bash
cd /mnt/d/Pentest/Deepseek/deepseek-ui-gateway
node scripts/check_harness.mjs
```

From PowerShell, `python seekbridge.py --harness-check --wsl` runs the same check.
This uses a dedicated `.data/dsh-validation` harness home and two harmless files with
unpredictable values, proving actual reads rather than a guessed final answer;
it leaves the regular harness profiles alone. It requires `dsh` on that shell's PATH.
Stop the API and its relay from PowerShell using `python seekbridge.py --stop`.

## Entirely native Windows or Linux

Run `python seekbridge.py --setup --login --start` (`python3` on Linux), then
`python seekbridge.py --harness-config`. Follow its printed environment/patch command
in the shell where `dsh` is installed. The native provider uses the API's own loopback
port, normally **8001**. Omit `--wsl`; each computer needs its own normal browser login.
The launcher can export portable source with `--export seekbridge-portable.zip`.

The native Windows workflow was also verified with actual dsh 0.1.5-rc.3 and Node
24.14.0: two real reads, followed by project file creation and unit-test execution.
The WSL runtime now starts normally, and its actual two-file Harness tool round trip
passed through the Windows relay again on 2026-10-03. Native Windows validation uses
an isolated installation/home and preserves the WSL profiles.
For native Windows after installing Node.js and the official Harness package:

```powershell
python seekbridge.py --harness-config --output seekbridge.windows.dsh.yml
python seekbridge.py --harness-check --patch seekbridge.windows.dsh.yml
```

The checker resolves the installed package's JS entry and invokes Node directly, so
paths with spaces/Unicode and Windows `.cmd` shims work without shell quoting. Set
`SEEKBRIDGE_DSH_ENTRY` to `lib/bin.js` for an isolated package installation and
`SEEKBRIDGE_CHECK_HOME` to a separate check home if desired. The default native check
home is `.data/dsh-validation-windows`; WSL uses `.data/dsh-validation`.

## Provider behavior and limits

The patch follows the harness [provider configuration](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/providers.md)
and uses its `openai-completions` adapter. It disables developer-role/store/streaming
usage/arbitrary reasoning-effort options, uses `max_tokens`, derives its request timeout
from the gateway's deadline plus 30 seconds (930 seconds by default), and disables
automatic client retries. The stream-idle timeout also covers the gateway's total
deadline plus 30 seconds (930 seconds by default), because SDKs may ignore SSE comments
while a buffered answer is still generating. Its model metadata uses conservative
8192-context/2048-output planning values; those do not measure or enforce the UI
model's capacity. JSON is written as a YAML-compatible patch to avoid extra dependencies.

| Behavior | Implementation |
|---|---|
| Plain text | `deepseek-ui` streams incremental browser content; rejects tool fields |
| Harness tools | `deepseek-ui-harness` asks the UI to produce a JSON envelope and maps it to OpenAI `tool_calls` |
| Tool execution | Performed by dsh under its normal permissions; never by the gateway |
| Tool validation | Declared function names, JSON arguments/schema, choice constraints and matching result IDs |
| Tool SSE | Buffered until the complete envelope validates; then emits native indexed calls and `finish_reason=tool_calls` |
| Final text SSE | Validated answer released after completion by default; optional progressive mode disables regeneration retries |
| Thinking SSE | Visible DeepThink text streams separately as `delta.reasoning_content`; Harness displays reasoning deltas |
| Context | Stateless by default; dsh replays each session's history; website chats are isolated per request |
| Follow-up | Assistant calls and tool results are replayed as labeled text into the chat UI |
| Output tokens | `max_tokens`/`max_completion_tokens` are advisory prompt instructions; no exact tokenizer or native cutoff |
| Memory bounds | Prompt/response character limits plus bounded queue/history |
| Long generation | 900-second total request, 840-second generation, 120-second first activity/idle deadlines; SSE keep-alive comments every 10 seconds |
| Usage | No invented token counts; streaming usage requests disabled in the provider |
| Invalid tool output | Eligible completed stateless output gets bounded recovery; exhausted/unsafe failures return `invalid_tool_response` |
| Concurrency | One warm browser worker by default; other requests queue within bounded admission |

## Recovery and retries

The installed dsh 0.1.5-rc.3 includes `dsh-llm-retry`. Its normal defaults are five
retries for `EMPTY_RESPONSE`, `RATE_LIMIT`, `SERVER`, `TIMEOUT`, and `TRANSPORT`,
with backoff. The generated SeekBridge provider explicitly sets `maxRetries: 0`.
The pi-ai adapter also disables its underlying SDK retries. Keep these client
retries disabled: a timeout or broken connection does not prove that the website
failed to accept the prompt.

SeekBridge handles a narrower case internally. `HARNESS_RESPONSE_RETRIES=1` permits
one format correction after a **completed stateless tool-envelope response**
fails strict validation. In the default sticky-chat mode, every allowed correction
uses that response's existing chat and a short correction message. Invalid formatting
alone never creates a replacement chat. Exhausted corrections report the failure
and retain the original chat locator for explicit resumption. Original schemas and
the total deadline remain authoritative. No answer or tool call from the failed attempt reaches Harness. It never
executes tools or guesses malformed arguments. Retry notices are SSE comments and
metadata logs; public thinking from both attempts can appear, separated by a blank line.

`HARNESS_STREAM_FINAL_CONTENT=false` buffers the final answer until completion and
validation while thinking remains live. This also tolerates Markdown answer rerenders.
Code-block Copy/Download buttons are ignored as completion signals: they are visible
while JSON is still streaming. Completion requires an observed busy-to-idle composer
transition, or an explicitly configured `FINISHED_SELECTOR` that genuinely appears
only after the whole response finishes.
Setting it to `true` restores progressive answer streaming and disables regeneration
retries. `HARNESS_RESPONSE_RETRIES=0` disables internal retries; values are bounded at 2.
Conversation-extension requests, incomplete/uncertain submissions, timeouts, browser
errors, size limits, login/verification, and service limits are never automatically
resubmitted. Cancellation during retry backoff prevents the next submission.
Large prompt entry has a separate `PROMPT_FILL_TIMEOUT_SECONDS=60` budget under
the original total request deadline. Fill and send timeouts have distinct error
codes; logs record the submission stage and exception class without prompt text.
As of 0.4.10, complete editor text is checked before Send. Large textarea values
use the public input event instead of the large keyboard-insertion path. A known
entry failure can reload the same page once before submission, preserving the
selected modes and checking retained history. This pre-Send recovery never
replays a submitted prompt. Safe logs include input sizes and the recovery phase.

If the website rewrites thinking already sent, further thinking deltas stop for that
attempt; the real prefix remains and answer capture continues. The timing sample
records `reasoning_rewritten`. This avoids corrupting either channel. Upstream downtime,
UI changes, context limits, and model mistakes still prevent a failure-proof guarantee.

Tool support is **prompt emulation**. Website generation can fail to follow the
envelope, and larger tool schemas consume prompt space. Tool responses cannot provide
incremental tool arguments before validation. Requests advertise
`X-SeekBridge-Tool-Mode: prompt-emulated` and `X-SeekBridge-Output-Limit: prompt-advisory`.
The chat UI does not give system/developer instructions real API role authority.
Images, audio, temperature, stop sequences, arbitrary extra parameters, `/v1/responses`
and native structured-output constraints are unsupported. SeekBridge enables the normal
DeepThink toggle when available; set `DEEPTHINK_ENABLED=false` in `.env` for faster
answer-only generation. Arbitrary reasoning-effort levels are not controlled.
Managed Harness web search uses the normal website Search toggle and native
citations through `/internal/web-search`, sharing the chat worker queue. It
does not require a separate paid search key. See [DEEPBRIDGE.md](DEEPBRIDGE.md).
Keep the standard harness permissions in place.
Internal tool envelopes use a JSON code block so the website's Markdown renderer cannot
consume source-code and Windows-path escapes. Only its code text is captured; language
headers and Copy button labels are excluded. Names, arguments and choice constraints
are still validated before any tool call is emitted.
Standard OpenAI function wrappers are also accepted, including strictly parsed JSON
argument strings; malformed/unknown calls remain errors. When tools are optional,
ordinary final prose is returned as text and never converted into executable calls.
JSON-looking or tagged tool output remains strict, and required/named tool choices
cannot fall back to prose. Non-JSON code examples keep their surrounding answer text.

If prompts or completed replies disappear, check storage on both the gateway drive
and the WSL virtual-disk/Harness-home drive. A full host drive can cause WSL I/O errors
and prevent transcript persistence even while DeepSeek generates an answer. `/ready`
reports gateway/profile free MiB; chat requests return HTTP 507 below
`MIN_DISK_FREE_MIB` (256 by default) before any browser submission. The gateway cannot
check a client's separate filesystem. Restore host space before coordinating a WSL
restart, which stops every WSL process, then reopen the refreshed Harness web page.

If readiness fails, use `--doctor`, then stop/login/start normally. If the API is busy,
readiness can temporarily be false; increasing workers is not a promise of account
concurrency. Headless Chromium received a CDN error here, so visible Chromium is the
tested mode. Harness versions can change provider schemas; the tested version and
actual checks are recorded in [VALIDATION.md](VALIDATION.md).

## Live thinking and large projects (0.2.4)

Use **SeekBridge / DeepSeek UI · Harness** in the model selector. Thinking appears
while DeepSeek generates it, followed by the final answer. The installed Harness
adapter already supports `reasoning_content`; no Harness source patch is needed.
Only the public thinking panel is captured. Status labels, user messages, and previous
chats are excluded. If the website does not produce thinking, no thinking is invented.
Thinking is bounded by `MAX_REASONING_CHARS`, independently of the answer limit.
Collapsing the panel preserves already captured thinking. Non-streaming responses
include `message.reasoning_content` when present.

Harness may send that thinking back with later assistant messages. SeekBridge accepts
the field but excludes it from the labeled browser prompt: prior answers, instructions,
tool calls and results are retained. This avoids duplicating reasoning in every UI
request. Tool JSON is parsed and validated separately from thinking, and unfinished or
invalid tool responses never receive a successful completion marker.

Long requests have bounded deadlines and a stalled-generation timeout. Only new answer
or thinking text resets the idle deadline; keep-alive comments do not. Cancellation
stops the pending browser read and releases its worker. Timings distinguish first
thinking (`ttfr_ms`) from first answer content (`ttfc_ms`). These controls improve
transport stability; DeepThink may increase model latency.

Large projects require bounded working context. The managed `deepbridge` launcher
installs project memory and safe history handoffs; see [PROJECT_MEMORY.md](PROJECT_MEMORY.md).
Every request still supplies its complete working context, and `MAX_PROMPT_CHARS`
counts that context plus tool instructions. Managed sessions use verified
[hybrid browser reuse](HYBRID.md); unmarked clients remain stateless.
The managed model's 32768-token planning
value is client metadata, not a measured website context window. Original events
remain archived. Unmanaged Harness compositions need their own context policy;
overflow returns `context_length_exceeded`. Increasing timeouts does not enlarge
the website's capacity.

After upgrading, restart SeekBridge and regenerate the provider overlay:

```powershell
python seekbridge.py --stop
python seekbridge.py --harness-config --wsl
python seekbridge.py --start --wsl
```

Launch Harness using the generated `--patch` command above so it uses the new provider
timeouts. Existing `.env` values remain explicit overrides; compare them with
`.env.example` when upgrading from older defaults.

Version 0.2.0 keeps a single warm Windows helper for multiplexed WSL HTTP/SSE rather
than spawning one per request. CloudFront access errors and verification pause page
replacement and preserve the visible browser for ordinary resolution. If a normal
intermediate page navigates while readiness is checking, the gateway waits within its
deadline. `SIGBUS` before any model request is a WSL runtime/storage failure: free host
disk space and coordinate restarting WSL, which stops existing dsh sessions.
