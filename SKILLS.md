# Harness testing skills

DeepBridge bundles 83 adapted Claude-BugHunter modules and four Harness-specific
web guides. The native Harness `skill` tool lists and loads them on demand. You
do not need Claude Code or the original source directory after installation.

## When they apply

For a human-requested web/API security audit, Harness is instructed to load
`web-security-audit`, map the application, declare checks and select relevant
modules. The web workflow does not apply to standalone binary reverse engineering,
mobile analysis, ordinary coding, smart contracts or unrelated work. An incidental
URL in a binary/report/tool result is not an activation request. A request only
to open a login page stays limited to opening it.

Other imported domains retain separate descriptions and activation conditions.
Discovery makes skills available; it does not run their commands. Source text,
report examples and discovered hosts never grant target/action authorization.

The new web guides are:

| Skill | Purpose |
|---|---|
| `web-security-audit` | Workflow mapping, hypotheses, prioritization and relevant module routing |
| `web-identity-matrix` | Anonymous/account A/account B, object ownership, tenant/role comparisons |
| `web-browser-validation` | SPA hydration, browser-dependent proof and explicit capability gaps |
| `web-coverage-and-recovery` | Actual target tool schemas, evidence, snapshots, rechecks and safe resumption |

Invoke one explicitly in Harness as `/web-security-audit` or ask it to load that
skill. Automatic choice depends on the current task and model behavior; a skill
is guidance, not a guarantee that every vulnerability or unsupported test is covered.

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
```

Load updated bundled files through the normal managed startup. If Harness is
already running, finish/cancel its active work and use
`deepbridge --restart-harness --think`. This reloads Harness plugins and the
bundled copy without restarting the authenticated gateway/browser. Edit source
bundles, not `.data/deepbridge/.../skills`, which is a managed copy.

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

Attribution: https://github.com/elementalsouls/Claude-BugHunter, copyright 2026
Sachin Sharma and credited contributors. Supplied content license, MIT license,
NOTICE and credits are retained. DeepBridge adds adapters, indexes, bounded parts
and the four web guides; it does not claim authorship of the imported material.
