import asyncio
import json
import os
import sys
import uuid

import websockets


async def reader(ws):
    async for raw in ws:
        print("\n<<", raw)
        try:
            m = json.loads(raw)
        except ValueError:
            continue
        if m.get("type") == "chat" and m.get("message_id") and not os.getenv("NOACK"):
            await ws.send(json.dumps({"type": "ack", "message_id": m["message_id"]}))


async def main(me: str, other: str, host: str):
    async with websockets.connect(f"ws://{host}/ws/{me}") as ws:
        task = asyncio.create_task(reader(ws))
        try:
            while True:
                text = await asyncio.to_thread(input, f"{me} > ")
                await ws.send(json.dumps({
                    "type": "chat",
                    "to": other,
                    "text": text,
                    "message_id": uuid.uuid4().hex,
                }))
        finally:
            task.cancel()


if __name__ == "__main__":
    me, other = sys.argv[1], sys.argv[2]
    host = sys.argv[3] if len(sys.argv) > 3 else "localhost:8000"
    asyncio.run(main(me, other, host))