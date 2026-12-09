# --- FILE: networks-project-main/protocols/__init__.py ---
"""Application-layer protocol codecs, validation, and manager. Owner: Student 4."""

from .binary_protocol import BinaryCodec, decode_binary, encode_binary
from .json_protocol import JsonCodec, decode_json, encode_json
from .protocol_manager import ProtocolManager
from .protocol_validation import (
    MAX_ID_BYTES,
    MAX_PAYLOAD_BYTES,
    PROTOCOL_VERSION,
    ProtocolValidationError,
    validate_canonical_dict,
    validate_wire_message,
)

__all__ = [
    "PROTOCOL_VERSION",
    "MAX_ID_BYTES",
    "MAX_PAYLOAD_BYTES",
    "ProtocolValidationError",
    "validate_canonical_dict",
    "validate_wire_message",
    "JsonCodec",
    "encode_json",
    "decode_json",
    "BinaryCodec",
    "encode_binary",
    "decode_binary",
    "ProtocolManager",
]