# Validation status — 2026-10-28

## DeepBridge Harness identity

The owned branding plugin passed **107 JavaScript checks**, **44 launcher/update
Python tests**, Ruff lint/format checks, a dedicated installed-SDK branding test,
and the full native Settings/cleanup workflow. The branding test verified the
matching bridge drawing in sidebar and welcome screen, branded browser-title
suffix and favicon, welcome typography, Trajectory switching, current-mode
selector interaction and all six custom Settings sections. It recorded zero
page errors and zero model requests.

README screenshots come from real native rendering with synthetic chats and a
disposable workspace. Installed SDK code, API/package identifiers, user messages,
archived evidence and provider origins were not rewritten. The official brand
occupant is disabled only in the owned runtime overlay; native conversation and
composer occupants remain registered. See [UPSTREAM.md](UPSTREAM.md).

## Approved Settings redesign

The six DeepBridge-owned sections share the approved visual direction through
`harness/operations/ui.mjs` and the embedded `styles.mjs` source. The change
passed **105 JavaScript regressions**, **44 launcher/update Python tests**, Ruff
lint/format checks and the complete disposable installed-SDK browser workflow.
The browser verified styled controls, cleanup search with retained selection,
explicit confirmations, all existing action workflows, both native themes, and
all six sections at a narrow viewport with no horizontal overflow or page errors.
Cleanup retained the same native process and showed no reconnect indicator.

Desktop, review, narrow and light-theme captures are local validation artifacts;
they contain only synthetic fixture data. They are excluded from releases.
The shared style source is included in immutable release staging, so rebuilding
or installing another PC does not depend on a local preview image or external
stylesheet. Built-in Harness sections keep their original presentation.

## Seamless chat deletion follow-up

The follow-up passed **73 focused Python regressions**, **105 JavaScript tests**,
ten installed-SDK recovery-persistence checks and the native lifecycle contract
check. The complete disposable installed-SDK browser workflow passed with
`native_process_preserved: true`, `no_reconnecting_during_deletion: true`,
zero page errors and zero model requests. It deleted selected chats across two
projects, including owned subagents and referenced context; retained project
files and kept output; and resumed an independent seeded fork after deletion.
Lost cleanup responses were reconciled without resubmission. Other Settings
controls were also exercised against their synthetic gateway fixtures.

The lifecycle check verifies setup-race refusal, creation/resume admission,
ordered per-session disposal, failure retention, unrelated-owner preservation,
workspace index removal and refusal of late retired-cache writes. The worker
uses the admitted runtime's copied Python executor. Interrupted live requests
are inspected rather than replayed. Legacy restart receipts remain compatible.
An update-relay regression verifies restoration of an unavailable owned relay
before reading saved preferences, without replaying login or target actions.

```text
node scripts/check_cleanup_lifecycle.mjs /absolute/path/to/dsh/lib/bin.js
node scripts/check_recovery_persistence.mjs /absolute/path/to/dsh/lib/bin.js
python scripts/check_chat_cleanup_ui.py
```

The full Python-suite counts below belong to the earlier baseline; they are not
a new full-suite run for this follow-up. No real user chat was deleted by these checks.

## Current feature and button verification

Final verification passed **824 Python tests** in two isolated groups: **392**
in 378.08 seconds and **432** in 501.67 seconds. Two remote integration tests
were excluded. The final code also passed **97 JavaScript checks**, the **25
cleanup Python regressions**, **28 update/recovery/transport regressions**, and
the complete installed-SDK browser check. Ruff lint,
formatting and whitespace checks passed. The installed SDK discovered **122
skills**, loaded ten sampled entrypoints and observed file changes without restart.

The installed-SDK browser check exercised the following controls with disposable
data, zero page errors and zero model requests:

| Feature | Verified controls and behavior |
|---|---|
| 1. Activity | Activity tab, actual parent/child lineage, owned child job, worker display; running child work blocks cleanup and update admission. Trace correlation, queues and long turns also have regression coverage. |
| 2. Updates | Stage and validate, Activate when idle, Cancel pending update; immutable staging and child-job idle fence. Reload/rollback, changed-source refusal and storage failures have separate regression coverage. |
| 3. Recovery | Show provider login window, Inspect chat, Inspect receipt, confirmed-GET recheck and target-login confirmation. Uncertain receipts offer no recheck; confirmed GET requires explicit selection and dispatches once. |
| 4. Skills | Evaluate, Promote, disabled Available state, Previous/Next pagination, native discovery and version matching. Promotion is disabled before successful evaluation. |
| 5. Shared budgets | Save shared limits, Refresh policy, target switching and placeholder selection. Separate real Chromium tests enforce shared limits across account callers and charge reservations/overruns. |
| 6. Retest/reports | Compare evidence, Save reviewed outcome, Prepare redacted bundle, Download reviewed bundle, Clear selection and Capture checkpoint. Downloaded JSON excludes supplied credentials; checkpoint invalidates old context. |
| 7. Offline rehearsal | Create, inspect, reviewed run and remove for malformed response, disconnect, delayed reply and browser race. Corrupt fixtures cannot run and have a bounded removal preview. |
| Chat cleanup | Preview, Refresh, Back, explicit delete/cache confirmations, manual status inspection and Done. Delete spans two projects, removes referenced context and owned subagents, and keeps project files/unselected chats. A seeded independent fork resumes after parent deletion. Lost replies never repeat deletion. |

Live postflight verified all six Settings sections after a coordinated update:
native plugins, gateway and disk fingerprints matched, with completion recorded
and no queued update. All four offline rehearsal classes passed through the live
gateway; only the check's own example fixtures were created and removed.
Live chat cleanup was previewed without committing deletion of user chats.
Configuration and continuity hashes remained unchanged.

This live activation exposed a Windows helper working-directory defect: updates
launched from another project read that project's relative configuration/key
paths. A disposable regression first reproduced the failure, then passed after
anchoring the helper to its installation directory. Live activation from the
existing separate project subsequently completed and verified both services.

Conditional recovery operations use synthetic scoped receipts/login flows; no real
target action or authentication claim is inferred from the UI test. Service tests
cover receipt fingerprints, changed-login rejection, scope enforcement, evidence
integrity and the four replay classes with unmatched HTTP/WebSocket blocking.
Private chats are never deletion-test fixtures. These results describe exercised
workflows, not arbitrary future SDK, operating-system or provider changes.

Browser tests require `PLAYWRIGHT_BROWSERS_PATH` to point to the configured
installation's `.data/browsers`. An initial repeat omitted this environment
setting and could not launch Chromium; that run is not a release pass. Use the
installed browser cache rather than downloading a separate browser to mask it.

