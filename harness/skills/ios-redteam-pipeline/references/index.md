# ios-redteam-pipeline: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11081 | When to use this skill / Stage 0 — Inventory all org-owned iOS apps / App Store search API (no auth, no scraping needed) / Pull the full metadata for a known bundle ID (once you have one) |
| [part-002.md](source/part-002.md) | 3496 | Decision tree — what to do with what you find / Anti-patterns / Tooling install (one-time) / Jailbroken test device (checkra1n/palera1n) or a Corellium virtual iOS device for runtime work |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.
