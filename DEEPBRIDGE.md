# DeepBridge Harness launcher

Follow [INSTALL.md](INSTALL.md) for installation and updates. Run the integrated
launcher inside WSL with source on a Windows drive; browser automation stays on
Windows. Run from the project Harness should work on.

```bash
deepbridge --think
deepbridge --login --think
deepbridge --status
deepbridge --memory-status
deepbridge --help
deepbridge --stop
```

`--think` selects the actual website DeepThink control; `--fast` selects ordinary
chat. Ctrl+C closes managed Harness and keeps the browser/API warm. `--stop`
stops the managed stack. `--restart-harness` reloads its plugins while preserving
saved chats and the warm gateway. Finish/cancel work before maintenance.

The launcher pins Harness `@deepseek-ai/dsh@0.1.5-rc.3` and installs its provider,
project memory, recovery UI, target tools, Operations and Chat cleanup. These
customizations are built from the versioned `harness/` source on every managed
startup; copying an installed SDK or development-machine runtime is unnecessary.
Keep the printed web URL private.

For a code-only release, the Operations panel compares running/disk versions,
stages validation and reconnects idle services. Dependency changes use the stopped
update steps in [INSTALL.md](INSTALL.md). See [OPERATIONS.md](OPERATIONS.md) and
[CHAT_CLEANUP.md](CHAT_CLEANUP.md) for the new sidebar actions and their safeguards.

## Login and browser choice

```bash
deepbridge --browser chromium --login --think
deepbridge --browser chrome --login --think
deepbridge --browser msedge --login --think
deepbridge --import-firefox --think
```

Chromium is installed during setup. Chrome/Edge must be installed separately.
Each uses a dedicated persistent profile, separate from your personal browser.
Login, CAPTCHA and MFA are manual. Firefox import detects your Windows Firefox
profile with saved DeepSeek login. To select one explicitly, in PowerShell:

```powershell
py -3 seekbridge.py --import-firefox "C:\path\to\Firefox\Profiles\your-profile" --browser chromium --headed --start
```

Import reads only DeepSeek default-container cookies and its `userToken` storage
entry, without an intermediate credential export. It excludes other sites,
passwords and browsing history. Imported authentication still needs verification
and may be refused by the website. Import cannot guarantee access or evade account
restrictions. Private passive diagnostic reports contain only permitted metadata.

## Continuity

A managed Harness session owns one working native chat. Durable hashes and chat
metadata restore it across gateway restarts after checking the visible transcript.
Established chats receive new messages/results, without the complete historical
dossier again. Compaction updates context without itself requiring a new chat.
A confirmed unavailable/exhausted chat can be replaced and seeded with necessary
context. Oversized seeds use acknowledged parts; uncertain Send is never replayed
automatically. See [HYBRID.md](HYBRID.md).

Search reuses a separate conversation per Harness session/project. It sends the
current query and captures that answer's observed sources, preserving the main
working chat. Archives and evidence references are in [PROJECT_MEMORY.md](PROJECT_MEMORY.md).

## Target accounts

Declare your target in a human Harness message, or use:

```bash
deepbridge --think --target https://example.com --target-account account-a --target-role member
```

Log in manually in that target's dedicated browser, then use its Resume testing
dialog or `Login complete account-a`. Up to four profiles can be open. Role
labels describe intended identity; actual evidence establishes access. See
[TARGET_AUDITS.md](TARGET_AUDITS.md) for policy, comparisons and evidence.

## Testing skills

```bash
deepbridge --skills-list
deepbridge --skills-check
deepbridge --skills-sync
deepbridge --skill-new export-permissions --skill-description "Test web export ownership."
```

Web-audit skills apply only to active web/API testing, not standalone reverse
engineering or unrelated tasks. The new-skill command creates a project-local
bundle and prints its editable path; existing skills are preserved. See
[SKILLS.md](SKILLS.md) for the library, on-demand references and custom domains.
`--skills-sync` publishes validated bundled updates through native discovery
without restarting Harness, the browser or background jobs.

## Standalone gateway

In PowerShell:

```powershell
py -3 seekbridge.py --setup --login --start --headed
py -3 seekbridge.py --status
py -3 seekbridge.py --doctor
py -3 seekbridge.py --stop
```

The launcher defaults to `http://127.0.0.1:8001/v1` and generates its local bearer
key. See [HARNESS.md](HARNESS.md) for manual integration and
[PRODUCTION.md](PRODUCTION.md) for operating limits.
