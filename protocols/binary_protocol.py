# --- FILE: networks-project-main/protocols/binary_protocol.py ---
"""Custom compact binary application-layer protocol (v1).

Frame layout (network byte order / big-endian):
  Offset  Size  Type    Field
  0       1     uint8   version (1)
  1       1     uint8   msg_type (1=chat, 2=ping, 3=pong, 4=ack, 5=receipt,
                                  6=error, 16=private_message, 17=group_message)
  2       1     uint8   flags (bit0=is_group, bit1=text_payload,
                               bit2=has_timestamp, bit3=ts_is_iso_str)
  3       1     uint8   reserved (0)
  4       8     float64 timestamp (epoch seconds; 0.0 when unset)
  12      1     uint8   sender_len
  13      1     uint8   target_len (recipient_id or group_id)
  14      1     uint8   msg_id_len
  15      4     uint32  payload_len
  19      ...   bytes   sender_id (UTF-8, sender_len bytes)
  ...     ...   bytes   target_id (UTF-8, target_len bytes)
  ...     ...   bytes   message_id (UTF-8, msg_id_len bytes)
  ...     ...   bytes   [if ts_is_iso_str: 1-byte ts_len + UTF-8 ts_str]
  ...     ...   bytes   payload (raw UTF-8 text if text_payload else compact JSON)
"""
from __future__ import annotations

import json
import struct
from datetime import datetime

from server.models import Message

from .protocol_validation import (
    MAX_ID_BYTES,
    MAX_PAYLOAD_BYTES,
    PROTOCOL_VERSION,
    ProtocolValidationError,
    validate_canonical_dict,
    validate_wire_message,
)

HEADER_STRUCT = struct.Struct("!BBBBdBBBI")
HEADER_SIZE = HEADER_STRUCT.size  # 19 bytes

FLAG_GROUP = 0x01
FLAG_TEXT_PAYLOAD = 0x02
FLAG_HAS_TIMESTAMP = 0x04
FLAG_TS_STR = 0x08
VALID_FLAGS_MASK = FLAG_GROUP | FLAG_TEXT_PAYLOAD | FLAG_HAS_TIMESTAMP | FLAG_TS_STR

TYPE_TO_CODE = {
    "chat": 1,
    "ping": 2,
    "pong": 3,
    "ack": 4,
    "receipt": 5,
    "error": 6,
    "private_message": 16,
    "group_message": 17,
}
CODE_TO_TYPE = {code: name for name, code in TYPE_TO_CODE.items()}


def _pack_frame(
    msg_type: str,
    sender_id: str,
    recipient_id: str | None,
    group_id: str | None,
    message_id: str | None,
    timestamp: float | int | str | None,
    payload: dict,
) -> bytes:
    type_code = TYPE_TO_CODE.get(msg_type)
    if type_code is None:
        raise ProtocolValidationError(f"Unsupported message type: {msg_type!r}")

    flags = 0
    if group_id is not None:
        flags |= FLAG_GROUP
        target = group_id
    else:
        target = recipient_id or ""

    ts_float = 0.0
    ts_bytes = b""
    if isinstance(timestamp, str):
        flags |= FLAG_HAS_TIMESTAMP | FLAG_TS_STR
        ts_float = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp()
        ts_bytes = timestamp.encode("utf-8")
        if len(ts_bytes) > MAX_ID_BYTES:
            raise ProtocolValidationError("timestamp string exceeds 255 bytes")
    elif timestamp is not None and not isinstance(timestamp, bool):
        flags |= FLAG_HAS_TIMESTAMP
        ts_float = float(timestamp)

    if msg_type in ("chat", "private_message", "group_message") and isinstance(
        payload.get("text"), str
    ):
        flags |= FLAG_TEXT_PAYLOAD
        payload_bytes = payload["text"].encode("utf-8")
    else:
        payload_bytes = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")

    sender_b = (sender_id or "").encode("utf-8")
    target_b = target.encode("utf-8")
    mid_b = (message_id or "").encode("utf-8")

    if len(sender_b) > MAX_ID_BYTES or len(target_b) > MAX_ID_BYTES or len(mid_b) > MAX_ID_BYTES:
        raise ProtocolValidationError("Identifier exceeds 255-byte binary header limit")
    if len(payload_bytes) > MAX_PAYLOAD_BYTES:
        raise ProtocolValidationError("Payload exceeds maximum binary length")

    header = HEADER_STRUCT.pack(
        PROTOCOL_VERSION,
        type_code,
        flags,
        0,
        ts_float,
        len(sender_b),
        len(target_b),
        len(mid_b),
        len(payload_bytes),
    )
    if flags & FLAG_TS_STR:
        return header + sender_b + target_b + mid_b + bytes([len(ts_bytes)]) + ts_bytes + payload_bytes
    return header + sender_b + target_b + mid_b + payload_bytes


