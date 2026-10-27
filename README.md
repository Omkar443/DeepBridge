<p align="center"><img src="assets/deepbridge-mark.svg" width="76" alt="DeepBridge bridge logo"></p>
<h1 align="center">DeepBridge Harness</h1>
<p align="center">Your workspace for focused, connected work.</p>

DeepBridge Harness combines native agent chat, Trajectory, persistent project
memory and isolated audit browsers with a local browser-backed model gateway.
The approved bridge identity appears in the sidebar, welcome screen, browser tab
and favicon. Native conversation controls, including current-mode indicators,
permission selection and model selection, remain available.

![DeepBridge Harness welcome screen](assets/deepbridge-harness.png)

[View the native conversation screen with Trajectory and mode controls](assets/deepbridge-conversation.png).

The interface is composed from owned plugins and the pinned upstream SDK.
See [upstream dependencies and licensing](UPSTREAM.md) for attribution and
technical identifiers. Provider websites, package names, persisted chat IDs and
API contracts retain their real identities; branding never rewrites chat content.

This repository is the complete installable source for **DeepBridge Harness and
its gateway**. Clone it on another Windows PC and follow
[INSTALL.md](INSTALL.md); you do not need files from the original development PC.
The integrated application requires Windows with WSL2. It is not a native macOS
or Linux-only installer.

The **0.7.1** stability release repairs the 18 audited cleanup/operations issues.
See [release notes](RELEASE_NOTES.md) for fixes, compatibility and validation limits.

Chat cleanup removes the selected chat's saved context and multipart memory as
well as its temporary data, while preserving project directories. See
[cleanup behavior and module ownership](CHAT_CLEANUP.md) and
[feature verification](VALIDATION.md) before changing these boundaries.

| Included source | What installation restores |
|---|---|
| `app/`, `deepbridge.py`, `seekbridge.py` | Gateway, Windows/WSL launcher, browser controls, update and recovery services |
| `harness/project-memory/`, `website-search/`, `target-browser/`, `recovery-ui/` | Context/preset customizations, search, target tools and recovery notices |
| `harness/operations/`, `harness/chat-cleanup/` | Native Settings for activity, updates, recovery, skill labs, shared budgets, retest reports, offline rehearsal and chat cleanup |
| `harness/branding/`, `assets/` | Bridge logo, sidebar/welcome identity, browser title, favicon and real sample-data README screenshots |
| `harness/skills/`, `harness/audit-recipes/` | Bundled testing skills, required references, attribution and audit recipes |
| `scripts/`, `maintenance/`, `tests/`, templates and dependency constraints | Setup, maintenance, reproducible checks and configuration defaults |

The launcher installs the pinned upstream Harness SDK, then recreates the
customized presets and plugins from this versioned source. Installed
`node_modules`, generated runtime overlays, browser binaries and virtual
environments are recreated locally. Logins, chats and private evidence stay local.

## Maintenance and repairs

Start with [MAINTENANCE.md](MAINTENANCE.md). Run `deepbridge --doctor`, then
`deepbridge --manual N` and `deepbridge --self-test N` for one of 12 owned modules.
Reviewed UI selector profiles support adapter repairs after website changes.
Diagnostics send no prompts and never restart active work.

## Deep web audits

The `web_audit` tool adds a resumable work queue, bounded recon/search, application
mapping, feature-selected procedures, owned-account comparisons, evidence-gated
verification and discovered-map coverage. See [WEB_AUDIT.md](WEB_AUDIT.md) for
commands, extensions and the six local benchmarks (`deepbridge --audit-benchmark`).
There are 122 bundled skills (115 baseline and seven evaluated candidates) and
15 recipe packs; context-dependent testing still
uses the model and actual browser evidence.

## Features

Prompt integrity uses verbatim context by default, verified DeepThink activation,
automatic original-evidence restoration and exact long-line source reads. See
[REASONING_INTEGRITY.md](REASONING_INTEGRITY.md) and run
`deepbridge --reasoning-benchmark` for the local regression/installed-SDK checks.

- One-command startup from WSL, with the browser running visibly on Windows.
- DeepThink mode and streamed reasoning from the website's actual thinking panel.
- Native chat reuse for each managed Harness session, with bounded same-chat
  format corrections and replacement only when the chat is unavailable or exhausted.
- A separate reusable search conversation per Harness session and project; each
  continuation sends the current query and captures citations from that answer.
- Visible, persistent recovery notices explain format repair, network waits,
  website verification and confirmed exhausted-chat replacement.
