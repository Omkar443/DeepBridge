---
name: hunt-async-workflows
description: "Test authorization and lifecycle consistency in background jobs, exports, imports and report generation during an authorized web/API audit. Use when submission, processing and result retrieval happen at different times or through different endpoints."
metadata:
  domain: web
---

# Asynchronous workflow security

Follow a disposable job from submission through execution and result retrieval.
Use only observed, authorized workflows. Do not start jobs merely because their
names appear in a bundle or API schema.

## Define the authorization timeline

Map submit, status/list, execute, result generation, download, cancel, retry and
expiry. Identify principal, tenant, input objects, output location and any
delegated service identity at each boundary. Read [lifecycle cases](references/lifecycle.md)
when a workflow includes role changes, retries or capability links.

Establish whether the product intentionally uses an authorization snapshot or
current permissions at execution/download. These are different valid designs;
record the promised behavior before classifying a result. Completion after
revocation alone is insufficient to prove unauthorized access.

## Controlled procedure

1. Submit a small owned canary job and record its returned ID, timestamps and
   expected output. Verify status and result from its authorized account.
2. From an owned second account/tenant, vary one job ID or input reference at a
   time. Test list, status, result and cancellation separately: metadata disclosure
   can differ from the right to retrieve or mutate a result.
3. For a selected policy transition, pause a local/staging worker when available
   or use an intentionally small pending job. Revoke a grant before execution,
   then before download in a separate run. Never create a large queue to force a
   race or delay. If timing cannot be controlled, report that limitation.
4. Observe which identity reads input and which identity authorizes output.
   Confirm contents with harmless owner-specific canaries and authoritative
   state; different status codes alone do not establish a cross-tenant effect.
5. Check result locators, retention and signed-link scope. Possessing a bearer
   download link can be the intended model; demonstrate an unauthorized way to
   obtain it, excess scope, or contradiction of a promised revocation guarantee.
6. Exercise cancel/retry only on owned disposable jobs. Verify whether a canceled
   job still publishes results or retries repeat side effects. Use receipts and
   idempotency semantics to resolve uncertain outcomes before any retry.

## Proof and false positives

Record a timeline containing actor, tenant, credential label, state transition,
policy expectation and actual input/output access. Include an allowed owner and
an unrelated-user denied control. A status response with an error body is not
success; job completion is not proof of retrieval; an old downloaded copy is not
a new read. Distinguish authorization bugs from stale UI and eventual consistency.

For imports, demonstrate the persisted effect with a harmless test record. Do not
infer server execution from a submitted filename or a successful upload receipt.
Keep raw job payloads and credentials out of the report.

## Cleanup and local lab

Cancel outstanding disposable work, delete result artifacts when allowed, revoke
temporary links/credentials and restore test grants if appropriate. Do not replay
jobs with uncertain payment, notification or import effects.

Run `python scripts/local_lab.py` for deterministic local cases covering snapshot
policy, current-policy execution, cross-tenant result access, cancellation and
retry idempotency. The model deliberately avoids a live queue or external service.

Reference: [OWASP business logic testing](https://owasp.org/www-project-web-security-testing-guide/latest/4-Web_Application_Security_Testing/10-Business_Logic_Testing/).
