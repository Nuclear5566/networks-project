from collections import deque
import time


class Metrics:
    """Server-side connection, message and performance counters.

    Everything runs on the single asyncio event-loop thread, so no locks are
    needed. If any code ever updates these from another thread (for example
    a blocking database call), add a threading.Lock.
    """

    def __init__(self):
        self.started = time.time()
        self.active_connections = 0
        self.total_connections = 0
        self.disconnections = 0
        self.reconnections = 0
        self.failed_connections = 0
        self.messages_received = 0
        self.messages_sent = 0
        self.send_failures = 0
        self.errors = 0
        self.bytes_received = 0
        self.bytes_sent = 0
        self.bad_messages = 0
        self.offline_queued = 0
        self.received_by_protocol: dict[str, int] = {}
        self._seen_users: set[str] = set()
        self.received_timestamps: deque[float] = deque()
        self.send_timestamps: deque[float] = deque()
        self.processing_timestamps_ms: deque[float] = deque(maxlen=1000)

    def conn_opened(self, user_id: str) -> bool:
        """Count a new session. Returns True if this user connected before."""
        self.active_connections += 1
        self.total_connections += 1
        is_reconnect = user_id in self._seen_users
        if is_reconnect:
            self.reconnections += 1
        self._seen_users.add(user_id)
        return is_reconnect

    def conn_failed(self):
        """Count a connection attempt that was rejected."""
        self.failed_connections += 1

    def conn_closed(self):
        self.active_connections = max(self.active_connections - 1, 0)
        self.disconnections += 1

    def msg_received(self, protocol: str, size: int):
        """Count one valid message received from a client."""
        self.messages_received += 1
        self.bytes_received += size
        self.received_by_protocol[protocol] = self.received_by_protocol.get(protocol, 0) + 1
        self.received_timestamps.append(time.time())
        self._trim(self.received_timestamps)

    def msg_sent(self, size: int):
        """Count one chat message delivered to a client."""
        self.messages_sent += 1
        self.bytes_sent += size
        self.send_timestamps.append(time.time())
        self._trim(self.send_timestamps)

    def processing_time(self, duration_sec: float):
        """Record how long the server spent handling one message (not end-to-end latency)."""
        self.processing_timestamps_ms.append(duration_sec * 1000)

    @staticmethod
    def _trim(q: deque, window_sec: float = 10.0):
        """Drop timestamps older than the window so the deque cannot grow forever."""
        cutoff = time.time() - window_sec
        while q and q[0] < cutoff:
            q.popleft()

    def _rate(self, q: deque, window_sec: float = 10.0) -> float:
        """Events per second over the last window_sec seconds."""
        self._trim(q, window_sec)
        return round(len(q) / window_sec, 2)

    def snapshot(self, online_users: list[str]) -> dict:
        times = self.processing_timestamps_ms
        return {
            "uptime": round(time.time() - self.started, 1),
            "active_connections": self.active_connections,
            "total_connections": self.total_connections,
            "disconnections": self.disconnections,
            "reconnections": self.reconnections,
            "failed_connections": self.failed_connections,
            "messages_received": self.messages_received,
            "messages_sent": self.messages_sent,
            "send_failures": self.send_failures,
            "errors": self.errors,
            "online_users": list(online_users),
            "by_protocol": self.received_by_protocol.copy(),
            "messages_received_per_second": self._rate(self.received_timestamps),
            "messages_sent_per_second": self._rate(self.send_timestamps),
            "average_processing_time_ms": round(sum(times) / len(times), 3) if times else 0,
            "max_processing_time_ms": round(max(times), 3) if times else 0,
            "bytes_received": self.bytes_received,
            "bytes_sent": self.bytes_sent,
            "bad_messages": self.bad_messages,
            "offline_queued": self.offline_queued,
        }