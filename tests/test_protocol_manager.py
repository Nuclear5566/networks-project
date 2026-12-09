# --- FILE: networks-project-main/tests/test_protocol_manager.py ---
import pytest

from protocols.protocol_manager import ProtocolManager
from protocols.protocol_validation import ProtocolValidationError
from server.models import Message


def test_protocol_manager_roundtrip_both_protocols():
    pm = ProtocolManager()
    assert pm.supported_protocols() == ["binary", "json"]

    sample = {
        "message_id": "pm-1",
        "sender_id": "alice",
        "recipient_id": "bob",
        "group_id": None,
        "content": "Protocol manager test",
        "timestamp": "2026-11-19T20:00:00",
        "message_type": "private_message",
    }
    for proto in pm.supported_protocols():
        raw = pm.encode(sample, proto)
        assert pm.decode(raw, proto) == sample

    sizes = pm.compare_sizes(sample)
    assert sizes["binary"] < sizes["json"]


def test_protocol_manager_message_object_and_errors():
    pm = ProtocolManager()
    msg = Message(type="chat", sender_id="alice", recipient_id="bob", payload={"text": "yo"}, message_id="m9")
    raw = pm.encode(msg, "binary")
    decoded = pm.decode_message(raw, "binary")
    assert decoded.type == "chat"
    assert decoded.payload["text"] == "yo"

    with pytest.raises(ProtocolValidationError):
        pm.encode(msg, "xml")
    with pytest.raises(ProtocolValidationError):
        pm.decode(b"123", "xml")