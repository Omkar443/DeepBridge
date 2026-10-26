---
name: web-identity-matrix
description: Compare anonymous and multiple owned accounts or roles during an active web/API audit. Use for web authorization and tenant isolation, not binary reverse engineering or unrelated tasks.
metadata:
  domain: web
---

# Web identity and object matrix

Apply only inside a human-requested web/API security test. Use separate
`target_browser open` calls at the SAME declared origin with `account_label`
`account-a` and `account-b` (and a distinct role label only if the human provided
it). Preserve returned session IDs. Never swap/export credential values to the
model, shell, notes or another account profile.

## Confirm prerequisites

- Use each profile's login/Resume flow. Fallback confirmations are account-specific:
  `Login complete account-a` and `Login complete account-b`; default needs its
  own label when several profiles are open. Do not poll login with model turns.
- Establish private access with a meaningful endpoint and visible account-owned
  data. A cookie name, 200, public navigation bar or Resume click is not proof.
  `unverified` is unknown, not failed authentication. A login redirect is not a
  target authorization finding until identity and the intended endpoint are known.
- Record A's and B's own object IDs and positive controls from real evidence.
  Use harmless owned fixtures if the approved policy permits creation. Do not
  invent object IDs, enumerate strangers' objects or assume an empty account is
  the application's complete behavior.

## Build the matrix from observed operations

For each private object/operation record owner, tenant, intended role, state,
endpoint and positive-control evidence. Exercise:

| Request identity | Object | Expected behavior to validate |
|---|---|---|
| Anonymous | A's private object | Denied or intentionally public fields only |
| A | A's own object | Valid positive control |
| B | B's own object | Valid positive control |
| B | A's object | Denied unless a real share/membership grants access |
| A | B's object | Symmetric countercheck |
| Lower role | Higher-role operation | Server enforces the actual role boundary |

Use a consistent method, route, object state and request shape; vary the security
identity or ownership input deliberately. `compare` handles authenticated versus
anonymous for one session. For A versus B, issue each account's own request and
compare retrieved evidence locally. Evidence IDs are account-scoped: cite each
only in its owning session, linking the cross-account relationship in project
notes rather than copying foreign evidence IDs into that account's record.

Expand only to observed variants: list/detail/export/download, REST/GraphQL,
parent-child ownership, tenant membership, sharing/revocation, and asynchronous
job/result access. For writes, verify before/after state and effects under the
approved policy. Public objects, valid sharing and granted cross-role privileges
are counterevidence, not bypasses.

Stop after the minimal supported violation. Record exactly which account could
access which owned object and what data/action crossed the boundary. A success
status with an error body, fallback shell or no actual state change is not proof.
Keep account identity uncertainty and missing second-account coverage explicit.