- Native **Settings → DeepBridge** shows parent/child agents, jobs, queued work,
  browser workers, wait reasons and shared trace IDs. It stages source updates,
  waits for idle services, verifies reload health and offers receipt-based
  recovery. Separate settings sections provide skill evaluation/promotion,
  shared target budgets, reviewed retest reports and isolated offline HAR rehearsal.
  See [OPERATIONS.md](OPERATIONS.md).
- **Chat cleanup** searches archived chats, previews retirement, requires confirmation and
  removes the selected chat's context and lets you keep chosen generated outputs
  while preserving project files and unrelated chats. Deletion keeps the native process and connection running. See [CHAT_CLEANUP.md](CHAT_CLEANUP.md).
- Delivery checkpoints keep timeout/resume and gateway restarts from reinjecting
  already delivered history into an existing chat. Only hashes and chat metadata persist.
- Restart restoration verifies the original chat's visible content before Send;
  a failed verification preserves the checkpoint without replaying old work.
- Temporary network failures receive bounded page-load and pre-click retries;
  slow responses keep the same observer and get one extra recovery window.
- Durable project archives, evidence references, checkpoints and change-aware retesting.
- Automatic multipart delivery for individual messages that exceed the configured
  browser message limit. Complete supplied context is saved locally, delivered in
  order, and acknowledged before task continuation.
- Separate target/account profiles and role labels, authenticated/anonymous comparisons, manual login,
  exact evidence paging and search, scope controls and single-use action approvals.
- Tool-contract validation, stream watchdogs, shared account pacing, durable target
  request receipts and conservative handling of uncertain submissions.
- Modular testing skills: 105 imported modules from four repositories and four
  Harness web-audit guides, loaded on demand with separate domain activation.
  See [SKILLS.md](SKILLS.md) for source attribution and extension commands.

## Reinstall from GitHub: Windows + WSL

Follow [INSTALL.md](INSTALL.md) for the complete first-install, update and
troubleshooting procedure. The short path is below.

Requirements:

- Windows Python 3.11 or newer, available through the Windows Python launcher.
- WSL2 with Python 3.11 or newer and Windows interop enabled.
- Node.js 24 or newer installed **inside WSL**.
- Git and access to this repository.
- Your own provider account; complete normal login and verification manually.

Clone into your Windows user folder and install the Windows dependencies in
PowerShell. `--dev` also installs the validators used by **Safe updates**:

```powershell
$DeepBridgeHome = Join-Path $env:USERPROFILE 'deepthink'
git clone https://github.com/Omkar443/deepthink.git "$DeepBridgeHome"
Set-Location "$DeepBridgeHome"
py -3 seekbridge.py --setup --dev

# Open the same folder in your default WSL distribution.
$LinuxHome = (wsl.exe --exec wslpath -u "$DeepBridgeHome").Trim()
wsl.exe --cd "$LinuxHome"
```

In that WSL terminal, after installing Linux Python 3.11+ and Node 24+:

```bash
python3 deepbridge.py --install
export PATH="$HOME/.local/bin:$PATH"
deepbridge --login --think
```

The launcher creates its Windows virtual environment, installs Python dependencies
and Chromium when absent, and installs the validated Harness release
`@deepseek-ai/dsh@0.1.5-rc.3` if a compatible installation is unavailable. It opens
Chromium for normal login/verification, then starts Harness. Keep the source folder
in place; rerun `python3 deepbridge.py --install` after moving it.

Use normal GitHub authentication when cloning a private repository. If your SSH
identity is configured inside WSL, clone there using
`git@github.com:Omkar443/deepthink.git` into a Windows-mounted folder instead.
No existing login, generated bearer key or `.data` directory is needed on a new PC.

For later use, run from the project you want Harness to work on:

```bash
deepbridge --think
deepbridge --status
deepbridge --stop
```

