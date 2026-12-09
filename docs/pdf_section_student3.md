# PDF section: client, client-side reliability, group chat (Student 3)

> Paste into the shared 3-page PDF/README. Bullets only, about one page. Items in [brackets] must be confirmed or
> filled with real measurements before submitting. Do not submit placeholders.

## Client architecture (mobile web app, plain JS, no framework)
- Runs in the phone's browser, served by the laptop server; connects back over one WebSocket (`/ws/{user}`). Nothing is installed or edited on the phones.
- Five modules, one responsibility each:
  - `transport.js`: the only file touching the socket (connect, reconnect, heartbeat).
  - `codec.js`: the only file knowing the wire format (JSON envelope; second protocol plugs in here) [Student 4: name of protocol B].
  - `store.js`: state, dedup index, per-chat logs, unread counts.
  - `api.js`: acks, resend, sync, auth, groups.
  - `ui/*`: login, chat list, conversation, new-group screens.
- Design decision: UI never sees the wire format, so protocol A/B can be switched without changing screens.

## Client-side reliability (no loss, no duplicates, instant sync)
- Each message gets a client-generated `message_id`; it stays *pending* until the server's `ack`, and is re-sent with the same id every 3 s and after each reconnect.
- Duplicates are impossible to display: every incoming message is checked against an index of known ids (the server dedups by the same id).
- Server stamps each stored message with a global `seq`. After every (re)connect the client sends `sync_request(last_seq)` and receives all missed messages.
- `last_seq` advances only from received messages (never from our own ack) and is held back while a sync is in progress, so a live message cannot hide an earlier missing one.
- Reconnect: browser `offline`/`online` events, `visibilitychange`, heartbeat ping every 15 s (dead after ~37 s of silence), backoff 0.5 s doubling to a 3 s cap, 3 s connect timeout.
- A server reset (restart without a database) is detected: if `sync_response.head` is below a seq the client holds, the client discards its cached history and reloads from seq 0, so old and new seq numbers never mix.
- Static files are served with `Cache-Control: no-cache`, otherwise browsers silently keep running an old client version.
- Token kept in `localStorage` for silent re-login; the server closes with code 4401 for a bad token and the client returns to the login screen.

## Additional feature: group chat
- **What it does:** a user creates a named group with at least 3 members (creator included); every message sent to the group reaches every member, once, including members who were offline; group messages never appear in one-to-one chats.
- **How it works (main design decision):** a group message carries `group_id` instead of `recipient_id`. [The server stores ONE copy with ONE `seq` and fans it out to members; the alternative, one copy per member, was rejected because...  confirm with Student 2 and write the real reason.] Offline members receive the group list and missed messages in `sync_response`. The client files messages under `g:<id>` vs `u:<user>`, which keeps the logs separate.
- **Known limits:** membership is fixed at creation (no add/remove/leave, no admin); only members may send (others get an error and the message is shown as "not sent"); no read receipts or typing indicators; group names are not unique.

## User interface
- Phone-first: viewport meta tag, flex layout sized with `100dvh`, fixed input bar, Back button works through the URL hash.
- Distinct chat log per user and per group, with unread badges and a "You: online / reconnecting" indicator.
- Safe rendering: text inserted with `textContent` only, `white-space: pre-wrap`, `dir="auto"` for Arabic; messages are never trimmed or rewritten.

## Client-side performance measurement
- Tool: `diag.html` sends messages to the user itself and times the round trip (send to arrival, includes serialization, server routing and delivery).
- Setup to state in the report: [protocol], message sizes 16 B / 1 KB / 8 KB, N = [20+] per size, [phone model], [hotspot/Wi-Fi], distance [near / far], laptop server.
- Results table (fill with the CSV the page produces, one table per condition):

| Condition | Size | N | Lost | Min ms | Avg ms | P95 ms | Max ms |
|---|---|---|---|---|---|---|---|
| [e.g. near AP] | 16 B | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| [e.g. far from AP] | 16 B | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |

- Explanation to write after measuring: [why larger messages / longer distance / protocol B changed latency].
