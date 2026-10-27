# 8. Chat continuity, search and multipart delivery

Owner: `app/conversations/hybrid.py`, `checkpoints.py`, `delivery.py`, `transfer.py`,
`app/service.py`; `harness/project-memory/`, `harness/website-search/`.

Symptoms: unnecessary new chats, full history sent to the same chat, long ACK
transfers on every request, changed receipt, context errors after a restart.

1. Run `deepbridge --doctor 8`. Check checkpoint availability, error/damaged counts,
   reuse-until-failure and delivered-message-delta policy. This reports no chat URL
   or transcript. An old gateway without new fields is unverified, not healthy.
2. A normal continuation sends only undelivered messages/results. Search has a
   separate reusable lane. A replacement chat receives preserved full context,
   split only when the *per-message* size limit requires it. Zero turn/idle limits
   are intentional under reuse-until-failure; do not add arbitrary chat rotation.
3. Same URL alone is not continuity proof. Verify native public-tail fingerprint,
   request-prefix and tool-contract agreement. If a human changed the provider
   chat, preserve that fact; never mark unknown history as already delivered.
4. Inspect durable receipt state through existing diagnostics. For a changed or
   uncertain receipt, observe/reconcile that transfer; do not blindly resend all
   parts or activate an uncertain transfer. Never delete a checkpoint to “fix” it.
5. Corrupt records are quarantined privately and salvaged independently. Preserve
   original/quarantine, tombstones and pending receipts. Restore from a verified
   user-owned archive only after the process stops; never splice unrelated sessions.
6. Run `deepbridge --self-test 8`. Changes to DOM fingerprints also need area 2
   browser tests and restart/folded-history fixtures. Preserve byte/character
   bounds and exact original content; a summary must not silently replace evidence.

Success: one working chat across normal turns/restart, one reusable search lane,
new-chat-only full-context delivery, durable interruption recovery without loss
or duplicate dispatch. Checkpoint damage remains visible until actually resolved.

Verbatim is the default context policy. Inspect `context_policy` in preflight;
do not turn a capacity failure into an implicit archive handoff. Active manifest
and checkpoint citations restore complete originals. `source_read` retrieves exact
workspace character ranges. See `REASONING_INTEGRITY.md` and run
`deepbridge --reasoning-benchmark` after changes to these contracts.
