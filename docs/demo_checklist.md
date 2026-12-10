# Demo, integration and oral defense (Student 3)

## A. Start everything
1. `pip install -r requirements.txt`, then `python -m scripts.start_server` (not plain uvicorn: it sets the ping timeouts).
2. `python -m scripts.get_local_ip` for the laptop IP; open `http://<ip>:8000/dashboard` on the laptop.
3. Check the whole stack once: `pytest` and `node client/tests/e2e.mjs` (optional: `python client/tests/e2e_browser.py`).
4. Registration needs `MSG_AUTH=password` (default in `.env`). Delete `chat.db*` for a clean database.

## B. Before the evaluation slot (same laptop, phones and hotspot as on the day)
- [ ] Phone auto-lock = 10 minutes on EVERY phone. Battery saver off. Keep the browser tab open.
- [ ] All devices on the same hotspot; the hotspot owner is NOT a phone that goes into airplane mode.
- [ ] Laptop IP checked again today (it can change). Windows firewall allows Python on Private networks.
- [ ] Every phone opened `http://<ip>:8000/diag.html` and shows "Done: connection works".
- [ ] Every phone shows `version <build>` on the login screen = `client/js/build.js` (else hard refresh / clear site data).
- [ ] Accounts for all members registered; dashboard open on the laptop.

## C. Demo script (5-minute limit, rehearse with a timer)
| # | Do | Shows (rubric) |
|---|---|---|
| 1 | All phones open the URL and log in; one closes the tab, opens it again | All clients connect; metrics show the count |
| 2 | Wrong password | Registration check 1 |
| 3 | A chats with B, then C | Distinct chat logs |
| 4 | Special-character message (Arabic, quotes, braces, literal `\n` `\t`, 3 lines) | Encapsulation |
| 5 | Send 1,2,3,4,5 quickly | No merge/split, no loss, no duplicates |
| 6 | Circle A>B>C>A, then B and C chat; A shows nothing | Bi-directional, no leaks |
| 7 | B airplane ON; A sends 1,2,3; B airplane OFF (do not touch the app) | Instant sync, no loss, no duplicates |
| 8 | Phone in airplane mode: dashboard count drops within ~8-10 s | Closed sockets handled |
| 9 | Create a group with 3+ members, send | Group 1 |
| 10 | One member airplane ON; send 1,2,3 to the group; OFF | Group 2 (exactly once) |
| 11 | Look at the one-to-one chats | Group 3 |
| 12 | Log in as one user on a second device | Registration 2 (history) |
| 13 | Restart the server process, log in again | Registration 3 (nothing lost) |
| 14 | Switch the login-screen protocol to Binary and chat | Two protocols |
| 15 | A laptop browser joins while B and C chat | Simultaneous connections |

If a step fails, do not debug: the TA marks it and moves on.

## D. Oral defense questions (about 1 minute each)
1. **Why a WebSocket?** Browsers cannot open raw TCP/UDP sockets; a WebSocket is one long-lived TCP connection so the server can push.
2. **Two protocols, difference?** JSON text frames vs a binary header + payload (see `docs/protocol_specification.md`); the `/diag.html` table shows the frame-size and latency difference.
3. **Avoid duplicates?** `message_id`; the client keeps an index and drops repeats; the server dedups the same id and does not forward a re-sent message.
4. **Avoid loss?** Pending until `receipt`, re-sent with the same id; the server keeps un-acked messages and pushes them on connect; the client always acks.
5. **Why always ack duplicates?** Otherwise the server believes the message was not delivered and pushes it again on every connect.
6. **Airplane mode?** `offline` event drops the socket, sends queue as pending, `online` reconnects at once (backoff max 3 s), backlog pushed, history read, queue flushed.
7. **Why start the history read after the pong?** The server sends the backlog before reading our frames, so the pong proves the backlog arrived; pushed messages then count as new/unread.
8. **How do you notice a dead connection?** Server: WebSocket ping every 4 s, drops after 4 s without a pong (~8 s). Client: ping every 15 s, dead after ~37 s silence, plus browser `offline` event.
9. **How are groups routed?** `group` instead of `to`; client files them under `g:<id>`, one-to-one under `u:<user>`; the server delivers to every member except the sender; group membership checked server-side.
10. **Why do groups need polling?** The server creates groups over HTTP and sends no notification, so clients read the list on connect, on an unknown group message and every 8 s.
11. **Message order?** Server timestamp; own messages use local time + measured clock offset until the server's stamp is read back.
12. **Injection / Arabic / newlines?** `textContent` only, `pre-wrap`, `dir="auto"`, nothing trimmed.
13. **Where is X?** `transport.js` socket, `codec.js` wire format, `store.js` state + dedup, `api.js` receipts/acks/history/groups, `ui/*` screens.
14. **Mobile browser differences?** A backgrounded/locked tab may be paused or lose its socket without an event; hence `visibilitychange`, ping, auto-reconnect.
15. **Limits?** Fixed group membership, no read receipts, no encryption (`ws://`), password used as WebSocket token (server design).

## E. If something goes wrong
| Symptom | Likely cause | Fix |
|---|---|---|
| Phone cannot open the page | Client isolation, wrong IP, firewall | `/diag.html` or `/health` on the phone; other hotspot; allow Python |
| Old version / old chats on a browser | Cached JavaScript | Hard refresh once; or status badge > Clear local data |
| "Session expired" | New database or wrong password | Log in / register again |
| Stays "reconnecting" after airplane mode | Wi-Fi left off; phone hosts the hotspot | Turn Wi-Fi on; use another hotspot |
| Group does not appear on a member | Polling (up to 8 s) | Wait, or send a message to it |
