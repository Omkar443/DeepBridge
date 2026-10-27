# 5. Tool response contract

Owner: `app/protocol/harness.py`, `schemas.py`, `jsonutil.py`, `message_adapter.py`,
`app/service.py`, `app/protocol/content_stream.py`.

Symptoms: `invalid_tool_response`, “UI response did not match the harness tool
contract”, rejected finding/coverage fields, duplicate or unknown tool-call IDs.

1. Run `deepbridge --doctor 5`. On the gateway's Python runtime this performs a
   local positive/negative parser smoke check; no model or tool is invoked.
   The WSL launcher intentionally has no gateway dependencies; run its suggested
   `--self-test 5` to check the Windows implementation.
2. Distinguish invalid model output from an invalid tool request. A rejected
   `finding` oracle or undeclared coverage check needs the target tool's declared
   schema, not a relaxed gateway validator. Inspect sanitized synthetic examples.
3. Reproduce the exact *shape* with fake values in `test_harness.py`. Verify
   allowed tool names, argument schema, call/result IDs and JSON boundaries.
4. Keep complete-envelope validation before releasing a tool call. Never turn
   malformed tool-looking text into a successful prose answer or execute a
   partially parsed call. Same-chat format correction is bounded and applies
   only after a completed response; uncertain sends are never replayed.
   Verify the completed-turn receipt before correction when available, then
   check that same receipt and chat URL again immediately before Send. Older
   virtual rows remounting must not invalidate an unchanged completed pair.
   A changed/missing captured receipt or an actual chat edit still blocks Send;
   never replace a captured receipt with a newer turn to bypass that guard.
5. Run `deepbridge --self-test 5` and the module 4 native plugin tests if changing
   the transport envelope. Preserve SSE finalization and cancellation semantics.

Success: valid calls arrive once, invalid calls execute zero tools, normal answers
and thinking remain distinct, model correction cannot bypass target policy.
