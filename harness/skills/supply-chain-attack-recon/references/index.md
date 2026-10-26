# supply-chain-attack-recon: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11910 | When to use / The supply-chain attack surface map / Step 1 — GitHub org discovery / Direct guesses |
| [part-002.md](source/part-002.md) | 10627 | Then run gitleaks / trufflehog over extracted filesystem / Step 8 — SBOM / artifact metadata leakage / Look for SBOMs published as releases (SPDX, CycloneDX format) / JSON dependency lockfiles in releases |
| [part-003.md](source/part-003.md) | 10658 | 3. MOVEit Transfer mass exploitation (CVE-2023-34362, May–July 2023) / 4. Codecov bash uploader compromise (Apr 2021) / 5. ua-parser-js npm hijack (Oct 2021) / 6. event-stream npm package (Nov 2018) |
| [part-004.md](source/part-004.md) | 8937 | 10. PyPI typosquats (`colourama`, `python3-dateutil`, `jeIlyfish`, et al.) / 11. Alex Birsan dependency-confusion disclosure (Feb 2021) / 12. XZ Utils (CVE-2024-3094, March 2024) / Coverage map: cases → recon skill steps |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.
