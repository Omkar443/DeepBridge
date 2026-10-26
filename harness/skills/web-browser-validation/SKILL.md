---
name: web-browser-validation
description: "Validate SPA and browser-dependent security behavior during web/API testing: rendering, network evidence, origin controls and execution. Do not activate for standalone reverse engineering."
metadata:
  domain: web
---

# Browser evidence for web testing

Use only during an active human-requested web/API audit. `target_browser page`
captures a real document plus bounded rendered/network evidence. Inspect
`render_settled`, pending app requests, blocked resources, `page_available`,
fallback and truncation metadata before interpreting the result.

For an SPA shell, retrieve the observed scripts and `network_responses` views to
find actual endpoints and object IDs. Use `evidence` offsets/pages and literal
`search_evidence` queries for decisive sections. An unhydrated or blocked page
cannot establish that a feature or data API does not exist. Read complete decisive
content; retain any capture/decode/network limitation.

## Match the claim to the required observation

- XSS/HTML/DOM: separate raw reflection, parsed markup, executable sink and actual
  script execution in the correct origin. A stripped/encoded payload or JSON text
  is counterevidence. Stored/blind claims need the receiving view/callback and
  realistic victim prerequisites; no proof means hypothesis or blocked coverage.
- CORS: establish whether the browser can send required credentials and read the
  sensitive response from the proposed origin. Reflected Origin or missing headers
  in a raw HTTP test do not alone establish exploitability.
- CSRF: evaluate the browser's cross-site method/body/content-type, SameSite,
  origin/referer checks and actual state change. Removing a token in a same-origin
  request establishes only that narrow observation.
- Clickjacking: prove frameability and a meaningful actionable UI in the real
  browser context; a missing header alone does not establish a harmful action.
- Messaging/WebSocket: test origin binding and message effects with a protocol-
  capable authorized client; do not infer them from an endpoint name or status.
- OAuth/SSO: preserve redirect-chain evidence and account association. A third-party
  identity provider is not implicitly a new active target.

The existing target browser does not promise arbitrary JS evaluation, arbitrary
header injection, cross-origin PoC hosting or raw protocol concurrency. Check the
actual available tool contract. If a decisive experiment is unsupported, record
the exact missing capability and preserve the hypothesis. Do not fabricate a
browser result, treat a shell replay as equivalent, or change target policy to
obtain it. Use a human-authorized additional test setup only when available.

For read-only HTTP findings, obtain a complete scoped GET and service recheck.
For execution/state-change claims the current audit gate may not express every
oracle; retain reproduced evidence and limitations rather than falsely marking
the finding verified. See `web-coverage-and-recovery`.
