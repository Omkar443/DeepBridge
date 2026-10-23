# Authenticated target audits

Start Harness with `deepbridge --think`, then declare a target in your own chat:

> Test example.com authenticated and unauthenticated.

Harness can use `target_browser open` to create the dedicated target profile.
Opening is authorized from an unambiguous target declaration in durable human
messages. Page links, tool output, quoted documents and subagent reports cannot
approve another origin. Chat opening grants read-only scope on that exact origin
(including port), preserves existing restrictions, and does not authorize redirects
to another host. For custom scope or multiple targets, use the launcher:

```bash
deepbridge --target https://app.example.test \
  --target-read-path /app --target-read-path /api \
  --target-write-path /api/test-records --target-write-method POST
```

Log in yourself in the separate visible Chromium window. Each canonical origin
(scheme, host and port) has its own persistent profile. DeepSeek's browser profile
is separate. The default read scope is `/`; narrow it with repeated read-path
flags. Writes are disabled unless both write paths and methods are declared.
CLI reopening or a new login revokes pending approvals. Chat discovery/open reuses
a healthy existing profile without resetting its authentication or login wait.
Close it with `deepbridge --gateway-only --close-target SESSION_ID`. Evidence is retained.

When authentication is needed, `login` opens the login page and a local **Resume
testing** dialog. Log in/MFA/SSO in Chromium, then click Resume. The tool waits
outside model generation with bounded local long-polls, not repeated DeepSeek
prompts. Anonymous GETs do not clear or take over the human login window.
Authenticated testing waits for human readiness. Readiness itself does not prove
login: compare an appropriate account endpoint and inspect actual responses.

If the dialog is unavailable, paused or expired, finish login and say **Login
complete** in Harness chat. `resume` accepts a direct human confirmation, never
model/page claims. A new human confirmation can also release an existing wait.
Unchanged failed waits do not repeatedly reopen dialogs. A wait expires after
twenty minutes with a recoverable state; the browser and pending work remain.
CLI sessions retain their earlier first-test/manual-login behavior for compatibility.

The first authenticated testing action clears existing page scripts and
popups, and arms context-wide request controls. Subresources and frames must stay
on the approved origin and read paths. Page redirects, downloads, WebSockets,
service workers and unapproved writes are blocked during testing. Use `get` to
inspect a redirect response, then explicitly read its approved destination.
Strict subresource scope can prevent pages requiring outside CDNs from rendering;
scoped API requests remain available. Manual login may use the site's normal SSO.

Use the Harness `target_browser` tool:

| Operation | Behavior |
|---|---|
| `open` | Profile for the exact human-declared target, read-only by default |
| `login`, `resume` | Human login/Resume wait and direct-human chat fallback |
| `list`, `status` | Registered targets, declared scope and manual-login state |
| `page`, `get` | Rich DOM/HTML/forms/links/scripts/network or scoped HTTP evidence |
| `compare` | Same GET with an isolated anonymous client and the authenticated session |
| `propose` | Show the exact target, method, path, identity and body in a local desktop dialog |
| `approval` | Read pending/approved/denied/consumed/expired state using `approval_id` |
| `request` | Submit the exact approved request once; no retry on timeout or failure |
| `recheck` | Reproduce a captured GET using `evidence_id`; writes are never automatically replayed |
| `evidence`, `search_evidence` | Exact selected-view pages or literal excerpts, with hashes and offsets |
| `result` | Durable action receipt by `action_id`, with no target request replay |
| `snapshot`, `plan` | Fingerprint sources, compare application observations and select affected checks |
| `finding`, `coverage`, `records`, `report` | Persist research state and show unfinished work |

Every write needs a separate desktop approval, even inside the declared write
scope. The approval expires after five minutes and is bound to exact request
bytes and identity. Changed bodies, different targets and replayed approvals fail.
Closing or failing the desktop dialog denies the action. Known consequential GET
paths also need approval; all GET endpoints in the declared read scope must be
chosen responsibly because applications can attach side effects to arbitrary URLs.

Cookies and captured authorization/CSRF/API-key headers remain local. The service uses
cookies and same-origin auth headers observed during manual login for authenticated
requests. Anonymous requests use a separate cookie jar and no captured auth headers.
Tool responses and stored captures redact known cookie/auth values and common
credential fields. Raw credential headers and browser storage are not tool outputs.
Response content can still contain application secrets not recognized by redaction;
review evidence before sharing it. Profile and audit directories are private local
data and excluded from the portable source export. Browser tests use disposable
local servers and synthetic accounts.

## Evidence and findings

Each observation receives a random evidence ID, capture time, request method/path,
identity, response, response hash, truncation flag and local snapshot ID. Request
and response bodies are captured after credential redaction, not silently described
as raw bytes. The initial text preview is 48,000 characters per view. Retrieve exact
remaining data with `evidence`, `id`, `view`, `offset` and `limit` (up to 96,000
characters per page); `next_offset`, view hash and total length describe the exact
range. Views include `record`, `request`, `body`, `visible_text`, `html`, `headers`,
`links`, `forms`, `scripts` and `network`. `search_evidence` returns literal matches
and original offsets, not a model summary or proof of full-source review.

