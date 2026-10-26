# DeepBridge stability audit

Scope: gateway, Harness transport, browser ownership, cancellation, shutdown,
restart checkpoints, target browser lifecycle, login polling, evidence capture,
WSL relay and long-session resource retention. This audit changes no application
implementation or settings in its original audit run. It did not restart the gateway or submit live model
prompts. Faults were injected into isolated fixtures, local Chromium and synthetic
streams. No target website was tested.

## Evidence and limits

- Existing selected Python regressions: **89 passed**. These cover target browser,
  recovery, identity isolation, SPA evidence, audit storage, relay, HTTP disconnects
  and scheduler behavior.
- Existing JavaScript regressions: **44 passed**, covering transport, preflight,
  project archives, source snapshots and target workflow.
- New audit probes: **12 Python reproductions and one JavaScript reproduction**
  demonstrate the 13 defects below. A passing audit probe means the defect was
  reproduced; it does not mean that defect has been fixed.
- Read-only runtime sample: one worker was busy, no queued requests, and no error
  kinds among the 18 retained timing samples. Busy-only readiness was false with
  no manager error; this is not evidence of a browser failure.
- A real multi-hour recovery soak and real process memory growth measurement were
  not performed. Tests with fake 120/300-turn loops do not establish that result.
- Reproduction sources and safe runtime metadata are in `.tmp/stability-audit/`.
  No production credentials or browser state were copied into this report.

## Ordered repair backlog

Repair pass (2026-10-25): S01–S05 are implemented, validated and loaded into the
owned gateway, WSL relay and Harness. S06–S15 now have implemented repairs and passing
regressions in the release candidate, but are not yet activated. S16 remains open.
The original observations and probe names below
describe the pre-repair behavior; current regression tests assert the corrected
behavior in `tests/unit/test_stability_repairs.py`, `test_mux_faults.py` and
`tests/hybrid_transport.test.mjs`. Passing historical reproduction probes must
not be counted as passing repair tests.

Release verification:

- **417 unit checks verified.** The initial full run passed 416; its one failure
  was a new assertion using the wrong default deadline. After correction, all 39
  tests in the affected unit group passed.
- **155 browser checks verified.** The initial full run passed 153. Two fixtures
  used global 50/120ms timeouts that could expire during unrelated navigation or
  editor operations. These now isolate the intended failure boundary; the two
  complete affected suites passed **58 tests** on the final rerun.
- **46 JavaScript tests passed**; Ruff lint and formatting checks passed.
- Actual installed Harness, synthetic model: **163 model requests, 161 file
  reads, one context handoff**. Reasoning-only and truncated responses each
  failed explicitly without executing tools.
- Activation preserved the Chromium profile, Harness workspace/chats and
  DeepThink setting. Updated plugin source hashes match the managed installation;
  a large preflight through the new relay passed and advertised the live
  **930,000ms** client budget. Runtime metadata is in
  `.data/stability-release.json`; it contains no credentials or research text.
- Live ordinary DeepSeek website through the updated relay: **two valid synthetic
  tool turns**, one native chat, second turn in `reuse` mode, no multipart/history
  replay, and no external target actions.

These checks establish the repaired boundaries; the sustained multi-hour soak
remains S16 and has not been completed by this pass.

### S01 — High — A canceled request can still send after browser recovery

**Repair:** one disconnect owner covers readiness, acquisition, pacing and response
delivery; a queued disconnect wins before dispatch and is checked before Send.

**Trigger:** browser transport is recovering; the client disconnects during the
readiness wait. **Observed:** the request remains alive, and one prompt is
submitted after the disconnected client has gone.

`app/api/chat.py:70` awaits transport readiness before installing the disconnect
watcher defined at `app/api/chat.py:103`. The reproduction queues an actual ASGI
disconnect before recovering the fake browser and observes one subsequent Send.

**Fix:** make the entire preflight/readiness/acquisition/submission lifecycle
cancellation-aware. A disconnect already received must win before dispatch.
**Acceptance:** disconnect during every pre-Send wait produces zero sends and
releases all request, queue and worker ownership.

Probe: `test_transport_readiness_wait_does_not_notice_disconnected_client`.

