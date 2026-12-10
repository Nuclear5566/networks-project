# Server WebSocket Contract (Student 1)

This describes what the server **actually does** (`server/websocket_handler.py`,
`server/message_dispatcher.py`). Message field names for each wire format are
defined by Student 4 in `docs/protocol_specification.md`; this file covers the
connection behaviour around them.

## 1. Connecting

    ws://<laptop-ip>:8000/ws/{user}?protocol=json|binary&token=<token>

| Part | Rule |
|---|---|
| `{user}` | Must match `^[\w.-]{1,32}$`. Send it lower-case (the engine expects canonical lower-case). |
| `protocol` | `json` (default) or `binary`. Fixed for the lifetime of the connection. |
| `token` | Passed to `engine.authenticate(user, token)`. Required only when the engine runs with `MSG_AUTH=password`. |
| Page / API | Served over `http://<laptop-ip>:8000/`. Use `ws://` (not `wss://`): there is no TLS. |

Build the URL from `location.host` instead of hard-coding the IP, so it keeps
working when the laptop's address changes.

## 2. Handshake behaviour

The server **accepts the WebSocket first**, then validates, so the browser can
read the close code.

| Close code | Meaning | Client should |
|---|---|---|
| 4400 | Unknown `protocol` or invalid username | Not retry; fix the URL |
| 4401 | Authentication failed | Return to login; not retry |
| 1001 | Server shutting down | Reconnect with backoff |
| anything else / network drop | Connection lost | Reconnect with backoff |

After a successful handshake the server, in order:

1. Registers the connection (one user may have several sessions).
2. Calls `engine.on_client_connected(user, is_reconnect)`.
3. Pushes every message returned by `engine.pending_for(user)` (offline sync),
   encoded with this connection's protocol. **No manual refresh is needed.**
4. Starts reading frames.

## 3. What the server handles

| Client sends | Server does |
|---|---|
| `chat` (direct or group) | Engine stores it (dedup by `message_id`), server replies `receipt` with the `message_id` to the sender, then forwards to every online recipient. Offline recipients keep it pending. |
| `ack` | `engine.mark_delivered(user, message_id)`. Tracked per user. |
| `ping` | Server replies `pong` (payload echoed). |
| anything else / malformed | Server replies `error` with `payload.reason`. **The connection stays open.** |

Rules:

- The server overwrites `sender_id` from the authenticated connection. A client cannot impersonate another user.
- A duplicate `message_id` is confirmed with a `receipt` but **not forwarded again**.
- Delivery is at-least-once: a message stays pending until the recipient sends `ack`. Clients must ignore a `message_id` they already show.
- Messages are encoded per recipient, so a JSON sender and a binary recipient can talk to each other.
- Group messages go to every member except the sender.

## 4. Keep-alive and disconnects

- Keep-alive uses WebSocket ping/pong at the transport level (`WS_PING_INTERVAL`, `WS_PING_TIMEOUT`, default 4 s each). This is applied only when the server is started with `python -m scripts.start_server`, not with a bare `uvicorn` command.
- A closed or dead socket only affects its own connection. Sending is wrapped in a timeout (`SEND_TIMEOUT`, default 5 s); on failure that connection is removed and closed and all other clients continue.
- `engine.on_client_disconnected(user)` is called only when the user's **last** session closes.

## 5. HTTP endpoints owned by the server

| Route | Purpose |
|---|---|
| `GET /health` | `{"status":"ok","online":[...]}` |
| `GET /metrics` | JSON snapshot (fields in `docs/server_guide.md`) |
| `GET /dashboard` | Live metrics page |
| `GET /testclient` | Minimal browser test client |

## 6. Open items for the whole team

1. **Message vocabulary.** `docs/contract.md` (`send` / `sync_request` / `seq`) differs from the server's current protocol (`chat` / `receipt` / `ack` / push on connect). Pick one. Until then the server's behaviour in this file is authoritative.
2. **Static folder.** `server/app.py` mounts `frontend/`, but the client is in `client/`. Mount the folder that exists (with a no-cache header, see `docs/contract.md`).
3. **Auth routes.** Include Student 2's router in `server/app.py`: `if hasattr(engine, "router"): app.include_router(engine.router)`.
4. **Token format.** Currently the engine decides (`MSG_AUTH=open` or `password`).