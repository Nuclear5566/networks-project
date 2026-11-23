from collections import deque
import time

class Metrics:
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
        self.by_protocol: dict[str, int] = {}
        self.__active_users: set[str] = set()
        self.recieved_timestamps: deque[float] = deque()
        self.send_timestamps: deque[float] = deque()
        self.processing_timestamps: deque[float] = deque(maxlen=1000)

    def conn_opened(self, user_id: str):
        self.active_connections += 1
        self.total_connections += 1
        self.__active_users.add(user_id)

    def conn_closed(self, user_id: str):
        self.active_connections -= 1
        self.disconnections += 1
        self.__active_users.discard(user_id)

    def msg_received(self, protocol: str):
        self.messages_received += 1
        self.by_protocol[protocol] = self.by_protocol.get(protocol, 0) + 1
        self.recieved_timestamps.append(time())

    def msg_sent(self, protocol: str):
        self.messages_sent += 1
        self.by_protocol[protocol] = self.by_protocol.get(protocol, 0) + 1
        self.send_timestamps.append(time())

    def processing_time(self, duration_sec: float):
        duration_ms = duration_sec * 1000
        self.processing_timestamps.append(duration_ms)

    @staticmethod
    def messages_per_second(messages: deque[float], window_sec: float = 10) -> float:
        now = time()
        while messages and now - messages[0] > window_sec:
            messages.popleft()
        return round((len(messages) / window_sec), 2)

    def snapshot(self, online_users: list[str]) -> dict:
        data = dict()
        data["uptime"] = time.time() - self.started
        data["active_connections"] = self.active_connections
        data["total_connections"] = self.total_connections
        data["disconnections"] = self.disconnections
        data["reconnections"] = self.reconnections
        data["failed_connections"] = self.failed_connections
        data["messages_received"] = self.messages_received
        data["messages_sent"] = self.messages_sent
        data["send_failures"] = self.send_failures
        data["errors"] = self.errors
        data["messages_received_per_second"] = self.messages_per_second(self.recieved_timestamps)
        data["messages_sent_per_second"] = self.messages_per_second(self.send_timestamps)
        data["average_processing_time"] = sum(self.processing_timestamps) / len(self.processing_timestamps) if self.processing_timestamps else 0
        data["max_processing_time"] = max(self.processing_timestamps) if self.processing_timestamps else 0
        return data