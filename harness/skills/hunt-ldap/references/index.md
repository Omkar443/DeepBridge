# hunt-ldap: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11975 | HUNT-LDAP — LDAP Injection & XPath Injection / Crown Jewel Targets / CRITICAL — Active Directory vs generic LDAP / Attack Surface Signals |
| [part-002.md](source/part-002.md) | 3262 | "Blind LDAP injection" labs mirror the Phase-3 oracle exactly. / OOB (rare but decisive): some JNDI/LDAP stacks resolve a referral. If you can / inject a referral/URL the server dereferences, point it at Collaborator: / (uid=*))(referral=ldap://<COLLAB>/x)   — a DNS/LDAP hit at Collaborator |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.

- [Upstream report pointers](../../_sources/disclosed-reports/hunt-ldap.md)
