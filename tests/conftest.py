import os
import time

os.environ["ENGINE"] = "mock"          # these tests use the in-memory engine whatever .env says (set before server.config is imported)

import pytest
from fastapi.testclient import TestClient

from server.app import create_app


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def wait_until(cond, timeout=2.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def chat(to, text, mid):
    return {"type": "chat", "to": to, "text": text, "message_id": mid}


def expect_silence(ws):
    """Prove nothing else is queued: a ping must be answered before anything else."""
    ws.send_json({"type": "ping", "ts": 1})
    assert ws.receive_json()["type"] == "pong"