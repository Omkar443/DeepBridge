# Install and reinstall DeepBridge Harness 0.7.1

DeepBridge Harness runs the browser/gateway on Windows and Harness inside WSL2. This
repository contains both programs' owned source and customizations, bundled
skills/references, generated plugin clients, tests, templates and dependency
constraints. It excludes your login, private projects and audit evidence. On
another Windows computer, install from this repository and sign in normally again.
The integrated launcher requires Windows interop; macOS and Linux-only hosts are
not supported by this installation procedure.

You do not need to copy or patch an existing installed Harness. On startup,
`app/cli/deepbridge.py` installs/checks the pinned upstream SDK and composes private
managed copies of its presets with the plugins under `harness/`. Project memory,
website search, target-browser tools, recovery notices, Operations, Chat cleanup
and the bundled skills all come from this repository. Rebuilding that managed
runtime is part of normal startup, rather than a manual dependency-directory edit.

## 1. Prerequisites

Install Git, Windows Python 3.11+ and WSL2 with Windows interop enabled. Check in
PowerShell:

```powershell
py -3 --version
git --version
wsl --list --verbose
```

If WSL is missing, follow Microsoft's [WSL installation guide](https://learn.microsoft.com/en-us/windows/wsl/install):
run `wsl --install` from an administrator PowerShell, restart when requested, and
finish creating your Linux user. Use a distribution shown as version **2** by
`wsl --list --verbose`. Distribution selection and other commands are documented
in Microsoft's [WSL command reference](https://learn.microsoft.com/en-us/windows/wsl/basic-commands).

Inside your WSL distribution, check Python 3.11+, Node.js 24+, npm and Git:

```bash
python3 --version
node --version
npm --version
git --version
```