def _unpack_frame(data: bytes | bytearray | memoryview) -> tuple:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ProtocolValidationError("Binary protocol expects binary frames")
    buf = bytes(data)
    if len(buf) < HEADER_SIZE:
        raise ProtocolValidationError("Truncated binary header")

    (
        version,
        type_code,
        flags,
        reserved,
        ts_float,
        sender_len,
        target_len,
        mid_len,
        payload_len,
    ) = HEADER_STRUCT.unpack_from(buf, 0)

    if version != PROTOCOL_VERSION:
        raise ProtocolValidationError(f"Unsupported protocol version: {version}")
    if reserved != 0:
        raise ProtocolValidationError("Non-zero reserved header byte")
    if flags & ~VALID_FLAGS_MASK:
        raise ProtocolValidationError(f"Unsupported header flags: {flags:#x}")

    msg_type = CODE_TO_TYPE.get(type_code)
    if msg_type is None:
        raise ProtocolValidationError(f"Unsupported binary message type: {type_code}")
    if payload_len > MAX_PAYLOAD_BYTES:
        raise ProtocolValidationError("Payload exceeds maximum binary length")

    offset = HEADER_SIZE
    min_needed = offset + sender_len + target_len + mid_len + (1 if (flags & FLAG_TS_STR) else 0) + payload_len
    if len(buf) < min_needed:
        raise ProtocolValidationError("Truncated binary frame")

    try:
        sender_id = buf[offset : offset + sender_len].decode("utf-8")
        offset += sender_len
        target_id = buf[offset : offset + target_len].decode("utf-8")
        offset += target_len
        message_id = buf[offset : offset + mid_len].decode("utf-8")
        offset += mid_len

        if flags & FLAG_TS_STR:
            ts_len = buf[offset]
            offset += 1
            if offset + ts_len + payload_len != len(buf):
                raise ProtocolValidationError("Binary frame length mismatch")
            timestamp: float | str | None = buf[offset : offset + ts_len].decode("utf-8")
            offset += ts_len
        else:
            if offset + payload_len != len(buf):
                raise ProtocolValidationError("Binary frame length mismatch")
            timestamp = ts_float if (flags & FLAG_HAS_TIMESTAMP) else None

        raw_payload = buf[offset : offset + payload_len]
        if flags & FLAG_TEXT_PAYLOAD:
            payload = {"text": raw_payload.decode("utf-8")}
        else:
            payload = json.loads(raw_payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProtocolValidationError(f"Malformed binary frame payload: {exc}") from None

    if not isinstance(payload, dict):
        raise ProtocolValidationError("Binary payload must decode to an object")

    is_group = bool(flags & FLAG_GROUP)
    group_id = target_id if is_group else None
    recipient_id = None if is_group else (target_id or None)
    return (
        msg_type,
        sender_id,
        recipient_id,
        group_id,
        message_id or None,
        timestamp,
        payload,
    )


class BinaryCodec:
    """Server ProtocolCodec adapter for binary WebSocket frames."""

    name = "binary"
    is_binary = True

    def decode(self, data: str | bytes) -> Message:
        (
            msg_type,
            sender_id,
            recipient_id,
            group_id,
            message_id,
            timestamp,
            payload,
        ) = _unpack_frame(data)

        if msg_type in ("private_message", "group_message"):
            msg_type = "chat"
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp()

        msg = Message(
            type=msg_type,
            sender_id=sender_id,
            recipient_id=recipient_id,
            group_id=group_id,
            payload=payload,
            message_id=message_id,
            timestamp=timestamp,
            protocol=self.name,
        )
        validate_wire_message(msg)
        return msg

    def encode(self, message: Message) -> bytes:
        validate_wire_message(message)
        return _pack_frame(
            msg_type=message.type,
            sender_id=message.sender_id,
            recipient_id=message.recipient_id,
            group_id=message.group_id,
            message_id=message.message_id,
            timestamp=message.timestamp,
            payload=message.payload,
        )


_BINARY_CODEC = BinaryCodec()


def encode_binary(message: dict | Message) -> bytes:
    """Encode either a canonical message dict or a server Message to binary."""
    if isinstance(message, Message):
        return _BINARY_CODEC.encode(message)
    if not isinstance(message, dict):
        raise ProtocolValidationError("message must be a dict or Message")
    if "message_type" in message:
        clean = validate_canonical_dict(message)
        return _pack_frame(
            msg_type=clean["message_type"],
            sender_id=clean["sender_id"],
            recipient_id=clean["recipient_id"],
            group_id=clean["group_id"],
            message_id=clean["message_id"],
            timestamp=clean["timestamp"],
            payload={"text": clean["content"]},
        )

    msg = Message(
        type=message.get("type", ""),
        sender_id=message.get("from", "") or "",
        recipient_id=message.get("to") or message.get("recipient_id"),
        group_id=message.get("group") or message.get("group_id"),
        payload=(
            {"text": message["text"]}
            if "text" in message
            else (
                {"message_id": message["message_id"]}
                if message.get("type") in ("ack", "receipt") and "message_id" in message
                else (
                    {"reason": message["reason"]}
                    if message.get("type") == "error" and "reason" in message
                    else (
                        {"ts": message.get("ts")}
                        if message.get("type") in ("ping", "pong")
                        else message.get("payload", {})
                    )
                )
            )
        ),
        message_id=message.get("message_id") if message.get("type") not in ("ack", "receipt") else None,
        timestamp=message.get("timestamp"),
        protocol="binary",
    )
    return _BINARY_CODEC.encode(msg)


def decode_binary(data: bytes) -> dict:
    """Decode a binary frame into a validated dictionary."""
    (
        msg_type,
        sender_id,
        recipient_id,
        group_id,
        message_id,
        timestamp,
        payload,
    ) = _unpack_frame(data)

    if msg_type in ("private_message", "group_message"):
        canonical = {
            "message_id": message_id,
            "sender_id": sender_id,
            "recipient_id": recipient_id,
            "group_id": group_id,
            "content": payload.get("text"),
            "timestamp": timestamp,
            "message_type": msg_type,
        }
        return validate_canonical_dict(canonical)

    msg = Message(
        type=msg_type,
        sender_id=sender_id,
        recipient_id=recipient_id,
        group_id=group_id,
        payload=payload,
        message_id=message_id,
        timestamp=timestamp,
        protocol="binary",
    )
    validate_wire_message(msg)
    out = {
        "type": msg.type,
        "from": msg.sender_id,
        "to": msg.recipient_id,
        "group": msg.group_id,
        "message_id": msg.message_id,
        "timestamp": msg.timestamp,
    }
    out.update(msg.payload)
    return out