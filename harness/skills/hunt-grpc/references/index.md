# hunt-grpc: source sections

Choose sections by the current hypothesis. Do not ingest every part
before doing work. Parts preserve exact source bytes and can continue
a paragraph/code block; read an adjacent part when interpretation needs it.

| Part | Characters | Topics |
|---|---:|---|
| [part-001.md](source/part-001.md) | 11911 | HUNT-GRPC — gRPC Security / Crown Jewel Targets / Phase 1 — Fingerprint & Port Discovery / Common gRPC ports (50051 native; 443/8443 via TLS+ALPN h2; 9090/8080 h2c) |
| [part-002.md](source/part-002.md) | 5231 | Fingerprint the HTTP/2 implementation and version (patched versions are known): / nghttp2 >=1.57.0, Go net/http with the 2023-10 fix, Envoy >=1.27.1/1.26.5/1.25.10/1.24.11, / grpc-go >=1.56.3/1.57.1/1.58.3 are mitigated. Version-match instead of flooding. / Tools |

## Resource mapping

Original relative files in this skill bundle are under `resources/`,
with their original subpaths. Cross-skill names load through `skill`.
Original `docs/disclosed-reports/<file>` pointers map to
`../../_sources/disclosed-reports/<file>` from this index. Missing
external tools/files remain unavailable; report a gap instead of inventing them.
