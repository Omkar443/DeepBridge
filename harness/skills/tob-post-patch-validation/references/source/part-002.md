## Coverage Rules

- Derive variants from the root cause, not cosmetic mutations of the original payload.
- Enumerate sibling call sites, alternate callbacks/outputs, error paths, teardown, ownership,
  serialization, and boundary values touched by the fix.
- Make each exploit or variant test assert the safe behavior. It must fail on the vulnerable
  base; a test that passes on both revisions proves nothing about remediation. Read the base-side
  stderr and confirm the failure is the assertion you wrote, not a harness that never got there.
- Keep exploit and variant assertions limited to the security invariant. Test liveness, exact
  error types/messages, timing, and compatibility separately as `behavior` or `regression` checks;
  otherwise an unrelated contract change can masquerade as proof that the vulnerability remains.
- Keep the `control` harness benign and make it exercise the changed component. It
  establishes that the harness works on both revisions. Failed controls leave gaps and prevent
  attributing other failures to the patch. The raw observations remain available for review.
- Use `behavior` only for behavior that should remain unchanged. Exact output comparison is
  deliberate; move unstable values behind a deterministic test harness instead of normalizing
  them away in prose.
- Make `security` checks pass on the vulnerable base before treating a patched failure as newly
  introduced. A failed baseline leaves attribution unresolved.
- Do not edit the patch during validation. Return failures to the patch author and start a new,
  freshly pinned run.

## Reading the result

`result.json` schema 2.0 contains an `assessment` with `status`, `findings`, `gaps`, and
`human_review_required`. Status is `complete` when all required checks produced usable evidence,
even if some checks found failures. Status is `incomplete` when any gap remains. Findings name the
check ID, check kind, and failed expectation. Gaps name the check ID and missing evidence, with a
null check ID for run-level problems such as cleanup failures.

Suite checks run on the patched revision first. A completed failure triggers the same check on
baseline. If baseline passes, report the failure after the patch. If both fail, preserve both logs
and report that attribution is unresolved. Do not assume matching exit codes mean the same failure.

The runner exits 0 for complete checks with no findings, 1 for complete checks with findings,
10 for incomplete validation, and 64 for invalid inputs. Read the artifact even after exit 10:
it can contain supported findings alongside gaps. Source or build evidence cannot establish
runtime behavior. State the evidence level alongside any passing result.

## Claude Dynamic Workflow

Claude Code exposes the bundled workflow as `/post-patch-validation:validate-patch`.
To pass structured inputs through the `Workflow` tool, use the name without a leading slash:

```javascript
Workflow({
  name: 'post-patch-validation:validate-patch',
  args: {
    finding: '<finding text or local path>',
    baseRef: '<vulnerable-ref>',
    patchRef: '<patched-ref>',
    workdir: 'post-patch-validation',
  },
})
```

Use `patchFile` instead of `patchRef` when appropriate. The workflow uses fixed coverage
lenses to propose checks and a fixed executor to run this skill. Agents may author test
artifacts. The Python runner records findings and gaps, and reviewers report coverage or evidence
concerns separately. `NEEDS_REPAIR` returns supported failures even when other checks left gaps.
`BLOCKED` means evidence is incomplete without a supported failure. Passing checks advance to
`READY_FOR_HUMAN_REVIEW` only after both evidence reviews approve, otherwise `REVIEW_REQUIRED`.
The workflow cannot ask questions after launch, so pass every input up front.

## Rationalizations to Reject

| Rationalization | Required response |
|---|---|
| "The original PoC no longer works" | Test at least one independent root-cause variant |
| "The exploit failed on base, so it reproduced" | Confirm the marker and that the failure is the assertion, not a broken harness |
| "The full suite passes" | Prove baseline reproduction and targeted behavior explicitly |
| "This matches the upstream/canonical patch" | Treat provenance as context, not evidence |
| "The diff is tiny" | Exercise callers, failure paths, and teardown affected by the change |
| "All supplied checks passed" | Preserve artifacts and require human review |
| "A flaky rerun passed" | Keep the first pinned result; fix nondeterminism before retrying |
| "There is no obvious variant" | Inspect sibling sites and boundaries; otherwise report the missing coverage |
