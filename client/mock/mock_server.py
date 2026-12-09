"""Dummy server for developing the client without the real one.

Run:   pip install fastapi uvicorn websockets
       python client/mock/mock_server.py          (port 8000, or PORT=...)
Open:  http://<laptop-ip>:8000/?user=alice   and   ...?user=bob

Speaks BOTH formats on /ws/{user}: v1 envelope (has "type") and the legacy
{"to","text"} that server/main.py speaks today. It also serves client/.

Chaos endpoints (open in a browser tab, they simulate network trouble):
  /chaos/block/{user}    drop the user and refuse reconnects  (= airplane mode ON)
  /chaos/unblock/{user}  allow reconnects                      (= airplane mode OFF)
  /chaos/mute/{user}     half-open: user stays 'online' on the server but nothing flows (/unmute/ ends it)
  /chaos/drop/{user}     drop once; the client may reconnect at once
  /chaos/dup/{n}         deliver the next n messages twice
  /chaos/ack_delay/{s}   delay every ack by s seconds
  /chaos/ack_drop/{n}    swallow the next n acks (client must resend; no duplicate!)
  /chaos/reset           clear all of the above
Auth: POST /api/register and /api/login -> {username, token}; GET /api/users.
A registered name needs ?token= on the WebSocket (closed with code 4401 otherwise);
an unregistered name may join without one (quick join, for development).
Accounts live in memory only. Groups: create_group / group_created, group messages go to every member.
"""
import asyncio
import hashlib
import json
import os
import re
import secrets
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles

CLIENT_DIR = Path(__file__).resolve().parents[1]
app = FastAPI()

log: list[dict] = []                 # every accepted message, in seq order
by_id: dict[str, dict] = {}          # message_id -> stored message (server-side dedup)
online: dict[str, list[WebSocket]] = {}
blocked: set[str] = set()
muted: set[str] = set()              # half-open connection: socket stays open but nothing flows (airplane mode)
groups: dict[str, dict] = {}         # group_id -> {group_id, name, members, created_by}
accounts: dict[str, dict] = {}       # username -> {salt, hash}   (in memory only)
tokens: dict[str, str] = {}          # token -> username
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{2,20}$")
chaos = {"dup": 0, "ack_delay": 0.0, "ack_drop": 0}


def live(user) -> list:
    """Sockets we can really reach. A muted user looks connected but receives nothing."""
    return [] if user in muted else list(online.get(user, []))


async def push(ws: WebSocket, obj: dict) -> None:
    try:
        await ws.send_text(json.dumps(obj))
    except Exception:
        pass


def wire(m: dict) -> dict:
    return {"type": "message", **m}


async def delayed(ws: WebSocket, obj: dict, secs: float) -> None:
    await asyncio.sleep(secs)
    await push(ws, obj)


class Cred(BaseModel):
    username: str
    password: str


def _hash(pw: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 100_000).hex()


def _issue(user: str) -> dict:
    t = secrets.token_hex(16)
    tokens[t] = user
    return {"username": user, "token": t}


@app.post("/api/register")
async def register(c: Cred):
    if not NAME_RE.match(c.username):
        raise HTTPException(400, "Username must be 2-20 letters, digits, _ . or -")
    if len(c.password) < 4:
        raise HTTPException(400, "Password must be at least 4 characters")
    if c.username in accounts:
        raise HTTPException(409, "Username already taken")
    salt = secrets.token_bytes(16)
    accounts[c.username] = {"salt": salt, "hash": _hash(c.password, salt)}   # never plain text
    return _issue(c.username)


@app.post("/api/login")
async def login(c: Cred):
    a = accounts.get(c.username)
    if not a or not secrets.compare_digest(a["hash"], _hash(c.password, a["salt"])):
        raise HTTPException(401, "Wrong username or password")
    return _issue(c.username)


@app.get("/api/users")
async def users():
    return {"users": sorted(set(accounts) | set(online) | {m["sender_id"] for m in log})}


@app.websocket("/ws/{user}")
async def ws_endpoint(ws: WebSocket, user: str, token: str | None = None):
    await ws.accept()
    if user in blocked:                  # airplane mode: connection is cut right away
        await ws.close(code=1013)
        return
    # a registered name needs its token; a token that is not valid for this user is always refused
    if (user in accounts or token) and tokens.get(token or "") != user:
        await ws.close(code=4401)
        return
    online.setdefault(user, []).append(ws)
    try:
        while True:
            try:
                raw = await ws.receive_text()
                if user in muted:            # half-open: frames sent by a muted client never arrive
                    continue
                d = json.loads(raw)
            except ValueError:
                await push(ws, {"type": "error", "payload": {"text": "bad json"}})
                continue
            if "type" not in d:
                await legacy(ws, user, d)
            elif d["type"] == "ping":
                await push(ws, {"type": "pong"})
            elif d["type"] == "sync_request":
                last = int(d.get("last_seq", 0))
                mine = [g for g in groups.values() if user in g["members"]]
                gids = {g["group_id"] for g in mine}
                msgs = [wire(m) for m in log
                        if m["seq"] > last and (user in (m["sender_id"], m["recipient_id"])
                                                or str(m.get("group_id")) in gids)]
                await push(ws, {"type": "sync_response", "messages": msgs, "groups": mine, "head": len(log)})
            elif d["type"] == "send":
                await accept_send(ws, user, d)
            elif d["type"] == "create_group":
                await create_group(ws, user, d)
    except WebSocketDisconnect:
        pass
    finally:
        if ws in online.get(user, []):
            online[user].remove(ws)
        if not online.get(user):
            online.pop(user, None)


