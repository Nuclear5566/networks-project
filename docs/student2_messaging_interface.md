
---
# Plugging into the server (`ENGINE=real`)

`messaging/engine.py::MessagingEngine` implements `server/interfaces.py::MessagingEngine` on top of `MessageService`.
`server/app.py::load_engine()` already imports it when `.env` has `ENGINE=real`.

| Server call | What the engine does |
|---|---|
| `authenticate(user, token)` | username must be canonical lower-case. `MSG_AUTH=open` (default): create the user on first connection. `MSG_AUTH=password`: `?token=` must be the registered password |
| `accept_message(msg)` | `payload.text` -> `content`; server stamps the time; stores atomically; `(stored, is_new)`; duplicates -> `is_new=False` |
| `recipients_for(msg)` | direct -> `[recipient]`; group -> members except sender (errors become the client's `error` frame) |
| `pending_for(user)` | every message not yet acked by that user, oldest first (offline sync) |
| `mark_delivered(user, id)` | called when the client sends `{"type":"ack"}`; tracked per user, so groups work per member |

Environment: `DB_URL` (default `sqlite:///chat.db`), `MSG_AUTH` (`open`/`password`).

**Delivery is at-least-once**: a message is only marked delivered after the client acks, so an un-acked message comes again on the next connection. The client must ignore a `message_id` it already shows.

## HTTP routes (`engine.router`, prefix `/api`)
| Route | Purpose |
|---|---|
| `POST /api/register` `{username,password}` | 201 `{user_id}` / 409 taken / 422 invalid |
| `POST /api/login` `{username,password}` | `{user_id}` / 401 |
| `GET /api/users` | contact list |
| `POST /api/groups` `{name,creator,members}` | create group -> `{group_id,name,members}` (members must be registered) |
| `GET /api/groups?user=` | groups of a user |
| `GET /api/history?user=&other=` or `?user=&group=` | full history for a new device |

**One line for Student 1** in `server/app.py`, after `engine = ...`:
`if hasattr(engine, "router"): app.include_router(engine.router)`

## Open items to agree with Students 1 and 3
* `docs/contract.md` (v1: `send` / `sync_request` / global `seq`) and the server's current protocol (`chat` / `receipt` / `ack` / push-on-connect) differ. The engine implements the server's current interface. `messages.seq` is already a global gapless counter in the DB, so adding `sync_request` (messages with `seq > last_seq`) is a small addition once the team picks one protocol.
* Client must send the user name lower-case in `/ws/{user}`.
