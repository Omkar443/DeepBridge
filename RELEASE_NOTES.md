# DeepBridge 0.7.1 — audited stability repairs

## Cleanup and gateway follow-up

- Permanent deletion removes the chat's saved context, checkpoint/manifest and
  continuation parts even when other memory records cite it. Deleted-source
  markers prevent resurrection; dependent evidence is explicitly unavailable.
  Project directories and source files remain protected.
- Completed shared continuation manifests can be detached per chat; backing
  files still owned by another chat are removed when that final owner is deleted.
- A centralized SDK lineage adapter handles current `parentSession` metadata and
  older persisted headers for activity, recovery and skills. Independent forks
  keep their copied logs. Cleanup previews explicitly include owned subagent
  sessions, recheck ownership at commit and preserve unrelated chats.
- Gateway outages show actionable connection state and stop false loading
  messages. Submitted mutations are not automatically replayed.
- The Windows helper anchors configuration and key lookup to the installation
  directory. Coordinated updates launched from a separate project no longer
  read that project's settings or fail to locate the managed gateway key.
- Native browser verification covers all seven Settings features, four offline
  rehearsal classes, real child-job idle fences and cleanup across two projects.

See [VALIDATION.md](VALIDATION.md) for measured results and limits, and
[CHAT_CLEANUP.md](CHAT_CLEANUP.md) for module ownership.

## Original audit repairs

This release repairs the 18 issues identified in the cleanup and features 1–7
audit. Repairs were implemented and checked sequentially. Private chats,
evidence, profiles and project files are outside source updates.

| Audit ID | Repair |
|---|---|
| H01 | Read earlier recovery events through a narrow owned persistence adapter; retain original bytes and validate all other required events. New on-disk notices carry an ignorable marker. |
| H02 | Reject Windows junctions, resolved escapes and linked fixture storage before reading, writing or removing it. |
| H03 | Save cleanup receipt identity before dispatch and reconcile lost replies for both permanent and cache-only cleanup without resending. |
| H04 | Persist update transitions before publishing them; storage failures leave staging retryable and gateway admission open. |
| H05 | Validate skill receipt structures without blocking startup; retain malformed bytes in quarantine before a new evaluation. |
| H06 | Journal skill replacements and recover complete previous/committed versions after interruption; preserve ambiguous/local edits. |
| H07 | Include ancestor-project `.agents`/`.dsh` roots and observed configured roots in the skill catalog. |
| H08 | Index immutable turn boundaries so long turns retain elapsed time and shared trace correlation. |
| H09 | Clear obsolete recovery waits when real stream/model/tool progress resumes. |
| H10 | Persist rehearsal start/result before reporting them; failed writes cannot claim phantom running work or durable success. |
| H11 | Offer hash-bound retirement previews for corrupt/incomplete fixtures; refuse links and unknown files. |
| H12 | Redact common quoted JSON, single-quoted, escaped and header/cookie credential assignments from report notes. |
| H13 | Reject retest equivalence when captured noncredential headers or capture operations differ. |
| H14 | Show unavailable chat discovery separately from a genuinely empty archive. |
| H15 | Keep Recovery errors separate from successful Activity polling. |
| H16 | Clear and restore budget target selections without losing the policy form. |
| H17 | Clear recovered polling errors without hiding action errors. |
| H18 | Restore clean UTF-8 punctuation in Retest and its generated client. |

## Compatibility and recovery

The pinned SDK remains `@deepseek-ai/dsh@0.1.5-rc.3`; installed dependencies are
not patched. DeepBridge disables the stock JSONL provider in its owned composition
and inserts the compatibility adapter using the same private session root. Run
through `deepbridge` to apply it. Original recovery logs are not rewritten or
deleted. Unrelated unsupported/corrupt logs still require inspection.

Incomplete promotion transactions are reconciled only when hashes and ownership
establish a complete previous or committed bundle. Earlier receipt-verified orphan
backups can be restored while candidate files remain retained. User edits are
never overwritten to force recovery.

## Validation

The expanded installed-SDK browser fixture checks normal Settings flows and
injected listing/polling failures, accepted lost cleanup replies, recovery-error
isolation, target deselection/reselection, quoted-credential redaction and corrupt
fixture retirement. Local tests include real Windows junctions, abrupt promotion
process exits, storage-write failures, long turns and all four isolated Chromium
HAR scenarios. Current totals and release activation evidence are recorded in
[VALIDATION.md](VALIDATION.md).

No finite test run makes future failures impossible. Sanitized HAR rehearsals
exercise local failure classes rather than certifying a live provider/target fix.
Budget scope remains managed target tools with configured cost estimates and
conservative in-flight/unknown transfer accounting. Inspect and approve report
previews before sharing; redaction is not a substitute for that review.
