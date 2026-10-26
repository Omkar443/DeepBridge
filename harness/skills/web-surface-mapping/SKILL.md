---
name: web-surface-mapping
description: Map routes, forms, APIs, parameters, object clues and identities from observed evidence during a web audit. Not a standalone code or binary analysis workflow.
metadata:
  domain: web
---

Use `web_audit inventory` and `plan`. Inspect their pagination. Routes from JavaScript, DOM, search and network traffic retain different provenance; an observed URL or 200 shell is not existence/authorization proof.

Map method, parameter names, form/API fields, relevant application features, actual object identifiers and account contexts. Use missing-route controls to distinguish SPA fallback/WAF/CDN output. Do not infer private ownership from an object ID or role label.

For authenticated SPA evidence, use the existing human login profile and rendered `target_browser page`/network evidence. Bind each account before ingesting its evidence into the primary run. The engine schedules authenticated rendering for bound accounts. Anonymous HTTP and authenticated rendered observations are separate capabilities; unsupported anonymous-browser semantics remain explicit gaps.

New features select additional recipes. Method-specific POST/PUT/PATCH/DELETE workflows need real application requests through the existing policy, followed by evidence-backed assessment. Do not turn them into GET tests or mark them covered because their form was discovered.
