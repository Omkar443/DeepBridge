# 11. Disk, locks, databases and resource pressure

Owner: `app/storage.py`, `storage_budget.py`, `app/cli/runtime_logs.py`,
`scripts/storage_maintenance.py`, `harness/project-memory/`,
`app/chat_cleanup.py`, `app/cli/chat_cleanup.py`, `harness/chat-cleanup/`.

Chat deletion and its module contract are documented in [CHAT_CLEANUP.md](../CHAT_CLEANUP.md).
Delete only the previewed chat namespaces and saved context. Project directories
remain protected. A deleted-source marker prevents stale context restoration;
references in surviving memory records become unavailable and require rechecking.
Current and legacy SDK lineage are normalized by `harness/operations/trace.mjs`.
`harness/chat-cleanup/selection.mjs` includes owned subagents in the confirmed
preview, revalidates ownership and preserves independent forked histories.

Symptoms: low disk/quota, log pressure, SQLite locked/corrupt, startup lock,
large retained transfers/evidence, file-sharing violations on Windows.

1. Run `deepbridge --doctor 11`. Check both current/WSL and Windows gateway drive
   free space. Missing gateway evidence means unverified; a healthy WSL drive
   cannot prove the Windows profile drive is healthy. Capacity admission prevents
   accepting work that cannot preserve its evidence.
2. Use `python scripts/storage_maintenance.py --help` and its `status` operation
   for an explicit project archive root. Inspect before taking any cleanup action.
   Managed logs rotate; evidence/archive quotas never silently delete research.
3. Preserve `.data`, browser profiles, target sessions, project archives, pending
   receipts and checkpoint quarantine. Never delete a whole data directory,
   database WAL/SHM or a lock file to fix a generic busy/error message.
4. A live owner holds locks intentionally. Inspect ownership and running jobs.
   Atomic writes retry only transient Windows sharing failures on the same
   completed temporary file. Persistent sharing failure must remain visible.
5. If an archive is needed use its explicit export command and online SQLite
   backup; copying only a live `.db` can omit WAL evidence. Verify the export
   before retiring any inactive data, with the user's explicit deletion scope.
6. Run `deepbridge --self-test 11`. Exercise quota/full-drive rejection, log
   bounds, concurrent writes, evidence-preserving export and resource release.
   All fixtures use disposable directories; no local backup archive is retained.

Success: bounded failure without lost evidence, valid exports, closed temporary
resources, readable disk status and no cleanup of a running user's data.

For explicit archived-chat retirement, use the Harness **Chat cleanup** panel;
see [chat cleanup](../CHAT_CLEANUP.md). Its confirmed expiring manifest defines
the deletion scope. Protect project files, unrelated chat data and uncertain receipts.
Require a fresh authenticated idle check, session-setup admission fence and
ordered disposal of only the selected sessions. The running web server stays up.
The Python executor still acquires every selected native kernel lease before
retiring files. A missing lifecycle adapter refuses deletion. Preview
drift or an unavailable check must retain originals. Test on disposable data only.
