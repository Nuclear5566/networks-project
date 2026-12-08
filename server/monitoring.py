from collections import deque
import time

class Metrics:
    """reports serverside connections and diagnostics metrics"""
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
        """Count a failed connection."""
        self.failed_connections += 1

    def conn_closed(self):
        self.active_connections = max(self.active_connections - 1, 0)
        self.disconnections += 1

    def msg_received(self, protocol: str, size: int):
        """Count a received message."""
        self.messages_received += 1
        self.bytes_received += size
        self.received_by_protocol[protocol] = self.received_by_protocol.get(protocol, 0) + 1
        self.received_timestamps.append(time.time())
        self._trim(self.received_timestamps)

    def msg_sent(self, size: int):
        """Count a sent message."""
        self.messages_sent += 1
        self.bytes_sent += size
        self.send_timestamps.append(time.time())
        self._trim(self.send_timestamps)

    def processing_time(self, duration_sec: float):
        duration_ms = duration_sec * 1000
        self.processing_timestamps_ms.append(duration_ms)

    @staticmethod
    def _trim(q: deque, window_sec: float = 10.0):
        cutoff = time.time() - window_sec
        while q and q[0] < cutoff:
            q.popleft()

    def _rate(self, q: deque, window_sec: float = 10.0) -> float:
        self._trim(q, window_sec)
        return round(len(q) / window_sec, 2)
    
    @staticmethod
    def _messages_per_second(messages: deque[float], window_sec: float = 10) -> float:
        now = time.time()
        while messages and now - messages[0] > window_sec:
            messages.popleft()
        return round((len(messages) / window_sec), 2)

    def snapshot(self, online_users: list[str]) -> dict:
        temp_online_users = list(online_users)
        temp_by_protocol = self.received_by_protocol.copy()
        data = dict()
        data["uptime"] = round(time.time() - self.started, 1)
        data["active_connections"] = self.active_connections
        data["total_connections"] = self.total_connections
        data["disconnections"] = self.disconnections
        data["reconnections"] = self.reconnections
        data["failed_connections"] = self.failed_connections
        data["messages_received"] = self.messages_received
        data["messages_sent"] = self.messages_sent
        data["send_failures"] = self.send_failures
        data["errors"] = self.errors
        data["online_users"] = temp_online_users
        data["by_protocol"] = temp_by_protocol
        data["messages_received_per_second"] = self._messages_per_second(self.received_timestamps)
        data["messages_sent_per_second"] = self._messages_per_second(self.send_timestamps)
        data["average_processing_time_ms"] = round((sum(self.processing_timestamps_ms) / len(self.processing_timestamps_ms) if self.processing_timestamps_ms else 0), 3)
        data["max_processing_time_ms"] = max(self.processing_timestamps_ms) if self.processing_timestamps_ms else 0
        data["bytes_received"] = self.bytes_received
        data["bytes_sent"] = self.bytes_sent
        data["bad_messages"] = self.bad_messages
        data["offline_queued"] = self.offline_queued
        return data