# 12. Skills and optional Firefox session import

Owner: `app/cli/skills.py`, `harness/skill-sources.json`, `harness/skills/`,
`app/cli/firefox_profiles.py`, `firefox_session.py`.

Symptoms: a guide is missing, wrong domain auto-activates, native skill discovery
stops, upstream source hash differs, or Firefox's saved session format changes.

1. Run `deepbridge --doctor 12` and `deepbridge --skills-check`. This checks local
   metadata, links, retained upstream source/resources and their hashes. Optional
   upstream tools such as CodeQL/Semgrep are not required gateway dependencies.
2. Run `deepbridge --skills-list` to find the owning bundle. Fix its entrypoint,
   domain/description and progressive references. Web testing instructions must
   not activate for standalone reverse engineering, mobile analysis or coding.
3. Use `deepbridge --skill-new NAME` for a project-local web template. For another
   domain replace *all* template web instructions/metadata and add domain-specific
   steps/tests. Keep changes in the intended skill root, not installed SDK files.
4. Imported source text, license, pin and hashes form a receipt. An intentional
   upstream refresh must retain its license/attribution and regenerate verified
   provenance through the importer workflow. Do not “repair” a changed hash by
   removing validation or turn upstream shell examples into startup commands.
5. Publish reviewed bundled changes using `deepbridge --skills-sync`. It validates
   staged bundles and updates the native watched library without restarting
   Harness. Preserve authored/unrecognized files and keep body reads on demand.
6. Firefox import is an optional local transfer of the user's own session. Close
   the source profile for a consistent snapshot, use the documented command,
   retain origin restrictions/private handling and never export session values
   to logs/support reports. A new storage format requires a parser update and
   synthetic fixture. A provider verification challenge still needs normal login.
7. Run `deepbridge --self-test 12`, `deepbridge --skills-check` and the native
   skill loader tests in `VALIDATION.md` after discovery/provider changes.

Success: exact retained-source integrity, useful domain-specific activation,
safe native hot sync, preserved authored guides and private session handling.

Settings → Skills & labs uses `app/skill_readiness.py`, `harness/skill-labs.json`
and `harness/operations/skills.mjs`. Only pinned bundled labs may execute.
The seven candidates are excluded from startup/sync until a version-bound passing
evaluation permits explicit promotion. Preserve user edits and effective session
precedence; dependency/bundle changes invalidate prior approval.
