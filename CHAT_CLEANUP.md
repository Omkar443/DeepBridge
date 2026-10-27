# Archived chat cleanup

Open **Settings → Chat cleanup** in Harness. Archive a chat from
its normal menu first; select up to 50 archived chats here, then preview.

Failed discovery is shown as unavailable, not as an empty archive. Cleanup saves
the known receipt ID before dispatch. If an accepted reply is lost, it inspects
that receipt without resubmitting. Cache-only cleanup also has a durable native
receipt. An unverified outcome retains its ID and blocks another preview until
the existing result is inspected; never infer failure from a disconnected UI.

- **Delete chat and temporary data** retires native conversation files,
  project-archive events/cursors/checkpoint and manifest, matching main/search
  continuity records, completed context-transfer sources/receipts, and native
  projection-cache records. It reconnects Harness after confirming all agents,
  inboxes and background jobs are idle.
- **Clear temporary data; keep chat** removes completed matching gateway
  transfer artifacts and projection caches, retaining history, continuity and research.

The preview lists files and protected project folders. Confirm the selection
before cleanup. Select optional outputs inside native chat storage to keep them
in private `cleanup/kept/` storage; their paths appear in the result. Source files
and outputs inside project directories stay in place. Files outside managed chat
storage, shared attachments, account profiles, dependencies, skills and unrelated
chats remain. Ownership of existing shell-generated files is never guessed.

Another chat's references to selected evidence, shared project-record references,
and surviving child chats block permanent deletion. Resolve these references or
explicitly archive/select the intended child. Uncertain submissions, unfinished
transfers, changed files, linked storage and unavailable activity checks retain
the affected originals. Plans expire after four minutes.

Cleanup receipts contain status/counts and kept-output paths, not conversation
content or credentials. Partial failures remain visible and are never blindly
replayed. Reopen the panel after reconnect to inspect a pending receipt. SQLite
compaction runs when capacity/locks permit; otherwise compaction remains pending.
Estimated data deletion differs from disk space immediately returned.

This cleans local Harness storage. Provider-hosted DeepSeek chats and copies in
user-created backups/exports remain. Native Archive retains its data. The pinned
SDK has no public per-row deletion/menu extension; this uses its supported footer
slot and authenticated request fence without patching installed dependencies.

Validation, exclusively against disposable data:

```text
deepbridge --self-test 11
node --test tests/chat_cleanup.test.mjs
.venv\Scripts\python.exe scripts/check_chat_cleanup_ui.py
```

The last command runs the installed native SDK and disposable Chromium with a
fake loopback gateway that forbids provider calls. It exercises the real UI,
shutdown/restart, archive retirement and kept outputs. Never use research chats
as deletion-test fixtures.