### S02 — High — Harness cancels before the gateway's recovery window finishes

**Repair:** generated provider/plugin deadlines share one policy; preflight
advertises the live gateway budget so an older short client setting cannot win.

**Trigger:** actual thinking has streamed, then the response stalls temporarily.
**Observed:** a synthetic response scheduled inside the gateway's allowed recovery
window is canceled by the transport's earlier idle watchdog.

`harness/project-memory/index.mjs:199` defaults to a **180-second** client idle
limit. `app/config.py:26` and `app/config.py:33` allow **120 seconds idle plus
120 seconds recovery grace**. The generated memory configuration in
`app/cli/deepbridge.py:457` sets the request timeout but omits this idle setting.
SSE recovery comments do not reset the client's data watchdog. The standard SDK
provider's longer timeout does not repair the custom transport's separate timer.

**Fix:** derive compatible deadlines from one policy, including buffered answers,
account pacing and recovery. Preserve one absolute turn deadline.
**Acceptance:** the real Harness transport permits the full gateway recovery
budget and still terminates a permanent stall. Test both layers together.

Probe: `transport_deadline_probe.mjs`; scaled timings reproduce `TIMEOUT` after
`gateway_recovery_started`, before the valid answer.

### S03 — High — Worker recovery begins before request cleanup is complete

**Repair:** checkpoint/abort cleanup runs inside the worker lease; the watchdog
also checks explicit lease ownership before repairing workers or their context.

**Trigger:** a browser turn fails while submitted or streaming. **Observed event
order:** `pool_release` then `abort`.

`app/scheduler/scheduler.py:97` releases the recovering worker and wakes the
watchdog before the outer service cleanup calls `worker.abort()` at
`app/service.py:1124`. Recovery can therefore inspect, replace or requeue a page
while the old request is still stopping generation or preserving its state.
The probe demonstrates the unsafe ownership order, not every possible resulting
race on a real browser.

**Fix:** keep exclusive ownership until checkpointing, observer cleanup and abort
finish; publish the worker to recovery only afterward.
**Acceptance:** a deliberately slow abort cannot overlap watchdog repair or a
new lease, and a subsequent request cannot have its generation stopped by an old
request's cleanup.

Probe: `test_worker_is_released_before_abort_cleanup`.

### S04 — High — Shutdown returns while canceled request cleanup is still running

**Repair:** complete HTTP tasks are registered; shutdown awaits cancellation
cleanup before closing dependencies and reports a bounded incomplete drain.

**Trigger:** the initial drain period expires with an active request.
**Observed:** `ChatService.shutdown()` returns with cancellation cleanup still
running.

`app/service.py:1145` cancels tasks after the drain timeout without awaiting their
completion. `app/lifespan.py:39` then proceeds to close target services and the
browser. These dependencies can disappear while request cleanup is still using
them or persisting state.

**Fix:** stop admission, cancel remaining work, await bounded cleanup, then close
browser and storage dependencies. Track target requests in the same shutdown
ownership model.
**Acceptance:** shutdown during Send, response observation, target dispatch and
receipt persistence leaves no running task using a closed browser or database.

Probe: `test_shutdown_returns_before_cancelled_task_cleanup`.

### S05 — High — One blocked upstream write can stall every WSL relay channel

**Repair:** independent bounded channel writers, upload credit windows and fair
response scheduling isolate blocked sockets. Physical pipe stalls terminate the
peer for supervised replacement, with no uncertain byte replay.

**Trigger:** an upstream socket stops reading a request body. **Observed:** the
second channel's OPEN frame remains unprocessed until the first channel's blocked
write is released.

`app/cli/tunnel.py:69` disables socket timeouts. The single frame dispatcher calls
blocking `conn.sendall()` at line 86. While blocked there, it cannot process other
channels' OPEN, DATA or CLOSE frames. The peer remains alive, so process-exit
supervision alone does not detect this condition.

**Fix:** use bounded per-channel outbound queues/writers and stall deadlines;
isolate one blocked channel and add peer progress monitoring. Never replay
uncertain upstream request bytes.
**Acceptance:** a blocked upload cannot prevent another channel's status response,
cancellation or normal request from completing.

