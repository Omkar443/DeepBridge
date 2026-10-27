# Asynchronous boundaries

| Stage | Binding to inspect | Countercheck |
|---|---|---|
| Submit | Caller -> tenant -> each input object | Owned allowed input and owned other-tenant denied input |
| Queue/execute | Job owner and input grant, policy snapshot/version | Documented snapshot versus current-policy behavior |
| Status/list | Job visibility and metadata scope | Guessable IDs alone are not a vulnerability |
| Publish | Output tenant, owner, storage key and retention | Result contents and authoritative owner |
| Retrieve | Current grant or deliberately scoped capability | Sharing design, expiry, method and object binding |
| Cancel/retry | Caller rights and idempotency scope | Acknowledged cancellation can be best-effort; check product contract |
| Delete/expire | Result retention and ability to retrieve new copies | Cache/browser downloads are not new origin reads |

For tenant switches, label the tenant at creation and the tenant effective during
later calls. A worker's service account may legitimately access many tenants;
the relevant boundary is what the requesting user can cause it to process.

Separate these hypotheses: read another job's status; download another result;
export forbidden input via one's own job; alter another job's state; repeat a
non-idempotent side effect. Do not roll them into one undifferentiated IDOR.

Suggested evidence: submit receipt; input owner canary; revocation receipt/time;
worker start/finish when available; result owner/location; download receipt and
canary; independent owner control. Missing worker visibility is an explicit gap.
