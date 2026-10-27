---
name: hunt-xs-leaks
description: "Investigate cross-origin information inference through browser side channels during an authorized web audit. Use for XS-Search, load/error events, frame or timing observations where direct response reading is unavailable."
metadata:
  domain: web
---

# Browser XS-Leaks

Demonstrate whether an attacker-controlled origin can infer a protected fact in
an owned victim account without directly reading its cross-origin response.
An endpoint response difference observed by an HTTP client is not browser proof.

## Define the inference

Name the specific sensitive fact and intended attacker knowledge. Use owned
accounts and synthetic records, not real-user searches. Identify the mechanism:
load/error events, frame/window properties, redirects, cache behavior or timing.
Read [browser controls](references/browser-controls.md) for selecting controls.

Record browser/engine version, both origins and sites, cookie settings, extensions,
cache state, authentication state, applicable COOP/COEP/CORP/CSP/Fetch Metadata
and embedding policy. Cross-origin is not synonymous with cross-site. A fixture
on two localhost ports does not validate third-party-cookie behavior.

## Validate in a browser

1. Establish two known victim states that differ only in the proposed fact.
   Confirm both through the victim's own authorized view.
2. Run the probe from the separate attacker origin without victim credentials
   being copied into script. Observe only information available to that origin.
3. Compare state A/B with interleaved trials, an unrelated endpoint/control and a
   mitigated or constant-response case when available. Use a held-out sequence
   of known states to measure inference accuracy rather than cherry-picking.
4. For timing, report distributions, sample count, order, effect size and errors.
   Control server load, connection reuse, caching and timer resolution. Do not
   use one slow request or a universal mean-plus-sigma cutoff as proof.
5. Verify the victim actually sends the required cookies and browser policies
   allow the proposed observation. A blocked resource or identical error event
   can eliminate the inference. Attacker JS must not read the protected response.
6. Retest with the relevant protection enabled when a local/staging fixture
   permits it. Attribute which mechanism changes; headers alone neither prove
   vulnerability nor prove comprehensive protection from all XS-Leaks.

## Interpret and report

A confirmed result requires reproducible inference of a policy-protected fact
under realistic attacker prerequisites, with controls and error rate. Login
state may be public by design; an observable event without sensitive inference
is insufficient. Report browser limitations and required user interaction.

Keep response-reading XSS/CORS bugs separate from inference-only behavior. Stop
when the authorized trial/time budget is reached or required state cannot be
established. Close test windows, remove canary records and restore the browser
settings changed for the fixture.

## Local browser regression lab

Run `python scripts/local_lab.py` with a Python runtime that already has Playwright
and a locally available Chromium browser. To use an existing system browser,
add `--channel msedge` or `--channel chrome`. The script binds two ephemeral loopback
ports, uses synthetic states, tests vulnerable image events and a CORP-protected
case, then shuts down servers/browser. It does not install browsers or contact a
remote target. Missing runtime/browser is a blocked lab, not a passed result.

Sources: [XS-Leaks Wiki](https://xsleaks.dev/),
[MDN CORP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Cross-Origin_Resource_Policy).
