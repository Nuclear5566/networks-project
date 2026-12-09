"""SQLAlchemy table definitions.

Tables: users, groups, group_members, messages, deliveries.

Design decisions
* ``messages.message_id`` is UNIQUE -> the database itself rejects a duplicate
  even if two requests with the same id race each other.
* ``deliveries`` holds ONE ROW PER RECIPIENT of a message.  A private message has
  one row, a group message has one row per member (except the sender).  This is
  what makes offline sync exactly-once per member.
* ``messages.seq`` is an auto-increment integer: a total, gap-free-per-insert
  server-side order used for history and for replaying pending messages.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, Index,
                        Integer, String, Text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    # user_id == (lower-cased) username.  Used everywhere as sender_id/recipient_id.
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Group(Base):
    __tablename__ = "groups"

    group_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GroupMember(Base):
    __tablename__ = "group_members"

    group_id: Mapped[str] = mapped_column(ForeignKey("groups.group_id"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), primary_key=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        # exactly one of recipient_id / group_id must be set
        CheckConstraint(
            "(recipient_id IS NULL AND group_id IS NOT NULL) OR "
            "(recipient_id IS NOT NULL AND group_id IS NULL)",
            name="ck_message_target",
        ),
        Index("ix_messages_pair", "sender_id", "recipient_id"),
        Index("ix_messages_group", "group_id"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    sender_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    recipient_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.user_id"), nullable=True)
    group_id: Mapped[Optional[str]] = mapped_column(ForeignKey("groups.group_id"), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[str] = mapped_column(String(40), nullable=False)
    message_type: Mapped[str] = mapped_column(String(20), nullable=False)


class Delivery(Base):
    __tablename__ = "deliveries"
    __table_args__ = (Index("ix_deliveries_pending", "recipient_id", "delivered"),)

    message_id: Mapped[str] = mapped_column(ForeignKey("messages.message_id"), primary_key=True)
    recipient_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"), primary_key=True)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
