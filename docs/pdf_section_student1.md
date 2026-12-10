# Server, Network and Monitoring (Student 1)

## Architecture
- Python 3.11, **FastAPI** on **Uvicorn**; one process on the laptop serves the web UI, REST routes and WebSocket endpoint.
- Components: WebSocket handler, `ConnectionManager`, `Dispatcher`, protocol adapter, messaging-engine interface, `Metrics`.
- Other modules plug in through two interfaces (`MessagingEngine`, `ProtocolCodec`), so the server never depends on a specific database or wire format.

## Network / Link Layer
- Laptop and four phones share one Wi-Fi LAN with private IPv4 addresses.
- Server binds to `0.0.0.0` (not `127.0.0.1`) so phones can reach it; `localhost` on a phone refers to the phone itself.
- Phones open `http://<laptop-ip>:8000`; the page derives the WebSocket URL from `location.host`, so no IP is hard-coded.
- Inbound TCP port 8000 allowed on the private network profile only; no TLS, LAN use only.

## Transport Layer
- WebSocket (HTTP upgrade, then a persistent bidirectional channel) running over a TCP connection per client.
- WebSocket is the carrier; the two application-layer protocols (JSON, custom binary) are Student 4's.
- `asyncio` event loop: all clients are handled concurrently in one thread, so a slow client does not block others.
- Registry `user -> {connection -> session}` supports several sessions per user.

## Connection management and graceful disconnect
- Sender identity comes from the authenticated connection, never from message content.
- Every send uses a per-connection lock and a timeout (5 s); a failed send removes only that connection.
- Normal close, network loss and send failure all end in one idempotent `unregister`, so a connection is never counted twice.
- Malformed messages produce an `error` frame; the connection stays open.
- Keep-alive via WebSocket ping/pong detects dead peers.
- Tested: one of four clients disconnects while the other three keep exchanging messages.

## Integration (what Student 1 owns versus delegates)
- Server decodes with Student 4's codec, passes the message to Student 2's engine (store, dedup, recipients), then delivers to online recipients.
- On (re)connect the server pushes `engine.pending_for(user)` over the live socket, so offline messages appear without a refresh.
- Student 1 provides the connection lifecycle hooks; durability and duplicate prevention are Student 2's.

## Monitoring and metrics
- `GET /metrics` (JSON) and `/dashboard` (live page): active/total connections, reconnections, messages in/out, per-second rates (10 s window), bytes, per-protocol counts, errors, offline-queued messages, uptime.
- **Server processing time** (average/max over the last 1000 messages) measures work inside the server only. It is not end-to-end latency, which also includes both network hops and the browsers.

## Performance data provided (server side)
- Processing time per message: [avg ___ ms, max ___ ms] with [__] clients.
- Throughput: [___ msg/s] sustained with [__] simultaneous clients.
- Bytes sent/received per protocol, used for Student 4's JSON vs binary comparison.
- End-to-end latency and the near/far Wi-Fi comparison are measured from the clients by the team: [state who measures and the result].

## Testing
- Automated `pytest` suite: connection manager, WebSocket flows, disconnect isolation, protocol tests; server tests use a mock engine so they run independently.
- Four-phone acceptance test: connect, bidirectional chat, one phone drops, others continue, reconnect, pending messages arrive, metrics update.