A Windows Node installation does not replace WSL Node. If you already use nvm
inside WSL, select the supported version with `nvm install 24`, `nvm use 24` and
`nvm alias default 24`. On Debian/Ubuntu/Kali, basic missing packages can be
installed with `sudo apt update` followed by
`sudo apt install git python3 python3-venv`. Check Python is at least 3.11 afterward.
If nvm is absent, use its [official installation instructions](https://github.com/nvm-sh/nvm#installing-and-updating)
inside WSL before running those nvm commands. Do not use Windows Node through
`/mnt/c/.../node.exe` for the Linux Harness.

Allow at least 2 GiB free for setup, plus room for projects/evidence. Serving
requires at least 256 MiB free on gateway/profile drives. Internet access is
needed for dependency installation and normal provider access.
Keep free space on the Windows drive hosting the WSL virtual disk as well as
the source/profile drive; free space reported inside Linux does not establish
that its Windows host drive can accept more writes.

## 2. Clone onto a Windows drive

From PowerShell:

```powershell
$DeepBridgeHome = Join-Path $env:USERPROFILE 'deepthink'
git clone https://github.com/Omkar443/deepthink.git "$DeepBridgeHome"
Set-Location "$DeepBridgeHome"
py -3 seekbridge.py --setup --dev
```

This does not require a D: drive or the original PC's username. Choose another
Windows destination if needed. Keep source on a Windows drive visible to WSL,
rather than only in the Linux filesystem. Use normal GitHub authentication if
the repository is private. An SSH identity configured inside WSL can instead
clone `git@github.com:Omkar443/deepthink.git` into the same Windows-mounted folder;
then open that folder in PowerShell and run the setup command above.

`--setup --dev` installs the constrained runtime, matching Chromium and validation
tools including pytest. It also creates the local `.env` when absent. The extra
validation tools are needed by the **Safe updates** stage/validate action and
maintenance self-tests. Runtime-only setup can omit `--dev`, but staged update
validation then requires installing those tools before use.

## 3. Install the short command and start

Open the same source folder in your chosen WSL distribution from PowerShell.
Replace `Ubuntu` with its exact name from `wsl --list --verbose`:

```powershell
$DeepBridgeHome = Join-Path $env:USERPROFILE 'deepthink'
$Distro = 'Ubuntu'
$LinuxHome = (wsl.exe -d $Distro --exec wslpath -u "$DeepBridgeHome").Trim()
wsl.exe -d $Distro --cd "$LinuxHome"
```

In the resulting WSL terminal:

```bash
python3 deepbridge.py --install
export PATH="$HOME/.local/bin:$PATH"
deepbridge --login --think
```

`--install` registers the short command. First startup creates its Windows
virtual environment, installs constrained Python dependencies and matching
Chromium when absent, and installs the validated Harness package
`@deepseek-ai/dsh@0.1.5-rc.3` when needed. Do not independently upgrade that SDK.

Complete normal login, CAPTCHA and MFA yourself in the visible Windows browser.
Keep the launcher terminal open while using Harness. Its printed local web URL
contains a private access token. `--think` enables the real DeepThink control.

Add this line once to `~/.bashrc` and reopen Bash to keep the command available:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

The wrapper points to this source folder. Keep it in place; after moving it,
rerun `python3 deepbridge.py --install` from the new directory.

### Check the complete installation

In WSL, run:

```bash
deepbridge --status
deepbridge --doctor 4
deepbridge --skills-check
```

Status should report a ready gateway and running Harness. Area 4 checks the
installed SDK/preset layout; skills-check validates the bundled library without
calling a model. A diagnostic marked unavailable or unverified is not a pass.
The default local endpoints are gateway 8001, WSL relay 8002 and Harness 3081.

In Harness, open **Settings** and check these sections:

- **DeepBridge**: Activity, Updates and Recovery.
- **Skills & labs**: installed/effective versions and registered candidate labs.
- **Target budgets**: limits shared by managed target-tool callers after declaration.
- **Retest & reports**: evidence comparison and reviewed redacted JSON download.
- **Offline rehearsal**: create a local example and run an isolated failure scenario.
- **Chat cleanup**: archived-chat selection and a preview before confirmation.

For permanent cleanup, review the listed owned subagent sessions as well as the
selected archived chats. Independent forks and project directories remain intact.
The confirmation removes the selected chat namespaces and their saved context;
archiving alone retains them. See [CHAT_CLEANUP.md](CHAT_CLEANUP.md).

If a panel reports that the Windows gateway is unavailable, run `deepbridge --status`
and restart through the normal `deepbridge` launcher from your project. Read panels
retry after reconnect. For a submitted change with an interrupted reply, inspect
its saved receipt before retrying; reconnecting does not resubmit the change.

The seven added web skills ship as candidates. Evaluate each under **Skills & labs**
and promote its passing version. Startup/sync preserves promotions and does not
bypass this gate. Setup's Python and matching Chromium support local labs and
rehearsals; no additional service or API key is needed. Receipts/HAR fixtures stay
local and are excluded from Git. See [OPERATIONS.md](OPERATIONS.md) for scope and limits.

The associated tools, project memory and bundled skills load through the managed
presets. Always start through `deepbridge` to get these customizations; starting
a stock `dsh` profile independently does not apply the DeepBridge overlay.

Version 0.7.1 includes the owned recovery-event persistence adapter for the pinned
SDK. It reads earlier DeepBridge recovery notices without rewriting original chat
logs, and marks new presentation-only records ignorable on disk. Start through
DeepBridge after updating; do not delete unreadable session logs or edit installed
SDK files. See [RELEASE_NOTES.md](RELEASE_NOTES.md) for the 18 audited repairs.

## 4. Everyday use

Run from the project you want Harness to work on:

```bash
cd ~/my-project
deepbridge --think
deepbridge --status
deepbridge --help
```

Ctrl+C closes managed Harness and keeps the gateway/browser warm. To stop the
complete managed stack gracefully, run `deepbridge --stop`.

For normal login again, use `deepbridge --login --think`. Installed Chrome and
Edge also work with dedicated profiles:

```bash
deepbridge --browser chrome --login --think
deepbridge --browser msedge --login --think
```

Your ordinary personal profile is not opened. Browser choice cannot bypass
website verification or account restrictions. Optional account-owned Firefox
session import is `deepbridge --import-firefox --think`; verification may still
be required. See [DEEPBRIDGE.md](DEEPBRIDGE.md).

## 5. Authenticated target testing

Declare the target in your own Harness message:

> Test example.com authenticated and unauthenticated.

Harness can open its separate target browser when login is needed. Log in there,
then use Resume testing or send `Login complete` in Harness. For labelled accounts,
use `Login complete account-a` for that profile. Endpoint evidence establishes
authenticated access; a resume signal or role label alone does not prove login.

```bash
deepbridge --think --target https://example.com --target-account account-a --target-role member
```

Accounts have separate profiles. Application actions follow the configured
target access policy. See [TARGET_AUDITS.md](TARGET_AUDITS.md) before changing it.
Browser scope controls do not sandbox arbitrary Harness shell commands.

## 6. Update an existing installation

### Complete update, including dependencies

This is the recommended path after cloning or pulling changed dependency/setup
files. Finish/cancel active work and confirm parent agents, child agents,
background jobs and queued prompts are idle. In WSL:

```bash
deepbridge --stop
```

In PowerShell, using the source folder chosen during installation:

```powershell
$DeepBridgeHome = Join-Path $env:USERPROFILE 'deepthink'
Set-Location "$DeepBridgeHome"
git status --short
git pull --ff-only
py -3 seekbridge.py --setup --dev
```

If Git reports your own source edits, review them before updating. Do not erase
them with a hard reset. If the installation came from a downloaded archive
without `.git`, make a fresh clone in a different folder and install its short
command; retain the old folder and private data for deliberate migration.

Then run `deepbridge --think` from your WSL project. If authentication expired,
use `--login --think`. Keep `.env` and `.data` in place during updates: they hold
private settings, profiles, continuity receipts and evidence. Git ignores them.
The source-only GitHub copy cannot restore private data you delete.

### Code-only update through Operations

For an existing managed installation with working Operations support and
validation tools installed:

1. Let managed work finish. In a separate terminal, enter the existing Git
   checkout and run `git pull --ff-only`. The panel does not fetch GitHub for you.
2. In **Settings → DeepBridge → Updates**, inspect **Running version**, **Files on
   disk**, and **Native plugins**.
3. Choose **Stage and validate**, wait for validation, then **Activate when idle**.
   The coordinator waits for native and gateway work, reloads the owned services
   and verifies their loaded code. Reopen/refresh Harness after reconnect if needed.
4. Confirm completion. If it reports rollback or recovery required, inspect that
   receipt and use the maintenance guide rather than repeating interrupted prompts.

Use the stopped, complete update path when Python dependencies, browser binaries,
the installed SDK, or setup requirements change. The code coordinator does not
install dependencies or upgrade the SDK. Keep source unchanged during staging
and activation. See [OPERATIONS.md](OPERATIONS.md) for bounds and recovery rules.

## 7. Another PC, source updates and private state

A fresh clone plus the prerequisite/setup/start steps above installs the complete
application. The validated SDK and dependencies are downloaded from their normal
package sources; no development-machine `node_modules`, virtual environment,
browser download cache or generated overlay is required.

| Location | Contents | Handling |
|---|---|---|
| Git checkout: `app/`, `harness/`, scripts, tests, templates and guides | Reinstallable application and all owned Harness customizations | Clone/pull from this repository |
| Checkout `.env` and `.data/` | Machine settings, generated local key, browser profiles, continuity, receipts and runtime data | Keep private; preserve in-place updates; create fresh settings/login on a new PC |
| WSL `~/.local/share/deepbridge/projects/` | Private project archives/evidence | Preserve if needed; not backed up by GitHub |
| WSL `~/.dsh/` or your configured `DSH_HOME` | Native Harness sessions and settings | Private local data; not restored by a source clone |
| Project-local files and custom skills | Your work outside the bundled application | Back up separately; do not delete when replacing application source |

Migrating private chat/research data is a separate, deliberate operation. Do not
delete the old installation or copy a live SQLite database/profile as an assumed
backup. A new PC should sign in normally and generate its own local key. Operations
recovery and Chat cleanup preserve their existing receipt/confirmation rules.

## Troubleshooting

| Symptom | Action |
|---|---|
| Command not found | Add `~/.local/bin` to PATH or rerun `--install`. |
| Windows Python unavailable | Check `py -3 --version`; `--windows-python` can select an installed interpreter. |
| Wrong Node version | Select Node 24+ inside WSL and restart the launcher. |
| Unsupported Harness SDK version | Use the isolated pinned-SDK commands below; do not patch an incompatible installed dependency. |
| Interrupted setup | Stop the stack, run `py -3 seekbridge.py --setup` in PowerShell, then retry. |
| Login/verification required | Run `deepbridge --login --think`; complete normal verification. |
| HTTP 507 | Free space on the reported drive; preserve research and uncertain receipts. |
| Uncertain submitted turn | Allow bounded recovery to inspect the existing response; avoid manually duplicating in-flight prompts. |
| Device-risk/policy block | Resolve it with the provider; migration or browser choice cannot guarantee access. |

Use `deepbridge --status` and PowerShell `py -3 seekbridge.py --doctor` for
diagnostics. Never publish `.env`, API keys, browser profiles or URL tokens.
See [PRODUCTION.md](PRODUCTION.md) and [RELIABILITY.md](RELIABILITY.md).

No local backup archive is required. Downloaded browsers and the virtual
environment are required runtime files, not backups.

## Maintenance after installation

Run `deepbridge --doctor` from WSL. For a specific problem use
`deepbridge --manual N` and `deepbridge --self-test N`; area numbers and repair
steps are in [MAINTENANCE.md](MAINTENANCE.md). Self-tests require the development
dependencies: from Windows while idle, run
`.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev]"`,
or select `python seekbridge.py --setup --dev` on a fresh setup.
The diagnostic command never installs packages or restarts running jobs.

### Existing incompatible Harness installation

An existing `dsh` on PATH can take precedence over the managed SDK. If area 4
reports a version/layout mismatch, install the validated package in its own WSL
directory and select it in that shell:

```bash
npm install --prefix "$HOME/.local/share/deepbridge/harness" @deepseek-ai/dsh@0.1.5-rc.3
export PATH="$HOME/.local/share/deepbridge/harness/node_modules/.bin:$PATH"
deepbridge --doctor 4
deepbridge --think
```

Run this after active work is stopped. It keeps unrelated global SDK installations
in place. Add the PATH selection to your shell startup file if you want it to
remain selected. The launcher applies this repository's plugins/presets to the
validated SDK; no installed `node_modules` source edits are required.
