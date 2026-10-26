# hunt-dom: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11215 | HUNT-DOM — DOM Clobbering / PostMessage / Service Worker / CSS Exfil / Crown Jewel Targets / Grounding — public research this is distilled from / Attack Surface Signals |
| [part-002.md](source/part-002.md) | 5704 | Step 2 leak attribute values char-by-char via attribute selectors + url() to OOB. / Generate a single-position CSS exfil set (loop positions with sequential @import in practice) / Real exfil needs recursion: serve a stylesheet whose @import pulls the next / position's rules only after the current prefix matched (d0nut technique) — |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.

- [Upstream report pointers](../../_sources/disclosed-reports/hunt-dom.md)
