import logging
import time
import uuid
from collections import defaultdict

from .models import Message

log = logging.getLogger("mock_engine")


# REPLACE THIS WITH STUDENT 2'S ENGINE WHEN AVAILABLE (same interface, see server/interfaces.py)

class MockMessagingEngine:
    """In-memory stand-in for Student 2's engine (same interface)."""

    def __init__(self):
        self.groups = {"g1": ["alice", "bob", "carol", "dave"]}
        self.seen: set[tuple[str, str]] = set()
        self.pending: dict[str, dict[str, Message]] = defaultdict(dict)

    async def authenticate(self, user_id, token):
        return True

    async def on_client_connected(self, user_id, is_reconnect):
        log.info("engine: %s connected (reconnect=%s)", user_id, is_reconnect)

    async def on_client_disconnected(self, user_id):
        log.info("engine: %s fully disconnected", user_id)

    async def recipients_for(self, message):
        if message.group_id:
            members = self.groups.get(message.group_id, [])
            if message.sender_id not in members:
                raise ValueError("You are not a member of this group")
            return [m for m in members if m != message.sender_id]
        return [message.recipient_id]

    async def accept_message(self, message):
        if not message.message_id:
            message.message_id = uuid.uuid4().hex
        key = (message.sender_id, message.message_id)
        if key in self.seen:
            return message, False
        recipients = await self.recipients_for(message)
        self.seen.add(key)
        message.timestamp = time.time()
        for user in recipients:
            self.pending[user][message.message_id] = message
        return message, True

    async def pending_for(self, user_id):
        return sorted(self.pending[user_id].values(), key=lambda m: m.timestamp)

    async def mark_delivered(self, user_id, message_id):
        self.pending[user_id].pop(message_id, None)