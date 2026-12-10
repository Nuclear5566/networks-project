# PDF section: client, client-side reliability, group chat (Student 3)

> Paste into the shared 3-page PDF/README. Bullets only, about one page. Items in [brackets] must be confirmed or
> filled with real measurements before submitting. Do not submit placeholders.

## Client architecture (mobile web app, plain JS, no framework)
- Runs in the phone's browser, served by the laptop; connects back over one WebSocket (`/ws/{user}?protocol=json|binary`). Nothing is installed or edited on the phones.
- Five modules, one responsibility each: `transport.js` (the only file touching the socket), `codec.js` (the only file knowing the wire format: JSON or the binary codec from `protocols/js`), `store.js` (state, dedup index, chat logs), `api.js` (receipts, acks, history, groups), `ui/*` (screens).
- Design decision: the UI never sees the wire format, so protocol A/B is a setting on the login screen.

## Client-side reliability (no loss, no duplicates, instant sync)
- Each message has a client-generated `message_id`; it stays *pending* until the server's `receipt`, and is re-sent with the same id every 3 s and after every reconnect (the server dedups by id).
- Every received message is stored once (index by `message_id`) and always acked, so the server does not push it again.
- After connecting, the server pushes everything un-acked; the client then reads `/api/history` (the database is the source of truth) and makes its local copy match it.
- Reconnect: browser `offline`/`online`/`visibilitychange` events, heartbeat ping every 15 s (dead after ~37 s), backoff 0.5 s doubling to a 3 s cap.
- Server restart or wiped database: reconnect is automatic; a login the server no longer knows returns to the login screen (close code 4401).
- Static files are served with `Cache-Control: no-cache`, otherwise browsers silently keep running an old client version.

## Additional feature: group chat
- **What it does:** a user creates a named group with at least 3 members (creator included); every message sent to the group reaches every member, once, including members who were offline; group messages never appear in one-to-one chats.
- **How it works (main design decision):** groups are created over HTTP and stored in the database; a group message carries `group` instead of `to`; [the server stores ONE copy and tracks delivery per member, so an offline member gets it on reconnect; confirm with Student 2 and add the reason one-copy-per-member was rejected]. The client files messages under `g:<id>` vs `u:<user>`, which keeps the logs separate. Because the server sends no notification when a group is created, clients read the group list on connect, when a message for an unknown group arrives, and every 8 s.
- **Known limits:** membership fixed at creation (no add/remove/leave, no admin); only members may send (others get an error and the message shows "not sent"); no read receipts or typing indicators; a new group can take up to 8 s to appear on a member that is online.

## User interface
- Phone-first: viewport meta tag, flex layout with `100dvh`, fixed input bar, Back button works through the URL hash; distinct chat log per user and group, unread badges, date separators, "You: online / reconnecting" indicator.
- Safe rendering: text inserted with `textContent` only, `white-space: pre-wrap`, `dir="auto"` for Arabic; messages are never trimmed or rewritten.

## Client-side performance measurement
- Tool: `/diag.html` on each phone. It measures the **ping round trip** and **send → receipt** (message stored in the database) for 3 message sizes, for JSON and Binary, and reports the frame size in bytes.
- Setup to state in the report: [phone model], [hotspot/Wi-Fi], distance [near / far from the access point], N = [20+] samples per row, laptop server, [number of clients connected].
- Results table (fill with the CSV the page produces, one table per condition):

| Condition | Protocol | Test | Text B | Frame B | N | Lost | Avg ms | P95 ms |
|---|---|---|---|---|---|---|---|---|
| [near AP] | JSON | send→receipt | 16 | [ ] | [ ] | [ ] | [ ] | [ ] |
| [near AP] | Binary | send→receipt | 16 | [ ] | [ ] | [ ] | [ ] | [ ] |
| [far from AP] | JSON | send→receipt | 16 | [ ] | [ ] | [ ] | [ ] | [ ] |

- Explanation to write after measuring: [why Binary frames are smaller, why larger messages or distance changed latency].