Use `deepbridge --login --think` when the website requires normal login again.
To use installed Google Chrome or Microsoft Edge for the model provider, run
`deepbridge --browser chrome --login --think` or
`deepbridge --browser msedge --login --think`. Sign in normally in that dedicated
window. Each browser has a separate persistent profile; ordinary personal browser
profiles are not opened or copied. Set `BROWSER_CHANNEL=chrome` (or `msedge`) in
the private `.env` for subsequent starts without the flag. Target testing browsers
keep their existing profiles. A browser choice does not bypass the provider's security
checks; a device-risk block still requires normal verification or provider support.
The dedicated `--login` flow records passive transport diagnostics in
`.data/login-diagnostics-<browser>.json`, including failed-request methods, HTTP
status, content-type category and allowed methods. It never records request/response
bodies, credentials, cookies, arbitrary URLs or CAPTCHA tokens, and never retries login.
Reports distinguish OTP-named APIs, verification resources and telemetry by URL-name
categories without saving those URLs. A recognized `x-amzn-waf-action` is recorded as
`challenge` or `captcha`. Endpoint-name categories and HTTP 200 alone do not prove that
an OTP was sent or that login completed; only verified chat readiness completes login.
hCaptcha POST JSON responses may be inspected locally for boolean `pass`/`success`
flags and a fixed list of documented error codes. Loading and checking a challenge
are labeled separately. Headerless HTTP/2/chunked responses are supported; declared
oversized bodies are skipped, and decoded bodies above 16 KiB are discarded before parsing.
Only those flags/codes are saved; tokens, answers and raw bodies are discarded.
Successful challenge image/script downloads are omitted so they cannot crowd
verification out of the report.

An explicitly selected Firefox profile can provide an existing provider login to
the managed browser without an intermediate credential export file. From Windows:

```powershell
python seekbridge.py --import-firefox "C:\path\to\Firefox\Profiles\your-profile" --browser chromium --headed --start
```

For the short version, run this in WSL from your usual project folder:

```bash
deepbridge --import-firefox --think
```

This detects the Windows Firefox profile with a saved provider login, imports it
into Chromium, and starts/reuses Harness. It prefers the default Firefox profile;
if several logged-in profiles remain ambiguous, it stops before restarting the
gateway. No profile path is needed in the usual case. In Windows PowerShell,
`python seekbridge.py --import-firefox --headed --start` also auto-detects the profile.
Use the explicit profile path above when you need to choose a particular account.

The importer reads only default-container provider cookies and the `userToken`
local-storage entry for `https://chat.deepseek.com`. Firefox is opened read-only;
other websites, saved passwords, CAPTCHA-provider storage, containers and browsing
history are not imported. UTF-8/UTF-16 and bounded raw Snappy values are supported.
Cookie expiry is converted using Firefox's database schema, supporting both older
seconds and newer milliseconds formats.
Destination state is staged through a locally fulfilled origin page without sending
a login request. An import receipt reports counts only; browser authentication must
still be verified. The provider can require verification again or reject a migrated session.
Close a separate managed login window before importing; `--start` drains an owned API.
Configuration starts from [.env.example](.env.example). The launcher generates local
credentials; keep `.env` and runtime data private. Do not copy browser credentials
between machines as a substitute for normal login.

## Authenticated target testing

Start `deepbridge --think`, then declare one target in your own Harness message:

> Test example.com authenticated and unauthenticated.

When authentication is needed, Harness opens the dedicated target browser. Log in
yourself, including MFA/SSO, then use **Resume testing**. If the local dialog is
unavailable, say **Login complete** in Harness. Actual endpoint comparisons establish
authenticated access; the readiness signal alone does not prove login.
For multiple accounts at the same target, ask Harness to open `account-a` and
`account-b` with separate account labels. Each has its own profile and session ID.
Log in separately. Use the account-specific Resume dialog, or say **Login complete
account-a** / **Login complete account-b**. With several profiles at that origin,
the original profile requires **Login complete default**. Labels describe the
intended account or role; actual endpoint evidence establishes access.

From the CLI, open a labelled profile with:

```bash
deepbridge --think --target https://example.com --target-account account-a --target-role member
```

At most four target profiles can be open at once. Compare each account with its
isolated anonymous context and compare the original captured account evidence.

Your signed-in window stays intact. Testing runs in a separate scoped Chromium
context using locally copied authentication state, with automatic tab recovery.
Unknown authentication is reported explicitly and must be checked against account evidence.
The browser can load its observed CDN bundles and capture the SPA's fetch/XHR
responses. For a test account, `--target-application-access` enables persistent
app/API access without per-action dialogs; add trusted dependencies with
`--target-asset-origin` and `--target-application-origin`.
Application mode discovers dependencies generically for any declared target.
Use `deepbridge --gateway-only --target-default-access application` to save that
preference for future targets; explicit per-target settings take precedence.

Chat-created targets start with read-only scope. Configured consequential actions
require the exact human approval. Cookies and captured authentication headers stay
local; the model receives redacted application evidence with explicit capture limits.
See [target audits](TARGET_AUDITS.md) for custom scope, evidence and approval semantics.

## Large messages and long sessions

