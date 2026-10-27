# 6. Browser, Python, Node and dependencies

Owner: `app/browser/launch.py`, `manager.py`, `pool.py`, `worker.py`,
`app/cli/launcher.py`, `requirements*.lock`, `pyproject.toml`.

Symptoms: missing browser executable/DLL/library, browser exited, profile lock,
unsupported interpreter, or failure after a dependency update.

1. Run `deepbridge --doctor 6`. WSL missing gateway packages is expected: the
   gateway runs in Windows. For actual Windows browser availability also use
   `python seekbridge.py --doctor` from the application directory.
2. Use Python 3.11+, WSL Node 24+ and the locked Playwright/browser revision.
   An existing unrelated Chromium installation is not proof the matching
   Playwright executable is present. The launcher also checks its project cache.
3. For missing dependencies use `python seekbridge.py --setup` only while the
   owned gateway is stopped. Setup refuses to replace a running environment.
   Do not perform broad pip/npm upgrades as a repair or edit installed packages.
4. Chrome/Edge must be installed separately. Never silently switch browser
   channels: each has a separate persistent login profile. A profile lock may
   belong to a real login window; inspect ownership rather than deleting locks.
5. Browser-manager recovery replaces dead owned workers, respects active leases
   and control blocks, and leaves uncertain submissions unreplayed. Fix lifecycle
   bugs here; do not restart the whole stack for every browser exception.
6. Run `deepbridge --self-test 6`. Fixtures use disposable contexts, never the
   persistent user profile. Keep cancellation, draining and recovery tests.

Success: correct executable launches locally; worker leases survive bounded
failure/recovery; no running jobs killed; original profile preserved.

Offline rehearsal ownership is `app/offline_rehearsal.py` and its authenticated
operations API. Area 6 includes real HAR/browser fixtures for all four failure
classes, unmatched HTTP/WebSocket blocking, hash integrity and interrupted receipts.
Keep fresh offline contexts, service-worker blocking and no signed-in profile.
