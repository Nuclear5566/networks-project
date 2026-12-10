"""What the browser client (client/js/api.js) relies on, checked against the REAL engine (SQLite, passwords on).

Run with the rest:  pytest        (the other tests use the in-memory mock engine, these build their own real one)
"""
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from messaging.engine import MessagingEngine
from protocols.binary_protocol import decode_binary, encode_binary
from server.app import create_app

PW = "pw1234"


@pytest.fixture
def real(tmp_path):
    engine = MessagingEngine(db_url=f"sqlite:///{tmp_path / 'client_contract.db'}", auth_mode="password")
    with TestClient(create_app(engine=engine)) as c:
        yield c


def register(c, *names):
    for n in names:
        assert c.post("/api/register", json={"username": n, "password": PW}).status_code == 201




def until(w, kind):
    """Read frames until one of this type arrives (a reconnecting user first receives his un-acked backlog)."""
    for _ in range(50):
        f = w.receive_json()
        if f["type"] == kind:
            return f
    raise AssertionError(f"no {kind} frame")


@contextmanager
def ws(c, user, protocol="json", token=PW, ready=True):
    """ready=True: wait until the connection is registered and its backlog was sent (ping -> pong), the way the
    client does. A message sent in the instant between registration and the backlog query can reach a freshly
    connected user twice (live + backlog); harmless for the client (it drops repeats by message_id) but it would
    make exact frame-by-frame assertions flaky."""
    with c.websocket_connect(f"/ws/{user}?protocol={protocol}&token={token}") as w:
        if ready:
            if protocol == "json":
                w.send_json({"type": "ping", "ts": 0})
                until(w, "pong")
            else:
                w.send_bytes(encode_binary({"type": "ping", "ts": 0}))
                while decode_binary(w.receive_bytes())["type"] != "pong":
                    pass
        yield w


def chat(to, text, mid):
    return {"type": "chat", "to": to, "text": text, "message_id": mid}


def test_accounts_and_clock(real):
    register(real, "alice", "bobby")
    assert real.post("/api/register", json={"username": "ALICE", "password": PW}).status_code == 409   # case-insensitive
    assert real.post("/api/register", json={"username": "al", "password": PW}).status_code == 422     # 3-32 chars
    assert real.post("/api/login", json={"username": "alice", "password": "bad"}).status_code == 401
    assert real.post("/api/login", json={"username": "Alice", "password": PW}).json() == {"user_id": "alice"}
    assert real.get("/api/users").json() == [{"user_id": "alice"}, {"user_id": "bobby"}]
    assert isinstance(real.get("/health").json()["time"], float)      # the client estimates its clock offset from this


def test_ws_needs_the_password_as_token(real):
    register(real, "alice")
    for bad in ("WRONG", ""):
        with real.websocket_connect(f"/ws/alice?token={bad}") as w:
            with pytest.raises(WebSocketDisconnect) as e:
                w.receive_json()
            assert e.value.code == 4401                               # the client then shows the login screen
    with real.websocket_connect("/ws/alice?protocol=nope&token=" + PW) as w:
        with pytest.raises(WebSocketDisconnect) as e:
            w.receive_json()
        assert e.value.code == 4400


def test_receipt_then_ack_then_no_redelivery(real):
    register(real, "alice", "bobby")
    with ws(real, "alice") as a:
        with ws(real, "bobby") as b:
            a.send_json(chat("bobby", "hello", "m-1"))
            assert a.receive_json() == {"type": "receipt", "from": "server", "to": None, "group": None, "message_id": "m-1", "timestamp": None}
            got = b.receive_json()
            assert got["text"] == "hello" and got["from"] == "alice" and got["to"] == "bobby" and isinstance(got["timestamp"], float)
            a.send_json(chat("bobby", "second", "m-2"))
            a.receive_json(); b.receive_json()
            b.send_json({"type": "ack", "message_id": "m-1"})            # only m-1 is acknowledged
            b.send_json({"type": "ping", "ts": 0})
            until(b, "pong")                                               # frames are handled in order: the ack is processed
        with ws(real, "bobby", ready=False) as b:                          # reconnect: un-acked m-2 comes back, acked m-1 does not
            assert b.receive_json()["message_id"] == "m-2"
            b.send_json({"type": "ping", "ts": 1})
            assert b.receive_json()["type"] == "pong"


def test_pong_arrives_after_the_whole_backlog(real):
    """The client starts its history sync on the first pong; this is the ordering guarantee it relies on."""
    register(real, "alice", "bobby")
    with ws(real, "alice") as a:
        for i in range(5):
            a.send_json(chat("bobby", f"offline-{i}", f"o-{i}"))
            assert a.receive_json()["type"] == "receipt"
    with ws(real, "bobby", ready=False) as b:
        b.send_json({"type": "ping", "ts": 42})
        frames = [b.receive_json() for _ in range(6)]
    assert [f["type"] for f in frames] == ["chat"] * 5 + ["pong"]
    assert [f["text"] for f in frames[:5]] == [f"offline-{i}" for i in range(5)]
    assert frames[5]["ts"] == 42


