# vmware-vcenter-attack: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11499 | When to use / Step 1 — Version fingerprinting / Build info endpoint (often public; revealing exact patch level) / UI build (visible in page source) |
| [part-002.md](source/part-002.md) | 11983 | Bridge to neighboring skills / Related Skills & Chains / Disclosed CVEs & coordinated-disclosure citations / 1. CVE-2021-21972 — vCenter `vropspluginui` unauthenticated arbitrary file upload (canonical pre-auth RCE) |
| [part-003.md](source/part-003.md) | 7360 | 8. CVE-2024-37085 — ESXi Active Directory integration "ESX Admins" auth bypass (ransomware-favorite) / 9. CVE-2024-22273 — ESXi / Workstation / Fusion / vCenter storage controller OOB read/write / 10. CVE-2020-3992 + CVE-2021-21974 — ESXi OpenSLP pre-auth use-after-free / heap overflow (ESXiArgs ransomware vector) / Bonus: CVE-2022-31656 — Workspace ONE Access / Identity Manager / vRealize Automation auth bypass (post-22972 follow-up) |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.
