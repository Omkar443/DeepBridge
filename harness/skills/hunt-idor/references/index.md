# hunt-idor: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11523 | Crown Jewel Targets / Attack Surface Signals / Step-by-Step Hunting Methodology / Payload & Detection Patterns |
| [part-002.md](source/part-002.md) | 9782 | Real Impact Examples / Chains & Compositions (Senior Hunting) / Chain 1 — IDOR on `/api/users/{id}/email` + Missing Re-Auth → Password Reset → ATO / Chain 2 — IDOR on File-Download + Filename-Controlled `Content-Disposition` → Reflected-XSS-Via-Download → Session Theft |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.

- [Upstream report pointers](../../_sources/disclosed-reports/hunt-idor.md)
