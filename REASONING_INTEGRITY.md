# Prompt and reasoning integrity

DeepBridge preserves complete supplied text and uses `CONTEXT_POLICY=verbatim`
by default. Fitting requests keep their original evidence. Capacity exhaustion
returns an explicit context error before a model request; it does not silently
replace active evidence with a checkpoint or summary. Website context capacity
and model attention are still finite and are not established by transport ACKs.

## Delivery

DeepThink must be available and verified whenever it is requested. Multipart
receipt turns may disable it, but substantive activation cannot proceed after
failed restoration. Confirmed receipt parts remain saved and can resume without
being sent again. Each substantive send verifies the requested thinking mode.

Ordinary verified continuations send new messages. An authoritative revision
that changes ordering or removes history carries the complete current ordered
context and explicitly revokes absent instructions. Historical calls are quoted
as completed actions. The editor's expected original value survives through
final Send checks. Uncertain submissions retain the existing no-replay policy.
Requests without tools keep their requested answer format through multipart
activation and continuation; they receive no invented tool-response envelope.

## Exact evidence and source

`project_memory` operation `manifest` writes a revision-checked JSON record:

```json
{"citations":[{"session":"SESSION","seq":42}],"constraints":["Exact active constraint"],"pending_decision":"The next substantive decision"}
```

Use the current `manifest/SESSION` revision from `status`; use revision zero for
a new record. Citations must refer to actual archived successful tool results.
Before each subsequent model request, cited originals are included in full as
quoted evidence with their hashes. Current-checkpoint citations are restored too.
Previously compacted contexts are recursively expanded from immutable original
event membership, preserving ordering and call/result associations. Missing,
corrupt or cyclic membership fails explicitly. No archived tool is executed.

Use `source_read` for long/minified UTF-8 workspace files. Arguments are `path`,
`offset`, `limit` and optional expected `sha256`. Offsets are Unicode codepoints;
the default page is 48,000 characters and the maximum is 96,000. Follow
`nextOffset` and retain the hash between pages. There is no per-line shortening.
The tool rejects sources outside the owning workspace, changed pages, invalid
UTF-8 and files above its declared 64 MiB capture bound. Original files persist.

Native read/search/shell tools retain their own explicit view limits. Follow
their spill locators or use exact source ranges; a preview is not full review.
Full generated search answers are stored before the audit presents bounded views.

## Application evidence completeness

The application map scans later JSON array entries, deeper fields and captured
SPA API responses. Request/response provenance and account identity are retained;
mapping captured POST responses never replays the request.

Capture completeness and extraction completeness are separate. Bounded parsing
exposes its reasons, JSON pointer prefixes or character ranges and original
evidence locators. Durable extraction gaps remain in coverage even when the work
queue is full. Guided evidence review can resolve the associated obligation.
The map's older inline object clues refer back to exact original captures.
Object-isolation work continues in batches of three bindings, reporting tested
and remaining bindings and scheduling the next batch.

## Compatibility and tests

`CONTEXT_POLICY=archive` explicitly selects the earlier archive-handoff behavior.
Its bounded checkpoint/index views are not the default no-replacement policy.
`CONTEXT_HANDOFF_FRACTION` only controls that compatibility mode. Changing policy
does not grant target scope, bypass provider controls or increase website capacity.

Run the reusable local benchmark in WSL:

```bash
deepbridge --reasoning-benchmark
```

It runs synthetic Python/Chromium checks and actual installed-Harness checks for
exact source, evidence restoration and capacity rejection. It sends no provider
prompts or external target requests. On Windows, the Python portion is:

```powershell
.venv\Scripts\python.exe scripts\benchmark_reasoning.py
```

A separate explicit quality probe sends synthetic material to the real website
model while the gateway is idle:

```powershell
.venv\Scripts\python.exe scripts\benchmark_reasoning_live.py --live
```

It measures correct decisions, original citations and acknowledgement of missing
evidence for long middle-position evidence, reordered policies and superseded
facts. It runs no tools and contacts no external targets. Only aggregate results
are printed; prompts and reasoning are not copied into reports. Finite benchmark
success does not guarantee absence of hallucinations or unlimited long-task recall.

The final three-case live run passed after correcting a no-tool transport-wrapper
defect and specifying exact decision enums/array types in the benchmark. Earlier
failures remain recorded in `VALIDATION.md`; the implementation does not hide or
reinterpret failed probes as successes.
