---
name: hunt-realtime-streams
description: "Test SSE, GraphQL subscriptions and other long-lived web streams for tenant isolation, replay authorization, expiry and permission changes during an authorized audit. Use when access continues after the initial HTTP or socket handshake."
metadata:
  domain: web
---

# Realtime streams and subscriptions

Validate authorization for delivered events, not merely connection establishment.
Use owned subscriptions and synthetic tenant-specific canaries. Existing
`hunt-websocket` covers handshake/message details when available; this skill adds
SSE, replay and authorization over time.

## Identify the actual transport

Record SSE/EventSource, fetch streaming, GraphQL subscription protocol or socket
transport; authentication placement; tenant/topic/resource selectors; heartbeat;
event IDs; replay window; reconnect behavior and documented revocation policy.
Read [transport cases](references/transports.md) for browser and protocol limits.

SSE is generally a server-to-client HTTP stream, not a WebSocket message channel.
Native browser EventSource cannot set arbitrary Authorization headers like a
generic HTTP client; use the application's actual cookie/fetch/polyfill behavior.
Do not export account credentials just to make an unsupported test client work.

## Controlled procedure

1. Open one authorized stream and create one harmless canary event. Verify its
   expected recipient, tenant/topic and content. Distinguish heartbeat/comments
   and protocol acknowledgments from protected application data.
2. Compare owned users, roles and tenants. Change only the observed topic/object
   or replay selector; keep each connection's identity separate. An accepted
   connection is not a finding unless it delivers unauthorized data or effects.
3. Revoke a test grant, change its role or expire its credential under a defined
   policy. Record transition time and create a NEW canary afterward. Observe
   whether new protected events continue; already-buffered events need separate
   analysis of enqueue time versus delivery time and product guarantees.
4. Reconnect using the same credential and then an appropriate fresh credential.
   Check replay cursors/Last-Event-ID against user, tenant, topic and current
   grants. A cursor identifies position; it must not substitute for authorization.
   Do not fabricate large or unbounded replay ranges.
5. For GraphQL subscriptions, compare operation-level and field-level permission,
   topic routing, variables and transport-specific reauthentication. One
   subscription's successful auth need not authorize every multiplexed operation.
6. Verify browser-only claims in a browser with actual origins and credentials.
   Generic HTTP clients can test server scoping but cannot prove CORS, cookie
   inclusion, cross-origin attacker access or automatic EventSource reconnection.

## Evidence and cleanup

Provide a sanitized event timeline: connection identity, handshake, canary ID,
grant transition, post-transition event, replay selector and delivery. Include
allowed-recipient and unrelated-recipient controls. Track event creation time
separately from client receipt time. Document finite stream time/event budgets.

No data from a quiet stream is inconclusive without an allowed control producing
the expected event. A heartbeat after revocation does not show a data leak.
Close connections and unsubscribe owned channels; stop automatic reconnect loops,
remove canaries and revoke disposable credentials.

## Local regression lab

Run `python scripts/local_lab.py`. A temporary loopback HTTP server emits real
SSE frames with synthetic identities. Tests verify per-event revocation, a
deliberately weak handshake-only policy, foreign tenant/cursor rejection and
reauthorization on reconnect. It does not test browser CORS/cookie semantics.

Sources: [WHATWG server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html),
[GraphQL over WebSocket protocol](https://github.com/enisdenjo/graphql-ws/blob/master/PROTOCOL.md).
