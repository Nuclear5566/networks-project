import argparse
import asyncio
import json
import time

import websockets


async def run_client(i, args, barrier, latencies, stats):
    me, peer = f"load{i}", f"load{(i + 1) % args.clients}"
    async with websockets.connect(f"ws://{args.host}/ws/{me}") as ws:
        await barrier.wait()

        async def sender():
            for k in range(args.messages):
                await ws.send(json.dumps({
                    "type": "chat", "to": peer,
                    "text": str(time.perf_counter()),
                    "message_id": f"{me}-{k}",
                }))
                await asyncio.sleep(args.interval)

        send_task = asyncio.create_task(sender())
        seen = set()
        try:
            async with asyncio.timeout(args.timeout):
                while len(seen) < args.messages:
                    msg = json.loads(await ws.recv())
                    if msg["type"] != "chat":
                        continue
                    if msg["message_id"] in seen:
                        stats["duplicates"] += 1
                        continue
                    seen.add(msg["message_id"])
                    latencies.append((time.perf_counter() - float(msg["text"])) * 1000)
                    await ws.send(json.dumps({"type": "ack", "message_id": msg["message_id"]}))
        except TimeoutError:
            pass
        await send_task
        stats["lost"] += args.messages - len(seen)


async def main(args):
    barrier = asyncio.Barrier(args.clients)
    latencies, stats = [], {"lost": 0, "duplicates": 0}
    t0 = time.perf_counter()
    await asyncio.gather(*(run_client(i, args, barrier, latencies, stats)
                           for i in range(args.clients)))
    elapsed = time.perf_counter() - t0
    lat = sorted(latencies)
    print(f"clients={args.clients} messages/client={args.messages}")
    print(f"received={len(lat)} lost={stats['lost']} duplicates={stats['duplicates']}")
    if lat:
        print(f"latency ms: avg={sum(lat)/len(lat):.2f} median={lat[len(lat)//2]:.2f} "
              f"p95={lat[int(0.95*(len(lat)-1))]:.2f} max={lat[-1]:.2f}")
        print(f"throughput: {len(lat)/elapsed:.1f} msg/s")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="localhost:8000")
    p.add_argument("--clients", type=int, default=4)
    p.add_argument("--messages", type=int, default=50)
    p.add_argument("--interval", type=float, default=0.05)
    p.add_argument("--timeout", type=float, default=15)
    asyncio.run(main(p.parse_args()))