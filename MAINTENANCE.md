# DeepBridge maintenance

Start here when a user or coding agent needs to repair DeepBridge. Diagnose one
module, reproduce locally, repair its owner, validate and then proceed to the
next module. Avoid rewriting working modules to fix an unrelated symptom.

## Commands

From WSL, in any working project:

```bash
deepbridge --doctor
deepbridge --doctor 1
deepbridge --manual 1
deepbridge --self-test 1
deepbridge --doctor --support-report deepbridge-support.json
```

`--doctor` is read-only: bounded authenticated GET probes and local metadata
checks, no model prompts, browser navigation, installations or restarts.
Its exit code 0 means a report was produced, **not** that every module is healthy.
Unavailable/unknown/runtime-required states are explicitly unverified. A busy
gateway is distinct from a dead one. Local tests cannot certify a provider's
uptime, account acceptance, future website layout or every target workflow.

`--manual N` displays the focused repair guide. `--self-test N` runs that area's
registered regression tests using Windows `.venv`, isolated temporary data and
disposable browser contexts. It returns pytest's result, excludes opt-in remote
integration tests and removes its own temporary test directory. It can take
several minutes and needs development test dependencies installed. It does not
restart the active gateway. Do not run it with a modified/unreviewed test suite.

From Windows PowerShell in the installed application directory:

```powershell
.venv\Scripts\python.exe scripts\maintenance.py --doctor
.venv\Scripts\python.exe scripts\maintenance.py --manual 1
.venv\Scripts\python.exe scripts\maintenance.py --self-test 1
```

Windows probes default to API port 8001, WSL to relay port 8002. WSL
`--relay-port N` or script `--port N` handles custom ports. WSL uses stdlib only:
Windows runtime/config/parser checks are explicitly deferred there. Windows
cannot certify the WSL SDK; run area 4 inside WSL. `python seekbridge.py --doctor`
additionally checks browser availability without a persistent profile.

Support reports contain allowlisted enums/counts/versions only, never raw logs,
prompts, answers, cookies, account labels, target URLs, key values or runtime
JSON. The destination must be a new `.json` file and is created exclusively.
Reports are optional, contain no archive, and can be deleted when no longer
needed. Never upload `.env`, `.data`, profiles or captured traffic for diagnosis.

## Ordered module map

| Area | Ownership and repair guide |
|---|---|
| 1 | [Website controls and selector drift](maintenance/01-website-ui.md) |
| 2 | [Thinking, response capture and completion](maintenance/02-response-capture.md) |
| 3 | [Login, CAPTCHA and provider restrictions](maintenance/03-provider-access.md) |
| 4 | [Harness SDK, plugins and presets](maintenance/04-harness-sdk.md) |
| 5 | [Tool response contract](maintenance/05-tool-contract.md) |
| 6 | [Browser and dependency runtime](maintenance/06-browser-runtime.md) |
| 7 | [Windows–WSL transport](maintenance/07-wsl-transport.md) |
| 8 | [Chat continuity and multipart context](maintenance/08-chat-continuity.md) |
| 9 | [Target identities, authentication and SPA](maintenance/09-target-browser.md) |
| 10 | [Configuration and local credentials](maintenance/10-configuration.md) |
| 11 | [Storage, locks and resources](maintenance/11-storage.md) |
| 12 | [Skills and optional session import](maintenance/12-skills-import.md) |

## Repair procedure for a coding agent

1. Read the selected guide and inspect its actual owner files. Record the
   symptom, typed error, versions and reproduction, using fake data in examples.
2. Compare report state with its limits. “Not observed” does not mean “passed”.
   For a UI issue inspect the current public DOM; do not assume an old selector
   is current or that an account restriction is a browser transport failure.
3. Add a focused regression for an actual failure. Repair the owner rather than
   bypassing its invariant, loosening every timeout or suppressing exceptions.
4. Run `--self-test N`, lint and appropriate adjacent module tests. Changes to
   SDK registration require actual offline native SDK tests; browser semantics
   require synthetic Chromium fixtures. Record newly run results, not old soaks.
5. Review privacy, cancellation, bounded retries, durable receipts and ownership.
   Never automatically replay uncertain sends/actions, erase private state,
   silently change accounts/chats or bypass normal provider restrictions.
6. Activate only when managed jobs are idle. Before a reload inspect active
   Harness child jobs as well as gateway workers; zero browser workers alone
   does not prove no shell jobs are running. Keep original profile and scope.
7. Confirm the specific workflow with a small authorized check when possible.
   Report exactly what passed and what remains unverified. Publish only reviewed
   source; exclude runtime/private/test artifacts. Remove owned test temporaries.

## Extending maintenance

The [native Settings sections](OPERATIONS.md) provide live activity, staged updates,
receipt-based recovery, skill labs, shared budgets, retest reports and offline
rehearsal. Updates wait for both native and gateway idleness, including local labs;
unknown ownership/activity is never treated as permission to restart.

Ownership/test registration is in `app/maintenance/catalog.py`; diagnosis is in
small modules under `app/maintenance/`; website safety probes are in
`app/deepseek/diagnostics.py`. Add a runbook and bounded allowlisted diagnosis,
register real synthetic tests and extend `tests/unit/test_maintenance.py`.
Do not put executable repair commands or page text into the diagnostic report.

For a substantial DeepSeek UI update, reviewed `UI_SELECTOR_PROFILE` settings
can repair selector drift without editing core logic. Known labels/selectors
and transient network failures have bounded fallback. New message semantics,
auth flows or completion rules still require an adapter update and fixtures.
Automatic repair cannot safely infer an arbitrary future website interface.