Responses retain all ordinary/custom and duplicate headers; cookie attributes are
available without values. Meaningful query parameters, business IDs, roles,
permissions, application errors, code and counterevidence remain intact. Short
preference-cookie values do not corrupt matching ordinary words or numeric IDs.
Credential redaction preserves JSON structure and masks credential HTML fields.
Page capture includes original HTTP evidence plus rendered structure and explicit
collection/preview limits. Rendering failure can return the already captured HTTP
response with `page_available=false`; it does not silently replay navigation.

The default streamed capture is 1 MiB. Explicitly set `capture_bytes` between
64 KiB and 16 MiB for a new permitted observation when more data is needed. Never
retry an uncertain write. Page subresources remain bounded at 1 MiB. Truncated or
lossily decoded captures cannot close reviewed coverage or support reproduced or
verified findings. Capture completeness/decode flags follow every evidence page
and search. Original decoded-body hashes are labelled as complete or captured-prefix
hashes; redacted view hashes are separate. Binary content needing another decoder
remains an explicit gap instead of being presented as complete text evidence.

Example finding record (pass as JSON in `record`, with `id="F-1"`, `revision=0`):

```json
{
  "status": "hypothesis",
  "claim": "A test account may be able to read another test account's record",
  "evidence_ids": [],
  "counterevidence_ids": [],
  "counterevidence": "Check ownership enforcement and an anonymous control",
  "poc": "Request the seeded test record as the two authorized test accounts",
  "impact": "Describe only the observed unauthorized access",
  "oracle": {"status": 200, "contains": "seeded test record marker"}
}
```

Records require expected revisions to prevent lost updates. Status can be
`hypothesis`, `reproduced`, `verified`, `rejected` or `blocked`. Reproduced findings
need complete evidence, PoC, impact and an oracle (`status` and/or `contains`) that
all supporting captures satisfy. Verified findings additionally require original
plus service-recorded recheck evidence, a counterevidence assessment, and a recheck
captured against the current snapshot. Put negative controls in counterevidence,
not supporting evidence. A recheck establishes an observation; assessing security
impact and reportability remains the researcher's responsibility.

## Source and application changes

For `snapshot`, supply `record` with a source inventory and explicit check mappings:

```json
{
  "files": ["app/auth.py", "app/routes.py", "app/billing.py", "app/catalog.py"],
  "checks": [
    {"id":"auth", "files":["app/auth.py"], "routes":["/api/me"], "permissions":["user"]},
    {"id":"billing", "files":["app/billing.py"], "routes":["/api/invoices"], "depends_on":["auth"]},
    {"id":"catalog", "files":["app/catalog.py"], "routes":["/api/catalog"]}
  ]
}
```

Harness hashes these files in its owning workspace; only paths/hashes reach the
service. Symlink escapes, absolute paths, credential files and oversized files
are rejected. Missing inventory files represent deletions. Include every relevant
source/configuration file in `files`, even if a precise check mapping is unknown.
For black-box targets use an empty source inventory and declared route checks.

Before `plan`, `report`, `finding` and `coverage`, Harness refreshes source hashes
and observed route fingerprints, including after restart. A changed mapped source
invalidates its checks and transitive dependents. A new/deleted unmapped source,
unknown changed route, scope change or mapping/permission change selects all
declared checks. Unchanged coverage is carried forward with provenance; affected
coverage needs fresh evidence. Application comparisons use credential-redacted content/status, security and custom
headers, and cookie-policy fingerprints. Timing, dates, request IDs and credential
rotation alone do not invalidate coverage; cache expiry is compared relative to
response date. Cookie flags, application revisions and meaningful content changes
still invalidate affected checks. Upgrading older fingerprint policy conservatively
invalidates coverage once. Unvisited routes are not automatically monitored.

Coverage records use `status` (`in_progress`, `blocked`, `reviewed`), current
`snapshot_id` and `evidence_ids`. Capture the baseline before testing, then record
fresh observations. Run `plan` again when a response changes. `report.complete`
requires all declared coverage reviewed and every finding verified against the
current baseline or rejected. Stale findings and blockers remain visible.

Scope and approval controls govern this service and its Harness tool. A model
with unrestricted shell/filesystem access under the same OS user is outside that
boundary; these controls do not create an operating-system sandbox.



## Recoverable failures and action receipts

Target tools return actionable blocked/waiting states for login failure, unavailable
browser/service, malformed responses, scope/validation failures and cancellation;
they do not throw those conditions as a failed model turn. Expected HTTP 401/403
from the target are actual observations, not automatically an account failure.

Network actions receive a durable `action_id`. The service binds it to the exact
request, records completion and evidence, and rejects reusing it with different
arguments. Concurrent duplicate IDs cannot send a write twice. If response delivery
is lost, the plugin reads `result` and returns a completed receipt without sending
the target request again. Unknown/running/interrupted receipts never mean nothing
happened. After service restart, unfinished receipts become uncertain, preserving
evidence for review. Only safe local metadata/evidence reads get one bounded
transport retry. Consequential target requests are never replayed automatically.

Live verification/authentication expiry, unsupported site behavior and outages can
still pause work. Fallbacks preserve evidence, pending work and the actual blocker;
they do not fabricate success, bypass scope or promise indefinite error-free uptime.