No manual splitting is required. Oversized supplied context is stored under private
`.data/context-transfers/` files and sent as ordered parts with transfer IDs, hashes
and verified acknowledgements. Confirmed transfers can resume without repeating
accepted parts. Task continuation waits for complete delivery. An unusable ingestion
can reconstruct once; uncertain final activation is never automatically replayed.

Initial/replacement-chat seed defaults are 48,000 characters / 64,000 UTF-8 bytes per
part, separately from the full working-context admission budget. Working chats
receive only new messages/results; verified large new evidence first uses one
complete editor entry. Proven native clipping can still require splitting that
new entry. Missing virtualized older rows do not justify replaying the old dossier.
Existing historical evidence stays
in the project archive and can be retrieved through its references. Splitting a
message does not enlarge the native conversation's total capacity or guarantee
perfect model recall. See [conversation architecture](HYBRID.md).

## Standalone gateway

The Windows + WSL launcher above is the recommended integrated workflow. To run
only the gateway from PowerShell in this source folder:

```powershell
py -3 seekbridge.py --setup --login --start --headed
```

The launcher defaults to the loopback API at `http://127.0.0.1:8001/v1`.
Models are `deepseek-ui` (text chat) and `deepseek-ui-harness` (validated tool envelopes).
API clients need the configured local bearer key. See [Harness integration](HARNESS.md)
and [deployment notes](PRODUCTION.md) for exact supported API semantics and alternatives.

## Development and validation

From PowerShell after setup:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH=(Resolve-Path .data/browsers).Path
.venv\Scripts\python.exe -m pip install -c requirements.lock -e '.[dev]'
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check app tests
```

With Node.js available, run `node --test tests/*.test.mjs` from WSL. Remote integration
tests are explicitly opt-in. Tests use disposable local targets and synthetic accounts.
Release 0.6.0 validation passed 495 non-browser Python cases, 163 Chromium cases
and 62 JavaScript cases. Its 12 maintenance guides and diagnostic/self-test
commands are documented in [MAINTENANCE.md](MAINTENANCE.md).
Historical release 0.5.0 validation covered 454 Python unit cases, 160 Chromium cases and 62
JavaScript cases. The installed Harness passed a two-hour, 406-cycle recovery run.
Live checks verified same-chat restart continuity and two searches in one separate
search chat without history replay. Finite checks do not establish indefinite
uptime; see [validation results](VALIDATION.md) for evidence and limitations.

## What this repository backs up

This repository contains application source, Harness plugins, tests, dependency
constraints, installation scripts, configuration templates and documentation.
It is sufficient to reinstall the software and then log in normally on the destination.

It intentionally excludes `.env`, API keys, browser profiles/cookies, login state,
audit databases, private research, captured traffic, saved chats, runtime logs,
screenshots, downloaded browsers, virtual environments and dependency caches.
It is a program backup; it does not back up account sessions or private audit history.
No local backup archive is required after the verified GitHub upload.
The install and update paths, dependency requirements, expected sidebar features,
and handling of an existing local installation are in [INSTALL.md](INSTALL.md).

## Documentation

| Guide | Contents |
|---|---|
| [Installation](INSTALL.md) | Clean setup, updates and troubleshooting |
| [Testing skills](SKILLS.md) | Web audit workflow, imported modules and adding your own skills |
| [DeepBridge startup](DEEPBRIDGE.md) | Launcher commands and installation details |
| [Harness integration](HARNESS.md) | Provider configuration and tool contract |
| [Conversation architecture](HYBRID.md) | Same-chat reuse and multipart delivery |
| [Project memory](PROJECT_MEMORY.md) | Archives, checkpoints and evidence references |
| [Operations](OPERATIONS.md) | Live activity, safe updates and recovery receipts |
| [Chat cleanup](CHAT_CLEANUP.md) | Confirmed archived-chat retirement and cache cleanup |
| [Target audits](TARGET_AUDITS.md) | Login, scope, approvals and evidence workflow |
| [Reliability](RELIABILITY.md) | Recovery, deadlines and verification commands |
| [Production](PRODUCTION.md) | Deployment and operating boundaries |
| [Compatibility](COMPATIBILITY.md) | Platform constraints |
| [Validation](VALIDATION.md) | Tested behavior and remaining limitations |

Use testing tools only against systems you are authorized to assess. Website
verification, authentication expiry, rate limits and UI changes can pause work.
This project does not bypass those controls. Target browser scope controls do not
create an OS sandbox for unrestricted Harness shell or filesystem tools.
