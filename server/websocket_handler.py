import logging
import re

from fastapi import APIRouter, WebSocket

from .models import BadMessage, Message
from .protocol_adapter import get_codec

log = logging.getLogger("ws")
router = APIRouter()
USER_RE = re.compile(r"^[\w.-]{1,32}$")


@router.websocket("/ws/{user}")
async def ws_endpoint(websocket: WebSocket, user: str):
    state = websocket.app.state
    manager, dispatcher = state.manager, state.dispatcher
    engine, metrics = state.engine, state.metrics

    await websocket.accept()          # accept first so the browser can read our close code

    codec = get_codec(websocket.query_params.get("protocol", "json"))
    if codec is None or not USER_RE.match(user):
        metrics.conn_failed()
        await websocket.close(code=4400)
        return
    if not await engine.authenticate(user, websocket.query_params.get("token")):
        metrics.conn_failed()
        await websocket.close(code=4401)
        return

    conn = manager.register(user, websocket, codec)
    try:
        await engine.on_client_connected(user, conn.is_reconnect)
        for pending in await engine.pending_for(user):     # sync after (re)connect
            await manager.send_to_connection(conn, pending)

        while True:
            event = await websocket.receive()
            if event["type"] == "websocket.disconnect":
                break
            raw = event["text"] if event.get("text") is not None else event.get("bytes")
            if raw is None:
                continue
            try:
                await dispatcher.handle(conn, raw)
            except BadMessage as exc:
                await manager.send_to_connection(
                    conn, Message(type="error", sender_id="server",
                                  payload={"reason": str(exc)}), count=False)
            except Exception:
                metrics.errors += 1
                log.exception("handler error for %s", user)
    except Exception:
        log.warning("connection %s ended abnormally", conn.connection_id, exc_info=True)
    finally:
        manager.unregister(conn)
        if not manager.is_online(user):
            try:
                await engine.on_client_disconnected(user)
            except Exception:
                log.exception("engine disconnect hook failed")