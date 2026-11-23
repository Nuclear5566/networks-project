from dataclasses import dataclass, field
from typing import Any

@dataclass
class Message: # inizalizes a message object with the following attributes
    type: str
    sender_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    message_id: str | None = None
    recipient_id: str | None = None
    group_id: str | None = None
    timestamp: float | None = None
    protocol: str = "json"

class BadMessage(Exception): # to be caught when a message is malformed or invalid
    pass