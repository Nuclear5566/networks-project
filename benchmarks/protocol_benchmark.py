# --- FILE: networks-project-main/benchmarks/protocol_benchmark.py ---
"""Benchmark comparing JSON vs custom Binary protocol (Student 4).

Run from repo root:
    python benchmarks/protocol_benchmark.py
    python benchmarks/protocol_benchmark.py --iterations 10000 --live
"""
from __future__ import annotations

import argparse
import statistics
import time

from fastapi.testclient import TestClient

from protocols.protocol_manager import ProtocolManager
from server.app import create_app


def make_sample(size_bytes: int, idx: int = 0) -> dict:
    text = ("A" * size_bytes) if size_bytes > 0 else "hi"
    return {
        "message_id": f"bench-{size_bytes}-{idx}",
        "sender_id": "alice",
        "recipient_id": "bob",
        "group_id": None,
        "content": text,
        "timestamp": "2026-11-19T20:00:00",
        "message_type": "private_message",
    }


def bench_serialization(iterations: int) -> None:
    pm = ProtocolManager()
    sizes = [16, 128, 1024, 8192]

    print("=== Offline Serialization Benchmark (JSON vs Binary) ===")
    print(
        f"{'Payload':>8} | {'Proto':>6} | {'Wire B':>7} | {'Saving':>7} | "
        f"{'Enc us':>8} | {'Dec us':>8} | {'P95 us':>8} | {'Throughput':>12}"
    )
    print("-" * 86)

    for sz in sizes:
        msg = make_sample(sz)
        size_map = pm.compare_sizes(msg)
        json_bytes = size_map["json"]

        for proto in ("json", "binary"):
            enc_times_us = []
            dec_times_us = []
            encoded = None
            for _ in range(iterations):
                t0 = time.perf_counter()
                encoded = pm.encode(msg, proto)
                t1 = time.perf_counter()
                pm.decode(encoded, proto)
                t2 = time.perf_counter()
                enc_times_us.append((t1 - t0) * 1_000_000)
                dec_times_us.append((t2 - t1) * 1_000_000)

            total_times_us = sorted(e + d for e, d in zip(enc_times_us, dec_times_us))
            avg_enc = statistics.mean(enc_times_us)
            avg_dec = statistics.mean(dec_times_us)
            p95_tot = total_times_us[int(0.95 * (len(total_times_us) - 1))]
            tot_sec = sum(total_times_us) / 1_000_000
            tput = iterations / tot_sec if tot_sec > 0 else 0.0
            wire_b = size_map[proto]
            saving = ((json_bytes - wire_b) / json_bytes * 100.0) if json_bytes else 0.0
            print(
                f"{sz:>7}B | {proto:>6} | {wire_b:>7} | {saving:>6.1f}% | "
                f"{avg_enc:>8.2f} | {avg_dec:>8.2f} | {p95_tot:>8.2f} | {tput:>9.0f} msg/s"
            )


def bench_websocket_roundtrip(messages_per_size: int) -> None:
    pm = ProtocolManager()
    sizes = [16, 1024, 8192]

    print("\n=== In-Process WebSocket Round-Trip Benchmark ===")
    print(
        f"{'Payload':>8} | {'Proto':>6} | {'Avg ms':>8} | {'P95 ms':>8} | "
        f"{'Max ms':>8} | {'Server B/msg':>12}"
    )
    print("-" * 68)

    for sz in sizes:
        text = "X" * sz
        for proto in ("json", "binary"):
            with TestClient(create_app()) as client:
                with client.websocket_connect(f"/ws/alice?protocol={proto}") as a, \
                     client.websocket_connect(f"/ws/bob?protocol={proto}") as b:
                    latencies_ms = []
                    for i in range(messages_per_size):
                        frame = {
                            "type": "chat",
                            "to": "bob",
                            "text": text,
                            "message_id": f"ws-{proto}-{sz}-{i}",
                        }
                        encoded = pm.encode(frame, proto)
                        t0 = time.perf_counter()
                        if proto == "binary":
                            a.send_bytes(encoded)
                            _receipt = a.receive_bytes()
                            _delivered = b.receive_bytes()
                        else:
                            a.send_text(encoded)
                            _receipt = a.receive_text()
                            _delivered = b.receive_text()
                        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

                    m = client.get("/metrics").json()
                    lat_sorted = sorted(latencies_ms)
                    avg_ms = statistics.mean(lat_sorted)
                    p95_ms = lat_sorted[int(0.95 * (len(lat_sorted) - 1))]
                    max_ms = lat_sorted[-1]
                    bytes_per_msg = m["bytes_received"] / messages_per_size
                    print(
                        f"{sz:>7}B | {proto:>6} | {avg_ms:>8.3f} | {p95_ms:>8.3f} | "
                        f"{max_ms:>8.3f} | {bytes_per_msg:>12.1f}"
                    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark JSON vs Binary protocol")
    parser.add_argument("--iterations", type=int, default=5000, help="Offline iterations per size")
    parser.add_argument("--live", action="store_true", help="Also run in-process WebSocket benchmark")
    parser.add_argument("--ws-messages", type=int, default=50, help="Messages per size for --live")
    args = parser.parse_args()

    bench_serialization(args.iterations)
    if args.live:
        bench_websocket_roundtrip(args.ws_messages)


if __name__ == "__main__":
    main()