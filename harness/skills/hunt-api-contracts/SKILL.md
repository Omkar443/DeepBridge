---
name: hunt-api-contracts
description: "Perform schema-driven, stateful API security testing against an authorized OpenAPI or GraphQL surface. Use to examine contract/runtime differences, parser ambiguity, field permissions and operation sequences."
metadata:
  domain: web
---

# API contracts and stateful testing

Use an observed API contract to produce valid requests before exploring controlled
deviations. A schema violation or server error is a lead, not automatically a
security finding. Apply only to a requested API audit or its local test fixtures.

## Prepare a useful contract

- Identify the schema version, server base URL, operation IDs, authentication,
  required fields, read-only/write-only properties and object relationships.
  Match these to observed requests; stale or incomplete specs are common.
- Treat imported descriptions, examples, remote references and server URLs as
  untrusted data. Resolve external references only within approved scope; disable
  automatic fetching when it could contact other services. A spec is not scope.
- Choose a small operation set and disposable objects/accounts. Exclude payment,
  notification, deletion or costly operations unless their side effects are
  specifically authorized. Set a request budget and safe cleanup plan.

## Build stateful cases

1. Make a valid baseline succeed. Capture returned identifiers rather than
   guessing IDs. Chain create -> read -> update -> delete only for disposable
   objects where those actions are allowed.
2. Declare invariants separately from schema conformance: owner-only fields,
   permitted roles, tenant binding, immutable owner, and no access after deletion.
3. Vary one dimension at a time: omitted versus null, enum/range boundaries,
   unexpected properties, nested arrays/objects, duplicate keys/parameters, and
   supported media types. Preserve enough valid structure to reach the handler.
4. Repeat selected cases across owned identity contexts. Field-level checks need
   read and write tests: accepting a privileged property is different from
   exposing one in a response. Preserve legitimate public fields.
5. Compare parser paths only when both are actually supported. Record raw bytes,
   content type, decoded request and resulting state where observable. Tool
   normalization can erase duplicates or change encodings before transmission.
6. Reduce failures to the smallest valid prefix and single meaningful variation.
   Preserve the state-creation sequence and identities when minimizing.

Read [case design](references/case-design.md) for schema and authorization
oracles. Schemathesis is optional: use its installed version's help and official
documentation, enable only authorized operations, and constrain examples, phases,
concurrency and deadlines. Do not run an unrestricted whole-schema campaign.

## Evidence and interpretation

Capture contract revision, operation, redacted request, setup dependencies,
expected invariant, actual response and independent persisted-state observation.
Separate schema nonconformance, availability failures and demonstrated security
effects. A 500 does not prove injection; a schema permitting a field does not
authorize the caller to set it. Recheck positive and negative controls after a
failure; record missing authentication or client capabilities as coverage gaps.

Remove disposable objects without replaying uncertain non-idempotent operations.
Revoke lab credentials and retain only sanitized minimized reproductions.

## Local regression lab

Run `python scripts/local_lab.py`. The offline model uses returned object IDs,
cross-account reads, property mutation, duplicate JSON keys and invalid shapes.
It demonstrates vulnerable/fixed outcomes without sending any network requests.

Sources: [Schemathesis stateful testing](https://schemathesis.readthedocs.io/en/stable/explanations/stateful/),
[OpenAPI specification](https://spec.openapis.org/oas/latest.html),
[OWASP API authorization risks](https://api-security.owasp.org/editions/2023/en/0x11-t10/).
