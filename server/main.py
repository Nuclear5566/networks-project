import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from . import config
from . logging_config import setup_logging

setup_logging(config.LOG_LEVEL)
log = logging.getLogger("main")

app = FastAPI()
online: dict[str, WebSocket] = {} # links username to a connection

@app.get("/health")
async def health():
    return {"status": "ok", "online": list(online)}

@app.websocket("/ws/{user}")
async def ws(websocket: WebSocket, user: str):
    await websocket.accept()
    online[user] = websocket
    log.info("user %s connected. Online: %s", user, list(online))
    try:
        while True:
            data = json.loads(await websocket.receive_text())
            target = online.get(data["to"])
            if target:
                await target.send_text(json.dumps({"from": user, "text": data["text"]}))
            else:
                await websocket.send_text(json.dumps({"error": f'{data["to"]} is offline'}))
    except WebSocketDisconnect:
        pass
    finally:
        online.pop(user, None)
        log.info("user %s disconnected. Online: %s", user, list(online))