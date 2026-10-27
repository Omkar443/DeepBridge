# 9. Authenticated targets, identities, SSO and SPA rendering

Owner: `app/target_browser.py`, `target_lifecycle.py`, `target_login.py`,
`target_research.py`, `target_application.py`, `target_identity.py`,
`target_policy.py`, `target_http.py`, `harness/target-browser/`.

Symptoms: login appears lost, anonymous/authenticated results identical, app
shell has no data, blocked bundles, off-target navigation, browser unavailable.

1. Run `deepbridge --doctor 9`. This reads counts only: sessions, live contexts,
   pending login and active actions. No cookies, account labels, URLs or evidence
   are included. A completed human login is not proof of authenticated testing.
2. Inspect target status through Harness: correct declared host/scope, account
   label/profile and role. For two accounts use separate identities; never load
   account A storage into account B or into anonymous contexts.
3. Use the human login flow and verify the signed-in account on the real page.
   Then compare a known protected workflow and its data response. HTTP 200,
   cookie names or a role label alone cannot verify authentication.
4. For an empty SPA inspect scoped resource/API evidence and asset/application
   policy. Trusted CDN assets and authorized API origins are separate from
   granting research scope to every host. SSO may require human navigation.
5. Lifecycle recovery can reopen owned pages/contexts with their original policy
   and profile. Read operations can retry only when proven safe. For a mutating
   or uncertain action inspect its durable receipt; never replay it automatically.
6. Run `deepbridge --self-test 9` against the disposable local target. Cover
   account A/B/anonymous isolation, human-page preservation, failed navigation,
   SPA scripts, scope/redirect enforcement and action uncertainty.

Success: real protected data under the intended account, anonymous controls,
isolated evidence and recoverable browser failures. Do not tailor recovery to a
single commercial site or suppress scope errors to make a test appear successful.

Deep workflow ownership: see `WEB_AUDIT.md` and `app/web_audit/` for queue, recon,
map, recipes, identity proof, verification, coverage and benchmarks. Diagnose its
typed reason before changing target transport. Search/operator limitations and
manual reasoning tasks are explicit; do not suppress them or fabricate coverage.

Shared budget ownership: `app/shared_budgets.py` and `shared_budget_transport.py`.
Retest/report ownership: `app/retest_workbench.py`, `app/api/retest.py`.
Area 9 registers their real request, identity, stale-snapshot and integrity tests.
These settings must not dispatch target requests or accept labels as identity proof.
