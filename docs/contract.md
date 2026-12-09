# Client <-> server contract (v1)

Transport: WebSocket at `/ws/{user}` on the same host that serves the page (`location.host`).
Page is served by the server: `app.mount("/", StaticFiles(directory="client", html=True))` (add LAST in `server/main.py`).
All frames are JSON text. Field names follow `server/models.py`. Timestamps are milliseconds.

## Client -> server
| type | fields |
|---|---|
| `send` | `message_id` (client-generated, unique), `recipient_id` OR `group_id` (never both), `payload:{text}`, `timestamp` |
| `sync_request` | `last_seq` (highest server seq the client has RECEIVED) |
| `ping` | none (sent every 15 s; server IDLE_TIMEOUT is 60 s) |

## Server -> client
| type | fields |
|---|---|
| `message` | `message_id`, `seq`, `sender_id`, `recipient_id`/`group_id`, `payload:{text}`, `timestamp` |
| `ack` | `message_id`, `seq` (server accepted and stored the message) |
| `sync_response` | `messages: [message, ...]` with `seq > last_seq` for this user (history for a new device = `last_seq 0`) |
| `pong` | none |
| `error` | `payload:{text}` |

## Rules both sides rely on
1. **Server dedups by `message_id`.** The client re-sends an unacked message every 3 s, same id. The server must ack it again but store/deliver it only once.
2. **`seq` is a global, gapless counter** assigned by the server when it stores a message. It is only used for catching up.
3. **Server pushes live messages and also answers `sync_request`** (sent by the client right after every (re)connect). Messages a user missed while offline are NOT pushed; they come in `sync_response`.
4. Client dedups by `message_id`, so overlap between live pushes and `sync_response` is harmless.
5. The client's `lastSeq` only advances from received `message`/`sync_response`, never from an `ack`.
6. A message has `recipient_id` or `group_id`, never both. Group messages never appear in one-to-one logs.

## Legacy mode (today's server.py)
`?proto=legacy` makes the client send `{"to","text"}` and read `{"from","text"}`. No acks/seq/sync/ping. Use it until Student 2 ships the v1 handlers.

## Dev workflow
```
pip install fastapi uvicorn websockets
python client/mock/mock_server.py        # dummy server + serves client/ on :8000
http://<laptop-ip>:8000/?user=alice       # open on two devices with different users
http://<laptop-ip>:8000/chaos/block/bob   # airplane mode on for bob   (/chaos/unblock/bob = off)
```
