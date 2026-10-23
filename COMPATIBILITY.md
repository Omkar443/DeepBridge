# SeekBridge 0.2.5 API compatibility

SeekBridge exposes a text Chat Completions subset over DeepSeek's ordinary authenticated
website. It cannot reproduce the official API's model controls, guaranteed access,
native function calling, tokenizer, pricing or latency.

| Contract | Behavior |
|---|---|
| HTTP routes | `/v1/chat/completions`, `/v1/models`; unprefixed aliases also work |
| Context | Stateless by default: each request supplies its complete message history |
| Project memory | Harness maintains each project/session transcript and sends that history |
| Website chat | Each stateless request starts a fresh website chat for isolation |
| Optional extension | `conversation_id` enables bounded local reuse; omit it for Harness |
| Responses | OpenAI-style IDs, choices, deltas, finish reasons, SSE and `[DONE]` |
| Thinking | Actual public DeepThink text in `delta.reasoning_content` or non-streaming `message.reasoning_content` |
| Thinking replay | Assistant `reasoning_content` accepted; previous answers/tools enter the UI transcript without duplicating thinking |
| Keep-alives | SSE comments after the first output; do not extend model idle or total deadlines |
| Authentication | Launcher-generated local bearer key; separate from website login and dsh web token |
| `deepseek-ui` | Text messages; incremental content streaming |
| `deepseek-ui-harness` | Tool definitions/results and developer messages translated into text instructions |
| Tool calls | Prompt emulated; names, strict JSON, argument schemas and call/result IDs validated |
| Tool streaming | Calls/arguments withheld until the entire JSON envelope validates |
| Completion | Observed busy-to-idle composer transition or explicit completion selector; code-toolbar Copy controls ignored |
| Code/path escaping | Internal fenced JSON is read from a code block, preserving escapes and excluding toolbar text |
| Final text streaming | Harness answers buffered until completion/validation by default; thinking stays live |
| Failed envelope | One bounded fresh-chat retry for completed stateless envelopes with withheld answers; otherwise error without `[DONE]` |
| Token limits | Harness output limits are prompt guidance, not exact enforcement |
| Usage | Token counts omitted, never invented |
| Unsupported | Images/audio, sampling controls, stop sequences, arbitrary reasoning-effort controls, `/responses` |
| Roles | Labeled transcript text has no official API system/developer-role authority |
| Concurrency | Bounded worker/admission queues; default one page; account restrictions still apply |

The generated dsh overlay disables automatic retries and unsupported adapter features.
Gateway retries apply only to completed, invalid stateless tool envelopes with final
content buffering enabled. See [HARNESS.md](HARNESS.md) for retry/cancellation boundaries.
Its context/output metadata are conservative planning values, not measured model capacity.
Do not assume the website model matches an official API model name or version.

CloudFront 403, authentication, verification, rate and concurrency controls pause page
replacement. The gateway preserves the visible page for ordinary resolution. It checks
the existing DOM for restored readiness; it does not reload blocked pages, rotate
identities, or resubmit prompts. Normal intermediate-page navigation is awaited within
the readiness deadline. A DOM event wakes recovery when normal verification is completed.

`X-SeekBridge-Context`, `X-SeekBridge-Tool-Mode`, `X-SeekBridge-Output-Limit` and
`X-Request-ID` identify these semantics. See [HARNESS.md](HARNESS.md) and
[VALIDATION.md](VALIDATION.md) for configuration and observed results.
