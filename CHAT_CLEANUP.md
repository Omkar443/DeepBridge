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

Deletion removes the selected chat's original archived context, checkpoint/manifest,
and multipart continuation memory even when another memory record cites it. A
content-free deleted-session marker prevents stale writers from restoring that
context. Other records show unavailable citations; findings and coverage needing
deleted evidence require review again. Project directories and source files remain.
Independent forked chats keep their own copied logs. Owned subagent sessions are
included recursively and listed in the preview with a separate confirmation;
the combined selection is limited to 50 sessions. Changes in ownership require
a new preview. Uncertain submissions, unfinished
transfers, changed files, linked storage and unavailable activity checks retain
the affected originals. Plans expire after four minutes.

Cleanup receipts contain status/counts and kept-output paths, not conversation
content or credentials. Partial failures remain visible and are never blindly
replayed. Reopen the panel after reconnect to inspect a pending receipt. SQLite
compaction runs when capacity/locks permit; otherwise compaction remains pending.
Estimated data deletion differs from disk space immediately returned.

This cleans local Harness storage. Provider-hosted DeepSeek chats and copies in
user-created backups/exports remain. Native Archive retains its data. The pinned
SDK has no public per-row deletion/menu extension; this uses its supported Settings
section slot and authenticated request fence without patching installed dependencies.

Validation, exclusively against disposable data:

```text
deepbridge --self-test 11
node --test tests/chat_cleanup.test.mjs
.venv\Scripts\python.exe scripts/check_chat_cleanup_ui.py
```

The last command runs the installed native SDK and disposable Chromium with a
fake loopback gateway that forbids provider calls. It exercises the real UI,
shutdown/restart, deletion across two projects, referenced-context removal,
child-job admission fences and kept outputs. Never use research chats
as deletion-test fixtures.

## Module boundaries

`harness/chat-cleanup/selection.mjs` resolves selected archived roots and their
owned subagents without selecting independent forks or unrelated sessions.
`storage.mjs` inventories native files and archive records;
`index.mjs` admits preview/commit requests and owns receipt reconciliation.
`app/cli/chat_cleanup.py` performs idle, leased native deletion after graceful
shutdown. `app/chat_cleanup.py` removes the matching main/search continuation
namespaces and completed multipart artifacts. Shared backing files remain only
when another chat owns a continuation manifest; the deleted chat's manifest is
removed. Unfinished or uncertain submissions require inspection first.

`harness/project-memory/store.mjs` owns deleted-source markers and citation
availability; `evidence.mjs` reports missing deleted sources without restoring
them. The marker stores only the deleted session ID, never its prompt or context.
`harness/operations/trace.mjs` normalizes current/legacy SDK lineage for activity,
skills and recovery. Preserve these boundaries when updating the SDK.
