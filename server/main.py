import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from . import config
from .logging_config import setup_logging
from .monitoring import Metrics
from .connection_manager import ConnectionManager
from .message_dispatcher import Dispatcher
from .models import BadMessage

setup_logging(config.LOG_LEVEL)
log = logging.getLogger("main")

app = FastAPI()
metrics = Metrics()
manager = ConnectionManager(metrics)
dispatcher = Dispatcher(manager, metrics)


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
            raw = await websocket.receive_text()
            try:
                await dispatcher.handle(conn, raw)
            except BadMessage as e:
                log.warning("bad message from %s: %s", user, e)
                await manager.send_to_user(user, json.dumps({"error": str(e)}))
            except Exception:
                metrics.errors += 1
                log.exception("handler error for %s", user)
    except WebSocketDisconnect:
        pass
    finally:
        manager.unregister(conn)