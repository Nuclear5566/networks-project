import logging
import time

from .connection_manager import Connection, ConnectionManager
from .models import BadMessage, Message
from .monitoring import Metrics

log = logging.getLogger("dispatcher")


def _size(raw) -> int:
    return len(raw) if isinstance(raw, bytes) else len(raw.encode())


class Dispatcher:
    def __init__(self, manager: ConnectionManager, metrics: Metrics, engine):
        self.manager = manager
        self.metrics = metrics
        self.engine = engine

    async def handle(self, conn: Connection, raw) -> None:
        start = time.perf_counter()
        try:
            try:
                message = conn.codec.decode(raw)
            except BadMessage:
                self.metrics.bad_messages += 1
                raise
            message.sender_id = conn.user_id     # never trust the client's claim
            message.protocol = conn.codec.name
            self.metrics.msg_received(conn.codec.name, _size(raw))

            if message.type == "ping":
                await self._reply(conn, Message(type="pong", sender_id="server",
                                                payload=message.payload))
            elif message.type == "ack":
                await self.engine.mark_delivered(conn.user_id, message.payload["message_id"])
            elif message.type == "chat":
                await self._route_chat(conn, message)
            else:
                raise BadMessage(f"Unsupported message type: {message.type}")
        finally:
            self.metrics.processing_time(time.perf_counter() - start)

    async def _reply(self, conn, message):
        await self.manager.send_to_connection(conn, message, count=False)

    async def _route_chat(self, conn, message):
        try:
            stored, is_new = await self.engine.accept_message(message)
        except ValueError as exc:
            raise BadMessage(str(exc)) from None

        await self._reply(conn, Message(type="receipt", sender_id="server",
                                        payload={"message_id": stored.message_id}))
        if not is_new:
            return                               # duplicate: confirm but don't re-forward

        recipients = await self.engine.recipients_for(stored)
        results = await self.manager.send_to_users(recipients, stored)
        for user, reached in results.items():
            if reached == 0:
                self.metrics.offline_queued += 1
                log.info("%s offline: message %s stays pending", user, stored.message_id)