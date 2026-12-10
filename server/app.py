# --- FILE: networks-project-main/server/app.py ---
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from protocols.binary_protocol import BinaryCodec
from protocols.json_protocol import JsonCodec

from . import config
from .connection_manager import ConnectionManager
from .message_dispatcher import Dispatcher
from .mock_engine import MockMessagingEngine
from .monitoring import Metrics
from .protocol_adapter import register_codec
from .routes import health, metrics as metrics_routes
from .websocket_handler import router as ws_router

log = logging.getLogger("app")
ROOT = Path(__file__).resolve().parent.parent

class NoCacheStatic(StaticFiles):
    """Static files that browsers re-check on every load (phones cache old JS otherwise)."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response

def load_engine():
    if config.ENGINE == "mock":
        return MockMessagingEngine()
    from messaging.engine import MessagingEngine   # Student 2's module (proposed path)
    return MessagingEngine()


def create_app(engine=None, extra_routers=()) -> FastAPI:
    metrics = Metrics()
    manager = ConnectionManager(metrics)
    engine = engine or load_engine()
    dispatcher = Dispatcher(manager, metrics, engine)
    register_codec(JsonCodec())
    register_codec(BinaryCodec())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log.info("server starting")
        yield
        log.info("shutting down; final metrics: %s", metrics.snapshot(manager.online_users()))
        await manager.close_all()

    app = FastAPI(title="CSEN 503 Messaging Server", lifespan=lifespan)
    app.state.metrics = metrics
    app.state.manager = manager
    app.state.engine = engine
    app.state.dispatcher = dispatcher

    app.include_router(health.router)
    app.include_router(metrics_routes.router)
    app.include_router(ws_router)
    if hasattr(engine, "router"):    # Student 2's /api/register, /login, /groups, /history
        app.include_router(engine.router)
    for r in extra_routers:          # e.g. Student 2's /register, /login, /groups
        app.include_router(r)

    client_dir = ROOT / "client"
    if client_dir.is_dir():          # mount LAST so it can't shadow API routes
        app.mount("/", NoCacheStatic(directory=client_dir, html=True), name="client")
    return app