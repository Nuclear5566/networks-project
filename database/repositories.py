"""Data-access functions.  Every function takes an open Session; the caller
(MessageService) decides the transaction boundary."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import uuid
from typing import Iterable, Optional

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .errors import (UnknownGroupError, UnknownUserError, UserExistsError,
                     ValidationError)
from .models import Delivery, Group, GroupMember, Message, User, utcnow

# ---------------------------------------------------------------- passwords
PBKDF2_ITERATIONS = 200_000
MIN_PASSWORD_LEN = 4
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")


def hash_password(password: str) -> str:
    """Salted PBKDF2-HMAC-SHA256.  Format: pbkdf2_sha256$iters$salt$hash (hex)."""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk, bytes.fromhex(hash_hex))   # constant-time
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password("dummy-password")   # burn equal time for unknown users


def normalize_user_id(username) -> str:
    """Usernames are case-insensitive: 'Ahmed' and 'ahmed' are the same user_id."""
    if not isinstance(username, str):
        raise ValidationError("username must be a string")
    uid = username.strip().lower()
    if not USERNAME_RE.match(uid):
        raise ValidationError("username must be 3-32 chars: letters, digits, _ . -")
    return uid


# -------------------------------------------------------------------- users
class UserRepository:
    @staticmethod
    def create(session: Session, username: str, password: str) -> dict:
        uid = normalize_user_id(username)
        if not isinstance(password, str) or len(password) < MIN_PASSWORD_LEN:
            raise ValidationError(f"password must be at least {MIN_PASSWORD_LEN} characters")
        if session.get(User, uid) is not None:
            raise UserExistsError(uid)
        session.add(User(user_id=uid, password_hash=hash_password(password)))
        try:
            session.flush()
        except IntegrityError:           # lost a registration race
            session.rollback()
            raise UserExistsError(uid)
        return {"user_id": uid}

    @staticmethod
    def authenticate(session: Session, username: str, password: str) -> Optional[dict]:
        if not isinstance(password, str):
            return None
        try:
            uid = normalize_user_id(username)
        except ValidationError:
            verify_password(password, _DUMMY_HASH)
            return None
        user = session.get(User, uid)
        if user is None:
            verify_password(password, _DUMMY_HASH)
            return None
        return {"user_id": uid} if verify_password(password, user.password_hash) else None

    @staticmethod
    def exists(session: Session, user_id: str) -> bool:
        return isinstance(user_id, str) and session.get(User, user_id) is not None

    @staticmethod
    def list_all(session: Session) -> list[dict]:
        rows = session.scalars(select(User).order_by(User.user_id)).all()
        return [{"user_id": u.user_id} for u in rows]


# ----------------------------------------------------------------- messages
def message_to_dict(m: Message) -> dict:
    """The common message structure agreed by the team (docs/message_schema.md)."""
    return {
        "message_id": m.message_id,
        "sender_id": m.sender_id,
        "recipient_id": m.recipient_id,
        "group_id": m.group_id,
        "content": m.content,
        "timestamp": m.timestamp,
        "message_type": m.message_type,
    }


class MessageRepository:
    @staticmethod
    def exists(session: Session, message_id: str) -> bool:
        return session.scalar(
            select(Message.seq).where(Message.message_id == message_id)) is not None

    @staticmethod
    def get(session: Session, message_id: str) -> Optional[dict]:
        m = session.scalar(select(Message).where(Message.message_id == message_id))
        return message_to_dict(m) if m else None

    @staticmethod
    def insert(session: Session, msg: dict, recipients: Iterable[str]) -> bool:
        """Store the message + one delivery row per recipient, atomically.
        Returns False (and stores nothing) if message_id was already stored.
        Expects a fresh session: on a lost race the session is rolled back."""
        if MessageRepository.exists(session, msg["message_id"]):
            return False
        session.add(Message(**msg))
        try:
            session.flush()                      # parent row first (deliveries FK -> messages)
            for r in recipients:
                session.add(Delivery(message_id=msg["message_id"], recipient_id=r))
            session.flush()
        except IntegrityError:
            session.rollback()
            if MessageRepository.exists(session, msg["message_id"]):
                return False            # UNIQUE(message_id) caught the duplicate
            raise
        return True

    @staticmethod
    def conversation(session: Session, a: str, b: str, limit: Optional[int] = None) -> list[dict]:
        cond = and_(
            Message.group_id.is_(None),
            or_(and_(Message.sender_id == a, Message.recipient_id == b),
                and_(Message.sender_id == b, Message.recipient_id == a)),
        )
        return MessageRepository._ordered(session, cond, limit)

    @staticmethod
    def group_history(session: Session, group_id: str, limit: Optional[int] = None) -> list[dict]:
        return MessageRepository._ordered(session, Message.group_id == group_id, limit)

    @staticmethod
    def _ordered(session, cond, limit):
        if limit is None:
            rows = session.scalars(select(Message).where(cond).order_by(Message.seq)).all()
        else:   # last N messages, still returned oldest-first
            rows = session.scalars(
                select(Message).where(cond).order_by(Message.seq.desc()).limit(limit)).all()[::-1]
        return [message_to_dict(m) for m in rows]

    # -- delivery state
    @staticmethod
    def pending_for(session: Session, user_id: str) -> list[dict]:
        stmt = (select(Message)
                .join(Delivery, Delivery.message_id == Message.message_id)
                .where(Delivery.recipient_id == user_id, Delivery.delivered.is_(False))
                .order_by(Message.seq))
        return [message_to_dict(m) for m in session.scalars(stmt).all()]

    @staticmethod
    def is_pending(session: Session, message_id: str, user_id: str) -> bool:
        return session.scalar(
            select(Delivery.message_id).where(
                Delivery.message_id == message_id,
                Delivery.recipient_id == user_id,
                Delivery.delivered.is_(False))) is not None

    @staticmethod
    def mark_delivered(session: Session, message_id: str, user_id: str) -> bool:
        res = session.execute(
            update(Delivery)
            .where(Delivery.message_id == message_id,
                   Delivery.recipient_id == user_id,
                   Delivery.delivered.is_(False))
            .values(delivered=True, delivered_at=utcnow()))
        return res.rowcount > 0


# ------------------------------------------------------------------- groups
class GroupRepository:
    @staticmethod
    def create(session: Session, name: str, creator_id: str, member_ids: Iterable[str]) -> dict:
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ValidationError("group name must be 1-100 characters")
        members = set(member_ids) | {creator_id}
        if len(members) < 2:
            raise ValidationError("a group needs at least 2 members")
        for u in members:
            if not UserRepository.exists(session, u):
                raise UnknownUserError(u)
        gid = "grp_" + uuid.uuid4().hex[:12]
        session.add(Group(group_id=gid, name=name.strip(), created_by=creator_id))
        session.flush()
        for u in sorted(members):
            session.add(GroupMember(group_id=gid, user_id=u))
        session.flush()
        return GroupRepository.get(session, gid)

    @staticmethod
    def get(session: Session, group_id: str) -> Optional[dict]:
        g = session.get(Group, group_id)
        if g is None:
            return None
        return {"group_id": g.group_id, "name": g.name, "created_by": g.created_by,
                "members": GroupRepository.members(session, group_id)}

    @staticmethod
    def members(session: Session, group_id: str) -> list[str]:
        return list(session.scalars(
            select(GroupMember.user_id).where(GroupMember.group_id == group_id)
            .order_by(GroupMember.user_id)).all())

    @staticmethod
    def is_member(session: Session, group_id: str, user_id: str) -> bool:
        return session.get(GroupMember, (group_id, user_id)) is not None

    @staticmethod
    def add_member(session: Session, group_id: str, user_id: str) -> None:
        if session.get(Group, group_id) is None:
            raise UnknownGroupError(group_id)
        if not UserRepository.exists(session, user_id):
            raise UnknownUserError(user_id)
        if not GroupRepository.is_member(session, group_id, user_id):
            session.add(GroupMember(group_id=group_id, user_id=user_id))
            session.flush()

    @staticmethod
    def groups_for_user(session: Session, user_id: str) -> list[dict]:
        gids = session.scalars(select(GroupMember.group_id)
                               .where(GroupMember.user_id == user_id)
                               .order_by(GroupMember.group_id)).all()
        return [GroupRepository.get(session, g) for g in gids]
