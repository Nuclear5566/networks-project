import asyncio
import json
import sys
import websockets

async def main(me, other):
    async with websockets.connect(f"ws://localhost:8000/ws/{me}") as ws:
        async def reader():
            async for m in ws:
                print("\n>>",m)
        asyncio.create_task(reader())
        while True:
            text = await asyncio.to_thread(input, f"{me} >")
            await ws.send(json.dumps({"to": other, "text": text}))
reader_task = asyncio.run(main(sys.argv[1], sys.argv[2]))