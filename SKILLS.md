# Harness testing skills

DeepBridge bundles 105 imported modules and ten Harness-specific web guides:

| Source | Imported modules | Focus |
|---|---:|---|
| Claude-BugHunter | 83 | Existing bug-hunting methodology and vulnerability classes |
| Trail of Bits skills | 12 | Source context, differential/variant review, false-positive checks, scan interpretation and local test design |
| UnboundCompute security-agent-skills | 9 | Webhook, signed URL, payment, passkey and canonicalization trust; source authorization/taint checks |
| Cloudflare security-audit-skill | 1 | Source-first security review and evidence-ledger methodology |

The native Harness `skill` tool lists and loads them on demand. Neither Claude
Code nor the downloaded/source checkouts are required after installation. The
original Claude-BugHunter folder and the three new checkouts were removed after
verifying retained content. Scanner engines and execution sandboxes are not
installed by importing these guides.

## When they apply

For a human-requested web/API security audit, Harness is instructed to load
`web-security-audit`, map the application, declare checks and select relevant
modules. The web workflow does not apply to standalone binary reverse engineering,
mobile analysis, ordinary coding, smart contracts or unrelated work. An incidental
URL in a binary/report/tool result is not an activation request. A request only
to open a login page stays limited to opening it.

Other imported domains retain separate descriptions and activation conditions.
The `tob-*` and `cf-source-security-audit` guides require a source-security-review
objective and available source/artifacts; they do not start a code audit during
ordinary binary reverse engineering. `uc-*` guides distinguish web versus source
testing in their descriptions. Missing tools, protocol controls and sandbox
capabilities remain explicit limitations, not passing tests.
Discovery makes skills available; it does not run their commands. Source text,
report examples and discovered hosts never grant target/action authorization.

The original web guides are:

| Skill | Purpose |
|---|---|
| `web-security-audit` | Workflow mapping, hypotheses, prioritization and relevant module routing |
| `web-identity-matrix` | Anonymous/account A/account B, object ownership, tenant/role comparisons |
| `web-browser-validation` | SPA hydration, browser-dependent proof and explicit capability gaps |
| `web-coverage-and-recovery` | Actual target tool schemas, evidence, snapshots, rechecks and safe resumption |

Invoke one explicitly in Harness as `/web-security-audit` or ask it to load that
skill. Automatic choice depends on the current task and model behavior; a skill
is guidance, not a guarantee that every vulnerability or unsupported test is covered.

## Deep audit engine guides

Six additional web-only guides route the persistent engine: `web-audit-orchestration`,
`web-recon-discovery`, `web-surface-mapping`, `web-workflow-testing`,
`web-evidence-verification`, `web-coverage-gates`. These form the 115-skill baseline.
The engine selects 15 feature-based recipe packs; detailed vulnerability skills
remain on-demand. `needs_analysis` is work for the agent to perform with existing
tools and permissions, followed by evidence-backed assessment.
See [WEB_AUDIT.md](WEB_AUDIT.md) for contracts, customization and benchmarks.

Seven candidates bring the bundled total to **122**: `hunt-api-contracts`,
`hunt-async-workflows`, `hunt-authorization-lifecycle`, `hunt-realtime-streams`,
`hunt-resource-consumption`, `hunt-scim-provisioning` and `hunt-xs-leaks`.
Open **Settings → Skills & labs**, evaluate the exact bundled version with its
pinned local positive/negative lab, then promote it. Startup and `--skills-sync`
exclude candidates from automatic copying and preserve existing promoted bundles.
The panel distinguishes installed sources and effective session availability.
See [OPERATIONS.md](OPERATIONS.md).

## Add a skill with a short command

From the WSL project where you use Harness:

```bash
deepbridge --skill-new export-permissions --skill-description "Test export ownership and permissions during web/API audits."
```

