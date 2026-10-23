# Operating SeekBridge 0.2.5

Keep the API on loopback, use its generated bearer key, and run one ASGI process per
browser profile. Use the launcher for lifecycle ownership and key/relay management.
The combined `--login --start` command drains the authenticated owned API, waits for
its profile lock to be released, verifies login, then starts again. It aborts if draining
fails. Login alone requires `--stop` first. Run `--wsl` on Windows and `dsh` in WSL.

```powershell
python seekbridge.py --setup --dev
python seekbridge.py --login --start --wsl
# Another terminal:
python seekbridge.py --status
python seekbridge.py --harness-config --wsl
python seekbridge.py --harness-check --wsl
python seekbridge.py --stop
```

Installation uses tested `requirements.lock` constraints and matching Playwright
Chromium. Windows/Linux environments and browser caches are separate. Setup requires
2 GiB free on the project drive; serving requires 256 MiB. Profiles and WSL/Docker
virtual disks can grow further: monitor host and guest storage. `--doctor` reports
free MiB. Extract the source ZIP on another machine, install Python 3.11+, run
`--setup`, and log in normally there. Keys, profiles and `.env` are excluded.
Serving also checks the gateway/profile drives on every chat request. Below
`MIN_DISK_FREE_MIB` (256 by default), or if storage is unreadable, it returns HTTP 507
before submitting a prompt; `/ready` reports `insufficient_storage` and free MiB.
Restoring space restores readiness without replacing the browser. This checks the
gateway drives; monitor the separate Harness home and WSL virtual-disk drive too.

The request path keeps Chromium warm, combines readiness checks, uses DOM events
instead of response polling, and bounds cumulative snapshots. Plain stateless requests
retain no gateway response history. Harness owns transcript replay and compaction.

| Limit | Default |
|---|---:|
| Raw body (`MAX_REQUEST_BYTES`) | 2 MiB |
| Active HTTP chat requests (`MAX_HTTP_REQUESTS`) | 64 |
| Body upload deadline (`REQUEST_BODY_TIMEOUT_SECONDS`) | 10 s |
| Browser workers (`BROWSER_WORKERS`) | 1 |
| Pending worker requests (`MAX_PENDING_REQUESTS`) | 50 |
| Prompt characters (`MAX_PROMPT_CHARS`) | 100000 |
| Response characters (`MAX_RESPONSE_CHARS`) | 200000 |
| Thinking characters (`MAX_REASONING_CHARS`) | 200000 |
| Total request deadline (`REQUEST_TIMEOUT_SECONDS`) | 900 s |
| Large prompt entry (`PROMPT_FILL_TIMEOUT_SECONDS`) | 60 s |
| Generation deadline (`GENERATION_TIMEOUT_SECONDS`) | 840 s |
| First activity / generation idle deadline | 120 s / 120 s |
| SSE keep-alive interval (`STREAM_HEARTBEAT_SECONDS`) | 10 s |
| Completed invalid stateless Harness envelope retries (`HARNESS_RESPONSE_RETRIES`) | 1 |
| Progressive Harness final answer (`HARNESS_STREAM_FINAL_CONTENT`) | false |

Oversized bodies are rejected before parsing or worker admission. Upload, queue,
preparation, generation and send waits have deadlines. Tool prompt limits are checked
before leasing. Disconnects stop generation when possible and quarantine the page;
uncertain submissions are never retried. Errors do not echo arbitrary input keys/values.
Thinking and answer text share a bounded latest-snapshot mailbox, then stream as separate
channels. Harness answers are withheld until completion/validation by default; actual
thinking streams live. Buffered answer revisions still count as generation activity.
One completed invalid stateless envelope may be regenerated in a fresh ordinary chat
within the original deadline. No invalid answer/tool call is exposed. Retry metadata is
logged without content; retry notices use SSE comments. Progressive-answer and conversation
extension requests cannot use this recovery. Thinking rewrites freeze that channel and
record `reasoning_rewritten`; answer capture continues. Keep-alive comments preserve
transport liveness without cancelling the pending
DOM read or extending a stalled model generation. Replayed `reasoning_content` is accepted
but excluded from UI transcript text. Stateless history and tool definitions still count
toward the prompt limit. Managed DeepBridge uses durable project-context handoffs
and exact archived evidence retrieval; see [PROJECT_MEMORY.md](PROJECT_MEMORY.md).
Configuration/provider/key files commit after a complete flushed write; a full drive
cannot silently truncate an existing configuration or leave a partly written new key.
Exclusive key creation prevents concurrent launches from overwriting each other's key.

The WSL relay uses one persistent multiplexed Windows helper, up to 16 channels and
bounded queues with backpressure. Failed relays stop their owned API. It does not
change firewall rules. `/health` checks process liveness without visiting DeepSeek;
authenticated `/ready` requires idle ready pages and may be false during work.
`/internal/stats` provides bounded timing/status samples. Logs contain metadata only.

CloudFront 403, login, verification and service limits preserve the visible page and
pause automatic replacement. Resolve access normally there; the gateway only checks
that existing DOM for restored readiness. It cannot modify upstream access policy.
Normal intermediate-page navigation is awaited. Ordinary crashes use event-triggered
recovery, opening replacements before closing the last headed tab.
An existing page becoming usable signals readiness directly through a DOM observer,
so normal verification does not require waiting for the periodic watchdog interval.

Before streaming, errors use HTTP status plus an error object. After streaming starts,
SSE errors close without a successful finish or `[DONE]`: discard partial output.
Keep client retries disabled for uncertain outcomes.

`--harness-check --wsl` uses an isolated home and two unpredictable harmless file values
to prove read-tool execution and result replay. Failed checks emit metadata only.
WSL `SIGBUS`/I/O errors indicate OS/storage trouble. Restarting WSL interrupts all
its sessions and needs coordination; free host-drive space before restarting it.

For native Windows, install Node.js and the official dsh package. The checker launches
its JavaScript entry directly without a shell. Native and WSL checks use separate homes.
`--harness-check --patch PATH` selects an existing provider overlay. Optional
`SEEKBRIDGE_DSH_ENTRY` and `SEEKBRIDGE_CHECK_HOME` select an isolated installation/home.
The actual coding acceptance check created a disposable Python project through Harness
and its tests passed independently; see validation for the remaining OS limitations.

Docker is optional: pinned dependencies, matching browser, nonroot user, enabled
sandbox and explicit container port 8000. Authenticated container profiles require
their own normal login and compatible OS/encryption environment. See validation for
actual checks; tests cannot guarantee future website availability.
