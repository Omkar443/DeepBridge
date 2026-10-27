# Transport-specific checks

| Transport | Additional binding | Misleading observation |
|---|---|---|
| Native EventSource | Cookie policy, withCredentials, automatic reconnect, Last-Event-ID | Manually added Authorization header in an HTTP tool does not reproduce browser behavior |
| Fetch streaming | Explicit request credentials/headers and abort handling | HTTP 200 before the stream fails is not successful protected delivery |
| GraphQL subscriptions | Chosen subprotocol, connection auth, each operation/topic/field | connection_ack alone does not mean a subscription is authorized |
| WebSocket multiplexing | Per-message operation identity and topic membership | A shared open socket may legitimately remain alive after one subscription is revoked |
| Replay/resume | Cursor scope, retention and current access | Globally monotonic IDs are not themselves a leak |

Some systems enforce bounded revocation delays or snapshot authorization. Record
their documented contract rather than assuming every event requires a database
lookup. A safe implementation may invalidate topic membership, rotate capability
keys or close the stream; test the observable guarantee rather than one mechanism.

SSE frames can span multiple data lines, have optional id/event fields and contain
comments. Preserve framing in evidence; do not accidentally concatenate events
into a purported cross-user response. The lab parser handles its own deliberately
simple frames only and is not a production SSE protocol validator.

For cookie-based cross-origin claims, inspect the actual browser origin, CORS
response, SameSite/third-party settings and script-visible event contents. An
origin that can cause a request but cannot read events has different impact.