Edit the printed `SKILL.md` path. It is created under the nearest Git project's
`.agents/skills/export-permissions/`, or the current directory if no Git root
exists. Existing bundles are never overwritten. Harness's default filesystem
provider discovers project skills and watches changes; load it by name afterward.

A minimal entrypoint uses standard frontmatter:

```markdown
---
name: export-permissions
description: Test export ownership and permissions during an active web/API audit.
---

Use only during the human's web testing objective. Identify a real owned export,
capture its positive control, compare another owned account and anonymous access,
and record observed data/permission differences with counterevidence.
```

Keep instructions specific: trigger, observed prerequisites, expected invariant,
test/control, evidence and stopping condition. Put long procedures under
`references/` and link when to read them. Use actual available tool operations.
State a different domain explicitly for non-web skills. Do not add blanket
permission claims or force a web checklist into every conversation.

For a shared bundled skill available in every managed workspace, create the same
folder under `harness/skills/<name>/SKILL.md` in this source repository. Run:

```bash
deepbridge --skills-check
deepbridge --skills-list
deepbridge --skills-sync
```

Use `deepbridge --skills-sync` to publish reviewed bundled updates without
restarting Harness or interrupting background jobs. It validates a staged copy,
publishes complete new bundles atomically and updates existing resources before
entrypoints. Native discovery watches the managed root. Unknown/user files are
preserved. For JavaScript plugin changes, finish/cancel active work before
`deepbridge --restart-harness --think`. Edit source bundles, not the managed copy
under `.data/deepbridge/.../skills`.

Project skills take precedence over bundled skills of the same name, using
Harness's native ranking. Use unique names unless an override is intentional.
No catalog JSON or router table is required to add a skill. To make it part of a
specialized workflow, add a relevant link in that workflow's instructions.

## Imported knowledge and maintenance

Each imported entrypoint is a small Harness adapter. `references/index.md` maps
its topics to bounded source parts (at most 12,000 characters each) and retained
resources. Only relevant parts should be read; these are local reference files,
not a multipart transfer to ingest before testing. Concatenating ordered source
parts reconstructs every original imported `SKILL.md` byte. Provenance hashes
and licenses are under `harness/skills/_sources/`.

The additional repository selections and pinned commits are declared in
`harness/skill-sources.json`. Each namespaced bundle's index maps original
resource paths and upstream skill names to retained files/catalog names. The
importer checks commits, refuses overwrites and duplicate source content, and
retains the supplied MIT or CC BY-SA 4.0 terms beside the relevant adaptations.
See `harness/skills/_sources/INDEX.md` for the full source and license map.

For a new reviewed source batch, use a selection file with the same schema:

```bash
python3 -m scripts.import_security_skill_repos --config /path/to/reviewed-selection.json --source-root /path/to/reviewed-checkouts
```

Include only the new selections in that batch; existing bundles/provenance are
preserved. Review domain triggers, dependencies and licenses before activation.
Keep external helpers as reference data unless their actual execution environment
and authorization have been established.

The original content includes historical Claude commands, tool assumptions,
high-volume examples and report claims. Harness adapters preserve useful patterns
while requiring the current human scope, target tool/action policy and evidence.
Unavailable capabilities stay explicit. Linked report counts and outcomes were
not independently revalidated by this import.

To review a new local upstream version without overwriting your edits:

```bash
python3 scripts/import_claude_skills.py /path/to/Claude-BugHunter --destination /path/to/new-review-directory
```

The importer refuses existing skill destinations and never executes source
commands or fetches external tools. Review the proposed version before replacing
bundles; preserve your additions and the upstream attribution/licenses.

Attribution: Claude-BugHunter (Sachin Sharma and credited contributors), Trail of
Bits, Cloudflare and UnboundCompute (Riyan Dhiman). Supplied licenses, copyright
notices and credits are retained per source. DeepBridge adds adapters, indexes,
bounded parts and the four web guides; it does not claim authorship of imported
material. Existing source claims/citations were not independently revalidated.
