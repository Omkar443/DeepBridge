# hunt-rce: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11901 | Autonomous Testing Priority / Crown Jewel Targets / Attack Surface Signals / URL Patterns |
| [part-002.md](source/part-002.md) | 11479 | First line of file leaks via 'help' error / → ERROR: Too many arguments: root:x:0:0:root:/root:/bin/bash / Full file leaks via 'connect-node' (every line returned as a "no such agent" error) / → All passwd lines echoed back |
| [part-003.md](source/part-003.md) | 6688 | Chain 3 — Image Upload + Path Traversal in Filename + Misconfigured MIME Serving → Webshell / Chain 4 — Prototype Pollution + Lodash/Mongoose Gadget Chain → `child_process.spawn` → Node RCE / Chain 5 — Unencrypted ViewState + Recovered MachineKey → ASP.NET Deserialization → RCE (ToolShell class) / Chain 6 — XXE + PHP `expect://` Stream Wrapper → Direct RCE on Legacy PHP |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.

- [Upstream report pointers](../../_sources/disclosed-reports/hunt-rce.md)
