import asyncio
import logging
import uuid
from dataclasses import dataclass, field

from fastapi import WebSocket

from . import config
from .monitoring import Metrics

log = logging.getLogger("connections")


@dataclass
class Connection:
    """One live WebSocket session belonging to a user."""
    user_id: str
    websocket: WebSocket
    connection_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class ConnectionManager:
    """Owns the registry of live connections and all sending to clients.

    Registry shape: user_id -> {connection_id -> Connection}, so one user
    can have several sessions. Sending never raises: a failed client is
    unregistered and only affects itself.
    """

    def __init__(self, metrics: Metrics):
        self.connections: dict[str, dict[str, Connection]] = {}
        self.metrics = metrics

    def register(self, user_id: str, websocket: WebSocket) -> Connection:
        """Add a new session, count it, and return it."""
        conn = Connection(user_id, websocket)
        self.connections.setdefault(user_id, {})[conn.connection_id] = conn
        self.metrics.conn_opened(user_id)
        log.info("user %s connected (conn %s). Online: %s",
                 user_id, conn.connection_id, self.online_users())
        return conn

    def unregister(self, conn: Connection) -> None:
        """Remove a session. Safe to call twice; only the first call counts."""
        sessions = self.connections.get(conn.user_id)
        if sessions is None or conn.connection_id not in sessions:
            return
        del sessions[conn.connection_id]
        if not sessions:
            del self.connections[conn.user_id]
        self.metrics.conn_closed()
        log.info("user %s disconnected (conn %s). Online: %s",
                 conn.user_id, conn.connection_id, self.online_users())

    def is_online(self, user_id: str) -> bool:
        """True if the user has at least one live session."""
        return user_id in self.connections

    def online_users(self) -> list[str]:
        """Sorted list of users with at least one live session."""
        return sorted(self.connections)

    async def _send(self, conn: Connection, text: str) -> bool:
        """Send one text frame to one session. Never raises."""
        try:
            async with conn.send_lock:
                await asyncio.wait_for(
                    conn.websocket.send_text(text),
                    timeout=config.SEND_TIMEOUT,
                )
            self.metrics.msg_sent()
            return True
        except Exception as exc:
            self.metrics.send_failures += 1
            log.warning("send to %s (conn %s) failed: %r",
                        conn.user_id, conn.connection_id, exc)
            self.unregister(conn)
            try:
                await conn.websocket.close()
            except Exception:
                pass
            return False

    async def send_to_user(self, user_id: str, text: str) -> int:
        """Send to every session of a user. Returns how many succeeded (0 = offline)."""
        sessions = list(self.connections.get(user_id, {}).values())
        if not sessions:
            return 0
        results = await asyncio.gather(*(self._send(c, text) for c in sessions))
        return sum(results)

    async def send_to_users(self, user_ids: list[str], text: str) -> dict[str, int]:
        """Send to several users at once. Returns {user_id: sessions reached}."""
        counts = await asyncio.gather(*(self.send_to_user(u, text) for u in user_ids))
        return dict(zip(user_ids, counts))

    async def close_all(self) -> None:
        """Close every connection (used at server shutdown)."""
        for sessions in list(self.connections.values()):
            for conn in list(sessions.values()):
                try:
                    await conn.websocket.close(code=1001)
                except Exception:
                    pass