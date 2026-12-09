# Integration, demo and oral defense (Student 3)

## A. Integrating with the real server (as soon as Students 1 + 2 push)

1. Pull their code, start their server: `python -m uvicorn server.main:app --host 0.0.0.0 --port 8000`
   (`--host 0.0.0.0` is required, otherwise phones cannot reach it).
2. Run the contract checker. It tells everyone exactly which contract items are missing:
   ```
   pip install websockets
   python client/tests/contract_check.py localhost:8000
   ```
   Send the FAIL lines to the owner: auth/sync/groups/dedup = Student 2, static files/ping/close handling = Student 1,
   field names/serialization = Student 4. Re-run until it prints `31/31 checks passed`.
3. Server must serve the page: `app.mount("/", StaticFiles(directory="client", html=True))` as the LAST line in `server/main.py`
   (after all routes and WebSockets, otherwise it hides them).
4. Open `http://<laptop-ip>:8000/` on a phone. Register, chat. Then run section C.

## B. Before the evaluation slot (rubric says: do a full test run with the SAME laptop, phones and hotspot)

- [ ] Phone auto-lock set to 10 minutes on EVERY phone (Settings > Display > Screen timeout).
- [ ] All devices on the same hotspot. Hotspot owner is NOT a phone that will go into airplane mode.
- [ ] Laptop IP noted (`ipconfig`, IPv4). It can change between sessions, check it again on the day.
- [ ] Windows firewall: Python allowed on Private networks.
- [ ] Every phone opened `http://<ip>:8000/diag.html` and shows "Done: connection works" (this catches client isolation).
- [ ] Server metrics page open on the laptop.
- [ ] Accounts pre-registered if the demo time is tight (the registration check still needs one new registration live).
- [ ] Browser on each phone: no private tab needed, keep the tab open, battery saver off.

## C. Demo script for my parts (5-minute limit, rehearse with a timer)

| # | Do | Shows (rubric item) |
|---|---|---|
| 1 | All phones open the URL, register/log in. One phone closes the tab and opens it again | All clients connect; registration check 1; session survives |
| 2 | Try a wrong password | Registration check 1 |
| 3 | A opens chat with B, then switches to C; send in each | Distinct chat logs per user |
| 4 | Send the special-character message (Arabic, quotes, braces, `\n` `\t` typed as characters, 3 lines) | Correct message encapsulation |
| 5 | Send 1,2,3 quickly | Fast sends: no merge/split |
| 6 | Circle A>B, B>C, C>A; then B and C chat; check A's screen stays empty | Bi-directional exchange, no leaks |
| 7 | B airplane mode ON; A sends 1,2,3 to B; B airplane OFF (do not touch the app) | Instant sync; no loss; no duplication |
| 8 | Create a group with 3+ members, send | Group check 1 |
| 9 | One member airplane mode ON; send 1,2,3 to the group; OFF | Group check 2 (exactly once) |
| 10 | Open the one-to-one chats | Group check 3 (no group messages there) |
| 11 | Log in as one user on a second device | Registration check 2 (full history) |
| 12 | A laptop browser joins while B and C are chatting | Simultaneous connections |

Rule: if a step fails, do not debug, the TA marks it and moves on.

## D. Oral defense: questions you should be able to answer (about 1 minute each)

