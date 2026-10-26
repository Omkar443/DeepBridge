# Operating DeepBridge 0.7.0

Keep the gateway on loopback with its generated bearer key and run one ASGI
process per browser profile. Use the managed launcher for ownership, relay and
key management. Installation and updates are in [INSTALL.md](INSTALL.md).

Read [MAINTENANCE.md](MAINTENANCE.md) before repairs. `deepbridge --doctor`
collects bounded, read-only facts; `--manual N` explains the owner and safe steps,
and `--self-test N` runs isolated regressions. A report is not a guarantee of
provider availability or a reason to restart active work.

## Maintenance and state

`deepbridge --status` checks the stack; `deepbridge --stop` gracefully drains its
owned services. Finish/cancel active work before updating or changing browsers.
Do not start another process against the same profile. Lifecycle actions verify
owned process identity and preserve unrelated processes.

Gateway profiles, checkpoints, receipts and logs are private under `.data/`.
Project archives stay with the managed workspace. Preserve them during updates.
GitHub contains source/templates, not login state or research. Never publish
`.env`, bearer keys, browser storage, captured traffic or local web URL tokens.

## Recovery boundaries

Known transient page-preparation and read-only preflight failures receive bounded
retry/backoff. Generation observes the existing submitted response and can wait
through a bounded recovery window. Completed malformed tool envelopes receive
bounded correction; no tools are exposed before contract validation. Managed
corrections retain the established native chat.

A connection lost after Send does not prove rejection. Durable delivery metadata
supports inspection of the existing response; uncertain prompts and consequential
target requests are never automatically replayed. Persistent UI recovery rows
explain decisions without entering model instructions. Heartbeats do not extend
model idle or total deadlines.

Restart recovery verifies the original native chat before continuation. Working
chats receive new messages/results; replacement chats receive necessary context
with verified ordered transfers when needed. Search has separate session/project
ownership.

CAPTCHA/MFA, account restrictions and expired login can still require human
action. Those states are preserved, not bypassed. Website UI changes can require
software updates. Finite validation cannot guarantee indefinite uptime.

## Default bounds

Defaults are configurable; see `.env.example` and `app/config.py`.

| Boundary | Default |
|---|---:|
| Raw request | 8 MiB |
| Active HTTP / pending browser requests | 64 / 50 |
| Browser workers | 1 |
| Upload deadline | 10 s |
| Full working prompt | 900,000 characters |
| Seed part | 48,000 characters / 64,000 UTF-8 bytes |
| Answer / reasoning capture | 200,000 characters each |
| Request / generation deadline | 900 s / 840 s |
| First activity / generation idle | 120 s / 120 s |
| Response recovery grace | 120 s, within overall bounds |
| SSE heartbeat | 10 s |
| Read-only Harness preflight | At most 3 attempts within 10 s |
| Open target profiles | 4 |
| Continuity checkpoint | 8 MiB / 4,096 records |
| Runtime log rotation | 4 MiB plus 3 backups per managed log |
| Transfer / audit / archive budgets | 512 MiB / 1 GiB / 2 GiB |
| Minimum gateway/profile drive free space | 256 MiB |

No fixed turn/idle rollover applies by default. Native capacity is determined
from observed website behavior; splitting messages cannot enlarge it. Capture
bounds and output guidance do not promise exact tokenizer enforcement.

HTTP 507 can reject work before Send when storage is unavailable. Restore space
without erasing research or uncertain receipts. Audit usage has a 90% soft
threshold. Budget exhaustion is explicit; evidence is not silently deleted.
Explicit archive export uses SQLite online backup, retaining committed WAL data
and excluding browser profiles. Monitor Windows and WSL disks separately.

## Monitoring and tested scope

`/health` checks liveness. Authenticated `/ready` checks idle browser readiness
and may be false during active work. `/internal/stats` provides bounded metadata.
Keep administration routes local and use their configured authentication. The
WSL relay multiplexes bounded channels to Windows and recovers owned transport
failures; it does not change firewall rules. A healthy relay alone does not prove
new model activity.

Release checks cover 454 Python unit cases, 160 Chromium cases, 62 JavaScript
cases, installed-Harness integrations and a measured two-hour, 406-cycle recovery
run. Live website checks verified restart continuity and search reuse. See
[VALIDATION.md](VALIDATION.md) for failed attempts and limits. An earlier private
fixture-control 503 was not reproduced; its cause remains unproven.
