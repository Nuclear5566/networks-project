# Server Guide (Student 1)

Owner: Student 1. Covers `server/`, `scripts/`, and the server-side tests.

## 1. Architecture

    Phones (browser) --ws://--> Uvicorn --> FastAPI app (server/app.py)
                                              |
        websocket_handler.py  (accept, validate, receive loop, cleanup)
              |-- ConnectionManager (registry, safe sending)
              |-- Dispatcher        (decode -> engine -> route)
              |-- Protocol adapter  (codec registry: json, binary)   <- Student 4's codecs
              |-- MessagingEngine   (store, dedup, pending, groups)  <- Student 2 (mock or real)
              `-- Metrics           (counters, rates, timings)

| File | Responsibility |
|---|---|
| `server/app.py` | Builds the app, wires components, lifespan startup/shutdown |
| `server/config.py` | Settings from environment / `.env` |
| `server/websocket_handler.py` | `/ws/{user}` endpoint and connection lifecycle |
| `server/connection_manager.py` | Registry `user -> {connection_id -> Connection}`, send with timeout |
| `server/message_dispatcher.py` | Decode, set sender, route chat/ack/ping, timing |
| `server/protocol_adapter.py` | Codec interface and registry |
| `server/interfaces.py` | `MessagingEngine` interface (Student 2 implements) |
| `server/monitoring.py` | `Metrics` class |
| `server/routes/` | `/health`, `/metrics`, `/dashboard`, `/testclient` |
| `server/mock_engine.py`, `mock_codec.py` | Stand-ins used for independent testing |

Student 1 does **not** implement persistence (Student 2), wire formats (Student 4) or the UI (Student 3).

## 2. Setup

Requires Python 3.11+. From the repo root:

    python -m venv .venv
    .venv\Scripts\activate            # Windows
    source .venv/bin/activate         # macOS / Linux
    pip install -r requirements.txt

Copy `.env.example` to `.env` and adjust if needed. Never commit `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `HOST` | `0.0.0.0` | Interface to listen on (`0.0.0.0` = reachable from the LAN) |
| `PORT` | `8000` | Server port |
| `LOG_LEVEL` | `INFO` | Logging detail |
| `WS_PING_INTERVAL` / `WS_PING_TIMEOUT` | `4` / `4` | WebSocket keep-alive seconds |
| `SEND_TIMEOUT` | `5` | Seconds before a non-reading client is dropped |
| `ENGINE` | `mock` | `mock` or `real` (Student 2's engine) |

## 3. Running

    python -m scripts.start_server

Run it from the repo root. It prints the phone URL and dashboard URL using the laptop's LAN IP.
Do not use `--reload` on demo day.

Check it:

    curl http://localhost:8000/health
    curl http://localhost:8000/metrics

Stop with Ctrl+C. Shutdown closes all connections and logs a final metrics snapshot.

## 4. Network setup

Why `localhost` doesn't work for phones: `127.0.0.1` means "this device", so a phone would connect to itself.
The server binds to `0.0.0.0` so the Wi-Fi interface accepts connections.

1. Connect laptop and all phones to the **same** Wi-Fi (same SSID, mobile data off).
2. Find the laptop IP: `python -m scripts.get_local_ip` (or `ipconfig` / `ifconfig`).
3. Allow the port through the firewall, private networks only. Windows (admin PowerShell):

       New-NetFirewallRule -DisplayName "CSEN503 Server" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private

   macOS: allow Python in System Settings > Network > Firewall. Linux: `sudo ufw allow 8000/tcp`.
4. On each phone open `http://<laptop-ip>:8000/health`. If that loads, the network path works.
5. Open `http://<laptop-ip>:8000/` for the app. The page opens `ws://<laptop-ip>:8000/ws/<user>`.

There is no TLS; use only on a trusted local network.

## 5. Metrics (`GET /metrics`, live view at `/dashboard`)

| Field | Meaning |
|---|---|
| `uptime` | Seconds since start |
| `active_connections`, `total_connections` | Current and cumulative sessions |
| `disconnections`, `reconnections`, `failed_connections` | Lifecycle counters |
| `online_users` | Users with at least one live session |
| `messages_received`, `messages_sent` | Valid chat messages in / delivered out |
| `messages_received_per_second`, `messages_sent_per_second` | Sliding 10-second window |
| `by_protocol` | Received messages per protocol (`json`, `binary`) |
| `bytes_received`, `bytes_sent` | Payload bytes |
| `average_processing_time_ms`, `max_processing_time_ms` | Server time per message, last 1000 |
| `send_failures`, `errors`, `bad_messages` | Failure counters |
| `offline_queued` | Messages whose recipient was offline (kept pending) |

Important: `processing_time` is time **inside the server** for one message. It is not end-to-end latency
(which includes both network hops and the browsers) and not network round-trip time.
End-to-end latency must be measured from clients, using sender and receiver timestamps.

## 6. Testing

    pytest

`pytest.ini` sets `pythonpath = .` and a 10 s timeout per test (needs `pytest-timeout`).

| File | Covers |
|---|---|
| `tests/test_connection_manager.py` | Register/unregister, double-unregister safety |
| `tests/test_server.py` | WebSocket flows through the real app, including disconnect isolation |
| `tests/test_*protocol*.py`, `test_binary_websocket.py` | Student 4's codecs and protocol integration |

Server tests run against `MockMessagingEngine`, so they do not depend on Student 2.

Manual checks:

1. Four clients connect; `/metrics` shows `active_connections: 4`.
2. A sends to B and B replies; both arrive.
3. Close one client's tab/terminal; the other three keep chatting; `active_connections` drops to 3.
4. Send malformed input; the sender gets an `error` and the connection stays open.
5. Reconnect the closed user; `reconnections` increments and pending messages arrive without refresh.

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Phone cannot open `/health` | Firewall, different network, Wi-Fi client isolation | Allow the port (Private profile); same SSID; try a phone hotspot |
| Works on laptop only | Server bound to `127.0.0.1` | Use `HOST=0.0.0.0` |
| Connection refused | Server not running or wrong port | Check `netstat -ano | findstr :8000` / `lsof -i :8000` |
| Timeout | Firewall or client isolation | As above |
| Page loads, chat does not connect | Wrong IP (it changed) or close code 4400/4401 | Re-run `get_local_ip`; check username format and token |
| `Address already in use` | Port conflict | Change `PORT` or stop the old process |
| `ModuleNotFoundError: server` | Wrong directory | Run from the repo root; use `python -m ...` |
| UI not served | `app.py` mounts `frontend/` but client is in `client/` | See open items in `docs/websocket_contract.md` |
| Messages not delivered offline | `ENGINE=mock` (no persistence) | Use `ENGINE=real` |

## 8. Demo-day checklist

1. Laptop on the demo Wi-Fi; note the IP from `python -m scripts.get_local_ip`.
2. Set `ENGINE=real`; start with `python -m scripts.start_server` (no `--reload`).
3. Keep the laptop awake and plugged in.
4. Open `/health` and `/dashboard` from one phone.
5. All four phones load the page and connect; the dashboard shows 4 active.
6. Keep the dashboard open for the TA.