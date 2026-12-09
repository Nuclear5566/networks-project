"""Offline synchronisation: replay everything a user missed, once, in order."""
from __future__ import annotations

import asyncio

from database.database import Database
from database.repositories import MessageRepository
from .delivery_manager import DeliveryManager


class Synchronizer:
    def __init__(self, db: Database, delivery: DeliveryManager):
        self.db = db
        self.delivery = delivery

    def get_pending(self, user_id: str) -> list[dict]:
        with self.db.session() as s:
            return MessageRepository.pending_for(s, user_id)

    async def synchronize(self, user_id: str) -> list[str]:
        """Send all pending messages to user_id (oldest first).
        Returns the message_ids delivered.  Stops at the first failure so order is
        preserved; the rest stay pending for the next reconnect.  Calling it again
        never re-sends what was already delivered."""
        delivered: list[str] = []
        async with self.delivery.user_lock(user_id):
            pending = await asyncio.to_thread(self.get_pending, user_id)
            for msg in pending:
                if not self.delivery.is_online(user_id):
                    break
                if not await self.delivery.attempt(user_id, msg):
                    break
                delivered.append(msg["message_id"])
        return delivered
