"""Contract conformance check for a chat server (rules in docs/contract.md).

Run it against the REAL server to see which parts of the contract it already follows:

    pip install websockets
    python client/tests/contract_check.py localhost:8000

It works against any server speaking the contract (the mock passes everything).
It creates users named chk<random>a..d, so run it as often as you like.
Prints PASS/FAIL per check; exit code is 1 if anything failed.
"""
import asyncio
import json
import random
import sys
import time
import urllib.error
import urllib.request

import websockets

HOST = sys.argv[1] if len(sys.argv) > 1 else "localhost:8000"
HTTP, WS = f"http://{HOST}", f"ws://{HOST}"
results: list[bool] = []
PREFIX = "chk" + "".join(random.choice("0123456789abcdef") for _ in range(4))
A, B, C, D = (PREFIX + x for x in "abcd")
PW = "pw1234"
TOKENS: dict[str, str | None] = {A: None, B: None, C: None, D: None}
WEIRD = 'مرحبا "q" {x} | \\ literal \\n \\t <b>x</b>\nline2'


def check(name: str, ok, detail: str = "") -> bool:
    ok = bool(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"   [{detail}]" if detail and not ok else ""))
    results.append(ok)
    return ok


def http(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(HTTP + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:  # server down, wrong port...
        return 0, {"error": str(e)}


class Cli:
    """One WebSocket connection; frames are queued so tests can wait for specific ones."""

    def __init__(self, user: str, token: str | None = None):
        self.user, self.token = user, token
        self.q: asyncio.Queue = asyncio.Queue()
        self.closed, self.code, self.max_seq = False, None, 0

    async def open(self):
        url = f"{WS}/ws/{self.user}" + (f"?token={self.token}" if self.token else "")
        self.ws = await websockets.connect(url, open_timeout=5)
        self.task = asyncio.create_task(self._pump())
        return self

    async def _pump(self):
        try:
            async for raw in self.ws:
                try:
                    f = json.loads(raw)
                except ValueError:
                    continue
                self.max_seq = max(self.max_seq, f.get("seq") or 0) if f.get("type") == "message" else self.max_seq
                self.q.put_nowait(f)
        except Exception:
            pass
        self.closed, self.code = True, getattr(self.ws, "close_code", None)

    async def send(self, obj: dict):
        await self.ws.send(json.dumps(obj))

    async def get(self, pred, timeout=3.0):
        """Next frame matching pred (others are discarded), or None on timeout."""
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return None
            try:
                f = await asyncio.wait_for(self.q.get(), left)
            except asyncio.TimeoutError:
                return None
            if pred(f):
                return f

    async def collect(self, pred, secs):
        out, end = [], time.monotonic() + secs
        while time.monotonic() < end:
            f = await self.get(pred, max(0.05, end - time.monotonic()))
            if f:
                out.append(f)
        return out

    async def close(self):
        try:
            await self.ws.close()
        except Exception:
            pass
        await asyncio.sleep(0.15)


def send_frame(to=None, group=None, text="x", mid=None):
    return {"type": "send", "message_id": mid or f"{PREFIX}-{random.randrange(10**9)}",
            "recipient_id": to, "group_id": group, "payload": {"text": text}, "timestamp": int(time.time() * 1000)}


is_msg = lambda f: f.get("type") == "message"
ack_for = lambda mid: (lambda f: f.get("type") == "ack" and f.get("message_id") == mid)


async def part_auth():
    print("\n-- auth (HTTP)")
    for u in (A, B, C, D):
        s, r = await asyncio.to_thread(http, "POST", "/api/register", {"username": u, "password": PW})
        if u == A:
            check("POST /api/register -> 200 {username, token}", s == 200 and r.get("token"), f"status {s} {r}")
        if s == 200:
            TOKENS[u] = r.get("token")
    s, _ = await asyncio.to_thread(http, "POST", "/api/register", {"username": A, "password": "other"})
    check("duplicate username -> 409", s == 409, f"status {s}")
    s, _ = await asyncio.to_thread(http, "POST", "/api/register", {"username": "a b!", "password": PW})
    check("invalid username -> 400/422", s in (400, 422), f"status {s}")
    s, r = await asyncio.to_thread(http, "POST", "/api/login", {"username": A, "password": "WRONG"})
    check("wrong password -> 401 with detail message", s == 401 and isinstance(r.get("detail"), str), f"status {s} {r}")
    s, r = await asyncio.to_thread(http, "POST", "/api/login", {"username": A, "password": PW})
    check("login -> 200 {username, token}", s == 200 and r.get("token"), f"status {s} {r}")
    s, r = await asyncio.to_thread(http, "GET", "/api/users")
    check("GET /api/users -> {users: [...]} (optional)", s == 200 and A in r.get("users", []), f"status {s}")
    if TOKENS[A]:
        c = await Cli(A, None).open()
        await asyncio.sleep(0.5)
        check("registered name without token -> closed with 4401", c.closed and c.code == 4401, f"closed={c.closed} code={c.code}")
        c = await Cli(A, "bogus").open()
        await asyncio.sleep(0.5)
        check("registered name with wrong token -> closed with 4401", c.closed and c.code == 4401, f"closed={c.closed} code={c.code}")


async def part_messaging():
    print("\n-- one-to-one messaging")
    a, b = await Cli(A, TOKENS[A]).open(), await Cli(B, TOKENS[B]).open()
    await a.send({"type": "ping"})
    check("ping -> pong", await a.get(lambda f: f.get("type") == "pong", 2))

    fr = send_frame(B, text=WEIRD)
    await a.send(fr)
    ack = await a.get(ack_for(fr["message_id"]))
    check("send -> ack {message_id, seq}", ack and isinstance(ack.get("seq"), int), str(ack))
    got = await b.get(is_msg)
    check("recipient gets message: same message_id, sender_id, seq", got and got["message_id"] == fr["message_id"]
          and got.get("sender_id") == A and ack and got.get("seq") == ack["seq"], str(got))
    check("text arrives exactly as typed (Arabic, quotes, braces, literal \\n, newline)", got and got["payload"]["text"] == WEIRD)

    await a.send(fr)                                   # same message_id again = client resend
    ack2 = await a.get(ack_for(fr["message_id"]))
    again = await b.get(is_msg, 1.0)
    check("resend of same message_id is acked again with the SAME seq", ack and ack2 and ack2["seq"] == ack["seq"], f"{ack} {ack2}")
    check("resend is NOT delivered a second time (dedup by message_id)", again is None, str(again))

    for i in range(1, 21):
        await a.send(send_frame(B, text=f"n{i}"))
    burst = [m["payload"]["text"] for m in await b.collect(is_msg, 2.0)]
    check("burst of 20: all arrive, in order, none twice", burst == [f"n{i}" for i in range(1, 21)], str(burst))
    await a.close()

    # ---- offline recipient + sync
    print("\n-- offline sync")
    last = b.max_seq
    await b.close()
    a2 = await Cli(A, TOKENS[A]).open()
    for i in (1, 2, 3):                                 # B is offline while these are sent
        await a2.send(send_frame(B, text=f"off{i}"))
    await asyncio.sleep(0.5)
    b = await Cli(B, TOKENS[B]).open()
    await b.send({"type": "sync_request", "last_seq": last})
    sync = await b.get(lambda f: f.get("type") == "sync_response", 3)
    texts = [m["payload"]["text"] for m in (sync or {}).get("messages", [])]
    check("sync_request(last_seq) -> sync_response with exactly the missed messages, once, in order",
          texts == ["off1", "off2", "off3"], str(texts))
    check("sync_response messages carry message_id and seq", sync and all(m.get("message_id") and m.get("seq") for m in sync["messages"]))
    check("sync_response.head = newest seq on the server (recommended: lets clients notice a reset server)",
          sync and isinstance(sync.get("head"), int) and sync["head"] >= max((m["seq"] for m in sync["messages"]), default=0),
          f"head={None if not sync else sync.get('head')}")
    await b.send({"type": "sync_request", "last_seq": 0})
    full = await b.get(lambda f: f.get("type") == "sync_response", 3)
    allt = [m["payload"]["text"] for m in (full or {}).get("messages", [])]
    check("sync_request(0) returns the full history (new device)", len(allt) >= 24 and allt[-3:] == ["off1", "off2", "off3"] and WEIRD in allt, f"{len(allt)} msgs")
    await a2.close(); await b.close()


async def part_groups():
    print("\n-- groups")
    a, b, c, d = [await Cli(u, TOKENS[u]).open() for u in (A, B, C, D)]
    is_gc = lambda f: f.get("type") == "group_created"
    await a.send({"type": "create_group", "request_id": "r1", "payload": {"name": "team", "members": [B]}})
    err = await a.get(lambda f: f.get("type") == "error", 2)
    check("group with fewer than 3 members total -> error", err is not None, "no error frame")
    await a.send({"type": "create_group", "request_id": "r2", "payload": {"name": "team", "members": [B, C]}})
    ga = await a.get(is_gc)
    check("creator gets group_created with request_id echoed", ga and ga.get("request_id") == "r2" and ga.get("name") == "team", str(ga))
    gb, gc_ = await b.get(is_gc), await c.get(is_gc)
    check("online members get group_created", gb and gc_)
    check("group_created lists all members (incl. creator)", ga and set(ga.get("members", [])) == {A, B, C}, str(ga))
    gid = ga and ga.get("group_id")
    if not gid:
        return
    fr = send_frame(group=gid, text="g1")
    await a.send(fr)
    check("group send -> ack to sender", await a.get(ack_for(fr["message_id"])))
    mb, mc = await b.get(is_msg), await c.get(is_msg)
    check("every member gets the group message with group_id and NO recipient_id",
          mb and mc and mb.get("group_id") == gid and not mb.get("recipient_id") and mc["message_id"] == fr["message_id"])
    check("both members got the SAME seq (one stored copy)", mb and mc and mb["seq"] == mc["seq"])
    check("non-member gets nothing", await d.get(is_msg, 0.8) is None)
    bad = send_frame(group=gid, text="intruder")
    await d.send(bad)
    e = await d.get(lambda f: f.get("type") == "error" and f.get("message_id") == bad["message_id"], 2)
    check("non-member send -> error carrying that message_id", e is not None, "no error with message_id")
    check("members never see the intruder message", await b.get(is_msg, 0.6) is None)

    lastc = c.max_seq
    await c.close()
    for t, who in (("g2", a), ("g3", a), ("g4", b)):
        await who.send(send_frame(group=gid, text=t))
    await asyncio.sleep(0.6)
    c = await Cli(C, TOKENS[C]).open()
    await c.send({"type": "sync_request", "last_seq": lastc})
    s = await c.get(lambda f: f.get("type") == "sync_response", 3)
    texts = [m["payload"]["text"] for m in (s or {}).get("messages", [])]
    check("offline member: sync returns missed group messages once, in order", texts == ["g2", "g3", "g4"], str(texts))
    check("sync_response includes the user's groups", s and any(g.get("group_id") == gid for g in s.get("groups", [])), str((s or {}).get("groups")))

    print("\n-- robustness")
    try:
        b.ws.transport.abort()                          # client vanishes without a close handshake
    except Exception:
        await b.close()
    await asyncio.sleep(0.5)
    fr = send_frame(C, text="still works")
    await a.send(fr)
    check("another client's sudden disconnect does not disturb the others",
          await a.get(ack_for(fr["message_id"])) and (m := await c.get(is_msg)) and m["payload"]["text"] == "still works")
    for x in (a, c, d):
        await x.close()


async def main():
    print(f"Checking {HOST}  (users {A}..{D[-1]})")
    s, _ = await asyncio.to_thread(http, "GET", "/api/users")
    if s == 0:
        print(f"Cannot reach http://{HOST} - is the server running?")
        sys.exit(2)
    for part in (part_auth, part_messaging, part_groups):
        try:
            await part()
        except Exception as e:                           # a missing feature should not hide the other results
            check(f"{part.__name__} ran to completion", False, f"{type(e).__name__}: {e}")
    ok = sum(results)
    print(f"\n{ok}/{len(results)} checks passed")
    sys.exit(0 if ok == len(results) else 1)


asyncio.run(main())
