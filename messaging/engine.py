"""Adapter: plugs Student 2's MessageService into Student 1's server.

The server expects `messaging.engine.MessagingEngine()` (no arguments) and calls the
methods of `server/interfaces.py::MessagingEngine`.  Enable with  ENGINE=real  in .env.

Environment (all optional)
    DB_URL    SQLAlchemy URL, default  sqlite:///chat.db
    MSG_AUTH  "open"     (default) any username may connect; unknown users are created on
                         first connection with an unusable random password.  Needed while the
                         client has no login screen.
              "password" an existing user must pass ?token=<password>; unknown users are
                         rejected (they must POST /api/register first).

Delivery model: the server pushes a message live, the client replies {"type":"ack"}, and only
then is it marked delivered (-> mark_delivered).  Anything un-acked is returned by
pending_for() on the next connection, so delivery is at-least-once; the client must ignore a
message_id it already displayed.
"""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional

from database.database import Database
from database.errors import (MessagingError, NotGroupMemberError, UnknownGroupError,
                             UnknownUserError, UserExistsError)
from database.repositories import normalize_user_id
from server.models import Message
from .message_service import MessageService
from .routes import router

log = logging.getLogger("engine")


def _reason(exc: MessagingError) -> str:
    """Text shown to the client in the server's error frame."""
    if isinstance(exc, UnknownUserError):
        return f"Unknown user: {exc}"
    if isinstance(exc, UnknownGroupError):
        return "Unknown group"
    if isinstance(exc, NotGroupMemberError):
        return "You are not a member of this group"
    return str(exc)


class MessagingEngine:
    def __init__(self, db_url: Optional[str] = None, auth_mode: Optional[str] = None):
        self.db = Database(db_url or os.getenv("DB_URL", "sqlite:///chat.db"))
        self.service = MessageService(self.db)
        self.auth_mode = (auth_mode or os.getenv("MSG_AUTH", "open")).lower()
        if self.auth_mode not in ("open", "password"):
            raise ValueError("MSG_AUTH must be 'open' or 'password'")
        self.router = router        # HTTP routes: /api/register, /api/login, /api/groups, ...

    # ------------------------------------------------------------ connection hooks
    async def authenticate(self, user_id: str, token: Optional[str]) -> bool:
        try:
            if normalize_user_id(user_id) != user_id:     # ids are canonical lower-case
                return False
        except MessagingError:
            return False
        if self.auth_mode == "password":
            return bool(token) and await self.service.login(user_id, token) is not None
        # open mode: auto-create on first connection
        try:
            await self.service.register(user_id, secrets.token_hex(16))
            log.info("created user %s on first connection", user_id)
        except UserExistsError:
            pass
        return True

    async def on_client_connected(self, user_id: str, is_reconnect: bool) -> None:
        log.info("engine: %s connected (reconnect=%s)", user_id, is_reconnect)

    async def on_client_disconnected(self, user_id: str) -> None:
        log.info("engine: %s fully disconnected", user_id)

    # ----------------------------------------------------------------- messages
    async def accept_message(self, message: Message) -> tuple[Message, bool]:
        text = message.payload.get("text") if isinstance(message.payload, dict) else None
        if not isinstance(text, str):
            raise ValueError("payload.text must be a string")
        data = {
            "message_id": message.message_id or uuid.uuid4().hex,
            "sender_id": message.sender_id,
            "recipient_id": message.recipient_id,
            "group_id": message.group_id,
            "content": text,
            "timestamp": datetime.now(timezone.utc).isoformat(),   # server clock, never the client's
            "message_type": "group_message" if message.group_id else "private_message",
        }
        try:
            result = await asyncio.to_thread(self.service.process_message, data)
        except MessagingError as exc:          # ValidationError is also a ValueError
            raise ValueError(_reason(exc)) from None
        return self._to_server_message(result["message"]), result["status"] == "stored"

    async def recipients_for(self, message: Message) -> list[str]:
        if not message.group_id:
            return [message.recipient_id]
        group = await asyncio.to_thread(self.service.get_group, message.group_id)
        if group is None:
            raise ValueError("Unknown group")
        if message.sender_id not in group["members"]:
            raise ValueError("You are not a member of this group")
        return [m for m in group["members"] if m != message.sender_id]

    async def pending_for(self, user_id: str) -> list[Message]:
        rows = await asyncio.to_thread(self.service.get_pending_messages, user_id)
        return [self._to_server_message(r) for r in rows]

    async def mark_delivered(self, user_id: str, message_id: str) -> None:
        await asyncio.to_thread(self.service.mark_as_delivered, message_id, user_id)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _to_server_message(d: dict) -> Message:
        return Message(
            type="chat", sender_id=d["sender_id"], message_id=d["message_id"],
            recipient_id=d["recipient_id"], group_id=d["group_id"],
            payload={"text": d["content"]},
            timestamp=datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp(),
        )
