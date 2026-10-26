---
name: web-workflow-testing
description: Perform owned account, tenant, sharing, upload, export, payment and integration procedures selected during an active web audit. Does not authorize new targets or unrelated actions.
metadata:
  domain: web
---

Follow the selected recipe's invariant and native vulnerability guide. Reuse granted target permissions. Map creation/read/update/share/revoke/export/job/delete transitions using disposable owned data, positive controls, account/role comparisons and cleanup.

Open distinct account profiles with `target_browser` when needed, let the human log in normally, then capture a known account JSON response. `web_audit bind_account` record example: `{"name":"account-a","source_session_id":"from open","evidence_id":"captured GET","subject_pointer":"/user/id"}`. Use observed JSON paths, not this example blindly. Bind account-b from its own proof. Roles are labels until permissions are demonstrated.

For automatic owned-object comparison, capture account A's object and bind: `{"name":"owned-item","owner":"account-a","evidence_id":"owned response","marker":"distinct private test marker","owner_pointer":"/owner_id","privacy_pointer":"/visibility"}`. The engine checks subject, ownership and private visibility and revalidates accounts before testing. Other response shapes remain available for a guided procedure; use the appropriate manual recipe and genuine evidence rather than fabricating the binding.

For sharing, invitations, uploads, exports, sandbox payments, webhooks, OAuth and passkeys, perform only applicable concrete workflows. Preserve exact methods and source data; observe real state and counterevidence. A refused/uncertain consequential request is handled through its receipt, never blind replay.
