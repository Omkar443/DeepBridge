---
name: hunt-resource-consumption
description: "Assess resource amplification, quotas and third-party spending controls in an authorized web/API audit using bounded measurements. Use for expensive queries, transformations, pagination, fan-out and metered integrations."
metadata:
  domain: web
---

# Resource consumption and spending controls

Determine whether a caller can cause resource use or cost outside its allowed
budget. Prefer local/staging measurement and configuration/source review. This
skill is not a load-test authorization and does not require exhausting a service.

## Establish limits before measurement

Identify the operation's expected CPU/memory/time, storage, output size, fan-out,
provider calls or token costs. Read [budget cases](references/budgets.md) for the
relevant resource. A missing visible rate-limit header is not proof of no quota.

Record the authorized request count, maximum input/output, concurrency, wall-clock
time and permitted spend. Default to sequential, small, reversible examples.
Unknown cost or unclear availability-testing permission means use source/config
review or a local fixture and report live coverage blocked. Do not send SMS,
email, paid model calls or transactions merely to demonstrate possible billing.

## Controlled procedure

1. Measure one ordinary, permitted baseline using a disposable object. Record
   client duration separately from server metrics; network delay is not CPU use.
2. Select one dimension: page size, nested query fan-out, number of operations,
   transformation outputs, compressed/decompressed size, retention or provider
   invocations. Use only small adjacent values within the declared envelope.
3. Compare per-request limits with per-user, tenant, API-key and provider budgets.
   Separate shared limits from intentionally independent tenant allocations.
4. Inspect accounting at reservation, execution, retry, cancellation and failure.
   Batching or concurrent requests may expose accounting gaps; reproduce those
   with an instrumented local model unless explicit live concurrency scope exists.
5. Use counters, bounded output sizes, trace receipts or configuration to verify
   the work performed. Extrapolation must be labeled an estimate with assumptions;
   a low-cost sample does not prove production exhaustion or an actual bill.
6. Stop before the next request would exceed any bound; stop on unexpected error
   rates, sustained latency, growth or unanticipated downstream calls. Preserve
   uncertain charge/reservation state rather than blindly retrying an operation.

## Interpret and report

A finding needs a demonstrated caller-controlled budget violation and concrete
impact supported by evidence. Expensive intended functionality, an absent 429, a
single timing outlier or a theoretical infinite loop is not enough. Distinguish
request throttling, resource allocation, application quotas and monetary caps.

Return measured resource/cost units, authorized envelope, minimum reproducer,
relevant budget identity, expected limit, actual work, controls and uncertainty.
Avoid making a severity claim based on hypothetical traffic volume alone.

## Cleanup and local regression lab

Cancel only owned pending work whose state is known, remove temporary artifacts,
and verify reservations/spending counters settle according to the contract.
Run `python scripts/local_lab.py` for an offline, unit-cost model. It tests batch
fan-out, per-tenant isolation, concurrent reservations, invalid costs and partial
settlement. It produces no traffic or charges and is not a performance benchmark.

Reference: [OWASP API4: resource consumption](https://api-security.owasp.org/editions/2023/en/0xa4-unrestricted-resource-consumption/).
