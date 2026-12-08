import asyncio

from server.connection_manager import ConnectionManager
from server.mock_codec import MockJsonCodec
from server.models import Message
from server.monitoring import Metrics


class FakeWS:
    def __init__(self, fail=False):
        self.fail, self.sent = fail, []

    async def send_text(self, t):
        if self.fail:
            raise ConnectionError("boom")
        self.sent.append(t)

    async def send_bytes(self, b):
        self.sent.append(b)

    async def close(self, code=1000):
        pass


def test_failed_send_is_isolated():
    async def scenario():
        metrics = Metrics()
        mgr = ConnectionManager(metrics)
        good, bad = FakeWS(), FakeWS(fail=True)
        mgr.register("good", good, MockJsonCodec())
        mgr.register("bad", bad, MockJsonCodec())
        msg = Message(type="chat", sender_id="x", payload={"text": "hi"})
        counts = await mgr.send_to_users(["good", "bad"], msg)
        assert counts == {"good": 1, "bad": 0}
        assert mgr.is_online("good") and not mgr.is_online("bad")
        assert metrics.send_failures == 1 and metrics.active_connections == 1
    asyncio.run(scenario())


def test_unregister_is_idempotent():
    mgr = ConnectionManager(Metrics())
    conn = mgr.register("a", FakeWS(), MockJsonCodec())
    mgr.unregister(conn)
    mgr.unregister(conn)
    assert mgr.metrics.disconnections == 1