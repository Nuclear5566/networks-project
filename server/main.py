import json
import logging
import time
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from . import config
from .logging_config import setup_logging
from . import monitoring
from .connection_manager import ConnectionManager

setup_logging(config.LOG_LEVEL)
log = logging.getLogger("main")

app = FastAPI()
metrics = monitoring.Metrics()
manager = ConnectionManager(metrics)


@app.get("/health")
async def health():
    return {"status": "ok", "online": manager.online_users()}


@app.get("/metrics")
async def get_metrics():
    return metrics.snapshot(manager.online_users())


@app.websocket("/ws/{user}")
async def ws(websocket: WebSocket, user: str):
    await websocket.accept()
    conn = manager.register(user, websocket)
    try:
        while True:
            data = json.loads(await websocket.receive_text())
            start = time.perf_counter()
            metrics.msg_received("json")
            delivered = await manager.send_to_user(
                data["to"], json.dumps({"from": user, "text": data["text"]})
            )
            if delivered == 0:
                await manager.send_to_user(
                    user, json.dumps({"error": f'{data["to"]} is offline'})
                )
            metrics.processing_time(time.perf_counter() - start)
    except WebSocketDisconnect:
        pass
    finally:
        manager.unregister(conn)