def test_resend_with_same_id_is_receipted_but_not_forwarded(real):
    register(real, "alice", "bobby")
    with ws(real, "alice") as a, ws(real, "bobby") as b:
        for _ in range(3):
            a.send_json(chat("bobby", "once", "dup-1"))
            assert a.receive_json()["type"] == "receipt"
        assert b.receive_json()["text"] == "once"
        b.send_json({"type": "ping", "ts": 1})
        assert b.receive_json()["type"] == "pong"                          # nothing else was queued for bobby


def test_rejected_messages_get_an_error_frame_with_a_reason(real):
    register(real, "alice", "bobby")
    with ws(real, "alice") as a:
        for payload, reason in ((chat("alice", "me", "e-1"), "yourself"), (chat("nobody", "x", "e-2"), "nobody"),
                                (chat("bobby", "   ", "e-3"), "empty"), (chat("bobby", "x" * 4001, "e-4"), "4000")):
            a.send_json(payload)
            f = a.receive_json()
            assert f["type"] == "error" and reason in f["reason"].lower()


def test_groups_over_http_then_chat(real):
    register(real, "alice", "bobby", "carol", "daniel")
    g = real.post("/api/groups", json={"name": "team", "creator": "alice", "members": ["bobby", "carol"]})
    assert g.status_code == 201
    gid = g.json()["group_id"]
    assert real.post("/api/groups", json={"name": "x", "creator": "alice", "members": ["bobby", "ghost"]}).status_code == 404
    assert [x["group_id"] for x in real.get("/api/groups?user=bobby").json()] == [gid]
    assert real.get("/api/groups?user=daniel").json() == []
    with ws(real, "alice") as a, ws(real, "bobby") as b, ws(real, "daniel") as d:
        a.send_json({"type": "chat", "group": gid, "text": "hi team", "message_id": "g-1"})
        assert a.receive_json()["type"] == "receipt"
        assert b.receive_json()["group"] == gid
        d.send_json({"type": "chat", "group": gid, "text": "intruder", "message_id": "g-2"})
        err = d.receive_json()
        assert err["type"] == "error" and "member" in err["reason"].lower()


def test_history_for_a_new_device(real):
    register(real, "alice", "bobby", "carol")
    gid = real.post("/api/groups", json={"name": "team", "creator": "alice", "members": ["bobby", "carol"]}).json()["group_id"]
    with ws(real, "alice") as a:
        a.send_json(chat("bobby", "one", "h-1")); a.receive_json()
        a.send_json({"type": "chat", "group": gid, "text": "grp", "message_id": "h-2"}); a.receive_json()
    with ws(real, "bobby") as b:
        b.send_json({"type": "chat", "to": "alice", "text": "reply", "message_id": "h-3"}); until(b, "receipt")
    one = real.get("/api/history?user=alice&other=bobby").json()
    assert [m["content"] for m in one] == ["one", "reply"] and one[0]["timestamp"].endswith("+00:00")
    assert [m["content"] for m in real.get(f"/api/history?user=carol&group={gid}").json()] == ["grp"]


def test_binary_and_json_users_talk_to_each_other(real):
    register(real, "alice", "bobby")
    text = 'مرحبا "q" {x} | \\ \n \t <b>'
    with ws(real, "alice", "json") as a, ws(real, "bobby", "binary") as b:
        a.send_json(chat("bobby", text, "x-1"))
        assert a.receive_json()["type"] == "receipt"
        assert decode_binary(b.receive_bytes())["text"] == text
        b.send_bytes(encode_binary({"type": "ack", "message_id": "x-1"}))
        b.send_bytes(encode_binary(chat("alice", "back", "x-2")))
        assert decode_binary(b.receive_bytes())["type"] == "receipt"
        assert a.receive_json()["text"] == "back"


def test_the_server_serves_the_client_without_caching(real):
    page = real.get("/")
    assert page.status_code == 200 and "<title>Chat</title>" in page.text
    assert page.headers["cache-control"] == "no-cache"                    # otherwise Chrome keeps yesterday's JavaScript
    js = real.get("/js/api.js")
    assert js.status_code == 200 and js.headers["cache-control"] == "no-cache"
    codec = real.get("/protocols/js/binary_protocol.js")                   # the browser loads Student 4's codec from here
    assert codec.status_code == 200 and "encodeBinary" in codec.text
    assert real.get("/api/users").status_code == 200                       # static mount does not shadow the API