Probe: `test_peer_blocks_all_channels_on_one_upstream_send` (injected blocked socket).

### S06 — High — Cancellation can orphan a newly launched target browser

**Trigger:** cancellation after target launch, during control installation.
**Observed:** the browser context is not closed and is absent from the session
registry, so normal manager cleanup cannot find it.

`app/target_browser.py:210` catches `Exception`; cancellation is not handled by
that cleanup branch. A launch that already returned a context can therefore leave
a process/profile owner behind. The probe establishes the orphaned context;
subsequent profile-lock failures are a plausible consequence, not measured here.

**Fix:** transactional registration with cancellation-safe ownership transfer and
bounded context cleanup on every unsuccessful exit.
**Acceptance:** cancellation after each awaited registration step leaves either
one registered usable target or no surviving context/profile lock.

Probe: `test_cancelling_new_target_registration_leaks_unregistered_context`.

### S07 — Medium — Restart verification can accept an older pair below a newer turn

**Trigger:** the original saved message pair remains mounted, followed by an
untracked manual user/assistant exchange. **Observed:** verification returns
`matched` for the older pair.

`app/deepseek/adapter.py:307` checks whether **any** of the recent pairs matches
the saved fingerprint, through line 359. This proves an earlier association but
does not prove that the current conversation tail is synchronized. A restarted
record is also marked interrupted, so it cannot simply rely on the in-memory
latest-receipt guard used by ordinary continuation.

**Fix:** persist turn/dispatch state and validate the latest allowable tail.
Distinguish a known interrupted owned turn from a later untracked exchange.
**Acceptance:** newer manual turns are detected without rejecting a legitimate
late response to an owned pending turn or replaying full history.

Probe: `test_restart_fingerprint_accepts_historical_pair_despite_newer_manual_turn`
(real local Chromium).

### S08 — Medium — A stalled target close blocks unrelated target registration

**Trigger:** target context close never finishes. **Observed:** the global target
guard stays locked and an unrelated target open remains blocked.

`app/target_browser.py:986` holds `_guard` and the session lock across unbounded
context shutdown. The direct close endpoint has no enclosing action deadline.

**Fix:** separate registry mutation from slow driver cleanup, bound lock/close
waits, and retain a tracked cleanup owner for incomplete shutdowns.
**Acceptance:** closing one unresponsive target cannot indefinitely block opening
or closing another target.

Probe: `test_stalled_target_close_holds_global_registration_guard`.

### S09 — Medium — One damaged checkpoint entry discards unrelated valid associations

**Trigger:** one of several saved continuity records fails validation.
**Observed:** zero records load; the next successful commit replaces the file
with only the new record, erasing the previously valid associations.

`app/conversations/checkpoints.py:61` validates the selected records as one load;
`app/conversations/hybrid.py:87` catches the resulting error around the entire
operation. The error flag does not prevent a later overwrite from an empty cache.

**Fix:** preserve and quarantine the damaged source, salvage independently valid
entries where safe, and make missing durable continuity explicit before creating
replacement chats. Do not overwrite unrecovered valid associations.
**Acceptance:** damaging one entry does not erase another session's chat mapping.

Probe: `test_one_bad_checkpoint_discards_good_records_then_overwrites_them`.

### S10 — Medium — Cache eviction permanently deletes saved chat mappings

**Trigger:** the number of remembered Harness sessions exceeds the cache capacity
(default 64). **Observed:** an evicted session is treated as `new_session`, including
after restart; its mapping is absent from the persisted file too.

`app/conversations/hybrid.py:163` and line 229 evict the record from the same
collection serialized by `checkpoints.save()`. The persistence layer is therefore
also bounded by the in-memory LRU, rather than serving as durable backing storage.

**Fix:** separate the active cache from durable association storage, with an
explicit retention policy and lazy retrieval of inactive mappings.
**Acceptance:** creating session 65 does not silently force session 1 into a new
native chat and full context transfer when it resumes.

Probe: `test_cache_eviction_is_also_permanent_checkpoint_eviction` (capacity 2,
three sessions; the same boundary applies to the configured capacity).

### S11 — Medium — Login polling leaks background event waiters

