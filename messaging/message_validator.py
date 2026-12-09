"""Business-level validation of the common message structure.

(Wire-format validation - bad JSON, bad binary frames - is Student 4's job.)
The message CONTENT is never modified: no strip, no escaping, no normalisation.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from database.errors import ValidationError

PRIVATE = "private_message"
GROUP = "group_message"
MESSAGE_TYPES = {PRIVATE, GROUP}
MAX_CONTENT_LEN = 4000
_ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
FIELDS = ("message_id", "sender_id", "recipient_id", "group_id",
          "content", "timestamp", "message_type")


def validate_message(message) -> dict:
    """Return a NEW dict with exactly the 7 contract fields, or raise ValidationError."""
    if not isinstance(message, dict):
        raise ValidationError("message must be a dict")

    for f in ("message_id", "sender_id", "content", "message_type"):
        if f not in message or message[f] is None:
            raise ValidationError(f"missing field: {f}")

    mid, sender, content, mtype = (message["message_id"], message["sender_id"],
                                   message["content"], message["message_type"])
    if not isinstance(mid, str) or not _ID_RE.match(mid):
        raise ValidationError("message_id must be 1-64 chars of [A-Za-z0-9_.:-]")
    if not isinstance(sender, str) or not sender:
        raise ValidationError("sender_id must be a non-empty string")
    if not isinstance(content, str):
        raise ValidationError("content must be a string")
    if not content.strip():
        raise ValidationError("content must not be empty")
    if len(content) > MAX_CONTENT_LEN:
        raise ValidationError(f"content longer than {MAX_CONTENT_LEN} characters")
    if mtype not in MESSAGE_TYPES:
        raise ValidationError(f"unsupported message_type: {mtype!r}")

    recipient = message.get("recipient_id")
    group = message.get("group_id")
    if mtype == PRIVATE:
        if not isinstance(recipient, str) or not recipient:
            raise ValidationError("private_message needs recipient_id")
        if group is not None:
            raise ValidationError("private_message must not have group_id")
        if recipient == sender:
            raise ValidationError("cannot send a message to yourself")
    else:
        if not isinstance(group, str) or not group:
            raise ValidationError("group_message needs group_id")
        if recipient is not None:
            raise ValidationError("group_message must not have recipient_id")

    ts = message.get("timestamp")
    if ts is None:
        ts = datetime.now(timezone.utc).isoformat()       # server fills it in
    else:
        if not isinstance(ts, str):
            raise ValidationError("timestamp must be an ISO-8601 string")
        try:
            datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            raise ValidationError("timestamp is not valid ISO-8601")

    return {"message_id": mid, "sender_id": sender,
            "recipient_id": recipient if mtype == PRIVATE else None,
            "group_id": group if mtype == GROUP else None,
            "content": content, "timestamp": ts, "message_type": mtype}
