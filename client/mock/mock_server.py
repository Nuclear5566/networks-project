"""Dummy server for developing the client without the real one.

Run:   pip install fastapi uvicorn websockets
       python client/mock/mock_server.py          (port 8000, or PORT=...)
Open:  http://<laptop-ip>:8000/?user=alice   and   ...?user=bob

Speaks BOTH formats on /ws/{user}: v1 envelope (has "type") and the legacy
{"to","text"} that server/main.py speaks today. It also serves client/.

Chaos endpoints (open in a browser tab, they simulate network trouble):
  /chaos/block/{user}    drop the user and refuse reconnects  (= airplane mode ON)
  /chaos/unblock/{user}  allow reconnects                      (= airplane mode OFF)
  /chaos/drop/{user}     drop once; the client may reconnect at once
  /chaos/dup/{n}         deliver the next n messages twice
  /chaos/ack_delay/{s}   delay every ack by s seconds
  /chaos/ack_drop/{n}    swallow the next n acks (client must resend; no duplicate!)
  /chaos/reset           clear all of the above
Not implemented yet in the mock: groups, register/login (added in later steps).
"""
import asyncio
import json
import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

CLIENT_DIR = Path(__file__).resolve().parents[1]
app = FastAPI()

log: list[dict] = []                 # every accepted message, in seq order
by_id: dict[str, dict] = {}          # message_id -> stored message (server-side dedup)
online: dict[str, list[WebSocket]] = {}
blocked: set[str] = set()
chaos = {"dup": 0, "ack_delay": 0.0, "ack_drop": 0}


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


@app.websocket("/ws/{user}")
async def ws_endpoint(ws: WebSocket, user: str):
    await ws.accept()
    if user in blocked:                  # airplane mode: connection is cut right away
        await ws.close(code=1008)
        return
    online.setdefault(user, []).append(ws)
    try:
        while True:
            try:
                d = json.loads(await ws.receive_text())
            except ValueError:
                await push(ws, {"type": "error", "payload": {"text": "bad json"}})
                continue
            if "type" not in d:
                await legacy(ws, user, d)
            elif d["type"] == "ping":
                await push(ws, {"type": "pong"})
            elif d["type"] == "sync_request":
                last = int(d.get("last_seq", 0))
                msgs = [wire(m) for m in log
                        if m["seq"] > last and user in (m["sender_id"], m["recipient_id"])]
                await push(ws, {"type": "sync_response", "messages": msgs})
            elif d["type"] == "send":
                await accept_send(ws, user, d)
    except WebSocketDisconnect:
        pass
    finally:
        if ws in online.get(user, []):
            online[user].remove(ws)
        if not online.get(user):
            online.pop(user, None)


async def legacy(ws: WebSocket, user: str, d: dict) -> None:
    to = d.get("to")
    if to not in online:
        await push(ws, {"error": f"{to} is offline"})
        return
    for w in list(online[to]):
        await push(w, {"from": user, "text": d.get("text", "")})


async def accept_send(ws: WebSocket, user: str, d: dict) -> None:
    mid = d["message_id"]
    m = by_id.get(mid)
    if m is None:                                   # new message
        m = {"message_id": mid, "seq": len(log) + 1, "sender_id": user,
             "recipient_id": d.get("recipient_id"), "group_id": d.get("group_id"),
             "payload": d.get("payload", {}), "timestamp": d.get("timestamp")}
        log.append(m)
        by_id[mid] = m
        copies = 2 if chaos["dup"] > 0 else 1
        if chaos["dup"] > 0:
            chaos["dup"] -= 1
        for w in list(online.get(m["recipient_id"], [])):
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


@app.get("/chaos/block/{user}")
async def block(user: str):
    blocked.add(user)
    for w in list(online.get(user, [])):
        await w.close(code=1011)
    return {"blocked": sorted(blocked)}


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
    chaos.update(dup=0, ack_delay=0.0, ack_drop=0)
    return chaos


@app.get("/health")
async def health():
    return {"status": "ok", "online": sorted(online), "messages": len(log)}


app.mount("/", StaticFiles(directory=CLIENT_DIR, html=True), name="client")   # keep last

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