**Trigger:** repeated login-status long polls time out while login remains pending.
**Observed:** eight timed-out polls leave eight background waiters alive.

`app/target_login.py:105` shields a newly created `login_event.wait()` coroutine.
The outer timeout cancels its shield but leaves the underlying task waiting.
Those tasks are not in the target manager's tracked task set. They settle when
that event is set, but accumulate throughout an extended pending login.

**Fix:** await the event without creating an unowned shielded task, or retain one
shared owned waiter with explicit lifecycle cleanup.
**Acceptance:** repeated polls, canceled callers and target closure leave a stable
task count.

Probe: `test_login_poll_timeout_leaves_event_waiters_alive`.

### S12 — Medium — DOM redaction performs hundreds or thousands of cookie RPCs

**Trigger:** capture a page containing many links, scripts or form fields.
**Observed:** 100 links cause 400 cookie-jar driver calls during sanitization.

`app/target_browser.py:734` recursively calls `_sanitize()` for each string;
`_sanitize()` at line 708 reads the human and research cookie jars again each
time. The public structure limits allow much larger pages. This consumes the
45-second action budget after the target response has already arrived and makes
capture more sensitive to a slow browser/driver.

**Fix:** collect a consistent redaction snapshot per capture phase, then apply a
pure in-memory traversal; explicitly incorporate newly observed credentials.
**Acceptance:** increasing form/link count does not multiply cookie RPCs, and
large-page capture remains within its deadline without weakening redaction.

Probe: `test_page_sanitization_reads_cookie_jars_for_each_text_field`.

### S13 — Medium — Restart forgets an already known account cooldown

**Trigger:** a gateway restarts after a rate/frequency rejection. **Observed:**
the new throttle has no remaining cooldown or slower recovery spacing.

`app/scheduler/throttle.py:12` initializes all pacing state in memory. Browser
profile and chat continuity survive a restart, but account-wide pacing does not.
This can cause another early request during the provider's existing restriction.

**Fix:** persist bounded expiry timestamps and restore the remaining cooldown;
handle clock changes conservatively and retain the account's normal restrictions.
**Acceptance:** restarting cannot shorten a known wait or its recovery spacing.

Probe: `test_gateway_restart_loses_known_account_cooldown`.

## Additional long-run work, distinct from reproduced defects

### S14 — Medium risk — Harness retains agent and project objects without a bound

`harness/project-memory/index.mjs:60` creates strong maps for agents, budgets and
project stores. Pre-step inserts agents at line 74; there is no matching eviction
or agent disposal cleanup. Stores close only when the whole plugin disposes.
Many sessions/subagents/workspaces can retain transcripts and database connections
for the lifetime of the Harness process. Actual RSS growth was not measured.

**Fix/verification:** establish lifecycle cleanup and bounded inactive caches;
measure retained objects, handles and RSS while repeatedly creating and disposing
agents and resuming archived sessions.

### S15 — Medium risk — Logs and transfer/archive storage have no runtime quota policy

Gateway logs are appended while the process runs; the normal Windows launcher
rotates its primary log on a later startup, not continuously
(`app/cli/deepbridge_windows.py:78`). Multipart source/receipt files accumulate
(`app/conversations/transfer.py:66`, line 264), and evidence/project archives retain
their history. Free-space checks stop new work once a drive is low, but do not
provide a size budget or an earlier maintenance path. No disk-exhaustion incident
was observed during this audit.

**Fix/verification:** bounded runtime log rotation, storage accounting and an
explicit retention/export policy that preserves active and uncertain receipts and
does not silently delete research evidence. Exercise low-space and failed-write
cases on both Windows and WSL volumes.

### S16 — Release validation gap — No real multi-hour recovery soak result

The 120-turn Python test uses fake workers
(`tests/unit/test_long_session_reliability.py:57`); the 300-turn JavaScript test
uses synthetic streams (`tests/hybrid_transport.test.mjs:110`). These are valuable
functional regressions and do not measure hours of browser, relay and database
lifetime under combined faults.

