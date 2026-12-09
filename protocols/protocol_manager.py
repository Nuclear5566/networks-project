# --- FILE: networks-project-main/protocols/protocol_manager.py ---
"""Unified facade over all registered application-layer protocols."""
from __future__ import annotations

from server.models import Message

from .binary_protocol import BinaryCodec, decode_binary, encode_binary
from .json_protocol import JsonCodec, decode_json, encode_json
from .protocol_validation import ProtocolValidationError


class ProtocolManager:
    """Provides a single encode/decode interface independent of protocol format."""

    def __init__(self) -> None:
        self._codecs = {
            "json": JsonCodec(),
            "binary": BinaryCodec(),
        }

    def supported_protocols(self) -> list[str]:
        return sorted(self._codecs)

    def get_codec(self, protocol: str):
        codec = self._codecs.get(protocol)
        if codec is None:
            raise ProtocolValidationError(f"Unsupported protocol: {protocol!r}")
        return codec

    def encode(self, message: dict | Message, protocol: str) -> str | bytes:
        self.get_codec(protocol)  # validates protocol name
        if protocol == "json":
            return encode_json(message)
        if protocol == "binary":
            return encode_binary(message)
        return self._codecs[protocol].encode(message)

    def decode(self, data: str | bytes, protocol: str) -> dict:
        self.get_codec(protocol)
        if protocol == "json":
            return decode_json(data)
        if protocol == "binary":
            return decode_binary(data)
        msg = self._codecs[protocol].decode(data)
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

    def decode_message(self, data: str | bytes, protocol: str) -> Message:
        return self.get_codec(protocol).decode(data)

    def compare_sizes(self, message: dict | Message) -> dict[str, int]:
        """Return serialized byte sizes for every registered protocol."""
        sizes: dict[str, int] = {}
        for name in self.supported_protocols():
            encoded = self.encode(message, name)
            sizes[name] = len(encoded) if isinstance(encoded, bytes) else len(encoded.encode("utf-8"))
        return sizes