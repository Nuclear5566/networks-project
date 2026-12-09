"""Pushes stored messages to connected users and records what was delivered.

Student 1 plugs in the real transport:
    DeliveryManager(db, connection_manager.send_to_user)

send_fn(user_id, message_dict) is an async callable.  It must RAISE (or return
False) if the user cannot be reached; returning None/True means "handed to the socket".

Delivery guarantee: at-least-once on the wire, exactly-once on screen.
  * a message is marked delivered only AFTER send_fn succeeds;
  * if the phone drops right after a send, the message may be sent again on
    reconnect -> the frontend MUST ignore a message_id it already displayed.
"""
from __future__ import annotations

import asyncio
import copy
from collections import defaultdict

from database.database import Database
from database.repositories import MessageRepository


async def mock_send_to_user(user_id, message):
    """Dummy transport used until Student 1's connection manager is ready."""
    print(f"Delivering to {user_id}: {message}")
    return True


class InMemoryTransport:
    """Fake network for tests/demos: keeps an inbox per connected user."""

    def __init__(self, delay: float = 0.0):
        self.inbox: dict[str, list[dict]] = defaultdict(list)
        self.connected: set[str] = set()
        self.fail_after: dict[str, int] = {}     # user -> successful sends left before failing
        self.delay = delay

    async def send(self, user_id, message):
        if user_id not in self.connected:
            raise ConnectionError(f"{user_id} is offline")
        n = self.fail_after.get(user_id)
        if n is not None:
            if n <= 0:
                raise ConnectionError(f"{user_id} dropped")
            self.fail_after[user_id] = n - 1
        if self.delay:
            await asyncio.sleep(self.delay)
        self.inbox[user_id].append(copy.deepcopy(message))
        return True


class DeliveryManager:
    def __init__(self, db: Database, send_fn=mock_send_to_user, *,
                 require_ack: bool = False, send_timeout: float = 5.0):
        """require_ack=False: mark delivered as soon as send_fn succeeds (default).
        require_ack=True : mark delivered only when the client calls acknowledge()."""
        self.db = db
        self._send_fn = send_fn
        self.require_ack = require_ack
        self.send_timeout = send_timeout
        self._online: set[str] = set()
        self._locks: dict = {}   # user_id -> (event loop, Lock)

    # ---- presence (called by the server on connect / disconnect)
    def set_online(self, user_id: str) -> None:
        self._online.add(user_id)

    def set_offline(self, user_id: str) -> None:
        self._online.discard(user_id)

    def is_online(self, user_id: str) -> bool:
        return user_id in self._online

    def user_lock(self, user_id: str) -> asyncio.Lock:
        """One lock per recipient: live delivery and sync never interleave, so a
        message can't be sent twice because both paths picked it up."""
        loop = asyncio.get_running_loop()
        entry = self._locks.get(user_id)
        if entry is None or entry[0] is not loop:    # Python 3.9 binds a Lock to its loop
            entry = (loop, asyncio.Lock())
            self._locks[user_id] = entry
        return entry[1]

    # ---- delivery
    async def deliver(self, message: dict, recipient_id: str) -> bool:
        """Try to push one freshly stored message now. False -> stays pending."""
        if not self.is_online(recipient_id):
            return False
        async with self.user_lock(recipient_id):
            still_pending = await asyncio.to_thread(self._is_pending, message["message_id"], recipient_id)
            if not still_pending:          # sync already delivered it
                return False
            return await self.attempt(recipient_id, message)

    async def attempt(self, user_id: str, message: dict) -> bool:
        """Send + record.  Caller must hold user_lock(user_id)."""
        try:
            ok = await asyncio.wait_for(self._send_fn(user_id, message), self.send_timeout)
        except Exception:                  # timeout, closed socket, ...
            self.set_offline(user_id)
            return False
        if ok is False:
            self.set_offline(user_id)
            return False
        if not self.require_ack:
            await asyncio.to_thread(self._mark, message["message_id"], user_id)
        return True

    async def acknowledge(self, user_id: str, message_id: str) -> bool:
        """Client confirms receipt (only needed when require_ack=True)."""
        return await asyncio.to_thread(self._mark, message_id, user_id)

    # ---- DB helpers (run in worker threads)
    def _is_pending(self, message_id, user_id) -> bool:
        with self.db.session() as s:
            return MessageRepository.is_pending(s, message_id, user_id)

    def _mark(self, message_id, user_id) -> bool:
        with self.db.session() as s:
            return MessageRepository.mark_delivered(s, message_id, user_id)