**Required verification:** after S01–S15, run a sustained isolated fixture through
the real Harness transport, WSL relay, gateway and Chromium. Inject slow/offline
loads, browser/peer crashes, client cancellation, malformed output, interrupted
multipart, restart and storage failure. Track deadlines, unique dispatch IDs,
receipt/checkpoint correctness, task/handle counts, browser processes, RSS and disk
growth. Add a separately authorized live-provider sample without deliberately
disrupting an active target audit or bypassing verification/rate controls.

## Repair sequencing

**S01–S05 are active; S06–S15 are implemented and regression-verified in staging.**
S16 remains the release gate. The 26-cycle, 13-fault smoke passed; the measured
two-hour test has not yet passed. One sustained attempt stopped at cycle 125
after about 36 minutes without a runner completion receipt. Captured turns and
resource samples remained within limits, but discarded child output prevented
a definitive exit diagnosis. The fixture now captures child output and exit codes.
Do not count this incomplete run as a stability pass.

Follow-on features 2, 3 and 4 are implemented in a separate isolated candidate.
Combined checks verify 445 unit tests, 159 Chromium tests and 56 JavaScript tests.
The installed Harness completed 35 synthetic requests and 33 real file reads.
Its recovery notices persisted in the UI and were excluded from model prompts.
No new source from this pass has been activated into production. Retain the
no-uncertain-replay, original-evidence and separate-profile guarantees at release.


### S17 — Confirmed during sustained validation — Closed observer retains detached rows

A real Chromium WeakRef/HeapProfiler check demonstrated that a removed historical
user node survived collection after `ResponseObserver.close()`. The observer held
a strong element-to-full-text Map; its closed global object and completion closure
could retain detached history until a later observer replacement.

The candidate stores only weak membership for rows already equal to the current
prompt and a separate prior-row boolean. Close disconnects observers, clears warning
references and releases current DOM anchors. The new collection regression passes;
39 affected browser/restart/transfer cases passed. A full browser rerun is pending.

The 76-minute S16 attempt also exceeded browser RSS. A separate probe without any
gateway observer used about 1.4 GiB rendering a 12.5 MiB fully mounted history;
the equivalent viewport used about 591 MiB. The fake provider now retains complete
server history while mounting/serving a bounded native tail. Limits were not raised,
and failing samples are saved before validation. A fresh two-hour result is still
required; the failed attempt is not a release pass.

## Sustained monitor correction — 2026-10-25

The 45-minute candidate attempt stopped on 14 reported orphan descendants. It
did not save their identities, so the observation cannot establish 14 real
browser leaks. The tracker followed creator PIDs without validating creation
order: Windows PID reuse can attach older unrelated processes to a new gateway.
A deterministic regression reproduced this defect before repair. The tracker now
checks parent/child creation order, checks process identity on every generation
and saves bounded orphan metadata. The real-orphan gate is unchanged and tested.
No remaining fixture-profile browser was found after controlled shutdown. The
failed attempt is preserved and is not counted as an S16 pass.

## S18 — Read-only preflight transport recovery

An 82-minute real-stack candidate run stopped on a single context-preflight
connection failure after an injected browser crash. No resource or ownership
gate failed. This boundary measures admission and cannot submit prompts or tools.
The candidate retries its network/read failures and transient 502/503/504 at
most three times under the original ten-second deadline, with abortable backoff
and visible recovery metadata. Auth/challenge, validation, rate and storage
failures are not retried. Deterministic regressions and the installed Harness
recover an actual dropped connection and 503 with no duplicate tool dispatch.
The two-hour gate remains incomplete and production has not been reloaded.

## Final sustained gate — 2026-10-26

The final unchanged candidate passed 7,211.797 seconds of installed Harness
execution: 406 cycles, 282 successful cycles, 124 expected blocked/cancelled
cycles, 35 auxiliary agents and 282 real reads. Each fault scenario ran 31–32
times. Resource and ownership limits remained unchanged; no gate failed and
no owned processes or idle request owners leaked. The final 84-minute control
503 did not recur after 50 focused cold restarts and this complete run. Its
cause remains unproven; preserve the failed report rather than calling it fixed.
Report: `.data/stability-features-soak.json`. The exact tested application/plugin
source is activated. Live restart continuity and separate search-chat reuse passed.
Earlier pending statements above record the state at each historical attempt.
