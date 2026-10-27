# Browser controls and false-positive checks

| Mechanism | Control that changes the decision |
|---|---|
| Load/error event | Same resource type, known valid/invalid response, constant or blocked response |
| XS-Search | Known synthetic hit/miss; no naturally public count or query echo |
| Frame/window inference | Actual opener/embedding relationships, COOP and frame-ancestor behavior |
| Cache inference | Fresh context and warm context, partition key/site relationship, cached versus origin result |
| Timing | Interleaved states, network jitter, connection reuse, server-side variation and held-out predictions |

Third-party cookie blocking, SameSite, partitioned storage/cache, Fetch Metadata,
CORP, COOP and embedding restrictions affect different channels. Do not prescribe
one header as a universal remedy. COEP imposes embedding rules; COOP changes
browsing-context relationships; CORP restricts relevant no-cors resource loads.
CORS governs response reading and does not by itself eliminate every side channel.

Preserve engine versions and exact settings with the evidence. A DevTools view
available to the tester may show the secret; that does not show attacker access.
Keep victim preparation and attacker observation in distinct steps/contexts.

The bundled lab uses cross-origin, same-site loopback ports and an image
load/error channel. It intentionally does not model cookies, remote sites,
timing accuracy or a complete XS-Leaks defense suite. Its successful protected
control establishes only that the chosen image-event signal is blocked there.
Each trial uses a fresh fixture URL: browsers can reuse decoded image data within
a document even when the origin response says no-store. Treat such reuse as a
separate cache hypothesis rather than evidence for the current origin state.
