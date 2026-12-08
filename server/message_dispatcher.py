import json
import logging
import time

from .connection_manager import Connection, ConnectionManager
from .models import Message, BadMessage
from .monitoring import Metrics

log = logging.getLogger("dispatcher")


class Dispatcher:
    """Validates one raw message from a connection and routes it.

    Raises BadMessage for invalid input; the endpoint turns that into an
    error reply. Records server processing time for every message.
    """

    def __init__(self, manager: ConnectionManager, metrics: Metrics):
        self.manager = manager
        self.metrics = metrics

    async def handle(self, conn: Connection, raw_text: str) -> None:
        start = time.perf_counter()
        try:
            # --- Student 4's decoder replaces this parse/validate/build section ---
            try:
                data = json.loads(raw_text)
            except ValueError:
                raise BadMessage("Invalid JSON") from None

            if not isinstance(data, dict):
                raise BadMessage("Invalid message format")

            if "type" not in data:
                raise BadMessage("Missing message type")

            if data["type"] not in ("chat", "ping"):
                raise BadMessage(f"Invalid message type: {data['type']}")

            if data["type"] == "ping":
                return

            if ("to" not in data) or (not isinstance(data["to"], str)) or (not data["to"]):
                raise BadMessage("Missing or invalid field: 'to'")

            if ("text" not in data) or (not isinstance(data["text"], str)) or (not data["text"]):
                raise BadMessage("Missing or invalid field: 'text'")

            message = Message(
                type=data["type"],
                sender_id=conn.user_id,  # from the connection, never from the client's JSON
                recipient_id=data["to"],
                payload={"text": data["text"]},
                timestamp=time.time(),
                message_id=data.get("message_id"),
            )
            # --- end of decoder section ---

            self.metrics.msg_received("json")  # counts only valid messages

            outgoing = json.dumps({
                "type": message.type,
                "from": message.sender_id,
                "text": message.payload["text"],
                "timestamp": message.timestamp,
                "message_id": message.message_id,
            })
            delivered = await self.manager.send_to_user(message.recipient_id, outgoing)

            if delivered == 0:
                # Stand-in: Student 2's engine will store messages for offline users
                await self.manager.send_to_user(
                    conn.user_id,
                    json.dumps({"error": f"{message.recipient_id} is offline"}),
                )
        finally:
            self.metrics.processing_time(time.perf_counter() - start)