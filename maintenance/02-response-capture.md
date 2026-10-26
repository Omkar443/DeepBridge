# 2. Thinking, answers and completion

Owner: `app/deepseek/observer.py`, `observer.js`, `transcript.js`, `delta.py`;
`app/browser/worker.py`. Diagnostics: `diagnostics.observer_health`.

Symptoms: website visibly responds but Harness stays thinking, loses output, or
times out; repeated or truncated answer; completion never detected.

1. Run `deepbridge --doctor 2`. `idle` or `not_installed` before the first request
   is expected. `thinking` means observed reasoning, not proof DeepThink is on.
2. For an active request compare `sequence`, `content_chars`, `reasoning_chars`,
   `last_change_age_ms`, `delivery_failures`, and native busy status. Only counts
   appear in the report. `waiting_without_new_content` is a symptom, not proof
   the website rejected or never received the prompt.
3. If the website is still working, allow the existing request's bounded response
   grace/reconciliation. Do not resubmit after Send just because delivery failed.
4. Reproduce with a local fixture: instant response, thinking-only interval,
   content rewrite, virtualized message, lost binding and page reload.
5. Change assistant/reasoning CSS via area 1. Change completion/anchoring logic
   only in this module. Preserve run IDs, monotonic sequences, cumulative
   snapshots and the exact submitted user anchor.
6. Run `deepbridge --self-test 2`, then an idle, explicit live small-prompt check.

Success: exact final text once, no old/user text or thinking in the answer;
bounded completion and cancellation; lost delivery recovered without another Send.
Diagnostics always strip unknown status fields even if the page mutates them.

Validation: observer recovery, reasoning, browser pipeline, incremental-tail and
long-session tests. Heartbeats do not count as new model content or extend deadlines.
