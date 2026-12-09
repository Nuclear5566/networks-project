# --- FILE: networks-project-main/protocols/json_protocol.py ---
"""JSON application-layer protocol implementation."""
from __future__ import annotations

import json

from server.models import Message

from .protocol_validation import (
    MAX_PAYLOAD_BYTES,
    PROTOCOL_VERSION,
    ProtocolValidationError,
    validate_canonical_dict,
    validate_wire_message,
)


def _wire_dict_to_message(obj: dict, protocol_name: str = "json") -> Message:
    if "version" in obj and obj["version"] != PROTOCOL_VERSION:
        raise ProtocolValidationError(f"Unsupported protocol version: {obj['version']!r}")

    mtype = obj.get("type")
    if mtype == "ping":
        return Message(
            type="ping",
            sender_id=obj.get("from") or "",
            payload={"ts": obj.get("ts")},
            protocol=protocol_name,
        )
    if mtype == "pong":
        return Message(
            type="pong",
            sender_id=obj.get("from") or "server",
            payload={"ts": obj.get("ts")},
            protocol=protocol_name,
        )
    if mtype == "ack":
        mid = obj.get("message_id")
        if not isinstance(mid, str) or not mid:
            raise ProtocolValidationError("ack needs message_id")
        msg = Message(
            type="ack",
            sender_id=obj.get("from") or "",
            payload={"message_id": mid},
            protocol=protocol_name,
        )
        validate_wire_message(msg)
        return msg
    if mtype == "receipt":
        mid = obj.get("message_id")
        if not isinstance(mid, str) or not mid:
            raise ProtocolValidationError("receipt needs message_id")
        msg = Message(
            type="receipt",
            sender_id=obj.get("from") or "server",
            payload={"message_id": mid},
            protocol=protocol_name,
        )
        validate_wire_message(msg)
        return msg
    if mtype == "error":
        payload = {"reason": obj["reason"]} if "reason" in obj else obj.get("payload", {})
        msg = Message(
            type="error",
            sender_id=obj.get("from") or "server",
            payload=payload if isinstance(payload, dict) else {"reason": str(payload)},
            protocol=protocol_name,
        )
        validate_wire_message(msg)
        return msg
    if mtype == "chat":
        payload_obj = obj.get("payload")
        text = obj.get("text") if "text" in obj else (
            payload_obj.get("text") if isinstance(payload_obj, dict) else None
        )
        to = obj.get("to") if "to" in obj else obj.get("recipient_id")
        group = obj.get("group") if "group" in obj else obj.get("group_id")
        sender = obj.get("from") if "from" in obj else obj.get("sender_id")
        msg = Message(
            type="chat",
            sender_id=sender if isinstance(sender, str) else "",
            recipient_id=to or None,
            group_id=group or None,
            payload={"text": text},
            message_id=obj.get("message_id"),
            timestamp=obj.get("timestamp"),
            protocol=protocol_name,
        )
        validate_wire_message(msg)
        return msg

    raise ProtocolValidationError(f"Unsupported message type: {mtype!r}")


class JsonCodec:
    """Server ProtocolCodec adapter for UTF-8 JSON text frames."""

    name = "json"
    is_binary = False

    def decode(self, data: str | bytes) -> Message:
        if not isinstance(data, str):
            raise ProtocolValidationError("JSON protocol expects text frames")
        if len(data.encode("utf-8")) > MAX_PAYLOAD_BYTES + 1024:
            raise ProtocolValidationError("JSON frame exceeds maximum allowed size")
        try:
            obj = json.loads(data)
        except ValueError:
            raise ProtocolValidationError("Invalid JSON") from None
        if not isinstance(obj, dict):
            raise ProtocolValidationError("Message must be a JSON object")
        return _wire_dict_to_message(obj, protocol_name=self.name)

    def encode(self, message: Message) -> str:
        validate_wire_message(message)
        out = {
            "type": message.type,
            "from": message.sender_id,
            "to": message.recipient_id,
            "group": message.group_id,
            "message_id": message.message_id,
            "timestamp": message.timestamp,
        }
        out.update(message.payload)
        encoded = json.dumps(out, ensure_ascii=False)
        if len(encoded.encode("utf-8")) > MAX_PAYLOAD_BYTES + 1024:
            raise ProtocolValidationError("Encoded JSON exceeds maximum size")
        return encoded


_JSON_CODEC = JsonCodec()


def encode_json(message: dict | Message) -> str:
    """Encode either a canonical message dict or a server Message to JSON."""
    if isinstance(message, Message):
        return _JSON_CODEC.encode(message)
    if not isinstance(message, dict):
        raise ProtocolValidationError("message must be a dict or Message")
    if "message_type" in message:
        clean = validate_canonical_dict(message)
        return json.dumps({"version": PROTOCOL_VERSION, **clean}, ensure_ascii=False)
    msg = _wire_dict_to_message(message)
    return _JSON_CODEC.encode(msg)


def decode_json(data: str) -> dict:
    """Decode a JSON frame into a validated dictionary."""
    if not isinstance(data, str):
        raise ProtocolValidationError("JSON protocol expects text frames")
    try:
        obj = json.loads(data)
    except ValueError:
        raise ProtocolValidationError("Invalid JSON") from None
    if not isinstance(obj, dict):
        raise ProtocolValidationError("Message must be a JSON object")
    if "version" in obj and obj["version"] != PROTOCOL_VERSION:
        raise ProtocolValidationError(f"Unsupported protocol version: {obj['version']!r}")
    if "message_type" in obj:
        return validate_canonical_dict(obj)
    msg = _wire_dict_to_message(obj)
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