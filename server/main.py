import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from . import config
from . logging_config import setup_logging
from . import monitoring
import time

setup_logging(config.LOG_LEVEL)
log = logging.getLogger("main")

app = FastAPI()
metrics = monitoring.Metrics()
online: dict[str, WebSocket] = {} # links username to a connection

@app.get("/health")
async def health():
    return {"status": "ok", "online": list(online)}

@app.get("/metrics")
async def get_metrics():
    return metrics.snapshot(list(online))

@app.websocket("/ws/{user}")
async def ws(websocket: WebSocket, user: str):
    await websocket.accept()
    online[user] = websocket
    metrics.conn_opened(user)
    log.info("user %s connected. Online: %s", user, list(online))
    try:
        while True:
            data = json.loads(await websocket.receive_text())
            start = time.perf_counter()
            target = online.get(data["to"])
            metrics.msg_received("json")
            if target:
                await target.send_text(json.dumps({"from": user, "text": data["text"]}))
                metrics.msg_sent()
                metrics.processing_time(time.perf_counter() - start)
            else:
                await websocket.send_text(json.dumps({"error": f'{data["to"]} is offline'}))
                metrics.errors += 1
    except WebSocketDisconnect:
        pass
    finally:
        metrics.conn_closed()
        online.pop(user, None)
        log.info("user %s disconnected. Online: %s", user, list(online))