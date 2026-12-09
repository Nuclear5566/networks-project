# --- FILE: networks-project-main/tests/test_json_protocol.py ---
import pytest

from protocols.json_protocol import JsonCodec, decode_json, encode_json
from protocols.protocol_validation import ProtocolValidationError
from server.models import Message


def test_canonical_private_and_group_roundtrip():
    priv = {
        "message_id": "m-1",
        "sender_id": "alice",
        "recipient_id": "bob",
        "group_id": None,
        "content": 'مرحبا "q" {x}\nline2',
        "timestamp": "2026-11-19T20:00:00",
        "message_type": "private_message",
    }
    encoded = encode_json(priv)
    assert isinstance(encoded, str)
    assert decode_json(encoded) == priv

    grp = {
        "message_id": "m-2",
        "sender_id": "alice",
        "recipient_id": None,
        "group_id": "g1",
        "content": "hello team",
        "timestamp": "2026-11-19T20:05:00",
        "message_type": "group_message",
    }
    assert decode_json(encode_json(grp)) == grp


def test_wire_message_roundtrip():
    codec = JsonCodec()
    cases = [
        Message(type="chat", sender_id="alice", recipient_id="bob", payload={"text": "hi"}, message_id="m1", timestamp=1700000000.5),
        Message(type="chat", sender_id="alice", group_id="g1", payload={"text": "all"}, message_id="m2"),
        Message(type="ping", sender_id="", payload={"ts": 123}),
        Message(type="pong", sender_id="server", payload={"ts": 123}),
        Message(type="ack", sender_id="", payload={"message_id": "m1"}),
        Message(type="receipt", sender_id="server", payload={"message_id": "m1"}),
        Message(type="error", sender_id="server", payload={"reason": "bad frame"}),
    ]
    for msg in cases:
        decoded = codec.decode(codec.encode(msg))
        assert decoded.type == msg.type
        assert decoded.recipient_id == msg.recipient_id
        assert decoded.group_id == msg.group_id
        assert decoded.payload == msg.payload
        assert decoded.protocol == "json"


def test_json_validation_errors():
    codec = JsonCodec()
    with pytest.raises(ProtocolValidationError):
        codec.decode(b'{"type":"ping"}')           # bytes rejected
    with pytest.raises(ProtocolValidationError):
        codec.decode("not json")                   # malformed JSON
    with pytest.raises(ProtocolValidationError):
        codec.decode("[1, 2, 3]")                  # non-object JSON
    with pytest.raises(ProtocolValidationError):
        codec.decode('{"type":"chat","to":"bob","text":""}')
    with pytest.raises(ProtocolValidationError):
        codec.decode('{"type":"chat","to":"bob","group":"g1","text":"hi"}')
    with pytest.raises(ProtocolValidationError):
        codec.decode('{"type":"ack"}')
    with pytest.raises(ProtocolValidationError):
        codec.decode('{"type":"ping","version":99}')
    with pytest.raises(ProtocolValidationError):
        codec.decode('{"type":"unknown"}')