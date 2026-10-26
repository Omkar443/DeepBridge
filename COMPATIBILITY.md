# DeepBridge 0.6.0 compatibility

The gateway translates text Chat Completions into ordinary authenticated
DeepSeek website interactions. An official API backend is not implemented.
Website availability, verification and account policy continue to apply.

| Contract | Behavior |
|---|---|
| Integrated platform | Windows Python 3.11+, WSL2 Python 3.11+, WSL Node 24+, Windows-drive source |
| Managed Harness | Validated/pinned `@deepseek-ai/dsh@0.1.5-rc.3` |
| Browser | Matching Playwright Chromium; installed Chrome/Edge with dedicated profiles |
| Routes | `/v1/chat/completions`, `/v1/models`; unprefixed aliases supported |
| Plain API requests | Stateless by default; caller supplies complete history |
| Managed Harness | Durable session/project association, native-tail verification and new-message delivery |
| Search | Separate reusable session/project conversation with observed answer citations |
| Explicit extension | Bounded `conversation_id` support; managed Harness uses its own contract |
| Responses | OpenAI-style choices, deltas, finish reasons and SSE completion on success |
| Thinking | Actual website DeepThink text through `reasoning_content` |
| Tool calls | Text-emulated envelopes validated for names, schemas, arguments and call/result IDs |
| Recovery | Bounded completed-envelope correction; uncertain submission is not replayed |
| Streaming | Tools withheld until validation; Harness final text buffered by default, thinking live |
| Recovery UI | Typed managed control events persist as UI rows, excluded from model messages |
| Authentication | Local bearer key, distinct from website login and Harness web token |
| Target accounts | Separate profiles and anonymous contexts; account-isolated evidence |
| Usage | Token counts omitted rather than invented |
| Unsupported | Images/audio, sampling/stop controls, arbitrary reasoning-effort controls, `/responses` |

`deepseek-ui` serves text and `deepseek-ui-harness` validates tool envelopes. The
generated Harness overlay disables unsafe generic retries and unsupported
adapter features. Heartbeats do not extend deadlines. Thinking replay does not
duplicate old thinking in the website transcript.

Prompt labels cannot reproduce official API system/developer-role authority.
Context metadata are planning values, not measured capacity; the website model
need not match an official model name/version. See [HARNESS.md](HARNESS.md),
[HYBRID.md](HYBRID.md) and [VALIDATION.md](VALIDATION.md).
