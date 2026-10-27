# Budget boundaries

| Resource | Bounded observation | False-positive control |
|---|---|---|
| Pagination/output | Small permitted sizes, actual returned records/bytes | Server may cap silently rather than return 429 |
| Query/batch fan-out | Instrumented resolver/provider counts | One HTTP request can legitimately contain multiple metered operations |
| Image/PDF/archive processing | Small local fixture; output allocation | Compressed size is not a decompressed-size limit; do not use a live decompression bomb |
| Paid provider integration | Sandbox stub/counter, configured spend cap | Differentiate simulated cost, estimate and actual invoice |
| Queue/storage retention | Disposable local jobs and retained bytes | Expected retention or account storage allocation may be intentional |
| Retry/cancel/accounting | Local reservation/settlement ledger | Cancellation need not refund already-performed work |

Capture the effective identity for a limit: account, tenant, key, connection or
provider account. A control scoped differently from an HTTP header may still be
effective. Token/operation weighting can matter more than request count.

Use an explicit measurement envelope in notes:
`requests`, `concurrency`, `input_bytes`, `output_bytes`, `duration`,
`provider_calls`, `permitted_cost`, `stop_signal`. Values come from authorization
and known resource behavior, not a universal attack recipe.

For concurrent accounting, test atomic reservations and correct settlement in a
local harness. Check negative/overflow cost values, reservations repeated after
timeouts and partial work. Do not assume all unfinished reservations are free.
