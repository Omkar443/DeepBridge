# Transition cases

Read only the cases matching observed product features. Preserve the product's
intended collaboration and delegated-access rules.

| Transition | Compare | Important countercheck |
|---|---|---|
| Invitation accepted, expired or revoked | Intended recipient, other owned recipient, pending and accepted state | A revoked pending invitation differs from revoking an already-created membership |
| Role downgrade or group removal | Old cookie/PAT and fresh session, read versus write | A separately owned object or explicit share may still grant access |
| Object moved or ownership transferred | Old and new tenants, list/direct/bulk APIs | Confirm move completion and whether old-owner collaboration was retained |
| Share revoked or expired | Recipient session and link/capability context | Previously downloaded data is not a new server-side read |
| User suspended or deprovisioned | Existing session, refresh, PAT, key, background result | Distinguish identity disablement from removing one tenant membership |
| API key rotated or scope reduced | Old key, new key, sibling operation | Label which credential actually signed each request |

Example evidence matrix (replace examples with observed policy):

| Actor | Credential label | Tenant/object | Operation | Before | After removal | Evidence |
|---|---|---|---|---|---|---|
| member-a | cookie-old | team-a/canary-a | read | allow | deny | request receipt + canary content |
| member-a | pat-old | team-a/canary-a | edit | allow | deny | persisted canary change |
| owner-a | cookie-owner | team-a/canary-a | edit | allow | allow | positive control |
| member-b | cookie-b | team-a/canary-a | read | deny | deny | unrelated-tenant control |

Record UTC timestamps for the transition, each request and propagation outcome.
If a result differs, isolate the credential, route, policy version and grant.
Do not assume that tokens must be bound to IP addresses or browser instances.
For bearer capabilities, evaluate possession and scope against their intended
sharing model instead of treating every holder as an unauthorized recipient.
