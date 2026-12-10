# Real-Time Client-Server Messaging System (CSEN 503)

A chat system where one **laptop is the server** and each team member's **phone is a client**. The client is a
mobile-friendly web app: the phone opens `http://<laptop-ip>:8000/` in its browser, so nothing is installed on the phones.

## Features
- One-to-one and **group chat**, separate chat logs, unread badges, dates ("Yesterday", "Today").
- **Registration / login** and **persistent storage** (SQLite): history is kept across restarts and across devices.
- **No loss, no duplicates, instant catch-up** after airplane mode or a server restart
  (receipts + acks + redelivery of un-acked messages, de-duplication by `message_id`).
- **Two application-layer protocols**, selectable on the login screen: **JSON** (text) and **Binary** (compact frames).
- **Live server metrics** at `/dashboard` and `/metrics` (active connections, throughput, latency, per protocol).
- A phone **connection test** at `/diag.html` that also measures latency for the performance report.

## Architecture
```
 phone browser  ──HTTP──▶  /  (client/ web app), /api/register, /api/login, /api/users, /api/groups, /api/history
      │
      └────WebSocket────▶  /ws/{user}?protocol=json|binary&token=<password>
                               │
              server/  (FastAPI: connections, dispatcher, metrics)
                               │
              messaging/ + database/  (engine: accounts, groups, messages, delivery tracking, SQLite)
              protocols/  (json_protocol, binary_protocol (+ js/ copy for the browser), validation)
```

| Folder | What it is |
|---|---|
| `server/` | FastAPI app, WebSocket handler, connection manager, dispatcher, metrics + dashboard |
| `messaging/`, `database/` | The messaging engine: accounts, groups, messages, delivery state, SQLite (SQLAlchemy) |
| `protocols/` | JSON and binary wire formats (Python) and `protocols/js/binary_protocol.js` (browser) |
| `client/` | The web app: `js/transport.js` (socket), `codec.js` (wire format), `store.js` (state), `api.js` (logic), `ui/` (screens) |
| `docs/` | Protocol specification, client integration notes, demo checklist, PDF section |
| `tests/`, `client/tests/` | Server tests (pytest) and end-to-end tests of the client |
| `scripts/`, `benchmarks/` | Start script, test client, benchmarks |

## Setup
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
Configuration is in `.env` (defaults are right for the demo: `ENGINE=real`, `MSG_AUTH=password`, `DB_URL=sqlite:///chat.db`).

## Run the server
```bash
python -m scripts.start_server
```
Use this command (not plain `uvicorn`): it enables the WebSocket ping settings that make the server drop a phone that
vanished (airplane mode) after about 8 seconds, so the active-connection count goes down by itself.

The script prints the address for the phones. Phones and laptop must be on the **same Wi-Fi / hotspot** (some Wi-Fi
networks block devices from reaching each other: use a hotspot). Allow Python through the Windows firewall (Private networks).

1. Phone browser: `http://<laptop-ip>:8000/` (`python -m scripts.get_local_ip` prints the IP).
2. **Register** (username 3-32 characters: letters, digits `_ . -`, case-insensitive; password 4+ characters), or **Log in**.
3. Type a username in "Start a chat with", or tap **New group** (name + at least 2 other members).
4. Server metrics: `http://localhost:8000/dashboard`.

## Tests
```bash
pytest                                  # server + protocols + what the client relies on (34 tests)
node client/tests/e2e.mjs               # the real client code vs the real server, both protocols, restart, wiped DB (Node 22+)
python client/tests/e2e_browser.py      # phone-sized Chromium, whole UI (pip install playwright; playwright install chromium)
```
Manual test script for the evaluation: `docs/demo_checklist.md`.

## Protocols
Both protocols carry the same messages: `chat`, `receipt`, `ack`, `ping`/`pong`, `error`. See `docs/protocol_specification.md`.
How the client uses them (reliability, history, groups): `docs/client_integration.md`.

## Known limits
- Group membership is fixed at creation; no read receipts; plain `ws://` (no encryption).
- The password is sent as the WebSocket `token` (server design); the browser keeps it only for the open tab, so closing the tab means logging in again.
- Groups have no live notification: members' clients fetch them on connect, on an unknown group message, and every 8 s.