From the Windows checkout that ran setup with development dependencies:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.data\browsers'
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe scripts/check_chat_cleanup_ui.py
```

The remaining checks use the supported Node runtime in WSL and managed Python:

```text
python -m pytest -q
node --test tests/*.test.mjs
python scripts/check_chat_cleanup_ui.py
node scripts/check_skills_native.mjs /absolute/path/to/dsh
python -m ruff check .
python -m ruff format --check .
```

The records below document earlier validation and its original limitations.

## 0.7.1 audited stability repairs

All 18 audit findings have targeted repairs and regressions, described in
[RELEASE_NOTES.md](RELEASE_NOTES.md). The first complete release run exposed one
obsolete positional overlay assertion; provider lookup now checks semantic IDs,
and all 39 adjacent skill/launcher/checker cases passed after that correction.
The complete final suite passed **821 tests**, with two remote integration tests
deselected, in **711.30 seconds**. No failing case remained in that run.

All **92 JavaScript tests** pass. Repository Ruff lint and formatting pass.
Ten actual pinned-SDK persistence cases pass for plain/compressed logs, empty
sessions, malformed notices, new ignorable records and unrelated unknown-event
refusal. A read-only check of the user's affected stored chat restored 45 events
and three recovery notices without changing the original log's file hash.

The expanded native Settings fixture passed with zero page errors or model
requests. It deliberately lost accepted delete/cache cleanup responses, rejected
the initial archive listing, failed Recovery independently from Activity, selected
and reselected the budget placeholder, recovered Retest/Rehearsal polls, redacted
quoted JSON credentials, retired a corrupt fixture, downloaded a reviewed report
and checked narrow layout. Original-project/output preservation checks passed.
A separate native conversation fixture rendered four notices and survived reload.

The managed 0.7.1 activation completed with matching native/gateway fingerprint
`81224007117db03efbd6b8e72ccbd486c1ab505052b6dda7accd6d1648d71b36`.
Read-only live verification showed **22 archived chats available**, readable
Recovery, all six owned Settings sections and zero page errors. All **122 skills**
remained available with the seven promoted versions unchanged and no blocked
promotion transaction. Fingerprinted configuration and continuity files remained
unchanged. No real archived chat was deleted to validate the release.

The normal and adversarial checks use disposable data and local services.
Storage-failure, NTFS-junction, process-exit and long-turn regressions exercise
the audited failures without changing original private evidence. These results
do not claim that arbitrary future failures or provider changes are impossible.

## Native Settings and remaining operations features

Activity, updates, recovery and chat cleanup now live inside native Settings,
alongside skill readiness/evaluation, shared target budgets, retest/reporting and
offline failure rehearsal. Seven bundled web candidates include pinned local
positive/negative labs and require version-bound evaluation before promotion.

The full local Python suite passed **794 tests**, with two remote tests deselected,
in 704 seconds. After final input-equivalence and target-draft corrections, the
affected budget/retest/rehearsal suite passed **26 tests**. All **78 JavaScript
tests** passed. Repository Ruff lint and formatting checks passed.

The actual installed SDK browser fixture verified native Settings navigation,
skill evaluation/promotion, shared policy saving, reviewed redacted report download,
local fixture controls, update staging/cancellation, receipt inspection and chat
cleanup with zero page errors or model requests. This fixture uses synthetic
gateway services. Separate real Chromium tests passed all four offline HAR cases,
including unmatched HTTP and WebSocket blocking and zero hits to a loopback server.
Evidence tests cover identity proof, incomplete observations, integrity tampering,
stale contexts, review conflicts and expired export previews. Budget tests cover
concurrent callers, account isolation, restart charging and reservation overruns.

These checks certify the exercised local workflows. Sanitized rehearsals are
structural failure-class reproductions and do not establish that a live incident
is fixed. Fresh operating-system installation and provider availability on another
computer remain outside these tests. See [OPERATIONS.md](OPERATIONS.md).

## Clean repository and complete installation source

The publishing checkout contains DeepBridge plus all owned Harness plugins,
custom preset composition, bundled skills/references, templates and dependency
constraints. Runtime state, credentials, local reports and caches are excluded.
Fresh-PC setup and dependency/code-update procedures are in [INSTALL.md](INSTALL.md).

The clean checkout passed 77 JavaScript tests, Ruff lint/format checks, local
documentation-link checks and the real installed-SDK browser fixture. That fixture
verified Operations activity, update staging/cancellation, recovery receipt
inspection and confirmed archived-chat cleanup, with zero page errors or model
requests. The browser check discovers its WSL runtime instead of assuming the
development machine's username or source path.

The full Python run passed 758 cases and exposed one test-isolation failure:
skill fixtures beneath a real Git checkout discovered the enclosing project root.
The fixtures now establish their own disposable project boundary. The affected
67-case skill/import maintenance suite passed after that correction. Two remote
integration tests remain opt-in. No repeated full-run result is claimed here.

This validates source and local/installed-SDK fixtures, not a fresh operating
system installation or provider availability on every destination computer.

## Prompt and reasoning integrity

- Four sequential improvements implemented and loaded: verified thinking/prompt
  delivery, exact context/evidence restoration, explicit extraction limits and
  exact ranged reads, and repeatable local/native/live quality benchmarks.
- Default `CONTEXT_POLICY=verbatim` refuses overflow before model dispatch instead
  of replacing active evidence. Existing compacted originals and active manifest
  or checkpoint citations are restored exactly. Missing/corrupt evidence fails.
- Final non-browser suite: **526 passed**, 173 deselected, in 88.17 seconds.
  Full local browser run: **171 passed** in 580.87 seconds. After adding a typed
  toggle-failure case and no-tool multipart case, **11 focused final browser cases
  passed**. The full browser suite was not rerun after those final additions.
- All **70 JavaScript cases** passed. Actual installed Harness checks passed exact
  source retrieval/manifest restoration in five synthetic model requests, strict
  capacity failure with zero model requests/handoffs, and the eight-request native
  skill workflow. Explicit archive compatibility passed five handoffs and restart
  resumption; it is not the default policy. Dependencies were not modified.
- `deepbridge --reasoning-benchmark` passed its Python/Chromium cases, native
  integrity/capacity scenarios and exact-source/restoration JavaScript tests.
- A synthetic live-model probe first exposed an unwanted tool-response wrapper
  on no-tool multipart/continuation requests. That transport defect was repaired,
  regression-tested and loaded. A second run returned correct evidence IDs but
  failed unspecified decision-label/missing-value conventions; it is not counted
  as a reasoning pass. The benchmark now declares exact enum and array types.
- All **three final live synthetic cases passed**: long middle-position evidence,
  reordered policies and missing current evidence. Decisions, citations, response
  schema and missing-value declaration matched. Visible reasoning was captured.
  Nine logical live benchmark cases were submitted across the three attempts;
  multipart receipt exchanges are additional transport turns. No external target
  assessment or target-tool action was performed by those probes.
- Final lint and format checks passed. Gateway and Harness were gracefully
  reloaded after checking owned processes and idleness. Four profile IDs/scopes,
  application policies and preferences were restored; audit record counts stayed
  unchanged. Six managed memory-module files matched source.
- Validation details are `.data/reasoning-integrity-validation.json` (local only).
  See `REASONING_INTEGRITY.md` for policy, tools and commands. These finite checks
  do not establish unlimited context, preserved internal model state, absence of
  hallucinations or future provider availability.

## 0.7.0 — Persistent deep web audit engine

- Implemented eight connected stages: durable orchestration, bounded cited recon,
  application/API mapping, feature-based skill selection, owned-account workflow
  testing, independent finding verification, discovered-map coverage and local
  benchmarks. Ownership/contracts are documented in `WEB_AUDIT.md`.
- Added six web-only guides (115 native skills total) and 15 declarative recipe
  packs. JSON extensions cannot introduce executable runners. Native skills remain
  on-demand; complex context-dependent procedures use the actual model/tools.
- Final full non-browser suite: **516 passed**, **169 deselected**, in 83.72 seconds.
  Targeted browser validation:
  **35 existing auth/isolation/recovery/SPA cases plus six new benchmark cases**.
  The prior 0.6.0 full browser suite remains historical, not a fresh full 169-case run.
  All **65 JavaScript cases**, Ruff lint and formatting passed.
- The actual installed Harness loaded/invoked `web_audit` and its orchestration
  guide in a three-request synthetic-model loop. The existing eight-request native
  skill/read loop also passed. Both used zero website/target requests and zero
  stderr output. All six new guides passed the skill-creator checker via WSL.
- The public `deepbridge --audit-benchmark` command ran all six real local-browser
  scenarios: secure, vulnerable, public object, misleading shell, transient leak,
  and closed-tab recovery. The vulnerable/recovery cases each produced the expected
  two verified findings. All other cases produced zero verified findings; no false
  positives or expected misses. Explicit guided coverage gaps remained visible.
  A final vulnerable-case rerun also passed after legacy-check preservation fixes.
- Fault/quality checks cover restart leases, CAS conflicts, scope changes, budgets,
  persisted pacing, duplicate discovery, same-account rejection, source provenance,
  cancellation/uncertain receipts, shared search continuity, bounded plan output,
  incomplete captures, queue capacity, rendered-page HTTP fallback gaps and original custom checks/hypotheses.
- Explicit fresh-run archiving keeps prior evidence and findings while refusing
  unresolved running or uncertain work; all nine focused lifecycle/API/coverage
  regressions passed. The six browser benchmarks and 65 JavaScript tests were
  rerun on the final source, together with installed-SDK audit/skill checks.
  An initial restricted-sandbox async test run stalled and was stopped; the
  normal Windows runtime completed the focused and full suites successfully.
- Activated the owned gateway and Harness with the original browser/preferences;
  all four target IDs/scopes were restored. The extra Node process previously
  mistaken for a background task was confirmed to be the compatibility launcher.
  Provider readiness returned HTTP 200 without requiring another login challenge.
  Live workflow routes were inspected without starting audits on user targets.
  The final fresh-run change was then loaded through a graceful idle-gateway
  reload. All four profile IDs, scopes, application policies and preferences
  matched their saved values; existing audit-record counts were unchanged.
  An invalid fresh-run flag was rejected before any audit was started, confirming
  that the new code was loaded. Harness chats remained running through this reload.
- Search/dork queries use the existing cited website-search backend, not a claim
  of direct Google indexing or newly installed DNS/archive scanners. Budgets count
  explicit runner operations; browser subresources remain under target policy.
  No new live target assessment, provider prompt, account-policy workaround or
  sustained multi-hour soak was performed for this release. Controlled success
  does not establish exhaustive vulnerability coverage or indefinite uptime.

## 0.6.0 — Module maintenance and safe diagnostics

- All 12 maintenance areas have ownership, symptom triage, safe repair steps,
  focused regression commands and success criteria in `MAINTENANCE.md` and
  `maintenance/`. `AGENTS.md` directs future repairs to those owners.
- Added read-only `--doctor [N]`, `--manual N`, exclusive allowlisted support
  reports and Windows-runtime `--self-test N` accessible through the WSL command.
  Failed inspectors are isolated; one unreadable module does not hide the others.
- Reviewed schema-1 selector profiles and input overrides cover adapter,
  readiness, login and observer paths. Ambiguous inputs and unsafe answer
  selectors fail before Send. Diagnostics distinguish capture, access, transport,
  configuration, checkpoint and storage states without exporting page text.
- Final non-browser suite: **495 passed**. Browser validation: **163 passed**
  (161 in the full suite plus the two added route/deadline cases in final focused
  runs). All **62 JavaScript cases**, Ruff lint and formatting passed.
- The documented WSL self-test command dispatched to Windows and passed all 56
  tool-contract cases. Final module-1 self-test with common safety checks passed
  38 cases. Module manuals and report-exclusive creation were exercised directly.
- A concurrent run exposed an existing 0.8-second fixture deadline that included
  browser preparation. The test now measures the post-Send cap independently;
  a separate injected-clock case verifies an exhausted absolute request budget
  adds no grace or replay. Production timeouts were not relaxed.
- New authenticated diagnostics routes passed a disposable Chromium/ASGI check:
  unauthorized callers rejected, injected text/status fields stripped, zero
  prompts sent. Loopback redirects cannot forward the local bearer key.
- Read-only checks against the existing WSL stack found the gateway ready, pinned
  Harness compatible, continuity checkpoints available and all 109 skill bundles
  valid. An active Harness background job was preserved. New gateway diagnostic
  fields require its next safe restart; CLI/manuals work immediately.
- No new provider prompt, account/CAPTCHA workaround or live target test was run
  for this maintenance change. Historical live and two-hour soak evidence below
  is not a fresh soak of 0.6.0. Finite regressions cannot guarantee indefinite
  uptime, future provider UI compatibility, or provider account acceptance.

## 0.5.2 — Additional reviewed skill sources and checkout removal

- Added 22 curated guides: 12 from Trail of Bits, nine from UnboundCompute and
  one from Cloudflare. Total: 109 skills, including 105 imported modules and the
  four Harness web guides. Source selections, commit pins and license notices
  are retained; importing guides does not install scanners, sandboxes or plugins.
- All 109 passed skill-creator and installed Harness parser validation. Native
  discovery resolved every imported name, loaded ten representative guides and
  passed watcher/body-refresh checks. All 53 focused importer/CLI/launcher tests,
  62 JavaScript cases, lint/format and dependency checks passed.
- Verified original source bytes, resources, licenses and retained reports, then
  deleted the three new checkouts and the supplied Claude-BugHunter checkout.
  The resulting library still passed validation. An actual installed-Harness
  offline eight-request loop then loaded guides from every new source, an original
  guide, a retained source part and a project-local skill without those checkouts.
- Live synthetic selection checks after removal passed: reverse engineering
  made zero skill calls and did not load the web workflow; fictional web-audit
  planning made six skill calls and loaded it. Both made zero target/search calls.
  These finite cases do not prove every future selection or technical finding.
- Source-audit and web activation remain separate. Unavailable tools and required
  execution isolation are explicit gaps; upstream delegation/install recipes are
  reference material and do not grant additional permission.
- Existing background jobs were preserved. The library was published through
  validated atomic bundle updates and native filesystem discovery, without
  restarting Harness or its authenticated browser. Invalid update preflight
  leaves the active library untouched; user files are preserved.

## 0.5.1 — Modular, domain-scoped testing skills

- 83 locally supplied Claude-BugHunter modules were imported with licenses,
  attribution and exact-byte source receipts; four Harness web guides were added.
  All 87 passed skill-creator validation and the actual installed SDK parser.
- Forty-seven focused skill/CLI/launcher cases passed; all 62 JavaScript cases,
  Ruff checks/formatting and dependency checks passed.
- Native SDK discovery loaded seven representative guides, detected a new bundle
  and read its edited body without a restart, with zero metadata warnings.
- Installed Harness completed an offline five-request loop: native catalog,
  web guide, IDOR adapter, exact source file and a project-local skill. No target
  or website was contacted by that offline check. Its initial failed attempts
  exposed a malformed YAML description and a test-only duplicate skill-tool mount;
  both were corrected before the passing run. The normal Web app already scopes
  skill tooling to the active preset.
- Live ordinary-provider checks used only synthetic tasks: standalone reverse
  engineering made zero skill calls and did not load the web workflow; fictional
  web-audit planning made five skill calls and loaded the web guide. Both made
  zero target or search calls. These checks exercise model selection, not a proof
  of behavior for every future ambiguous prompt or every vulnerability class.
- Imported historical techniques, report counts and citations are reference
  claims, not independently revalidated target findings. The skill does not add
  arbitrary browser/protocol capabilities or change target authorization.

The two-hour gate below belongs to release 0.5.0. It has not been relabelled as
a new sustained run of the skill integration. See SKILLS.md for extension and
activation boundaries.

## 0.5.0 — Stability release

Release 0.5.0 is activated. S01–S15, S17/S18 and follow-on features 2–4
are loaded in the Windows gateway and installed Harness. S16 passed the measured
two-hour gate. Ordinary live checks passed after activation: a gateway restart
preserved one native working chat and delivered only the new continuation; two
searches reused a separate native chat with three observed sources each and no
multipart history replay. Seventeen managed plugin files matched source.
Historical sections below describe earlier releases and failed attempts.

- 454 unit cases verified, all 160 Chromium cases after S17, and all 62 JavaScript cases
  passed. Ruff checks and formatting passed for changed application code.
- Installed Harness: 35 synthetic requests, 33 real file reads, and one recovery
  notice persisted without entering model messages. Reasoning-only and truncated
  streams each failed explicitly with zero tools.
- Installed Harness search: two independent sessions each completed two searches
  using one owner per session; cross-session owners differed. Six synthetic model
  requests and four search requests, with valid replayable citation results.
- Installed Harness UI: four distinct recovery rows survived reload; zero page
  errors. Coverage includes the maximum multipart/activation counters, and a
  protocol regression verifies every currently emitted gateway progress reason.
- Real Chromium target identities: account A 200, B 403, admin 200, anonymous 401;
  credentials redacted while business IDs remain intact. Lost A recovers its own
  profile without changing B. Cross-account evidence retrieval is refused. Closing,
  reopening and manager restart preserve each profile. Identity metadata failure
  refuses a browser launch with no reserved-profile or cleanup-owner leak.
- The current sustained run uses only synthetic local pages through the actual
  Windows gateway, WSL relay, installed Harness and Chromium. Source hashes,
  receipt integrity, owned processes, task/handle counts, RSS and storage are
  recorded. Short and interrupted attempts do not count as an S16 pass.

A sustained attempt failed its browser memory gate at about 76 minutes. A real
closed-observer detached-row retention defect was reproduced and repaired. A
separate large-page rendering probe established excessive fixture layout cost
without an observer; the provider fixture now preserves full server history while
serving and mounting a bounded native tail. Resource thresholds are unchanged.
A subsequent 45-minute attempt failed the process-ownership gate. The monitor
had a reproduced Windows parent-PID reuse defect and lacked orphan identity
evidence. Creation-time ancestry validation and bounded identity metadata were
added; all 11 resource/viewport cases pass, including real-orphan rejection.
That run remains failed. An 82-minute attempt then exposed missing recovery for a dropped read-only
context preflight, with resource/ownership checks still within bounds. The repair
uses three bounded attempts within one original 10-second deadline; login,
challenge, rate, validation and storage failures retain their explicit meaning.
All 62 JavaScript cases passed. Installed Harness recovered a dropped connection
and 503 in each of three scenarios; valid workflow completed 35 requests and 33
reads, and invalid-output scenarios executed zero tools. Prompt/tool submissions
remain unreplayed. A later 84-minute attempt stopped on an unclassified private fixture-control
503. Fifty independent cold gateway/target restart comparisons then passed.
Control-operation and underlying-cause diagnostics were added; the failure remains
unreproduced and the attempt remains failed. That failed attempt preceded the final passing two-hour run and live checks below.

The final measured attempt passed: 406 cycles, 282 successful cycles and 124
expected blocked/cancelled cycles, 35 auxiliary agents, 282 real file reads and
7,211.797 seconds of installed-Harness execution. Each fault scenario ran 31 or
32 times. Peak measured browser RSS was 1,292 MiB, gateway RSS 185 MiB and Harness
RSS 223 MiB; no owned process or idle request owners leaked. Source fingerprint
was unchanged throughout. Transfer source hashes and receipt ordering passed,
with interrupted transfer evidence preserved. The saved report is
`.data/stability-features-soak.json`. The earlier unclassified fixture-control
503 did not recur; its cause remains unproven, and its failed report is retained.



## Universal application rendering, dependency discovery and API evidence

The authenticated shell was missing its application execution: the old policy
blocked CDN scripts/styles and captured before asynchronous application data
arrived. The renderer now presents the already fetched response as a native
document with its real URL and CSP, loads dependencies and observes bounded
fetch/XHR response bodies. It does not issue the document request twice.
`network_responses` is an exact paginated/searchable evidence view; omitted headers,
truncated bodies, response-count limits and unfinished rendering stay explicit.

Application mode discovers dependency origins from real browser traffic, with no
brand list or domain template. Native app/API operations can proceed without
per-action dialogs under the human-authorized policy. Explicit API URLs and CDN
bundle inspection are supported. Unknown direct tool origins and public-to-local
network discovery remain restricted. Sessions are isolated by target. Multi-host
cookie/storage state comes only from that target's dedicated human profile;
testing rotations, human refresh and revocation are covered by local checks.

The human explicitly approved application access for future declared targets.
The saved default is enabled. Both the trusted CLI and local administration API
manage it; the model tool cannot grant or change it. Per-target overrides persist
and take precedence. Documentation is in TARGET_AUDITS.md.

Validation completed:

- Full regression run: **435 Python tests passed**, two opt-in remote cases
  deselected, 533.81 seconds. The subsequently added multi-host cookie case and
  final affected suite passed separately: **61 browser/auth/recovery/evidence
  tests**, 163.36 seconds. This covers 436 unique Python cases across those runs.
- **44 JavaScript tests passed**; Ruff lint and formatting passed.
- A new target with empty CDN/API host lists loaded its unknown cross-origin
  bundle, executed its credentialed POST and XHR, hydrated an exact order marker,
  and exposed the actual API response. An unrelated new target inherited the
  default; explicit opt-out survived restart. Large API body limits, exact
  evidence paging, credential masking, cookie refresh/logout and no context
  accumulation were checked on disposable local fixtures.
- Installed Harness with generic discovery and forced browser loss passed:
  nine model requests, eight target calls, exactly one app POST, one simulated
  local human signal, preserved human document, zero stderr bytes, 46.55 seconds.
- The comprehensive real DeepSeek/Harness SPA workflow also passed: 16 target
  calls, exactly one app POST, forced browser loss and preserved human document,
  zero stderr bytes, 413.64 seconds. The final live generic saved-default run
  passed in **118.44 seconds** with **zero preset CDN/API origins**, four target
  tool calls, one app POST, forced browser loss and preserved human document;
  the model returned the exact unpredictable order marker. No stderr output.
- The previously blocked real Flipkart public bundle returned HTTP 200 through
  the service, 27,696 bytes of JavaScript, using anonymous access. No real account
  endpoint or write was used for that check. This verifies the reported CDN
  permission failure independently of the disposable SPA fixtures.
- The trusted default-setting CLI returned exit zero and the saved preference
  is true. Managed plugin hashes match the completed source.

Safe release report: `.data/validation-universal-application.json`; live evidence
summary: `.data/target-harness-live.json`; public bundle proof:
`.data/flipkart-bundle-access.json`. No private session values are in these reports.

These finite checks do not establish compatibility with every possible site or
unlimited uptime. Normal browser security, login/MFA, website verification and
server access controls remain real prerequisites. Local test account signals
were simulated only in disposable fixtures, never for real account verification.

## Native authenticated context isolation and automatic recovery

The previous implementation parked the human login page at `about:blank` and
replaced scoped native navigation with a bounded HTTP proxy. Redirect/resource
aborts could therefore produce Chromium `ERR_FAILED`; `on_target=false` could be
an artifact of deliberate parking. Login status also always reported
`authentication_verified=false` although no account verification had occurred.

The human browser now remains native and separate from model-controlled testing.
A temporary scoped Chromium context copies approved-origin cookies, localStorage,
sessionStorage and IndexedDB locally in memory. Authenticated fetches use native
Chromium; anonymous requests use a separate HTTP client. Test response cookies
cannot modify the human profile. Closed/crashed testing contexts rebuild before
dispatch. Human navigation failures restore the login document with bounded
handling of Chromium's asynchronous error-page commit and a cooldown. Captured
application scripts cannot continue making target requests between actions.
Unknown authentication is null/unverified; actual scoped account evidence is
required. Missing native header observations and opaque redirect bodies are
explicit evidence gaps. Uncertain requests, especially writes, are never replayed.

Audit tool descriptions now specify the exact reproduction oracle and snapshot /
coverage shapes. Validation refusals preserve the service reason and return the
contract plus correction steps, without fabricating check IDs or weakening gates.

Final validation:

- **431 Python tests passed**, two opt-in remote tests deselected, 442.89 seconds.
- **43 JavaScript tests passed**; Ruff lint and formatting checks passed.
- All **49 target browser/workflow/recovery checks passed**, including 24 successive
  identity comparisons with five injected testing-context losses. The human
  document persisted and live contexts stayed at two rather than accumulating.
- The installed offline Harness passed nine model requests/eight tool calls with
  one forced browser shutdown and the human login document preserved (34.35 seconds).
- The real verified DeepSeek → installed WSL Harness → local Windows service →
  Chromium workflow passed with one forced browser shutdown, 21 target tool calls,
  one simulated human signal for the disposable local account, preserved human
  document, isolated 401/200 identities, rich evidence and exact marker retrieval
  (232.36 seconds, zero stderr bytes). Gateway counters recorded 16 successful
  model requests and zero failures; recent turns reused the same native chat.
- The running gateway is ready with one available worker; managed Harness is
  running and plugin hashes match. The original target reopened with its exact
  profile/scope and human readiness prerequisite.

Safe reports: `.data/validation-auth-context-isolation.json`,
`.data/target-harness-live.json`, `.data/target-harness-offline.json`, and
`.data/auth-release-runtime.json`. Live validation used a disposable local target,
not the real Flipkart account. No private credential values are in these reports.
These checks establish the tested recovery behavior, not unlimited uptime or
universal portability of device-bound authentication. Normal login/MFA and
website verification remain human-owned.

## Automatic target recovery and delta-only working chats

The reported anonymous GET was blocked solely because the target tab was closed,
before HTTP dispatch. Anonymous scoped GETs now work independently of both the
tab and browser context, including the exact supplied query shape against a
disposable local server. Browser-dependent operations adopt surviving suitable
tabs, reopen tabs in the same authenticated context, or restore the same scoped
persistent profile. Rebuilding the profile invalidates old proposals/auth-header
state and automatically opens the current human readiness flow. Pending login
waits recover a lost tab or receive a replacement wait locator without another
model turn. Failed launches have bounded deadlines and a cooldown; completed or
uncertain target actions are not replayed.

The ACK-loop trace showed several successful turns repeatedly submitting
578,941–590,373 characters as 13 parts after virtual transcript checks exposed
only six rows. Working chats now verify the owned completed native pair and API
history/answer anchor. They receive only exact new messages/results and novel
working-context updates, even across compaction. Large new evidence first uses
one completely checked editor entry, with splitting only after a known native
input limit. An unverifiable continuation seeds a replacement chat instead of
repeatedly injecting the full dossier into the old chat.

The clean full suite passed 422 Python tests (two remote opt-in tests deselected)
in 383.00 seconds. The later-added pending-profile login-wait case passed separately;
all ten target recovery cases, the quoted-length regression and both exhaustion
checks also passed against the final source. All 42 JavaScript checks and Ruff
lint/format checks passed. Local browser cases cover tab/process loss, concurrent
repair, pending human waits, pre-dispatch closure, failed launch cooldown, exact
scope retention, proposal revocation, no write replay, virtual-scan failure,
compacted API overlap and restored native documents.

Installed WSL Harness → Windows target service/Chromium passed with a forced
browser-process closure immediately after registration: the anonymous baseline
still completed, then the scoped profile/login flow recovered, comparison returned
anonymous 401/authenticated 200 and exact tail evidence was retrieved. This used
one simulated human readiness signal for a disposable local account, nine model
turns and eight target calls, completing in 21.82 seconds.

After ordinary human DeepSeek verification, the live three-turn synthetic check
staged the initial 71,716-character source once in two parts. Its approximately
83,000-character NEW evidence update then completed in one message with no ACK
transfer, and the third small turn reused the same chat too. All six random facts
were exact on every turn. The run completed in 38.21 seconds; its two continuation
calls took 8.05 and 6.03 seconds. The gateway and managed plugin were reloaded and
the original target scope/profile restored. See
`.data/validation-self-recovery-and-delta.json` for safe aggregate results.

## Direct login-opening requests

The reported Flipkart failure was a local declaration parser refusal, incorrectly
classified as `target_transport_unavailable` (503). The Windows service was running;
Linux Chromium process discovery did not diagnose that service. Direct human
opening requests now accept an explicit host without requiring a testing verb.
The reviewed Flipkart name maps only to `https://www.flipkart.com`, with no
inferred hosts for other brands. Local refusals return
`target_authorization_required` (403) and explain the actual prerequisite.
All 42 JavaScript checks passed, including quoted/agent provenance rejection,
wrong-origin aliases, multiple targets and explicit revocation. The managed
Harness plugin was reloaded while preserving the Windows target browser.
The requested Flipkart login URL was opened for human login; no target testing
or credential submission was performed. Safe confirmation is in
`.data/flipkart-login-opening-validation.json`.

## Response observation, multipart receipts and automatic target login

Historical logs contained 34 timeout failures in the first 2,138 completed request
records inspected: 28 first-content timeouts, four idle timeouts, one worker-acquire
timeout and one prompt-fill timeout. Several first-content records showed an
existing user anchor but no associated response after native virtual rows changed.
The logs do not establish the cause of every historical timeout. Two specific
row-reuse failures were independently reproduced in Chromium before the fix:
the old user node became the current prompt, or a connected current anchor was
recycled for an older message. Both prevented response capture.

The observer now revalidates exact prompt association, survives body replacement,
and pulls its existing cumulative snapshot when callback delivery fails. Pulls
are bounded and deduplicated by run/sequence. Neither busy controls nor unchanged
snapshots extend a stalled request. An actual stall still expires with its phase
and uncertain-delivery explanation, without resending the prompt.

Multipart guards now retain observed completed receipt proof when the website
collapses the source row, while requiring the exact latest native ACK and chat.
They no longer scan the entire transcript between every part. Proven pre-Send
activation failures can reconstruct once; uncertain activation cannot replay.
Multipart rebases also replace the old transcript signature instead of comparing
our own newly ingested messages against the pre-transfer history.

After ordinary human website verification, the live check seeded a native lane,
rebased 392,476 original characters through nine acknowledged parts, and recovered
all six random objective/completed/finding/counterevidence/decision/pending facts
exactly. The next request updated one fact and returned all six current values
using incremental reuse, with no second transfer. The run took 112.60 seconds;
the small continuation took 6.69 seconds. This demonstrates observed continuity,
not perfect recall for arbitrary evidence or an expanded native context window.

Authenticated Harness reads, comparisons, page captures and proposals now trigger
the human login prerequisite automatically. The installed offline Harness check
passed without an explicit model `login` call: it opened the disposable profile,
observed anonymous 401, triggered the login/Resume wait through `compare`, then
received authenticated 200 and anonymous 401. It also captured rich page evidence,
explicitly enlarged a truncated capture, and retrieved an exact random marker
beyond its preview. The nine model turns and eight tool calls completed in 19.50
seconds. The human signal was simulated only for this disposable local account.

The stricter association checks exposed a test-fixture error: its Edit→Send left
the old textarea mounted instead of showing the submitted user message. The
fixture now matches that native transition; all ten rejection-browser checks
passed with exact prompt association retained.

The final clean suite passed 410 Python checks (two remote opt-in tests deselected)
in 353.60 seconds, all 41 JavaScript checks, and Ruff lint/format checks. Browser
coverage includes recycled rows, lost anchors, body replacement, lost or hanging
callbacks, virtual viewport recovery, genuine stalls, sequence deduplication,
collapsed transfer sources, bad ACKs and pre-Send activation reconstruction.

The live DeepSeek → installed WSL Harness → Windows target service/browser workflow
also passed in 189.34 seconds with ten target tool calls and one simulated human
login/Resume signal. It captured the anonymous baseline, authenticated comparison,
rich page evidence, explicitly enlarged a truncated capture and retrieved the exact
random tail marker. No external target or real account was tested by this fixture.

Safe reports: `.data/context-transfer-live.json`,
`.data/target-harness-offline.json`, `.data/target-harness-live.json` and
`.data/validation-observer-recovery.json`. The original target scope and persistent
profile were restored after the idle reload. Real target login and MFA remain
human actions. These finite checks do not guarantee hours of upstream availability.

## Release 0.4.10: complete prompt entry and bounded recovery before Send

The two reported failures both occurred at `submission_stage=fill`, before Send.
The first raised Playwright `TargetClosedError`; the next raised
`prompt_fill_timeout`. The log establishes that the browser page closed during
the first attempt, but does not establish whether that was a renderer crash,
external closure, or another browser failure. Readiness later reported a logged-in
available worker. These were prompt-entry failures, not a failed Harness command.

Large textarea prompts now use the public textarea's native value setter and
normal input event, avoiding Chromium's large keyboard-insertion path. Both
small and large entries are checked after the editor processes its event. A
clipped or rewritten value fails before Send. The browser's standard textarea
line-ending normalization is accepted; project text is not summarized or clipped.

A known entry failure can reload the same page once before submission, restore
the selected Search/DeepThink mode, and fill again within the original request
deadline. History is reverified before Send on a reused conversation. This
recovery never applies to a submitted or uncertain request. A closed page before
Send now returns the specific `browser_unavailable` error rather than a generic
browser-interaction message. Safe failure telemetry includes prompt character
and byte counts, without logging prompt text.

Local affected checks passed: 64 unique unit/API/context/recovery checks and
nine Chromium prompt-entry checks. Two temporary-directory fixture failures in
the sandbox were rerun outside it and passed. Chromium checks cover complete
Unicode text and final markers, one input event, rewritten editor values,
fill-before-observe ordering, timeout phases, recovery retaining the chat URL
and Search selection, and persistent failure stopping after one reload without
Send. Ruff lint and formatting checks passed.

After normal manual website verification, the live synthetic prompt-entry check
passed with 450,280 original prompt characters (450,287 after serialization).
Complete entry through Send took 3.14 seconds; the correct exact-marker answer
returned in 12.25 seconds end to end. No entry retry was needed.

The real Windows API → WSL relay → installed Harness workflow passed in
63.9 seconds, reading 124,980 characters across six parallel source reads,
writing and checking its exact marker artifact, showing three progress notes,
and returning the correct counterevidence-based conclusion. All six combined
gateway calls (large-entry test, auxiliary call, and four workflow calls)
succeeded; zero failed. There was one fallback chat reconstruction after the
public transcript exposed an incomplete three-row view. This release verifies
the entry failures are repaired, not that all native transcript states guarantee
one-chat continuity. Safe aggregate results are saved in
`.data/validation-0.4.10-live.json`. The Windows API and WSL Harness reported ready.


## Release 0.4.9: larger context and verified chat continuity

The production trace behind this change recorded 75 browser-chat handoffs versus
five matched reuses in its recent request window. Large audit turns began with
roughly 80,000–95,000 serialized characters, close to the old 100,000-character
local ceiling. That ceiling caused early handoffs even when the website had not
reported a context-limit error. The gateway now admits up to 900,000 characters
and 900,000 UTF-8 bytes per serialized prompt, with an 8 MiB HTTP body ceiling.
These are conservative local guards, not a measurement of the website's exact
token capacity. Every source item remains available in the Harness evidence
archive; the gateway does not shorten project evidence for speed.

The affected predeployment checks passed: 91 Python unit/API/context checks,
14 unique Chromium checks (including the corrected readiness-recovery fixture),
and 21 Node checks. Two further continuity regressions passed with the other
26 hybrid unit tests after the large-chat diagnosis. The Chromium checks include
tall virtualized transcript rows and exact overlap validation.

The real Windows API → WSL relay → installed Harness large-context check passed
in 122 seconds. It preserved 124,980 original characters of six synthetic source
files, read them in six parallel calls, wrote and read back its evidence marker,
gave four progress notes, rejected the unsupported candidate using
counterevidence, and marked the missing external operator proof blocked. All six
gateway calls succeeded. One post-generation public-transcript recheck
temporarily invalidated reuse and the following request seeded a fresh chat;
the later two workflow requests matched and reused that chat. A follow-up large
run with delayed settling still found a switch. Privacy-safe scan metadata
identified the cause: the native virtual list exposed only three rows
(assistant, user, assistant) after a large turn, temporarily omitting the oldest
user row. This incomplete view failed the strict transcript check. The final fix
reloads the same conversation URL once and verifies the original history before
keeping that chat. A persistent mismatch still causes a fresh reconstruction.
The post-fix live large-context run passed in 54 seconds. Its five workflow
requests used one native chat: one seed and four matched reuses. One auxiliary
Harness call was separate. Six gateway calls succeeded and none failed; the
last workflow request submitted 862 new characters instead of repeating its
179,564-character Harness context. The browser-chat accounting reached 186,953
UTF-8 bytes, below the 900,000-byte local guard. The remount fallback did not
need to run in this final pass; its behavior is covered by the targeted unit
regression. Safe aggregate telemetry is in `.data/validation-0.4.9-live.json`.

A first live disposable app build reached the website and completed its first
workspace command, then the second model generation ended as an incomplete
transport after only reasoning text. No app files were produced in that attempt.
After the delayed-settle fix, a second live app build completed successfully
in 305 seconds. The agent created `index.html`, `app.css`, and `app.js`, ran a
Node syntax check, gave nine progress notes, and reached its final conclusion.
Independent Chromium checks passed for adding, completing and deleting tasks,
state persistence, literal rendering of untrusted task text, recovery from
malformed saved state, and 375px layout. The ten workflow requests used one
native browser chat: one seed followed by nine matched reuses, with no handoff.
One auxiliary Harness call was separate from that workflow.

Final affected regressions after the last source edit: 42 Python checks passed,
including real Chromium transcript and readiness cases; 21 Node checks passed;
Ruff lint and format checks passed. The owned Windows API and WSL Harness both
reported ready after validation.

These are synthetic integration checks. A model generation can still hang or
the website can reject a request; incomplete output is reported as a failure
rather than invented as a finished answer. Actual security findings still need
independent source review and reproducible proof.


## Release 0.4.8: capacity-based continuity and coherent work passes

**99 affected Python checks passed**: 88 unit/API/recovery/context checks and
11 real Chromium checks. **20 Node checks passed** for memory, preflight and
session-aware SSE. Ruff and formatting checks passed. This is an affected-suite
run, not a new full-suite result. A browser fixture's six-send pacing wait was
isolated from transcript checks; dedicated pacing tests remain separate.

Continuity checks cover 31 consecutive requests with simulated two-hour idle
gaps, optional explicit turn/idle limits, short continuations with no byte savings,
actual history/contract edits, cancellation, per-request and accumulated budgets,
and bounded DSML correction before any executable tool reaches Harness.
Chromium tests confirm exact history under changing virtual-row coordinates,
detect offscreen edits, and reject ambiguous repeated overlap windows.

The actual Harness offline pipeline preserved 147,372 characters of synthetic
source evidence across four capacity handoffs and resumed correctly. The large
parallel Fetch variant preserved original oversized results and retrieved 51
exact archive pages. An indivisible oversized-human-input variant failed before
any model/browser call. These tests use a deterministic local model.

The final **live Windows gateway → WSL relay → actual Harness** synthetic audit
completed in **36.7 seconds**. It read six independent files in one parallel
response, processed **37,980 original source characters**, displayed **three
progress notes**, wrote and read back the marker artifact, rejected the candidate
using counterevidence and correctly reported the unavailable external operator
prerequisite as blocked. Seven read calls include the final artifact readback.

All **four workflow requests stayed in one browser chat**: one `new_session`
followed by three verified `matched` reuses, with no handoff, cache loss or format
repair. Five total gateway calls, including an auxiliary Harness call, succeeded;
zero failed. The last two sends contained 993 and 1,193 new characters instead of
repeating the full 86,506- and 87,230-character requests. No source was shortened.
Safe aggregate telemetry is in `.data/validation-0.4.8-live.json`.

An earlier live pass completed but exposed one false transcript reset; it was
used to replace coordinate-based virtual-row identity with exact ordered overlaps.
The final result above is after that fix. The gateway is ready and DeepThink was
preserved. Default commands remain `deepbridge` and `deepbridge --think`.

This is a bounded integration check, not a promise about all project runtimes,
model accuracy or upstream availability. Genuine history changes, compaction,
capacity limits, unverifiable browser state and restarts still require reconstruction;
website rate limits and normal human verification remain upstream constraints.

## Release 0.4.7: account-wide burst pauses and recovery pacing

**50 affected tests passed** across submission pacing, frequency recovery,
bounded tool-response correction, API behavior and context admission. Ruff passed.
New deterministic-clock checks verify repeated six-send/45-second-rest groups,
parallel callers sharing the same group, deadline rejection before Send, natural
idle time satisfying rest, and successful responses retaining slower recovery
spacing and escalating rejection backoff. Existing cancellation and uncertain
submission safeguards continue to pass.

Defaults: one second minimum spacing; six sends then 45 seconds rest measured
from the sixth send; ten-second spacing for five minutes after the latest rate
rejection, combined with existing bounded exponential cooldown. All browser
requests share one clock, including Search and correction/native resend attempts.
This is deterministic load pacing, not a human-emulation or detection-bypass
claim. Actual website quotas and protection decisions are outside this gateway.
No remote stress test is used to intentionally provoke a live rate rejection.
The deployed authenticated stats confirmed burst_size=6 and
burst_pause_seconds=45 with the previous DeepThink selection preserved.
The reload then reported service_challenge; normal manual website verification
is required before further submissions. The gateway did not bypass that check.

## Release 0.4.6: bounded same-chat correction and useful handoffs

The complete Python suite passed **257 tests**, with two opt-in remote cases
excluded, using the project-installed Chromium. After the final transcript
recheck change, **82 affected synchronization, browser, protocol and recovery
tests passed**, including a new transient-scan regression. Ruff passed. All
**19 Node tests** passed. Earlier sandbox and browser-path setup failures were
resolved before these runs; they are not counted as successful validation.

Read-only saved-session diagnosis found a roughly 27,000-character handoff,
29,898 characters of function definitions and 9,669 characters of system text.
Recent handoffs frequently replaced nearly identical checkpoint text. Advisory
handoffs now require at least 10% of the hard character limit in actual serialized
savings. Mandatory overflow handling and the original evidence archive remain intact.

The real installed Harness passed the deterministic offline workflow: 34 model
calls, five handoffs, 14 reads, exactly one write, preserved markers and successful
resume. With an intentionally tiny advisory threshold, it passed with 34 calls,
12 handoffs and the same single-write/evidence guarantees.

After deployment, a real malformed tool response was corrected successfully in
the same browser chat (`response_repair=same_chat`, two attempts, successful).
No executable call from the rejected answer was released to Harness.

The first larger live synthetic audit completed six reads containing **75,180
characters**, verified its output file, and concluded REJECTED / BLOCKED with all
exact randomized markers. Its initial test result was false because it inserted
spaces around the final pipe separators; inspection of the synthetic archived
answer confirmed the correct conclusion and markers. The assertion now accepts
separator whitespace. That run also exposed a transient transcript mismatch,
which led to a bounded second verification while preserving strict edit detection.

The final gateway reload initially reported `ui_not_ready`; that live attempt
could not submit its synthetic prompt. After readiness was restored, the final
live rerun **passed in 143.06 seconds**, with all six source reads (75,180 original
characters), exact randomized markers, independently verified output file and
the expected REJECTED / BLOCKED verdict. It emitted zero stderr bytes.

The clean gateway run recorded **19 successful requests and zero failures**:
one auxiliary request and 18 hybrid requests. The hybrid requests used one
initial chat, nine verified reuses and eight context-handoff rotations. There
were no transcript-mismatch resets or response-repair retries in this run.
This confirms reuse and continuity across real handoffs; it does not claim that
all 18 requests fit a single browser conversation. Gateway readiness was true
after completion. Aggregate counters are in `.data/validation-0.4.6-live.json`.
These checks do not establish universal model accuracy, native API parity, or
immunity to upstream website failures.

## Release 0.4.5: virtualized transcript reuse and audit continuity

The final complete Python suite passed **241 tests**, with 2 opt-in remote cases
excluded, in 173.71 seconds. Ruff lint and formatting passed. **19 Node tests**
passed, including exact decision/counterevidence records, whole assistant-note
selection, explicit archive locators and prior transport/preflight safeguards.

The saved audit's recent 21 model requests included 14 handoffs. It did not show
repeated identical tool calls in the inspected sample. This evidence supports
frequent context disruption, not a claim that every scan was wasted. The gateway
also falsely invalidated its cache when DeepSeek's virtual list unmounted older
rows. Merely correcting generic user/assistant wrappers was insufficient; the
native live check exposed that and led to full public-UI transcript scanning.

The corrected live synthetic audit passed **nine consecutive model requests in
one browser conversation**: one initial request and eight `matched` reuses, with
no false resets or handoffs. It read six sequential fixture files containing
**37,980 characters** of original results, wrote and read back the exact randomized
markers, rejected a public-mint hypothesis using the owner guard and independent
non-owner test, and marked missing external operator evidence blocked. It returned
the final verdict and exact markers, with zero stderr bytes, in **70.69 seconds**.
The final accumulated browser count was 96,845 characters. This is a functional
continuity/counterevidence test, not proof of native-API parity or broad audit accuracy.

Chromium regressions verify six-turn reuse when assistant bodies lack generic
wrappers, old thinking panels rerender, or earlier rows are unmounted. The virtual
list fixture also edits an earlier off-screen message and verifies that the next
request reconstructs a fresh chat. The gateway scans ordinary public DOM rows by
scrolling; unknown/incomplete/changing layouts still fail closed. Actual text
edits, mode/contract changes, handoffs and configured budgets still cause rotation.

The advisory watermark is now 90% of the unchanged hard request limit. Handoffs
carry current exact decision/counterevidence records, recent complete assistant
notes, completed-tool receipts and explicit locators. No source evidence is
paraphrased or clipped. On the same deterministic Harness fixture, normal handoffs
fell from 8 to **5**, and large-result handoffs from 34 to **23**. Both completed
14 reads, one verified write and fresh-process continuation. The large-result run
still retrieved 51 original archive pages, preserved an oversized original tool
result and executed three search tools once; its largest request was 89,268 chars.
An oversized indivisible human-input case also passed: zero model calls and zero
tool execution. These fixture comparisons measure workflow behavior, not speed or
model reasoning quality.

The managed Harness source copies match this release and its GUI is reopened.
The owned Windows gateway and WSL relay report ready. Research, saved sessions and
original project archives were retained. A first request after gateway restart
reconstructs once because the disposable browser cache was cleared; subsequent
requests reuse while all checks and budgets permit. Search remains isolated.

## Release 0.4.4: hybrid conversations and saved subagent-report recovery

The complete release suite passed **238 Python tests** (2 opt-in remote cases
excluded) in 148.86 seconds. Ruff lint and formatting passed. **17 Node tests**
passed, covering archive integrity, exact report projection, session isolation,
fragmented reasoning/content/tool SSE, cancellation, incomplete streams and typed
preflight errors. These are functional tests, not a security-audit accuracy score.

The reported 400 was reproduced read-only from the actual saved project session.
Its surface contained a `subagent-settled` user message carrying historical child
tool calls. The old wire projection wrongly attached active `tool_calls` to a user
message; the gateway rejected it. The corrected adapter preserves the complete
report as quoted JSON data. The same saved context now passes authoritative
preflight: **88,593 serialized characters**, within the 100,000-character limit.
No research tool was executed and no research prompt was submitted during this
diagnosis. Saved events were read without modification. Preflight failures now
retain their public cause and typed code instead of becoming `UNKNOWN`.

The final live installed-Harness Standard-preset six-file workflow passed through
the Windows browser and WSL relay: six sequential source reads, a file write,
verification readback, and the exact final marker string. It preserved **37,179
characters of original synthetic file results**, finished in **44.69 seconds**,
and produced zero stderr bytes. Safe gateway timings confirmed incremental reuse
and full reconstruction after a handoff. A detected browser-history change during
generation prevented caching and caused reconstruction on the next request.

The final live native-Search Harness test also passed: exactly one Search call,
a source result containing official Python CSV documentation, and final
`SEARCH_OK`, with zero stderr bytes, in **61.47 seconds**. These are individual
observations, not a latency guarantee. The earlier live third-turn timeout and
Search final-answer timeout were resolved by scoping Send to the composer and
anchoring response discovery to the submitted user message. Controlled Chromium
regressions cover floating scroll buttons and old panel counts decreasing/remounting.

Actual-Harness offline context tests passed with the hybrid transport. The normal
case completed 34 model steps, 8 handoffs, 14 reads, one verified write and fresh
process continuation. The large-result case completed 89 steps, 34 handoffs,
51 exact archived-page retrievals, three single-execution search tools, 14 reads,
one verified write and continuation. Original tool results totaled 147,372
characters; the largest submitted working request was 74,087 characters. The
deterministic model/search fixtures make these context/transport tests, not live
reasoning or finding-quality measurements.

The owned managed Harness was reloaded with the corrected modules; deployed
`store`, `index`, `transport` and `budget` sources were checked against this release.
The Windows API and WSL relay remained warm. Use the existing saved chat and retry
its failed turn. The one-command interface remains `deepbridge`, with optional
`deepbridge --think`. Human verification, login, website limits and outages remain
upstream conditions; this release cannot guarantee freedom from those failures.

## Release 0.4.3: frequency rejection recovery and visible research progress

The final complete Python suite passed 210 tests (2 opt-in remote cases excluded).
Ruff lint and formatting passed.

The updated local browser/service tests cover recognition of the exact native
message-frequency warning, normal Retry, unchanged Edit → Send fallback,
cooldown escalation and retry exhaustion, cancellation, deadline enforcement,
refusal after thinking/answers start, late manual completion, changed edit text,
and separation of ordinary quoted warning text from native rejection UI.
Retry notices remain transport metadata. A progress-plus-tool-call SSE regression
verifies that both the assistant content and tool invocation reach the client.
The account gate runs after prompt fill and before the native Send action;
cancelling its wait submits nothing. The original request deadline is retained.

The live installed-Harness Standard-preset progress check passed in an isolated
workspace with two synthetic counterevidence files. It made exactly two reads,
displayed two intermediate assistant notes, and returned `CHECK_DONE` with no
stderr. The second note explained that the first file's owner guard denied
unauthorized callers and identified the independent evidence it would read next.
These were actual assistant content events, not thinking-panel text or gateway
heartbeats. The check completed in about 38 seconds; that is one observation,
not a latency or audit-accuracy guarantee.

The strengthened large-result integration also passed with the new progress
policy: 89 model steps, 34 handoffs, 51 original archive-page retrievals, three
search calls executed once, 14 file reads, one verified file write, and successful
fresh-process/chat continuation. Its largest model request was 74,507 characters.
Eight Node regressions passed. Upstream rate limits were not deliberately
triggered; frequency recovery was verified against controlled browser fixtures,
not claimed as a live forced-rate-limit stress result.

After the final send-time gate reload, the follow-up live Search check stopped
at normal website human verification before any Search tool call. That final
search retest has not completed; the gateway reports `service_challenge` until
the user completes the check. The owned Harness has been reopened, and its
managed plugin sources match this release. Saved research and sessions remain
untouched.

## Release 0.4.2: website search and oversized completed tool batches

The final complete Python run passed 190 tests (2 opt-in remote cases excluded).
Ruff lint and formatting passed. Eight Node regressions passed. New browser
regressions cover native citation provenance, popovers reusing their anchor,
unrelated/background links, buffered search-status rewrites, Search toggle
isolation, authenticated admission and healthy-worker reuse after missing sources.

After normal manual website verification, the live website search endpoint
returned completed answers and real Python documentation sources captured from
DeepSeek's numbered citation popovers. A separate installed-Harness Standard
preset check then passed end to end in a disposable session: one `web_search`
call, a successful result containing the official Python CSV documentation URL,
and the final `SEARCH_OK` answer. The check completed in about 45 seconds with
zero stderr bytes. It used the Windows browser through the WSL relay, not the
official paid search backend. This single measurement is not a speed guarantee.

The actual-Harness offline regression was strengthened to issue three parallel
search tools with oversized original synthetic results. Their combined rendered
results exceed the 100,000-character request budget. All three tools ran once;
34 handoffs and 51 exact archive-page retrievals completed the file workflow and
resumed it in a fresh process/chat. The largest model request was 75,389
characters. Fourteen file reads and one verified file write completed without
side-effect replay. Original oversized result events remained in the archive.
The fake search transport makes this a context/transport test, not a live search
or audit-accuracy measurement.

The normal offline variant also passed: seven handoffs, 14 reads, one write,
one search call, and successful fresh-process continuation. A separate indivisible
110,000-character human input was rejected with zero model calls or writes.
Completed balanced tool exchanges can now move into explicit original pages;
oversized human instructions and incomplete exchanges still fail honestly with
`CONTEXT_WINDOW_EXCEEDED`.

The final gateway code was reloaded, normal verification was completed, and the
owned managed Harness was reopened. Saved audit sessions, project archives,
official credentials and unrelated Harness instances were preserved. Website
changes, login challenges, upstream outages and model accuracy remain external
limits; these checks do not establish failure-proof operation.

## Release 0.4.1: task continuity and recoverable tool failures

The complete Python suite passed 183 tests; the final launcher/status changes
passed 19 targeted tests, including metadata larger than the old 16 KiB parsing
cutoff. Ruff lint and formatting passed. Eight Node regressions passed, covering
prefixed memory identifiers, human-task handoff priority, locator-only checkpoint
retrieval, URL-as-key rejection, repeated auth blocking and credential rotation,
plus the archive integrity and isolation checks from 0.4.0.

The strengthened actual-Harness Standard-preset regression rejects the old
imperative checkpoint notice. With 147,372 original synthetic source characters,
seven handoffs completed 14 reads and one verified write across a fresh process
and chat. Coverage updated using its full status locator; a prefixed finding
was recorded. The native Search tool rejected a synthetic URL credential with
zero provider dispatches. A forced early-threshold variant completed 31 handoffs
with the same single write, exercising no-shrink preflight recovery. A separate
110,000-character indivisible input again produced zero model calls or writes.

The owned Harness was reloaded on its previous port without restarting the
Windows browser/API or relay. A new preset-aware live check with 37,179 characters
of synthetic files timed out waiting for first content; afterward the gateway
reported `authentication_required`. It did not complete;
live output/task-continuity validation remains pending normal authentication.
The user's stored official search credential was confirmed to be a URL using
boolean-only diagnostics. Credentials were not printed or changed; native web
search requires a valid separate official key. Browser chat authentication does
not authorize it. No claim of failure-proof operation or audit accuracy follows
from these offline regressions.

## Release 0.4.0: durable project memory and bounded working context

The complete Python suite passed 183 tests (2 opt-in remote cases excluded)
after adding authenticated serializer-parity and preflight admission regressions.
Five Node archive regressions passed: exact preservation and corruption detection,
revision conflicts, evidence-reference validation, Unicode/text-tool projection,
and workspace isolation.

The offline integration check uses installed Harness 0.1.5-rc.3, its actual
Standard preset mounting path, agent loop, filesystem tools and durable session
protocol. Twelve sequential synthetic files contributed 147,372 original source
characters. Six automatic context handoffs preserved all unpredictable markers.
The final write ran once and was read back exactly. A second Harness process
created a fresh chat in the same workspace, discovered the saved checkpoint,
retrieved it and verified the same file without rewriting it. Across the two
chats: 14 read calls, one write, no duplicate side-effect replay. The largest
submitted request under the conservative fixture meter was 74,843 characters.
This is a deterministic transport/context regression, not a measurement of
DeepSeek accuracy or live browser response speed.

A separate actual-Harness oversized-input check rejected an indivisible
110,000-character input before model submission: zero model calls, reads or
writes, with the original input retained in the archive.

Live browser-backed validation of the new context engine is pending normal
DeepSeek human verification after the owned API restart. The authenticated
Windows preflight endpoint and WSL relay are reachable. Prior live 0.3.1
thinking/transport checks below remain historical evidence, not a new live
validation of 0.4.0.

## Release 0.3.1: transport lifetime and complete long-workflow output

179 local tests passed in the final complete run; 2 opt-in remote cases were
excluded. Ruff lint and formatting passed. Regressions cover a crashed owned
relay peer reconnecting without replay, delayed JSON rendering after composer
idle, authenticated diagnostics, and thinking resuming from its exact original
prefix after a transient rewrite.

Cold WSL startup initially exposed Windows process-job teardown after the
startup command returned. Owned API and relay-owner processes now request job
breakaway, with fallback for hosts that prohibit it. The retained Windows owner
keeps WSL interop alive; the Linux listener survives binary-peer failures. Actual
API/relay health remained available across subsequent short-lived WSL commands.

Synthetic tracing reproduced prematurely captured JSON ending inside strings.
The observer now confirms continuous idle and stable text, including extra grace
for incomplete JSON rendering. It still rejects invalid tool schemas and never
repairs arguments. Queue wait is bounded by the original total 900-second deadline.

Against the restored normal API, actual WSL Harness completed the same growing
workflow in both modes: six dependent reads, a write, a verification read, and an
exact unpredictable final answer. Each session recorded 9 assistant steps and
8 executed tools, retaining 37,179 characters of file results. DeepThink run:
78.71 seconds, reasoning emitted to stderr and present in saved assistant parts.
Ordinary run: 79.41 seconds, zero reasoning output, exact final answer. These are
whole-workflow measurements including startup/tool execution, not per-call latency
promises. Neither normal run needed the completed-invalid-response retry.

Temporary tracing was restricted to uniquely marked synthetic prompts, then
removed. The existing Harness session stayed open, and DeepThink was restored.
Full-context limits, normal website verification and upstream availability remain
real constraints; these tests do not establish unlimited or failure-free operation.

## Release 0.3.0: one-command WSL startup and full history

`deepbridge` is installed for RootGhostX in Kali WSL. A cold launch from WSL
started the detached headed Windows API, the multiplexed WSL relay and the
existing seekbridge Harness profile, then opened its browser tab. Normal website
verification was required once. The managed Harness uses port 3081 and preserves
the caller's workspace. A repeated `deepbridge --no-open` reused the same running
stack in 0.286 seconds. DeepThink can be changed live without restarting Chromium.

The managed copies of shipped Harness presets disable automatic compaction,
overflow compaction retries and the compaction tool-result pruner. Source preset
files and user data remain untouched. Full serialized prompts are admitted or
rejected explicitly. The advisory answer budget was raised from 2,048 to 32,768
tokens; this is not a claim about the website's model token capacity.

Local regression coverage: 172 tests passed in the full run; one new immediate
reply fixture initially had a faulty JavaScript callback. After correcting that
fixture, all 46 browser/launcher cases passed, including the previously failing
case. An additional active-audit reuse case also passed. All 174 local cases
therefore passed across those runs; 2 remote opt-in tests were excluded.
The final launcher recheck passed 14 cases, and the
changed native checker fixture passed. Ruff lint and formatting pass.

An actual isolated WSL Harness check using the new full-history overlay read two
files and returned both unpredictable values exactly. A separate real streaming
request with DeepThink received 90,907 prompt characters, returned the exact three
markers from the head, middle and tail, streamed 272 public thinking characters,
and finished with `[DONE]`. First delta: 10.42 seconds; total: 10.83 seconds.
Default non-DeepThink mode was restored afterward; API and Harness were ready.

The live gateway also served other Harness turns during validation; one exhausted
its bounded invalid-JSON retry and recovered its worker. The isolated check and
large-input check passed. These checks establish functional startup and delivery,
not universal accuracy, native-API performance or failure-free operation.

Generated release archives/hashes and disposable captures, isolated test sessions,
test browser profiles and caches were removed at the user's request. Historical
results below remain as text; referenced raw `.tmp` captures are no longer present.
Regression source remains available. No new release ZIP was created.
Cleanup removed 7 release ZIPs and 5 hash files (979,989 bytes), plus 1,452
disposable files in 21 directories (28,682,684 bytes), with no removal failures.
Browser login, managed runtime, real Harness sessions and regression source remain.

## Release 0.2.5: bounded recovery and validated Harness answers

**159 local tests pass**, with 2 opt-in remote tests excluded; Ruff lint/format pass.
Harness answer buffering tolerates renderer changes while actual thinking stays live.
Completed invalid stateless tool envelopes can retry once in a fresh chat within the
original deadline, before any answer or tool call is exposed. Uncertain submissions,
timeouts, controls, progressive-answer mode and conversation extensions cannot retry.
Cancellation prevents the next submission. Thinking rewrites freeze that channel and
preserve the real prefix while answer capture continues. Large input entry has its
own 60-second budget; fill/send errors and metadata identify the submission phase.

Installed WSL dsh 0.1.5-rc.3 normally supports five retries through `dsh-llm-retry`.
SeekBridge's generated provider disables client/SDK retries and sets request/stream-idle
timeouts to the gateway total deadline plus 30 seconds, allowing buffered final answers.

Early real Harness checks exposed truncated tool JSON, including a run that exhausted
its one retry. Isolated public-DOM capture found code-block Copy/Download controls
visible while responses were still streaming. The observer's generic Copy completion
fallback could prematurely terminate capture inside a JSON string. It is removed:
completion requires observed busy-to-idle composer state, or an explicit completion
selector. A local streaming-toolbar regression test verifies incomplete JSON cannot
finish from its Copy button.

After normal human verification and restoration of the standard gateway, **three
consecutive actual WSL Harness two-file tool/result checks passed**. The gateway served
10 API requests successfully, with zero retries, failures or worker replacements.
The latest Harness transcript contains actual reasoning chunks, two read-tool calls,
their results and a completed turn. The API and relay were ready afterward. Temporary
capture was restricted to the synthetic check and is absent from the running standard
gateway and portable package. These finite checks cannot guarantee all future outcomes.

A five-minute repeat load passed **27/28** protocol and semantic checks, including
all four tool-result replies; its largest input was **90,420 serialized characters**.
One generic submission-stage browser error occurred before the new entry budget and
diagnostics. Median successful request was 9.61 seconds. The final four focused
90,420-character requests passed after that change, and the gateway was ready afterward.
No regeneration retries were needed during either load; earlier Harness checks
exercised real retry success and exhaustion before the completion fix. Original
0.2.4 stress evidence is preserved.

See `RECOVERY_VALIDATION_2026-10-03.md` in the working checkout for detailed measurements
and limitations. Existing Harness processes must relaunch with the regenerated provider
patch to adopt its new timeout. Upstream/model failures and context limits still apply.

## Release 0.2.4: live thinking and longer-task stability

The authenticated public UI was inspected after normal human verification. DeepThink
uses a `.ds-toggle-button` with `aria-pressed`; its reasoning text is inside
`.ds-think-content > .ds-markdown`, separate from `.ds-assistant-message-main-content`.
No private upstream endpoints, challenge bypass, or fabricated reasoning are used.

**140 local tests pass**, with 2 opt-in remote tests excluded. Ruff lint/format checks
pass. New checks cover thinking before an answer, collapse/unmount preservation,
old-message isolation, coalesced snapshots, independent reasoning bounds, idempotent
toggle selection, stalled thinking, non-streaming reasoning, assistant replay, tool
parser separation, SSE keep-alives that preserve the pending read, and disconnect
cleanup during a heartbeat. Browser fixtures use isolated full Chromium in headless
mode; the real service uses its existing headed profile.

Two real streaming API turns passed: first-answer `323`, then `READY`, with reasoning
replayed on the second request. Thinking arrived before answer content in both cases;
the small prompts completed in roughly 4.8 and 5.1 seconds. These are smoke checks,
not throughput or large-project benchmarks.

The actual installed WSL dsh **0.1.5-rc.3** completed the two-file read/tool/result
check through the Windows API and WSL relay, returning both unpredictable values.
Its saved session contains `reasoning-chunks`, assistant reasoning blocks, two real
tool calls/results, and a completed turn. This verifies the installed adapter consumes
the gateway's thinking channel. An earlier live run rejected malformed model JSON;
the successful check followed normal login restoration. Invalid model envelopes remain
explicit failures, with no automatic resubmission or unvalidated tool execution.

Defaults now permit a 900-second total request and 840-second generation, with
120-second first activity/idle limits and 10-second SSE comments after output begins.
Client overlays derive their timeout from the gateway deadline plus margin. Existing
explicit settings override defaults; this machine's old timeout defaults were migrated.
The generated provider retains conservative 8192-context/2048-output planning metadata;
stateless replay, context compaction, and explicit context overflow remain unchanged.

Storage cleanup is complete: D: has over 100 GiB free at this check, replacing the
historical low-space status below. Other computers still need normal login, dependencies,
and their own live check. Website availability and future UI changes remain external.

## Release 0.2.3: missing output, storage recovery and response compatibility

The reported missing Harness output was reproduced in an isolated WSL tool check.
The host D: drive then measured **0 bytes free**, and WSL's `df` failed with
`Input/output error`. Native Windows Harness completed the same read-tool check.
Two unused generated headless browser caches were copied to a new C: temporary
folder, every file verified with SHA-256, and the D: copies removed, restoring about
530 MiB. Active Chromium, authentication/profile data and project/session data were
preserved. The user explicitly authorized a WSL shutdown/restart; the previously
failing runtime commands and `df` then worked. The gateway, WSL relay and existing
SeekBridge web profile were restarted, and the refreshed web interface opened.

The trace also showed tool-contract rejections (`call_shape` and `json_syntax`).
The parser now accepts standard OpenAI function wrappers, strictly parses their JSON
argument strings, validates declared functions/schemas/choice constraints, and emits
gateway-owned call IDs. Ordinary final prose is allowed when tools are optional and
never becomes a tool invocation; structured malformed output and required/named
tool choices remain strict. Browser tests ensure language/copy toolbar placeholders
are excluded from streaming and final prose keeps its non-JSON code examples.

Serving now checks gateway/profile free space on chat admission and `/ready`.
Full/unreadable storage returns HTTP 507 `insufficient_storage` before a prompt is
submitted. A restored drive restores readiness without replacing browser pages.
The check cannot inspect a client's separate Harness/WSL virtual-disk drive.

The final suite passes **126 local tests**, with 2 remote integration tests excluded;
Ruff lint and formatting pass. The actual installed WSL dsh tool check passed after
the output fixes: both unpredictable file values were read and returned correctly.
The gateway reports ready on Windows 8001, with the WSL relay on 8002 and Harness
web profile on 3081. Browser rendering fixtures and headless Harness output are
verified; the user's existing project UI should be reopened/refreshed and retried.

D: remains critically low (335 MiB at the last check). Several GiB must be freed for
sustained use; the 256 MiB admission guard cannot prevent other processes from
filling the host drive. Future malformed model tool output still returns an error.

## Release 0.2.2: combined login/start and WSL relay — 2026-10-03

The reported Windows profile-ownership error occurred because the managed API was
already running. `--login --start` now gracefully stops the authenticated owned instance,
waits for the lifecycle lock, verifies the saved login, and restarts. Control requests
are pinned to the original instance so a replaced runtime record cannot stop a new API.
Login alone remains protected against sharing an active browser profile. Linux `--wsl`
now gives the Windows-launcher/WSL-dsh commands instead of an ambiguous instruction.

The exact reported Windows command, `python seekbridge.py --login --start --wsl`,
passed against the running API: graceful shutdown, `LOGIN VERIFIED`, Windows serving
on **8001**, and WSL relay on **8002**. Readiness recovered to `ready: true`.
The real `--harness-check --wsl` passed using installed dsh **0.1.5-rc.3** and Node
**24.21.0**, reading both unpredictable file values and consuming their tool results.
The dedicated validation home preserves the user's normal Harness profiles.

The full local Windows suite passes **117 tests**, with 2 remote tests deselected;
Ruff lint and formatting checks pass. Launcher lifecycle tests include actual
control-server shutdown/profile release,
combined-command ordering/flag preservation, and aborting before login on drain failure.
The WSL runtime now starts normally; SeekBridge did not shut down any distribution.
Earlier Linux/Docker checks retain their original dates and have not been re-run here.

## Release 0.2.1: native Windows Harness completion — 2026-10-03

The actual official dsh **0.1.5-rc.3** was installed in an isolated Windows temporary
directory on C: using Node **24.14.0**. Its separate validation home did not change
the user's WSL profiles. The real read-tool check returned both unpredictable file
values. A separate coding acceptance run created `add.py` and `test_add.py` through
Harness tools, returned `PROJECT_OK`, and both unit tests passed independently.

The final Windows regression suite passes **114 tests**, with 2 remote tests excluded
from the default suite. Ruff lint/format, Python compileall and Node syntax checks pass.
Both remote tests were then explicitly enabled and passed: official OpenAI client
nonstreaming/SSE, concurrent clients, conversation continuation and incremental output.
The final `seekbridge.py --harness-check --patch ...` command also passed against the
authenticated API after the code-block fix. The portable 0.2.1 source ZIP is checked
for CRC integrity, exact source equality, private-path exclusion and absence of the
local API key; a SHA-256 checksum accompanies it.

The first coding attempt revealed invalid JSON in tool output. Internal JSON envelopes
now use a fenced code block and capture its code text, preserving source-code/path
escapes and excluding Markdown toolbar captions. Strict envelope/schema validation
remains enabled. The corrected project workflow passed; arbitrary/future model outputs
can still fail validation and are returned as errors, never silently executed.

Configuration and local-key writes now commit after a complete flushed write. Full-disk
tests prove existing configuration survives and incomplete new keys are discarded.
Exclusive creation keeps the first saved key during concurrent creation attempts.
A normal verification transition now wakes readiness through DOM events without a
reload or waiting for the watchdog timer. Actual Chromium fixtures verify this behavior.
The Windows checker resolves dsh's JS entry directly, avoiding `.cmd` launch failures;
spaces/Unicode paths and a separate validation home are tested.

At the 0.2.1 check, the Windows API ran natively on port **8001** with its saved login.
The WSL relay was not running because WSL reported unreadable libraries and SIGBUS.
Automatic approval review rejected `wsl --shutdown` because it would stop all active
WSL distributions/sessions without explicit approval for that interruption. No indirect
restart or workaround termination was performed. See the later 0.2.2 check above for
the restored WSL runtime and successful relay/Harness validation.

## Release 0.2.0 and reported CloudFront error — 2026-10-03

The user reported CloudFront 403 while the ordinary browser still opened DeepSeek.
A visible gateway diagnostic then observed an intermediate HTTP 202 document followed
by navigation that destroyed the readiness evaluation context. This proves a local
navigation-handling bug; it does not prove the cause of CloudFront's access decision.
Readiness now waits through normal navigation within its deadline. Explicit 403 and
visible CloudFront error pages become `upstream_access_denied`, preserving the blocked
page instead of repeatedly replacing it. Authentication/verification/service limits
also pause replacement. The existing page can regain readiness through normal resolution.

After the fix, the live browser initially reported verification, then regained readiness
without replacement navigation. The API passed three streamed PONG requests and a real
OpenAI-client tool loop: two unpredictable file values were actually read, their tool
results were replayed, and the exact combined final answer was returned.

| Check | Observed result |
|---|---|
| Final Windows local suite | **109 passed**, 2 live tests deselected; Ruff and compileall pass |
| Earlier 0.2.0 Linux suite before navigation/block fix | **103 passed**, 2 live tests deselected |
| Windows/Linux constrained setup | Both installed the tested 0.2.0 dependencies successfully |
| Pure ASGI admission/body bounds | Oversize, chunked upload, upload timeout, auth/request IDs and healthy liveness under capacity tested |
| Stateless isolation | Replayed transcripts and independent requests do not import gateway history |
| Progressive final content | Character-split escapes/Unicode, real early SSE and invalid-envelope rejection tested |
| Warm multiplex bridge | Concurrent binary channels, process reuse and bursts exceeding queue capacity tested |
| Browser navigation and upstream 403 | Actual Chromium fixtures pass; normal navigation survives; answer text mentioning 403 does not block |
| Access-block recovery | No replacement/reload/retry; same worker recovers after normal resolution; closing it preserves the pause |
| Live streamed PONG after fix | **3/3 successful**, 0 failures |
| Live UI tool calls/history replay | Two real file reads and exact final answer pass using official OpenAI client |
| Current isolated dsh check | Blocked before any API call: subprocess exited with **SIGBUS** |
| Current Linux/Docker validation | Blocked by WSL filesystem I/O/SIGBUS errors; not claimed as passing |

Host drive D: was completely full during these checks. A script write was truncated.
The script was restored and audited for empty source files. Obsolete generated WSL
venv and an unused Linux full-browser download were removed, reclaiming about 630 MiB.
Profiles, credentials, source and the active Windows browser were preserved. WSL still
reported I/O/SIGBUS after space was reclaimed; restarting it requires coordination
because existing WSL/dsh sessions would stop. The launcher now checks free space before
setup (2 GiB), serving (256 MiB), and export (10 MiB), and doctor reports free space.
The removed Linux full-browser download can be reinstalled by `--setup` after freeing
enough storage; the Linux headless fixture browser cache remains.

Three-request live measurements on the same host (concurrency one):

| Metric | Earlier baseline | After navigation fix |
|---|---:|---:|
| Successes | 3/3 | 3/3 |
| Mean client first-content latency | 1347 ms | 1574 ms |
| Median client first-content latency | 1024 ms | 1568 ms |
| Mean total latency | 1642 ms | 1818 ms |
| Mean queue wait | 0.061 ms | 0.033 ms |

These small samples do not establish a speed improvement or production capacity.
Remote generation variability dominates them. The implemented reductions in process
creation, buffering and browser round trips are verified structurally/by local tests.
The latest dsh tool check and Docker rebuild cannot be represented as complete while
their WSL runtime is failing. Earlier successful dsh/Docker checks are dated below.

## SeekBridge launcher and real Harness validation — 2026-10-02

| Check | Observed result |
|---|---|
| Windows Python 3.14 local regression suite | **79 passed**, 2 live tests deselected |
| Fresh Kali WSL2 Python 3.13 launcher setup | `.venv-linux`, editable dependencies and matching Chromium installed successfully |
| Fresh Linux regression suite | **79 passed**, 2 live tests deselected |
| Final Ruff lint/format and compileall | Pass |
| Combined launcher login/start/check | Saved login verified; login window closed after verification; real HTTP PONG passed; API closed cleanly |
| Launcher run from parent directory | Absolute script path correctly anchors configuration/profile/cache; login then serving passed |
| Authenticated WSL to Windows API | GET readiness passed through managed loopback interop relay |
| Installed dsh 0.1.5-rc.3, Node 24.21.0 | Actual headless agent requested `read`, received the result, and replied `PONG` |
| Packaged `scripts/check_harness.mjs` | Isolated harness home, real provider/tool/result round trip passed |
| Graceful `--stop` | API and relay stopped; both runtime records removed; Windows 8001 and WSL 8002 ports released |
| Duplicate lifecycle/invalid control token | Rejected without stopping another process; stale PID record never signals a process |
| Binary relay streaming | Preserves binary/UTF-8 bytes and flushes first content before response completion |
| Tool compatibility | Native OpenAI call IDs/results/SSE, argument schemas and invalid-output rejection tested |
| Response memory bound | Oversized response aborts rather than entering successful conversation history |
| Portable export | Allowlisted source; private state/config/keys/caches excluded |

The first actual dsh run rejected `supportsOpenAIGrammarTools` as an unsupported
custom-provider field. It was removed, and both subsequent actual agent/tool checks
passed. Provider patch composition alone was not treated as end-to-end validation.
Existing `web` harness configuration was preserved; validation used an isolated
workspace-local `DSH_HOME`. No supplied web-access token was used or saved by the gateway.

Tool calling is prompt emulation through the regular chat UI. The gateway validates
the completed JSON envelope before emitting tool calls; dsh performs tool execution.
The output token limit is prompt advice, not an exact native cutoff. These checks prove
the tested read-tool loop, not every possible harness workflow or future UI version.
Native authenticated Linux profile migration remains unverified: fresh portable
installations must use normal login on their own system. The tested WSL harness uses
the authenticated Windows browser through the managed relay.

## Authenticated Windows checks — 2026-10-02

Manual login succeeded through the ordinary browser. The login command was verified
against that real saved profile: `LOGIN VERIFIED` printed, Chromium remained open,
and closing the window saved the profile and exited cleanly. No terminal input is needed.

The premature closure bug came from closing the last persistent Chromium tab before
opening the first worker. Startup and failed-worker replacement now open their next
tab first. The launcher also locates the matching project-local Chromium installation.

The real API on loopback port **8001** passed two authenticated integration tests:

- Official OpenAI client nonstreaming and streamed PONG responses.
- Two simultaneous clients with distinct conversation identifiers (one worker queues
  them safely; this does not establish the website's multi-generation account limit).
- Same-conversation follow-up correctly recalled the word ORCHID.
- A longer answer produced multiple incremental content chunks before its stop chunk.

Ten real API requests completed successfully with no failures in that server run.
Three of those were measured streamed PONG benchmark requests, concurrency 1:

| Observed metric | Result |
|---|---|
| Successful requests | 3/3 |
| Mean time to first content, HTTP client | 1873 ms |
| Median time to first content | 1520 ms |
| Mean total latency | 2141 ms |
| Median total latency | 1781 ms |
| Mean queue wait | 0.056 ms |
| Observed successful throughput | 0.467 requests/s |

This is a three-request sample, not a stable capacity or percentile estimate.
At that stage, the local suite passed **63 tests**, with 2 live tests excluded by default.
Ruff lint, formatting and Python compileall pass. Updated tests cover the inspected
icon-only controls, disabled empty composer at completion, startup and replacement tab order.

This host's background/headless Chromium received a CDN error page titled
`ERROR: The request could not be satisfied`. Ordinary visible Chromium works; the
local `.env` therefore uses `BROWSER_HEADLESS=false` and `PORT=8001`. No control bypass
or credential injection was used. Headless operation on this host, authenticated
WSL/Docker profile portability, and the website's account concurrency limit remain
unverified. The earlier Linux/Docker checks below predate these login fixes.

## Initial local validation — 2026-10-01

The existing parent Selenium application and parent `.env` were preserved. This is a
separate project. No supplied session value was injected, stored in source/configuration,
or included in logs. No live DeepSeek prompt was submitted.

| Check | Observed result |
|---|---|
| Windows Python 3.14.3 local suite | **56 passed**, 1 remote integration test deselected |
| Kali WSL2 Python 3.13.14 local suite | **56 passed**, 1 remote integration test deselected |
| Ruff check and format check | Pass on Windows and WSL |
| Python compileall | Pass on Windows |
| Official OpenAI Python client | Real loopback socket: nonstreaming, streaming and concurrent conversations pass using fake workers |
| Actual Chromium fixtures | Incremental first content, completion/debounce, rerenders, service controls and timeout tests pass |
| HTTP disconnects | Before first content (streaming/nonstreaming) and during SSE: worker cleanup tests pass |
| Scheduler/recovery | Admission limits, same-conversation serialization, cancellation cleanup, watchdog recreation and no duplicate retries pass |
| Benchmark utility | Streaming/nonstreaming success accounting, latency samples and percentile calculation pass against local fixtures |
| Headed official DeepSeek readiness check | `authentication_required`; dedicated profile has no manual login |
| Real native WSL FastAPI/browser lifespan | `/health` 200; `/ready` 503 with `ui_not_ready` using an empty test profile; clean shutdown |
| WSL bootstrap shell syntax | `bash -n scripts/bootstrap_wsl.sh` passes |
| Linux dependency installation | Editable install and matching Chromium install pass |
| Docker 28.5.2 image build | Pass: Python 3.12, Playwright and matching Chromium/libraries installed |
| Docker Compose 2.40.3 config | `docker compose config --quiet` passes |
| Offline nonroot Docker browser smoke | Sandbox enabled + official seccomp: Chromium, MutationObserver and packaged JavaScript pass |

Browser/package versions tested: Playwright **1.63.0**, Chromium **153.0.8010.12**
(revision 1243), FastAPI **0.142.2**, OpenAI client **3.22.1**, Ruff **0.16.9**.
The browser revision is supplied by Playwright, not an independently guessed image tag.

Commands used included:

```bash
python -m pytest -q -m 'not integration' -p no:cacheprovider
ruff check .
ruff format --check .
python -m compileall -q app scripts examples tests
python scripts/check_ui.py
python scripts/startup_smoke.py
docker build -t deepseek-ui-gateway:local .
docker compose config --quiet
docker run --rm -i --shm-size=1gb \
  --security-opt seccomp=./docker/chromium-seccomp.json \
  deepseek-ui-gateway:local python - < scripts/container_smoke.py
```

Windows browser checks used a project-local `PLAYWRIGHT_BROWSERS_PATH` pointing to
`.data/browsers`; Linux uses its normal Playwright cache. The WSL virtual environment
is `.venv-wsl`; Windows is `.venv`. Both are ignored.

The first WSL browser run passed 8 tests and failed 1 when its original two-second
functional deadline expired during observer installation. The test deadline was changed
to 15 seconds (no additional waiting delay), and the entire Linux suite passed. These
are functional tests, not latency targets. Running a Linux venv from `/mnt/d` was slow;
the README recommends installing on the Linux filesystem.

The Docker fixture was passed through stdin after a host file bind-mount attempt did
not resolve to a file in the container. The authenticated `.data` bind mount/profile
portability and the full Compose login/runtime workflow remain unverified.

**Unverified on 2026-10-01:** live PONG, authenticated response selectors, actual DeepSeek SSE,
conversation persistence across live UI requests, service/account concurrency limits,
Ubuntu native installation, authenticated Docker profile flow and remote latency/throughput.
Kali is not on Playwright's supported OS list; Playwright reported an Ubuntu fallback
build. Its local Chromium tests passed, but this does not verify Ubuntu setup.

**At that time no live latency or throughput numbers were claimed.** Timing assertions used simulated
responses and are not DeepSeek performance measurements. Run the benchmark only after
manual login, selector verification and the headed PONG proof succeed.

## Target workspace and reliability validation — 2026-10-23

The final regression run passed **330 Python tests** (two explicitly opt-in remote
integration tests deselected), **25 JavaScript tests**, and Ruff checks. Chromium
fixtures used the existing `.data/browsers` cache. The complete Python run took
261.84 seconds. Later target queue/desktop-helper changes passed the focused
browser/audit checks as well.

The live installed Harness completed six sequential synthetic source reads, wrote
a result file, read it back and returned the exact randomized markers. It performed
seven reads, produced eight progress notes, and completed in 97.43 seconds without
transport errors. Normal DeepSeek verification was completed manually. This run
uses the ordinary website, not an external model API.

The offline installed-Harness soak passed 163 synthetic model requests and 161
actual read-tool executions with one real context handoff and exact final write
readback. Separate reasoning-only and truncated-stream scenarios ended explicitly
with errors and executed no tools. This is real Harness/tool/archive execution
with a synthetic loopback model source, not a multi-hour remote-service test.
The Python service fault test passed 120 turns with repeated format/early-stop
faults; JavaScript transport testing passed 300 sequential tool exchanges.

The reloaded running gateway also passed a real HTTP/browser/audit workflow using
two disposable loopback targets: authenticated/anonymous comparison, origin
isolation, scope rejection, credential redaction, fresh recheck and report gate,
source-change invalidation, and target cleanup. No real third-party target was
tested. Desktop approval state, binding, denial, expiry and replay controls are
tested with injected reviewers; the automated suite does not click a real human
approval dialog. The installed Tkinter runtime is available.

Security regressions include redirected-page origin escape, hostile subresource
and write requests, ambiguous scope paths, cross-target evidence access, changed
approval bodies/identities, concurrent approval reuse, response-size limits,
cookie rotation/redaction, stale evidence, optimistic revision conflicts and
transitive change impact. A redirect escape and dependency on an invalidated page
execution context were found during testing, fixed and rechecked.

All claims are limited to these tests. Finite tests do not prove indefinite uptime.
Authentication expiry, website verification, service rate limits, unknown UI changes
and network loss still require normal handling. Target-service scope controls do
not create an OS sandbox for an agent with unrestricted shell/filesystem access.
See [reliability](RELIABILITY.md) and [target audits](TARGET_AUDITS.md) for commands,
operational boundaries and evidence semantics. Machine-readable results are kept
locally in `.data/validation-2026-10-23-final.json` and excluded from source exports.


## Same native chat continuity — 2026-10-23

The default managed-session policy now retains its native DeepSeek chat across
working-context handoffs, changed function contracts, history edits, idle gaps
and accumulated character/byte/turn estimates. Exact verified prefixes remain
incremental; changed or unavailable transcript signatures send the complete
current authoritative context into the same native chat. Separate Harness
sessions retain separate chats. Optional DOM scans cannot discard valid answers.

A synthetic service run kept one chat for 151 turns despite configured turn/idle
expiry and deliberately exceeded accumulated capacity estimates. Browser tests
verified handoff/contract rebasing, edits before and during prompt fill, rejection
of untrusted restoration URLs, and output-free native conversation exhaustion.
Exhaustion recovery is bounded to one replacement under the original deadline;
started output, uncertain submission, authentication and account rate controls
cannot trigger automatic replay or replacement as a bypass. Two completed invalid
function responses permit fresh reconstruction after the same-chat correction.

The four-turn live continuity probe passed with modes fresh, reuse, rebase, reuse;
its committed handoff stayed in the same native chat. The separate installed
Harness live workflow passed six sequential source stages, seven reads and exact
write/readback, with nine progress notes in 233.64 seconds. Its ten managed model
requests created one native chat; subsequent requests reused or rebased it. There
were no live request failures after reload. DeepSeek verification was completed
normally by the user. Harness was reloaded while preserving the warm gateway.

The installed-Harness offline soak again passed 163 model requests, 161 actual
read calls, one context handoff and explicit reasoning-only/truncated failure
cases. The clean final Python run passed 355 tests (two explicitly opt-in remote tests
deselected) in 274.26 seconds. All 25 JavaScript tests and Ruff checks passed.
Safe live metadata and final run details are recorded in `.data/validation-chat-reuse.json`.

A full run exposed a test phase-isolation flaw under renderer load: the disabled
Send test's unrelated 200 ms fill budget could expire before Send. Its fill budget
now allows ordinary entry while preserving the intentional 200 ms Send deadline;
both phase tests passed afterward. Production submission deadlines were unchanged.

The bounded locator cache remains in memory: a gateway restart or cache eviction
requires reconstruction from the next complete request. Native server context
retention, verification, login expiry, account limits and network availability
remain upstream constraints. These finite checks do not prove indefinite uptime.

## Chat-driven authenticated target workflow — 2026-10-23

The final Python regression passed **375 tests**, with two explicitly opt-in remote
tests deselected, in 286.44 seconds. All **37 JavaScript tests** and Ruff checks
passed. The final JavaScript run includes the stricter human-target declaration
checks: narrative documents, quoted URLs, email addresses, page data and subagent
messages cannot authorize opening another origin.

The installed-Harness offline target workflow passed ten synthetic model requests
and nine actual target-tool calls in 16.55 seconds, with no stderr output. The
ordinary DeepSeek live run passed thirteen target-tool calls in 277.01 seconds,
with no stderr output. Both used a disposable local HTTP site, actual Chromium
and a simulated human readiness signal for that local test account. The live
model opened the declared target, observed anonymous 401, waited for login,
confirmed authenticated 200, inspected rich page evidence and retrieved a random
marker beyond the initial evidence preview. No third-party target was tested.

An earlier live run exposed a missing login route in the disposable fixture.
Harness returned an explicit login blocker and retained its anonymous evidence
without claiming authenticated success or crashing the chat. The fixture route
was corrected before the successful live run. This is a tested blocked outcome,
not a successful authenticated test of that earlier run.

Fault regressions cover desktop-login unavailability/cancellation/expiry,
preparation timeout, closed/reopened profiles, direct human chat resumption,
anonymous reads during manual login, malformed/oversized service responses,
lost response receipt recovery, concurrent duplicate write requests, uncertain
writes without replay, exact Unicode evidence paging, tail search, credential
redaction, capture/decoding limits and stable change fingerprints. Truncated or
lossy captures cannot establish reviewed coverage or verified findings.

Automated tests inject desktop reviewers; they do not click the actual human
Resume/approval dialogs. Finite regressions and this live run do not establish
multi-hour remote-service uptime. Safe reports are retained in
`.data/validation-target-chat-workflow.json`, `.data/target-harness-offline.json`
and `.data/target-harness-live.json`.

## Multipart per-message context delivery — 2026-10-23

The final complete suite passed **398 Python tests**, with two explicitly opt-in
remote tests deselected, in 328.73 seconds. All **37 JavaScript tests** and Ruff
checks passed. This includes the final delayed-URL and newline regressions.
The reloaded gateway reported ready, multipart delivery enabled, no active or
pending requests, and the original target scope restored. Harness remained running.
Consolidated safe results are `.data/validation-context-transfer.json`.

The ordinary DeepSeek live probe passed an exact **71,716-character** authoritative
context in **two acknowledged parts**, followed by final function-contract
activation. It returned all six random facts correctly: objective, completed work,
finding, counterevidence, decision and pending work. The next small turn reused
that same native chat, retained the earlier five facts and accepted the changed
pending fact, with no repeated multipart transfer. Both turns completed in
35.274 seconds combined. This is a synthetic no-op tool probe, not target testing.
Safe metadata is saved in `.data/context-transfer-live.json`.

The first live attempt safely stopped before sending any part because the website
assigns a new conversation URL only after its first submission. Local fixtures
had assigned it immediately. The gateway now binds an initially unassigned official
home-page chat to its owned native URL only after verifying the exact first
user/ACK pair. A Chromium regression reproduces this delayed URL assignment,
including ordinary editor newline normalization. The successful live run used
the corrected gateway. Normal DeepSeek verification was completed manually.

Focused tests cover exact Unicode splitting and private source files, ordered ACKs,
wrong/missing receipts, lost completion signals reconciled from native receipts,
interruption resumption without duplicate accepted parts, uncertain activation
without automatic replay, bounded complete reconstruction before activation,
malformed/corrupt/missing saved data, changed native context, per-message UTF-8
limits, native maxlength, silent editor clipping and an oversized pre-Send rebase.
The current target was reopened with its original scope and persistent profile
after the user authorized restart; in-memory login readiness was reset for human
confirmation. No third-party target requests were issued by this live probe.

The saved source is the complete supplied authoritative working context, including
its archive references. Older events already archived by Harness remain retrievable;
this feature does not inject the entire historical archive or increase the native
conversation's total capacity. Exact receipts establish observed delivery, not
perfect model recall. Every part retains the shared account pacing and original
request deadline. Finite checks do not guarantee indefinite uptime.
