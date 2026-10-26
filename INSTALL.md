# Install and reinstall DeepBridge 0.6.0

DeepBridge runs the browser/gateway on Windows and Harness inside WSL2. This
repository contains the program, tests and templates. It excludes your login,
private projects and audit evidence. On another computer, sign in normally again.

## 1. Prerequisites

Install Git, Windows Python 3.11+ and WSL2 with Windows interop enabled. Check in
PowerShell:

```powershell
py -3 --version
git --version
wsl --list --verbose
```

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

Allow at least 2 GiB free for setup, plus room for projects/evidence. Serving
requires at least 256 MiB free on gateway/profile drives. Internet access is
needed for dependency installation and normal DeepSeek access.

## 2. Clone onto a Windows drive

From PowerShell:

```powershell
git clone https://github.com/Omkar443/deepthink.git D:\Tools\deepthink
```

Choose another destination if needed. Keep integrated source on a Windows drive
visible to WSL, such as `/mnt/d/Tools/deepthink`, rather than only in the Linux
filesystem. Use normal GitHub authentication if the repository requires it.

## 3. Install the short command and start

Inside WSL:

```bash
cd /mnt/d/Tools/deepthink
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

## 6. Update

Finish/cancel active work first. In WSL:

```bash
deepbridge --stop
cd /mnt/d/Tools/deepthink
git pull --ff-only
python3 deepbridge.py --install
```

Refresh constrained Windows dependencies after updating, especially when they
changed. In PowerShell:

```powershell
Set-Location D:\Tools\deepthink
py -3 seekbridge.py --setup
```

Then run `deepbridge --think` from your WSL project. If authentication expired,
use `--login --think`. Keep `.env` and `.data` in place during updates: they hold
private settings, profiles, continuity receipts and evidence. Git ignores them.
The source-only GitHub copy cannot restore private data you delete.

## Troubleshooting

| Symptom | Action |
|---|---|
| Command not found | Add `~/.local/bin` to PATH or rerun `--install`. |
| Windows Python unavailable | Check `py -3 --version`; `--windows-python` can select an installed interpreter. |
| Wrong Node version | Select Node 24+ inside WSL and restart the launcher. |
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
