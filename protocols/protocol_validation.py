# --- FILE: networks-project-main/protocols/protocol_validation.py ---
"""Shared validation rules for both JSON and Binary application-layer protocols."""
from __future__ import annotations

from datetime import datetime

from server.models import BadMessage, Message

PROTOCOL_VERSION = 1
MAX_ID_BYTES = 255          # 1-byte length prefix in the binary frame header
MAX_PAYLOAD_BYTES = 65_536  # 64 KiB cap to protect server memory

WIRE_MESSAGE_TYPES = {"chat", "ping", "pong", "ack", "receipt", "error"}
CANONICAL_MESSAGE_TYPES = {"private_message", "group_message"}


class ProtocolValidationError(BadMessage):
    """Raised when a frame violates protocol syntax, version, or field rules."""


def _check_utf8_len(value: str, field: str, max_bytes: int = MAX_ID_BYTES) -> None:
    encoded = value.encode("utf-8")
    if len(encoded) > max_bytes:
        raise ProtocolValidationError(
            f"Field '{field}' exceeds maximum length of {max_bytes} bytes"
        )


def validate_wire_message(message: Message) -> None:
    """Validate an internal server Message before encoding or after decoding."""
    if not isinstance(message, Message):
        raise ProtocolValidationError("Expected a Message instance")

    if message.type not in WIRE_MESSAGE_TYPES:
        raise ProtocolValidationError(f"Unsupported message type: {message.type!r}")

    if not isinstance(message.sender_id, str):
        raise ProtocolValidationError("sender_id must be a string")
    _check_utf8_len(message.sender_id, "sender_id")

    if not isinstance(message.payload, dict):
        raise ProtocolValidationError("payload must be a dictionary")

    if message.message_id is not None:
        if not isinstance(message.message_id, str) or not message.message_id:
            raise ProtocolValidationError("message_id must be a non-empty string")
        _check_utf8_len(message.message_id, "message_id")

    if message.timestamp is not None:
        if isinstance(message.timestamp, bool) or not isinstance(
            message.timestamp, (int, float)
        ):
            raise ProtocolValidationError("timestamp must be a numeric epoch value or None")

    if message.type == "chat":
        text = message.payload.get("text")
        if not isinstance(text, str) or not text:
            raise ProtocolValidationError("Missing or invalid field: 'text'")
        _check_utf8_len(text, "text", MAX_PAYLOAD_BYTES)

        has_to = isinstance(message.recipient_id, str) and bool(message.recipient_id)
        has_group = isinstance(message.group_id, str) and bool(message.group_id)
        if has_to == has_group:
            raise ProtocolValidationError("chat needs exactly one of 'to' or 'group'")
        if has_to:
            _check_utf8_len(message.recipient_id, "recipient_id")
        if has_group:
            _check_utf8_len(message.group_id, "group_id")

    elif message.type in ("ack", "receipt"):
        mid = message.payload.get("message_id")
        if not isinstance(mid, str) or not mid:
            raise ProtocolValidationError(f"{message.type} needs message_id")
        _check_utf8_len(mid, "payload.message_id")


def validate_canonical_dict(message: dict) -> dict:
    """Validate and normalize a 7-field canonical message dictionary."""
    if not isinstance(message, dict):
        raise ProtocolValidationError("Message must be a dictionary")

    required = ("message_id", "sender_id", "content", "message_type")
    for key in required:
        if key not in message or message[key] is None:
            raise ProtocolValidationError(f"Missing required field: '{key}'")

    mid = message["message_id"]
    sender = message["sender_id"]
    content = message["content"]
    mtype = message["message_type"]

    if not isinstance(mid, str) or not mid:
        raise ProtocolValidationError("message_id must be a non-empty string")
    if not isinstance(sender, str) or not sender:
        raise ProtocolValidationError("sender_id must be a non-empty string")
    if not isinstance(content, str) or not content:
        raise ProtocolValidationError("content must be a non-empty string")
    if mtype not in CANONICAL_MESSAGE_TYPES:
        raise ProtocolValidationError(f"Unsupported message_type: {mtype!r}")

    _check_utf8_len(mid, "message_id")
    _check_utf8_len(sender, "sender_id")
    _check_utf8_len(content, "content", MAX_PAYLOAD_BYTES)

    recipient = message.get("recipient_id")
    group = message.get("group_id")
    if mtype == "private_message":
        if not isinstance(recipient, str) or not recipient:
            raise ProtocolValidationError("private_message requires recipient_id")
        if group is not None:
            raise ProtocolValidationError("private_message must not include group_id")
        _check_utf8_len(recipient, "recipient_id")
    else:
        if not isinstance(group, str) or not group:
            raise ProtocolValidationError("group_message requires group_id")
        if recipient is not None:
            raise ProtocolValidationError("group_message must not include recipient_id")
        _check_utf8_len(group, "group_id")

    ts = message.get("timestamp")
    if ts is not None:
        if isinstance(ts, str):
            try:
                datetime.fromisoformat(ts.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ProtocolValidationError("timestamp is not valid ISO-8601") from exc
            _check_utf8_len(ts, "timestamp")
        elif isinstance(ts, bool) or not isinstance(ts, (int, float)):
            raise ProtocolValidationError("timestamp must be ISO-8601 str, number, or None")

    return {
        "message_id": mid,
        "sender_id": sender,
        "recipient_id": recipient if mtype == "private_message" else None,
        "group_id": group if mtype == "group_message" else None,
        "content": content,
        "timestamp": ts,
        "message_type": mtype,
    }