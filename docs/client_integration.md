# Client integration notes (Student 3)

How the browser client (`client/`) talks to the real server. This replaces the old `docs/contract.md`.
Wire formats: `docs/protocol_specification.md`. Engine behaviour: `docs/student2_messaging_interface.md`.

## What the client uses

| Purpose | Call |
|---|---|
| Register / log in | `POST /api/register`, `POST /api/login` `{username, password}` (username is lower-cased first) |
| Chat connection | WebSocket `/ws/{user}?protocol=json\|binary&token=<password>`; close `4401` = wrong login, `4400` = bad username/protocol |
| People, groups | `GET /api/users`, `GET /api/groups?user=`, `POST /api/groups {name, creator, members}` |
| History (new device, source of truth) | `GET /api/history?user=&other=` and `GET /api/history?user=&group=` |
| Clock offset | `GET /health` field `time` |
| Frames | `chat` (send/receive), `receipt` (server stored it), `ack` (we received it), `ping`/`pong`, `error` |

## How reliability works (what to say in the oral defense)

- **Sending:** a message stays *pending* (shown with "…") until the server's `receipt`. Without one it is re-sent with the
  same `message_id` every 3 s and after every reconnect. The server de-duplicates by `message_id`: it receipts again but does not forward again.
- **Receiving:** every `chat` frame is stored (duplicates dropped by `message_id`) and **always acked**, also duplicates.
  Without the ack the server pushes the message again on every connect.
- **Offline catch-up:** right after connecting the server pushes everything un-acked. The client then sends a `ping`;
  the server reads our frames only after the backlog is sent, so the `pong` arrives *after* the backlog. Only then does the
  client read `/api/history`, so pushed messages count as unread and history fills in silently. This is the ordering guarantee the client relies on (tested in `tests/test_real_engine_for_client.py`).
- **Database is the truth:** after each history read the local copy is made equal to the server's: cached messages the server does not have
  are removed (e.g. database wiped), unsent messages are kept. Re-registering a name starts with an empty history.
- **Order:** by the server's timestamp. Our own messages use the local time shifted by the measured clock offset until a short
  re-read of the chat after the receipts gives them the server's timestamp, so all devices show the same order.
- **Errors:** an `error` frame has no `message_id`, but replies arrive in the order we sent, so it refers to the oldest message
  without a receipt: it is marked "✗ not sent" and not re-sent.
- **Dead connections:** ping every 15 s (dead after about 37 s without a frame), `offline`/`online` and `visibilitychange` events, backoff 0.5 s doubling to 3 s.
- **Groups:** created over HTTP; the server does not notify members, so the client reads the group list on connect, when a message for an unknown group arrives, and every 8 s.

## Changes made outside `client/`
- `server/app.py`: include the engine's routes (`/api/...`) and serve `client/` (and `protocols/js/` for the browser's binary codec) **with `Cache-Control: no-cache`**.
  Without that header Chrome keeps running yesterday's JavaScript for hours, even after F5.
- `server/routes/health.py`: `/health` also returns `time` (server clock).
- `.env`: `ENGINE=real`, `MSG_AUTH=password`, `DB_URL`. `tests/conftest.py`: the older tests still force `ENGINE=mock`.
- New: `README.md`, `requirements.txt`, `.gitignore`, `tests/test_real_engine_for_client.py`.

## Known server behaviour worth fixing (Student 1, optional)
`server/websocket_handler.py` registers the connection (`manager.register`) and only afterwards loads the backlog
(`engine.pending_for`). A message that arrives in that instant is pushed live **and** again from the backlog, so a user who has
just connected can receive the same frame twice (seen in about 3% of back-to-back test runs). Users never see it: the client drops
repeats by `message_id` and acks both copies. A fix without any risk of losing messages: remember the `message_id`s that
`send_to_connection` sent to this connection since registration and skip them when sending `pending`.
(Also: the `/testclient` route in `server/routes/metrics.py` points to a file that does not exist.)

## Troubleshooting
- **A browser shows an old version or old chats:** the login screen shows `version <build>` (must equal `client/js/build.js`).
  Hard refresh once (Ctrl+Shift+R; on a phone clear "cached files" for the site), or tap the status badge > **Clear local data & reload**.
- **Debug panel:** tap the status badge ("You: online"): protocol, ping, clock offset, pending messages, reconnects, last close code.
- **"Session expired":** the server restarted with a new database or the password is wrong: log in (or register) again.
- **Phone cannot open the page:** open `http://<ip>:8000/diag.html` / `/health` on it; check same network, hotspot client isolation, firewall, and that the server runs with `--host 0.0.0.0` (the start script does).
