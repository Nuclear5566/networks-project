import json

from .models import BadMessage, Message


class MockJsonCodec:
    name = "json"
    is_binary = False

    def decode(self, data):
        if isinstance(data, bytes):
            raise BadMessage("JSON protocol expects text frames")
        try:
            obj = json.loads(data)
        except ValueError:
            raise BadMessage("Invalid JSON") from None
        if not isinstance(obj, dict):
            raise BadMessage("Message must be a JSON object")

        mtype = obj.get("type")
        if mtype == "ping":
            return Message(type="ping", sender_id="", payload={"ts": obj.get("ts")}, protocol=self.name)
        if mtype == "ack":
            mid = obj.get("message_id")
            if not isinstance(mid, str) or not mid:
                raise BadMessage("ack needs message_id")
            return Message(type="ack", sender_id="", payload={"message_id": mid}, protocol=self.name)
        if mtype == "chat":
            text, to, group = obj.get("text"), obj.get("to"), obj.get("group")
            if not isinstance(text, str) or not text:
                raise BadMessage("Missing or invalid field: 'text'")
            if bool(to) == bool(group):
                raise BadMessage("chat needs exactly one of 'to' or 'group'")
            return Message(type="chat", sender_id="", recipient_id=to or None,
                           group_id=group or None, payload={"text": text},
                           message_id=obj.get("message_id"), protocol=self.name)
        raise BadMessage(f"Unsupported message type: {mtype!r}")

    def encode(self, m):
        out = {"type": m.type, "from": m.sender_id, "to": m.recipient_id,
               "group": m.group_id, "message_id": m.message_id, "timestamp": m.timestamp}
        out.update(m.payload)
        return json.dumps(out, ensure_ascii=False)