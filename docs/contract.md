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
| `create_group` | `request_id`, `payload:{name, members:[usernames]}` (creator is added by the server; at least 3 members in total) |

## Server -> client
| type | fields |
|---|---|
| `message` | `message_id`, `seq`, `sender_id`, `recipient_id`/`group_id`, `payload:{text}`, `timestamp` |
| `ack` | `message_id`, `seq` (server accepted and stored the message) |
| `sync_response` | `messages: [message, ...]` with `seq > last_seq` for this user, INCLUDING messages of every group the user belongs to (history for a new device = `last_seq 0`), plus `groups: [group, ...]` = ALL groups the user belongs to, plus `head` = the newest `seq` the server has (recommended, see rule 9) |
| `group_created` | `group_id`, `name`, `members`, `created_by`, `request_id` (echoed only to the creator's connection, else null). Pushed to every online member. Offline members get the group in their next `sync_response`. |
| `pong` | none |
| `error` | `payload:{text}`, and `message_id` when it refuses one specific `send` (e.g. sender is not in the group). The client then marks that message failed and stops re-sending it. |

## Auth (HTTP, JSON) - Student 2 implements, Student 1 mounts
| endpoint | body | success | errors |
|---|---|---|---|
| `POST /api/register` | `{username, password}` | `200 {username, token}` | `400` invalid input, `409` name taken |
| `POST /api/login` | `{username, password}` | `200 {username, token}` | `401` wrong username or password |
| `GET /api/users` | none | `200 {users: [name, ...]}` (optional; used for suggestions) | |

- Error body is `{"detail": "<message shown to the user as-is>"}` (FastAPI's `HTTPException` already does this).
- Username rule (client checks the same): `^[A-Za-z0-9_.-]{2,20}$`. Passwords are stored hashed + salted, never plain text.
- The WebSocket URL becomes `/ws/{user}?token=<token>`. If the token does not belong to `user`, the server accepts then **closes with code 4401**. The client then returns to the login screen and does not retry. A token that is unknown to the server (e.g. after a database reset) must be refused the same way. (Any other close code = network trouble, the client reconnects.)
- With no token the client is in "quick join" mode (development only, `?dev=1`), which only works while the server has no password for that name.

## Rules both sides rely on
1. **Server dedups by `message_id`.** The client re-sends an unacked message every 3 s, same id. The server must ack it again but store/deliver it only once.
2. **`seq` is a global, gapless counter** assigned by the server when it stores a message. It is only used for catching up.
3. **Server pushes live messages and also answers `sync_request`** (sent by the client right after every (re)connect). Messages a user missed while offline are NOT pushed; they come in `sync_response`.
4. Client dedups by `message_id`, so overlap between live pushes and `sync_response` is harmless.
5. The client's `lastSeq` only advances from received `message`/`sync_response`, never from an `ack`.
6. A message has `recipient_id` or `group_id`, never both. Group messages never appear in one-to-one logs.
7. A group message is delivered live to every member except the sender (the sender gets the `ack`), is stored once with ONE `seq`, and members who were offline get it from `sync_response`. Dedup by `message_id` applies exactly as for one-to-one messages.
9. **`seq` must only ever grow.** If the server loses its data (database wiped), the client notices because `sync_response.head` is lower than a seq it already holds; it then drops its cached chats and reloads from seq 0. Without `head` a restarted server leaves old browsers with stale history and broken catch-up, so please send it (`head` = highest seq stored, 0 if none).
8. `group_id` is a string. Only members may send to a group; otherwise reply with `error` + the `message_id`.

## Static files: must NOT be cached (Student 1)
Without a `Cache-Control` header Chrome keeps running yesterday's JavaScript for hours, even after the files were replaced
(F5 does not help). Mount the client like this so browsers re-check on every load (a cheap 304 when nothing changed):
```python
from fastapi.staticfiles import StaticFiles

class NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "no-cache"
        return r

app.mount("/", NoCacheStatic(directory="client", html=True), name="client")   # LAST line
```

## Legacy mode (today's server.py)
`?proto=legacy` makes the client send `{"to","text"}` and read `{"from","text"}`. No acks/seq/sync/ping. Use it until Student 2 ships the v1 handlers.

## Dev workflow
```
pip install fastapi uvicorn websockets
python client/mock/mock_server.py        # dummy server + serves client/ on :8000
http://<laptop-ip>:8000/                  # register two users (one per device), then chat
http://<laptop-ip>:8000/?dev=1            # adds a no-password "quick join" button
http://<laptop-ip>:8000/chaos/block/bob   # airplane mode on for bob   (/chaos/unblock/bob = off)
```