1. **Why a WebSocket and not raw TCP/UDP?** Browsers cannot open raw sockets. A WebSocket is one long-lived TCP connection, so the server can push messages without the page asking.
2. **How do you avoid duplicates?** Every message has a client-generated `message_id`. The client keeps an index of ids and ignores any id it already has. The server also dedups by id, so re-sending an unacked message is safe.
3. **How do you avoid loss?** A message stays "pending" until the server acks it, and is re-sent (same id) every 3 s and after every reconnect. After reconnecting the client sends `sync_request(last_seq)` and the server returns everything missed.
4. **What is the difference between `message_id` and `seq`?** `message_id` identifies a message (dedup + acks). `seq` is the server's global counter that says what order messages were stored in and where a client stopped (catch-up).
5. **Why does `lastSeq` not advance from acks?** Our own ack can carry a higher seq than a message sent to us that we have not received yet. Advancing on it would skip that message forever. Only received messages move `lastSeq`.
6. **Why hold `lastSeq` back during sync?** A live message with seq 6 arriving before the sync reply must not hide a missing seq 5.
7. **What happens in airplane mode?** The browser fires `offline`, the client drops the socket, shows "reconnecting" and queues sends. On `online` it reconnects at once, otherwise retries with backoff capped at 3 s, re-authenticates with its token, syncs, and flushes the queue.
8. **How do you notice a dead connection?** Ping every 15 s; no frame for about 37 s = dead, close and reconnect. When the tab returns to the front it pings immediately.
9. **How are groups routed?** Messages carry `group_id` instead of `recipient_id`. The client files them under key `g:<id>`, one-to-one under `u:<other user>`, so the two can never mix. The server stores one copy with one seq and sends it to every member except the sender. [Confirm with Student 2 that this is how the real server does it.]
10. **How is the page safe against injection?** Text is only inserted with `textContent`, never `innerHTML`, so `<script>` shows as plain text.
11. **How do you show Arabic and newlines correctly?** `dir="auto"` on each bubble, `white-space: pre-wrap` for newlines and tabs, `overflow-wrap: anywhere` for long strings. Nothing is trimmed or rewritten before sending.
12. **Where in the code is X?** `transport.js` socket + reconnect, `codec.js` wire format, `store.js` state + dedup, `api.js` ack/resend/sync/groups, `ui/*` screens.
13. **What is different in a mobile browser?** A backgrounded or locked tab may be paused or have its socket closed silently, so there is no event. That is why reconnect also triggers on `visibilitychange` and why we ping.
14. **Known limits?** Groups have fixed membership; no read receipts or typing indicators; history is kept in the browser's localStorage per user (can be cleared); one device per user is the tested case; plain `ws://` is not encrypted.

## D2. After restarting the server (mock or real) with wiped data

- Open pages notice, show "Session expired, please log in again" and go to the login screen. Log in again, or Register if the account is gone.
- Registering a name always starts with an empty history on that device, even if the same name was used before.
- A logged-in page whose server was reset drops its old history by itself when it reconnects (needs `head` in `sync_response`).
- Real server with a database: restarting must NOT lose anything (registration check 3). Verify: send messages, restart, log in on a second device, all history is there.

## D3. A browser keeps showing an old version / old chats

1. Open the login screen: it shows `version <date>`. Tap the status badge (top right once logged in) for the debug panel.
   No version label at all = the browser is running very old cached files.
2. Hard refresh ONCE: Chrome on a laptop = Ctrl+Shift+R (or F12 > Network > tick "Disable cache" > reload).
   Phone Chrome = Settings > Privacy > Delete browsing data > "Cached images and files" (and "Cookies and site data").
3. In the debug panel, "Clear local data & reload" wipes this browser's saved chats and session.
4. After that the server's `Cache-Control: no-cache` keeps every later update automatic.
5. Always compare: `version` in the page must equal the build in the zip (`client/js/build.js`).

## E. If something goes wrong on the day

| Symptom | Likely cause | Fix |
|---|---|---|
| Phone cannot open the page | Client isolation, wrong IP, firewall | `/diag.html` or `/health` on the phone; switch hotspot; allow Python in firewall |
| "Cannot reach the server" on Register | Page not served by the real server, or `/api/register` missing | Run the contract checker |
| Phone stays "reconnecting" after airplane mode | Wi-Fi left off, or the phone hosts the hotspot | Turn Wi-Fi on; use another hotspot |
| Messages missing after reconnect | Server did not answer `sync_request` | Contract checker, offline sync section |
| Messages appear twice | Server not deduping by `message_id` | Contract checker, resend check |
