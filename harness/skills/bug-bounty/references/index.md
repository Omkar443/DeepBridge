# bug-bounty: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11864 | Bug Bounty Master Workflow / THE ONLY QUESTION THAT MATTERS / Theoretical Bug = Wasted Time. Kill These Immediately: / CRITICAL RULES |
| [part-002.md](source/part-002.md) | 11913 | Authenticated raw request file — IDOR testing (save Burp request to req.txt, replace ID with FUZZ) / Authenticated API endpoint brute / Parameter discovery / Hidden POST parameters |
| [part-003.md](source/part-003.md) | 10583 | SSRF -- Server-Side Request Forgery / SSRF IP Bypass Table (11 Techniques) / SSRF Impact Chain / OAuth / OIDC |
| [part-004.md](source/part-004.md) | 9448 | Category 1: Code Injection & Expression Safety (CICD-SEC-04) / Category 2: Pipeline Poisoning & Untrusted Checkout / Category 3: Supply Chain & Dependency Security (CICD-SEC-08) / Category 4: Credential & Secret Protection |
| [part-005.md](source/part-005.md) | 11779 | Deep-Dive: From sisakulint Finding to Bounty Report |
| [part-006.md](source/part-006.md) | 11859 | SSTI -- Server-Side Template Injection / Detection Payloads / Where to Test / Jinja2 -> RCE (Python / Flask) |
| [part-007.md](source/part-007.md) | 10012 | Steps To Reproduce / Supporting Material / Impact / Severity Assessment |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.
