from typing import Protocol

from .models import Message


class MessagingEngine(Protocol):
    async def authenticate(self, user_id: str, token: str | None) -> bool: ...
    async def on_client_connected(self, user_id: str, is_reconnect: bool) -> None: ...
    async def on_client_disconnected(self, user_id: str) -> None: ...

    async def accept_message(self, message: Message) -> tuple[Message, bool]:
        """Store (with dedup). Fill message_id/timestamp if missing.
        Returns (stored_message, is_new). May raise ValueError(reason)."""

    async def recipients_for(self, message: Message) -> list[str]:
        """Direct: [recipient]. Group: members except the sender."""

    async def pending_for(self, user_id: str) -> list[Message]:
        """All messages not yet acknowledged by this user, oldest first."""

    async def mark_delivered(self, user_id: str, message_id: str) -> None:
        """Called when the client acks. Per user, so group messages are tracked per member."""