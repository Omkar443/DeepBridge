# Authenticated target audits

Start Harness with `deepbridge --think`, then declare a target in your own chat:

> Test example.com authenticated and unauthenticated.

Harness can use `target_browser open` to create the dedicated target profile.
For opening only, requests such as **Open https://example.com/login in a new tab**
are accepted without requiring a testing verb. **Open Flipkart login page** maps
to the exact named origin `https://www.flipkart.com`; other brand names require an
explicit host. A local declaration refusal returns `target_authorization_required`
(403), not a transport outage. Opening alone does not instruct Harness to test.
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
(scheme, host and port) and account label has its own persistent profile.
`default` keeps the original profile. For another account, use
`--target-account account-b --target-role member` with `--target URL`, or ask
Harness to `open` that same human-declared origin with `account_label:"account-b"`.
Role labels are descriptions, not verified permissions. There are at most four
active target profiles, each with its own exact session ID. Evidence, login and
single-use approvals stay bound to that session. Closing one account does not
close the other; reopen it with the same origin and label to reuse its profile. DeepSeek's browser profile
is separate. The default read scope is `/`; narrow it with repeated read-path
flags. Writes are disabled unless both write paths and methods are declared.
CLI reopening or a new login revokes pending approvals. Chat discovery/open reuses
a healthy existing profile without resetting its authentication or login wait.
Close it with `deepbridge --gateway-only --close-target SESSION_ID`. Evidence is retained.

If a tab closes unexpectedly, browser-dependent tools restore a suitable tab or
create another in the existing context automatically, retaining its cookies. If
the browser process closes, tools reopen the same persistent profile and scope;
normal human login/readiness may then be required. Anonymous HTTP GETs keep
working even while the browser is closed. Explicitly closing/unregistering a
target removes the session and is respected. Browser recovery happens before
target dispatch, never by replaying a failed or uncertain request. An unavailable
browser launch enters a bounded cooldown while independent anonymous work remains
available. Login waits also recover their browser without model polling.

When authentication is needed, authenticated `get`, `compare`, `page` and `propose`
automatically open the human login flow before dispatching the requested check.
This also applies to profiles opened from the CLI that are still in manual login.
Explicit `login` opens the same flow: the target page and a local **Resume
testing** dialog. The dialog briefly comes to the front, then releases its topmost
position so Chromium remains usable. Log in/MFA/SSO in Chromium, then click Resume. The tool waits
outside model generation with bounded local long-polls, not repeated DeepSeek
prompts. Anonymous GETs do not clear or take over the human login window.
Authenticated testing waits for human readiness. Readiness itself does not prove
login: compare an appropriate account endpoint and inspect actual responses.

If the dialog is unavailable, paused or expired, finish login and say **Login
complete** in Harness chat for the sole default profile. Named accounts require
the exact label, such as **Login complete account-b**. When multiple profiles share
an origin, the original profile requires **Login complete default**. The dialog
identifies its exact account and role. `resume` accepts a direct human confirmation, never
model/page claims. A new human confirmation can also release an existing wait.
Unchanged failed waits do not repeatedly reopen dialogs. A wait expires after
twenty minutes with a recoverable state; the browser and pending work remain.
Direct service/CLI clients retain their existing first-test behavior; the Harness
plugin requires explicit human readiness before using a manual profile.

The human login window remains native and human-owned throughout testing. Testing
uses a separate temporary Chromium context. Scoped mode copies the primary
origin; application mode mirrors this target's dedicated profile for multi-host
cookies, localStorage, sessionStorage and IndexedDB locally in memory. No session
state file or credential value is supplied to DeepSeek. A changed human session
refreshes this private testing context; testing cookie rotations cannot overwrite
the human cookie jar. Closed/crashed testing tabs rebuild independently. A failed
human navigation gets one native login-page restoration per cooldown.

Authenticated requests use Chromium's native network stack rather than an HTTP
proxy taking over the human page. Anonymous requests use a separate HTTP client.
`authentication_verified:null` and `authentication_state:unverified` mean unknown,
not logged out. Evaluate actual scoped account evidence before drawing conclusions.
The service learns CDN asset origins from the human window's normal resource
loads. Scoped testing can load those assets, including bundles outside the target
read-path prefixes. `page` serves the bounded captured response as a real browser
document with its original CSP and waits up to six seconds for app requests and
body observations. `render_settled:false` explicitly marks unfinished activity.
It captures up to 64 fetch/XHR responses at 256 KiB each in `network_responses`,
with exact URL, status, bounded request/response body, hash and completeness
metadata. Use `evidence` / `search_evidence` with `view:network_responses` for full
retained content; previews are limited independently. Header visibility is explicit.
Oversized response bodies remain marked truncated; inspect their approved API
URL directly with a larger GET capture when needed.

By default API writes still need exact approval. Downloads, WebSockets, service
workers and requests to unapproved origins stay blocked. Opaque redirect bodies and missing native
header events are marked incomplete, preserving the captured result without a
second request. Use `get` to inspect a redirect, then explicitly read its destination.
Manual login may use the site's normal SSO.
Rendered pages use bounded captured HTML in the isolated context; document CSP,
cross-origin dependencies and browser-bound credentials can limit rendering or
session portability. Such gaps remain explicit rather than being called a failed login.

For a test account that the human explicitly authorizes for full application
actions, enable its persistent application policy through the trusted local CLI:

```bash
deepbridge --think --target https://example.com --target-application-access \
  --target-asset-origin https://cdn.example.net \
  --target-application-origin https://api.example.com
```

In this mode native app requests discover public CDN/API origins from actual
browser traffic, without company names, host templates or manually assembled
lists. It also supports dependencies on domains different from the target's.
Public targets cannot use discovery to access loopback/private-address services.
Explicit origins remain available for controlled/internal dependencies.
Native app requests and explicit `request` calls can use the target
and approved application origins without per-action dialogs. Human-observed API
origins are also available to the app. `get`, `compare` and `request` accept a full
approved API URL in `path`; CDN URLs allow read-only inspection of shipped bundles.
Status reports `application_access`, `asset_origins` and `application_origins`.
The policy persists under `.data/target-application-policies.json`; the authenticated
local `/internal/target-browser/application-policy` endpoint can update or revoke
it without closing the human window. The model tool cannot grant this permission.
Durable receipts and no replay of uncertain writes still apply in this mode.

The human can select the preference for all future explicitly declared targets:

```bash
deepbridge --gateway-only --target-default-access application
# Restore per-target opt-in for future workspaces:
deepbridge --gateway-only --target-default-access scoped
```

This writes `__defaults__.application_access` in the same policy file. Explicit
per-target settings override the default. The authenticated local
`/internal/target-browser/application-defaults` endpoint manages the same preference;
it is intentionally absent from model tool operations. Normal browser CORS,
MFA/CAPTCHA and site access policies still apply; no renderer can guarantee that
every third-party website will permit automation.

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

With application access disabled, every write needs a separate desktop approval, even inside the declared write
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
