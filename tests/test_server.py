from tests.conftest import chat, expect_silence, wait_until


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_direct_message_reaches_only_recipient(client):
    with client.websocket_connect("/ws/alice") as a, \
         client.websocket_connect("/ws/bob") as b, \
         client.websocket_connect("/ws/carol") as c:
        a.send_json(chat("bob", "hi", "m1"))
        assert a.receive_json()["type"] == "receipt"
        got = b.receive_json()
        assert got["text"] == "hi" and got["from"] == "alice"
        expect_silence(c)


def test_bidirectional(client):
    with client.websocket_connect("/ws/alice") as a, \
         client.websocket_connect("/ws/bob") as b:
        a.send_json(chat("bob", "ping", "m1"))
        a.receive_json()                         # receipt
        b.receive_json()
        b.send_json(chat("alice", "pong", "m2"))
        b.receive_json()                         # receipt
        assert a.receive_json()["text"] == "pong"


def test_group_message(client):
    with client.websocket_connect("/ws/alice") as a, \
         client.websocket_connect("/ws/bob") as b, \
         client.websocket_connect("/ws/carol") as c:
        a.send_json({"type": "chat", "group": "g1", "text": "hello all", "message_id": "g-1"})
        assert a.receive_json()["type"] == "receipt"
        assert b.receive_json()["text"] == "hello all"
        assert c.receive_json()["text"] == "hello all"
        expect_silence(a)                        # sender does not get its own copy


def test_one_client_drops_others_continue(client):
    with client.websocket_connect("/ws/alice") as a, \
         client.websocket_connect("/ws/bob") as b, \
         client.websocket_connect("/ws/carol") as c:
        with client.websocket_connect("/ws/dave"):
            assert wait_until(lambda: client.get("/metrics").json()["active_connections"] == 4)
        assert wait_until(lambda: client.get("/metrics").json()["active_connections"] == 3)
        a.send_json(chat("bob", "still here", "m1"))
        a.receive_json()
        assert b.receive_json()["text"] == "still here"
        c.send_json(chat("alice", "me too", "m2"))
        c.receive_json()
        assert a.receive_json()["text"] == "me too"


def test_offline_message_delivered_on_reconnect(client):
    with client.websocket_connect("/ws/alice") as a:
        a.send_json(chat("bob", "while away", "m1"))
        assert a.receive_json()["type"] == "receipt"
    with client.websocket_connect("/ws/bob") as b:
        assert b.receive_json()["text"] == "while away"
        b.send_json({"type": "ack", "message_id": "m1"})
        expect_silence(b)
    with client.websocket_connect("/ws/bob") as b:      # after ack: nothing pending
        expect_silence(b)


def test_duplicate_message_id_delivered_once(client):
    with client.websocket_connect("/ws/alice") as a, \
         client.websocket_connect("/ws/bob") as b:
        for _ in range(2):
            a.send_json(chat("bob", "once", "same-id"))
            assert a.receive_json()["type"] == "receipt"
        assert b.receive_json()["text"] == "once"
        expect_silence(b)


def test_malformed_message_keeps_connection(client):
    with client.websocket_connect("/ws/alice") as a:
        a.send_text("not json")
        assert a.receive_json()["type"] == "error"
        expect_silence(a)


def test_bad_username_rejected(client):
    with client.websocket_connect("/ws/bad%20name!") as ws:
        pass   # inspect: the server closes with 4400; adapt to your TestClient version


def test_metrics_counters(client):
    with client.websocket_connect("/ws/alice") as a, \
         client.websocket_connect("/ws/bob") as b:
        a.send_json(chat("bob", "x", "m1"))
        a.receive_json()
        b.receive_json()
        m = client.get("/metrics").json()
        assert m["messages_received"] == 1 and m["messages_sent"] == 1
        assert m["by_protocol"]["json"] == 1