async def legacy(ws: WebSocket, user: str, d: dict) -> None:
    to = d.get("to")
    if not live(to):
        await push(ws, {"error": f"{to} is offline"})
        return
    for w in live(to):
        await push(w, {"from": user, "text": d.get("text", "")})


async def accept_send(ws: WebSocket, user: str, d: dict) -> None:
    mid = d["message_id"]
    m = by_id.get(mid)
    if m is None:                                   # new message
        gid = d.get("group_id")
        if gid:                                     # group message: every member except the sender
            g = groups.get(str(gid))
            if not g or user not in g["members"]:
                await push(ws, {"type": "error", "message_id": mid,
                                "payload": {"text": "You are not a member of that group"}})
                return
            targets = [x for x in g["members"] if x != user]
        else:
            targets = [d.get("recipient_id")]
        m = {"message_id": mid, "seq": len(log) + 1, "sender_id": user,
             "recipient_id": None if gid else d.get("recipient_id"),
             "group_id": str(gid) if gid else None,
             "payload": d.get("payload", {}), "timestamp": d.get("timestamp")}
        log.append(m)
        by_id[mid] = m
        copies = 2 if chaos["dup"] > 0 else 1
        if chaos["dup"] > 0:
            chaos["dup"] -= 1
        for t in targets:
            for w in live(t):
                for _ in range(copies):
                    await push(w, wire(m))
    # a resend of a known id is acked again but NOT delivered again
    ack = {"type": "ack", "message_id": mid, "seq": m["seq"]}
    if chaos["ack_drop"] > 0:
        chaos["ack_drop"] -= 1
    elif chaos["ack_delay"] > 0:
        asyncio.create_task(delayed(ws, ack, chaos["ack_delay"]))
    else:
        await push(ws, ack)


async def create_group(ws: WebSocket, user: str, d: dict) -> None:
    p = d.get("payload", {})
    name = str(p.get("name", "")).strip()[:40]
    members = sorted({str(x) for x in p.get("members", [])} | {user})
    if not name or len(members) < 3:
        await push(ws, {"type": "error", "payload": {"text": "A group needs a name and at least 3 members"}})
        return
    gid = str(len(groups) + 1)
    g = {"group_id": gid, "name": name, "members": members, "created_by": user}
    groups[gid] = g
    for member in members:                           # offline members learn about it in their next sync
        for w in live(member):
            await push(w, {"type": "group_created", **g,
                           "request_id": d.get("request_id") if w is ws else None})


@app.get("/chaos/block/{user}")
async def block(user: str):
    blocked.add(user)
    for w in list(online.get(user, [])):
        await w.close(code=1011)
    return {"blocked": sorted(blocked)}


@app.get("/chaos/mute/{user}")
async def mute(user: str):
    muted.add(user)                                  # like airplane mode: the server still thinks the user is online
    return {"muted": sorted(muted)}


@app.get("/chaos/unmute/{user}")
async def unmute(user: str):
    muted.discard(user)
    return {"muted": sorted(muted)}


@app.get("/chaos/unblock/{user}")
async def unblock(user: str):
    blocked.discard(user)
    return {"blocked": sorted(blocked)}


@app.get("/chaos/drop/{user}")
async def drop(user: str):
    sessions = list(online.get(user, []))
    for w in sessions:
        await w.close(code=1011)
    return {"dropped": len(sessions)}


@app.get("/chaos/dup/{n}")
async def dup(n: int):
    chaos["dup"] = n
    return chaos


@app.get("/chaos/ack_delay/{secs}")
async def ack_delay(secs: float):
    chaos["ack_delay"] = secs
    return chaos


@app.get("/chaos/ack_drop/{n}")
async def ack_drop(n: int):
    chaos["ack_drop"] = n
    return chaos


@app.get("/chaos/reset")
async def reset():
    blocked.clear()
    muted.clear()
    chaos.update(dup=0, ack_delay=0.0, ack_drop=0)
    return chaos


@app.get("/health")
async def health():
    return {"status": "ok", "mock_build": "2026-12-09-c", "online": sorted(online), "messages": len(log)}


class NoCacheStatic(StaticFiles):
    """Browsers must re-check every file (cheap 304 when unchanged). Without this Chrome keeps running
    yesterday's JavaScript for hours, even after you replaced the files."""

    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "no-cache"
        return r


app.mount("/", NoCacheStatic(directory=CLIENT_DIR, html=True), name="client")   # keep last

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
