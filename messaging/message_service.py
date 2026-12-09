"""Public interface of the messaging engine (what Students 1, 3 and 4 call).

    db       = Database("sqlite:///chat.db")
    delivery = DeliveryManager(db, connection_manager.send_to_user)
    service  = MessageService(db, delivery)

See docs/student2_messaging_interface.md for the integration contract.
"""
from __future__ import annotations

import asyncio
from typing import Optional

from database.database import Database
from database.errors import (NotGroupMemberError, UnknownGroupError,
                             UnknownUserError)
from database.repositories import (GroupRepository, MessageRepository,
                                   UserRepository)
from .delivery_manager import DeliveryManager
from .message_validator import GROUP, validate_message
from .synchronization import Synchronizer


class MessageService:
    def __init__(self, db: Database, delivery: Optional[DeliveryManager] = None):
        self.db = db
        self.delivery = delivery or DeliveryManager(db)
        self.synchronizer = Synchronizer(db, self.delivery)

    # ================= users (sync; use the async wrappers from the server) =================
    def register_user(self, username: str, password: str) -> dict:
        """-> {"user_id"}.  Raises ValidationError / UserExistsError."""
        with self.db.session() as s:
            return UserRepository.create(s, username, password)

    def authenticate_user(self, username: str, password: str) -> Optional[dict]:
        """-> {"user_id"} on success, None on wrong username/password."""
        with self.db.session() as s:
            return UserRepository.authenticate(s, username, password)

    def list_users(self) -> list[dict]:
        with self.db.session() as s:
            return UserRepository.list_all(s)

    async def register(self, username, password) -> dict:
        return await asyncio.to_thread(self.register_user, username, password)

    async def login(self, username, password) -> Optional[dict]:
        return await asyncio.to_thread(self.authenticate_user, username, password)

    # ================================= groups =================================
    def create_group(self, name: str, creator_id: str, member_ids) -> dict:
        with self.db.session() as s:
            return GroupRepository.create(s, name, creator_id, member_ids)

    def add_group_member(self, group_id: str, user_id: str) -> None:
        with self.db.session() as s:
            GroupRepository.add_member(s, group_id, user_id)

    def get_group(self, group_id: str) -> Optional[dict]:
        with self.db.session() as s:
            return GroupRepository.get(s, group_id)

    def get_user_groups(self, user_id: str) -> list[dict]:
        with self.db.session() as s:
            return GroupRepository.groups_for_user(s, user_id)

    def get_group_history(self, group_id: str, user_id: str, limit: Optional[int] = None) -> list[dict]:
        with self.db.session() as s:
            if GroupRepository.get(s, group_id) is None:
                raise UnknownGroupError(group_id)
            if not GroupRepository.is_member(s, group_id, user_id):
                raise NotGroupMemberError(user_id)
            return MessageRepository.group_history(s, group_id, limit)

    # ============================ storage / reliability ============================
    def is_duplicate(self, message_id: str) -> bool:
        with self.db.session() as s:
            return MessageRepository.exists(s, message_id)

    def process_message(self, message: dict) -> dict:
        """Validate + authorise + store (atomically, idempotently). No network I/O.
        -> {"status": "stored"|"duplicate", "message": dict, "recipients": [user_id]}
        Raises ValidationError / UnknownUserError / UnknownGroupError / NotGroupMemberError."""
        msg = validate_message(message)
        with self.db.session() as s:
            if not UserRepository.exists(s, msg["sender_id"]):
                raise UnknownUserError(msg["sender_id"])
            if msg["message_type"] == GROUP:
                group = GroupRepository.get(s, msg["group_id"])
                if group is None:
                    raise UnknownGroupError(msg["group_id"])
                if msg["sender_id"] not in group["members"]:
                    raise NotGroupMemberError(msg["sender_id"])
                recipients = [m for m in group["members"] if m != msg["sender_id"]]
            else:
                if not UserRepository.exists(s, msg["recipient_id"]):
                    raise UnknownUserError(msg["recipient_id"])
                recipients = [msg["recipient_id"]]

            if MessageRepository.insert(s, msg, recipients):
                return {"status": "stored", "message": msg, "recipients": recipients}
            stored = MessageRepository.get(s, msg["message_id"])
        return {"status": "duplicate", "message": stored, "recipients": []}

    def save_message(self, message: dict) -> bool:
        """Store only (no delivery). True if newly stored, False if duplicate."""
        return self.process_message(message)["status"] == "stored"

    def get_conversation(self, user_a: str, user_b: str, limit: Optional[int] = None) -> list[dict]:
        with self.db.session() as s:
            return MessageRepository.conversation(s, user_a, user_b, limit)

    def get_pending_messages(self, user_id: str) -> list[dict]:
        return self.synchronizer.get_pending(user_id)

    def mark_as_delivered(self, message_id: str, user_id: Optional[str] = None) -> bool:
        """For a private message user_id defaults to the recipient."""
        with self.db.session() as s:
            if user_id is None:
                m = MessageRepository.get(s, message_id)
                if m is None or m["recipient_id"] is None:
                    raise ValueError("user_id is required for group messages / unknown ids")
                user_id = m["recipient_id"]
            return MessageRepository.mark_delivered(s, message_id, user_id)

    # ================================ async API ================================
    async def send_message(self, message: dict) -> dict:
        """Store the message, then push it to every online recipient.
        Returns the ACK for the sender:
          {"status": "stored"|"duplicate", "message_id", "timestamp",
           "delivered_to": [...], "queued_for": [...]}
        A retransmitted message_id returns status "duplicate" and is NOT delivered again."""
        result = await asyncio.to_thread(self.process_message, message)
        msg = result["message"]
        delivered, queued = [], []
        if result["status"] == "stored":
            outcomes = await asyncio.gather(
                *(self.delivery.deliver(msg, r) for r in result["recipients"]))
            for r, ok in zip(result["recipients"], outcomes):
                (delivered if ok else queued).append(r)
        return {"status": result["status"], "message_id": msg["message_id"],
                "timestamp": msg["timestamp"], "delivered_to": delivered, "queued_for": queued}

    async def get_history(self, user_id: str, other_user_id: str, limit: Optional[int] = None) -> list[dict]:
        return await asyncio.to_thread(self.get_conversation, user_id, other_user_id, limit)

    async def synchronize(self, user_id: str) -> list[str]:
        """Push everything user_id missed, oldest first, exactly once."""
        return await self.synchronizer.synchronize(user_id)

    async def user_connected(self, user_id: str) -> list[str]:
        """Call right after the user authenticates on /ws: marks online THEN syncs."""
        self.delivery.set_online(user_id)
        return await self.synchronize(user_id)

    def user_disconnected(self, user_id: str) -> None:
        self.delivery.set_offline(user_id)
