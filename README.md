# deepthink

DeepBridge / SeekBridge connects DeepSeek Harness to your normally authenticated
DeepSeek browser session through a local OpenAI-compatible gateway. It also
provides isolated target browsers for authorized authenticated and anonymous testing.

## Features

- One-command startup from WSL, with the browser running visibly on Windows.
- DeepThink mode and streamed reasoning from the website's actual thinking panel.
- Native chat reuse for each managed Harness session, with bounded recovery when
  a chat is unavailable, exhausted, or repeatedly returns invalid tool responses.
- Durable project archives, evidence references, checkpoints and change-aware retesting.
- Automatic multipart delivery for individual messages that exceed the configured
  browser message limit. Complete supplied context is saved locally, delivered in
  order, and acknowledged before task continuation.
- Separate target profiles, authenticated/anonymous comparisons, manual login,
  exact evidence paging and search, scope controls and single-use action approvals.
- Tool-contract validation, stream watchdogs, shared account pacing, durable target
  request receipts and conservative handling of uncertain submissions.

## Reinstall from GitHub: Windows + WSL

Requirements:

- Windows Python 3.11 or newer, available through the Windows Python launcher.
- WSL2 with Python 3.11 or newer and Windows interop enabled.
- Node.js 24 or newer installed **inside WSL**.
- Git and access to this repository.
- Your own DeepSeek account; complete normal login and verification manually.

Clone onto a Windows drive from PowerShell. Choose another destination if needed:

```powershell
git clone https://github.com/Omkar443/deepthink.git D:\Tools\deepthink
```

Then open WSL:

```bash
cd /mnt/d/Tools/deepthink
python3 deepbridge.py --install
export PATH="$HOME/.local/bin:$PATH"
deepbridge --login --think
```

The launcher creates its Windows virtual environment, installs Python dependencies
and Chromium when absent, and installs the validated Harness release
`@deepseek-ai/dsh@0.1.5-rc.3` if a compatible installation is unavailable. It opens
Chromium for normal login/verification, then starts Harness. Keep the source folder
in place; rerun `python3 deepbridge.py --install` after moving it.

For later use, run from the project you want Harness to work on:

```bash
deepbridge --think
deepbridge --status
deepbridge --stop
```

Use `deepbridge --login --think` when the website requires normal login again.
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

Defaults are 48,000 characters / 64,000 UTF-8 bytes per browser message, separately
from the full working-context admission budget. Existing historical evidence stays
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
The latest implementation validation passed 398 Python tests, 37 JavaScript tests
and a live synthetic multipart/same-chat probe. These finite checks do not establish
indefinite uptime; see [validation results](VALIDATION.md) for evidence and limitations.

## What this repository backs up

This repository contains application source, Harness plugins, tests, dependency
constraints, installation scripts, configuration templates and documentation.
It is sufficient to reinstall the software and then log in normally on the destination.

It intentionally excludes `.env`, API keys, browser profiles/cookies, login state,
audit databases, private research, captured traffic, saved chats, runtime logs,
screenshots, downloaded browsers, virtual environments and dependency caches.
It is a program backup; it does not back up account sessions or private audit history.
No local backup archive is required after the verified GitHub upload.

## Documentation

| Guide | Contents |
|---|---|
| [DeepBridge startup](DEEPBRIDGE.md) | Launcher commands and installation details |
| [Harness integration](HARNESS.md) | Provider configuration and tool contract |
| [Conversation architecture](HYBRID.md) | Same-chat reuse and multipart delivery |
| [Project memory](PROJECT_MEMORY.md) | Archives, checkpoints and evidence references |
| [Target audits](TARGET_AUDITS.md) | Login, scope, approvals and evidence workflow |
| [Reliability](RELIABILITY.md) | Recovery, deadlines and verification commands |
| [Production](PRODUCTION.md) | Deployment and operating boundaries |
| [Compatibility](COMPATIBILITY.md) | Platform constraints |
| [Validation](VALIDATION.md) | Tested behavior and remaining limitations |

Use testing tools only against systems you are authorized to assess. Website
verification, authentication expiry, rate limits and UI changes can pause work.
This project does not bypass those controls. Target browser scope controls do not
create an OS sandbox for unrestricted Harness shell or filesystem tools.
