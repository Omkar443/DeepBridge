---
name: hunt-authorization-lifecycle
description: "Test authorization across invitations, role changes, ownership transfers, sharing and offboarding during an authorized web/API audit. Use when access must change over time or differ across tenant and credential contexts."
metadata:
  domain: web
---

# Authorization lifecycle

Determine whether permissions follow the current identity, tenant, object owner,
and lifecycle state. Apply during requested web/API testing; an incidental URL
or a code-editing task is not a reason to start testing a service.

## Establish the policy

Use declared scope and owned accounts. For a multi-tenant product, use two owned
tenants when authorized; otherwise mark that boundary blocked or not applicable.
Record relevant roles, test objects, and intended policy from product behavior or documentation. A
cross-tenant collaboration feature can legitimately grant access. Unknown policy
is an unanswered question, not a failed control.

For each operation, record actor, tenant, credential type, object owner, current
grant, lifecycle state, expected result, actual result, and evidence identifier.
Use pseudonyms and credential labels rather than copying secrets into notes.
Distinguish operation permissions: read, list, edit, export, share, and administer.

## Test a transition

1. Establish an allowed control and a denied control using separate account
   contexts. Create a harmless canary object whose contents identify its owner.
2. Select one observed transition: invite acceptance/revocation, role downgrade,
   group removal, share expiration, ownership transfer, suspension or offboarding.
3. Complete it through the supported product flow. Confirm authoritative state;
   UI disappearance alone does not establish that permission was revoked.
4. Repeat the same operation using the former principal's existing cookie, PAT,
   API key or delegated token, as applicable. Also test a fresh credential if the
   principal can still obtain one. Keep identity and tenant contexts separate.
5. Compare direct-object, collection, bulk/export and alternate API surfaces only
   when they expose the selected operation. Read [transition cases](references/transitions.md)
   for edge cases and the evidence matrix.
6. Check actual data or persisted effects, not only status codes. Compare cached
   and fresh representations; distinguish already-downloaded data from new reads.

## Interpret the result

- Access is a finding when it contradicts the established policy and yields an
  unauthorized operation after any documented, applicable propagation window.
- Record timestamps and observed convergence. Do not invent a universal grace
  period, require instantaneous revocation without a policy basis, or treat a
  refresh failure as proof that an old access token was invalidated.
- Permission at initiation and permission at execution can differ; for queued
  jobs use `hunt-async-workflows` if available. Otherwise document that gap.
- Determine whether the defect is object, function, property or lifecycle
  enforcement. A single low-privilege actor does not demonstrate cross-tenant
  isolation; test that boundary explicitly with owned objects.

## Output and cleanup

Return the policy source, compact before/after matrix, independent control,
minimal reproduction, concrete effect and uncertainty. Separate confirmed,
not reproduced, and blocked cells. Restore test memberships/shares where safe;
remove canaries and revoke disposable tokens. Do not restore real offboarded
users or replay an operation with an uncertain result.

## Local regression lab

Run `python scripts/local_lab.py`. It exercises a disposable in-memory policy
model with positive and negative controls, legacy credentials, explicit shares,
and ownership transfer. Its intentionally vulnerable policy demonstrates stale
grants. Passing this lab checks the examples, not a target application.

Reference: [OWASP authorization testing](https://owasp.org/www-project-web-security-testing-guide/latest/4-Web_Application_Security_Testing/05-Authorization_Testing/).
