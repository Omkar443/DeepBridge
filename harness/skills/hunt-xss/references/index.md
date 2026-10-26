# hunt-xss: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11784 | Autonomous Testing Priority / Crown Jewel Targets / OOB-Or-It-Didn't-Happen Gate (Blind / Stored XSS) / What is NOT confirmation |
| [part-002.md](source/part-002.md) | 11426 | Find reflected params in responses / Send payload then fetch with clean session to see if cached / Common Root Causes / Bypass Techniques |
| [part-003.md](source/part-003.md) | 6212 | Chain 3 — DOM XSS on /signin or /oauth Callback → Fragment Token Capture → ATO / Chain 4 — SVG Upload XSS + CSP Bypass → JS Execution on Trusted Origin → Cookie/Token Theft / Chain 5 — postMessage XSS + Origin Check Bypass → Cross-Origin Token Exfil → ATO / Chain 6 — Markdown/Wiki XSS + Privileged Viewer → Cross-Privilege Stored XSS |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.

- [Upstream report pointers](../../_sources/disclosed-reports/hunt-xss.md)
