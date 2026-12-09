# --- FILE: networks-project-main/tests/test_binary_websocket.py ---
from protocols.binary_protocol import decode_binary, encode_binary
from protocols.json_protocol import decode_json, encode_json
from tests.conftest import wait_until


def test_binary_direct_and_group_messaging(client):
    with client.websocket_connect("/ws/alice?protocol=binary") as a, \
         client.websocket_connect("/ws/bob?protocol=binary") as b, \
         client.websocket_connect("/ws/carol?protocol=binary") as c:
        a.send_bytes(encode_binary({"type": "chat", "to": "bob", "text": "hello bin", "message_id": "bm1"}))
        receipt = decode_binary(a.receive_bytes())
        assert receipt["type"] == "receipt" and receipt["message_id"] == "bm1"

        got = decode_binary(b.receive_bytes())
        assert got["type"] == "chat" and got["from"] == "alice" and got["text"] == "hello bin"

        # Group broadcast over binary
        a.send_bytes(encode_binary({"type": "chat", "group": "g1", "text": "team bin", "message_id": "bg1"}))
        assert decode_binary(a.receive_bytes())["type"] == "receipt"
        assert decode_binary(b.receive_bytes())["text"] == "team bin"
        assert decode_binary(c.receive_bytes())["text"] == "team bin"

        m = client.get("/metrics").json()
        assert m["by_protocol"]["binary"] == 2


def test_cross_protocol_binary_and_json(client):
    """Alice on binary can chat seamlessly with Bob on json."""
    with client.websocket_connect("/ws/alice?protocol=binary") as a, \
         client.websocket_connect("/ws/bob?protocol=json") as b:
        a.send_bytes(encode_binary({"type": "chat", "to": "bob", "text": "from binary", "message_id": "x1"}))
        assert decode_binary(a.receive_bytes())["type"] == "receipt"
        got_b = decode_json(b.receive_text())
        assert got_b["from"] == "alice" and got_b["text"] == "from binary"

        b.send_text(encode_json({"type": "chat", "to": "alice", "text": "from json", "message_id": "x2"}))
        assert decode_json(b.receive_text())["type"] == "receipt"
        got_a = decode_binary(a.receive_bytes())
        assert got_a["from"] == "bob" and got_a["text"] == "from json"


def test_binary_offline_ack_and_bad_frame_recovery(client):
    with client.websocket_connect("/ws/alice?protocol=binary") as a:
        a.send_bytes(encode_binary({"type": "chat", "to": "bob", "text": "offline bin", "message_id": "bo1"}))
        assert decode_binary(a.receive_bytes())["type"] == "receipt"

        # Malformed binary frame -> binary error response, connection remains usable
        a.send_bytes(b"\x01\x01\x00")
        err = decode_binary(a.receive_bytes())
        assert err["type"] == "error"

        a.send_bytes(encode_binary({"type": "ping", "ts": 99}))
        pong = decode_binary(a.receive_bytes())
        assert pong["type"] == "pong" and pong["ts"] == 99

    with client.websocket_connect("/ws/bob?protocol=binary") as b:
        pending = decode_binary(b.receive_bytes())
        assert pending["text"] == "offline bin"
        b.send_bytes(encode_binary({"type": "ack", "message_id": "bo1"}))
        b.send_bytes(encode_binary({"type": "ping", "ts": 1}))
        assert decode_binary(b.receive_bytes())["type"] == "pong"

    with client.websocket_connect("/ws/bob?protocol=binary") as b:
        assert wait_until(lambda: True)
        b.send_bytes(encode_binary({"type": "ping", "ts": 2}))
        assert decode_binary(b.receive_bytes())["type"] == "pong"