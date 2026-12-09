# --- FILE: networks-project-main/tests/test_binary_protocol.py ---
import struct

import pytest

from protocols.binary_protocol import (
    HEADER_SIZE,
    HEADER_STRUCT,
    BinaryCodec,
    decode_binary,
    encode_binary,
)
from protocols.json_protocol import encode_json
from protocols.protocol_validation import ProtocolValidationError
from server.models import Message


def test_canonical_dict_roundtrip():
    priv = {
        "message_id": "bin-1",
        "sender_id": "alice",
        "recipient_id": "bob",
        "group_id": None,
        "content": 'مرحبا "q" {x}\nline2',
        "timestamp": "2026-11-19T20:00:00",
        "message_type": "private_message",
    }
    raw = encode_binary(priv)
    assert isinstance(raw, bytes)
    assert decode_binary(raw) == priv

    grp = {
        "message_id": "bin-2",
        "sender_id": "alice",
        "recipient_id": None,
        "group_id": "g1",
        "content": "group hello",
        "timestamp": None,
        "message_type": "group_message",
    }
    assert decode_binary(encode_binary(grp)) == grp


def test_wire_message_roundtrip_and_header():
    codec = BinaryCodec()
    cases = [
        Message(type="chat", sender_id="alice", recipient_id="bob", payload={"text": "hi"}, message_id="m1", timestamp=0.0),
        Message(type="chat", sender_id="alice", group_id="g1", payload={"text": "team"}, message_id="m2", timestamp=1700000000.25),
        Message(type="chat", sender_id="", recipient_id="bob", payload={"text": "no ts"}, message_id="m3", timestamp=None),
        Message(type="ping", sender_id="", payload={"ts": 42}),
        Message(type="pong", sender_id="server", payload={"ts": 42}),
        Message(type="ack", sender_id="", payload={"message_id": "m1"}),
        Message(type="receipt", sender_id="server", payload={"message_id": "m1"}),
        Message(type="error", sender_id="server", payload={"reason": "bad frame"}),
    ]
    for msg in cases:
        encoded = codec.encode(msg)
        assert len(encoded) >= HEADER_SIZE
        decoded = codec.decode(encoded)
        assert decoded.type == msg.type
        assert decoded.sender_id == msg.sender_id
        assert decoded.recipient_id == msg.recipient_id
        assert decoded.group_id == msg.group_id
        assert decoded.message_id == msg.message_id
        assert decoded.timestamp == msg.timestamp
        assert decoded.payload == msg.payload
        assert decoded.protocol == "binary"


def test_binary_smaller_than_json():
    msg = Message(
        type="chat",
        sender_id="alice",
        recipient_id="bob",
        payload={"text": "Hello Bob!"},
        message_id="m1",
        timestamp=1700000000.0,
    )
    bin_bytes = encode_binary(msg)
    json_bytes = encode_json(msg).encode("utf-8")
    assert len(bin_bytes) < len(json_bytes)


def test_binary_validation_errors():
    codec = BinaryCodec()
    valid = codec.encode(
        Message(type="chat", sender_id="alice", recipient_id="bob", payload={"text": "hi"}, message_id="m1")
    )

    with pytest.raises(ProtocolValidationError):
        codec.decode("not bytes")
    with pytest.raises(ProtocolValidationError):
        codec.decode(valid[:10])                  # truncated header
    with pytest.raises(ProtocolValidationError):
        codec.decode(valid[:-1])                  # truncated payload
    with pytest.raises(ProtocolValidationError):
        codec.decode(valid + b"\x00")             # trailing garbage

    bad_ver = bytes([99]) + valid[1:]
    with pytest.raises(ProtocolValidationError):
        codec.decode(bad_ver)

    bad_reserved = valid[:3] + bytes([1]) + valid[4:]
    with pytest.raises(ProtocolValidationError):
        codec.decode(bad_reserved)

    bad_flags = valid[:2] + bytes([0x80]) + valid[3:]
    with pytest.raises(ProtocolValidationError):
        codec.decode(bad_flags)

    bad_type = valid[:1] + bytes([250]) + valid[2:]
    with pytest.raises(ProtocolValidationError):
        codec.decode(bad_type)

    oversized_hdr = HEADER_STRUCT.pack(1, 1, 0x02, 0, 0.0, 0, 0, 0, 100_000)
    with pytest.raises(ProtocolValidationError):
        codec.decode(oversized_hdr)

    with pytest.raises(ProtocolValidationError):
        codec.encode(
            Message(type="chat", sender_id="x" * 256, recipient_id="bob", payload={"text": "hi"})
        )