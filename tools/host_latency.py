#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Measure host↔Pico round-trip latency. Run it on each host and compare.

Why: the protocol is half-duplex with a tight turnaround. The receiver ACKs
about 30 ms after a frame lands, and by then the sender's Pico has to be armed
in RX — and arming it costs one host↔Pico round trip. If a host needs longer
than that turnaround, every ACK arrives while its radio is still deaf and the
direction fails wholesale, while the opposite direction works perfectly. Which
is exactly the reported symptom: Ubuntu→Windows fine, Windows→Ubuntu not, and it
followed the host when the nodes were swapped.

    python3 tools/host_latency.py                 # auto-detect
    python tools\\host_latency.py --port COM5      # Windows

Reference measured on Linux: VER ≈ 2 ms, 245-byte TX ≈ 25 ms, turnaround ≈ 5 ms.
A turnaround anywhere near 30 ms is the bug, not a detail.
"""

import argparse
import asyncio
import os
import platform
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ptac.radio.cc1101 import (  # noqa: E402
    CMD_INIT,
    CMD_RX,
    CMD_STATUS,
    CMD_TX,
    CMD_VER,
    ST_OK,
    PicoSerialTransport,
)


def _report(name: str, samples: list, note: str = "") -> float:
    med = statistics.median(samples)
    print(f"  {name:<34} median {med:7.2f} ms   min {min(samples):7.2f}   "
          f"max {max(samples):7.2f}  {note}")
    return med


async def run(args) -> int:
    t = PicoSerialTransport(port=args.port) if args.port else PicoSerialTransport()
    await t.connect()
    _, ver = await t.send_command(CMD_VER, timeout=3.0)
    print(f"host: {platform.system()} {platform.release()}  python "
          f"{platform.python_version()}  asyncio {type(asyncio.get_event_loop()).__name__}")
    print(f"pico: {t._port}  fw={ver.decode(errors='replace')}\n")
    await t.send_command(CMD_INIT, timeout=5.0)

    n = args.count

    # 1. Bare round trip: 3 bytes out, 8 bytes back. Pure host+USB+firmware cost.
    ver_ms = []
    for _ in range(n):
        t0 = time.perf_counter()
        await t.send_command(CMD_VER, timeout=3.0)
        ver_ms.append((time.perf_counter() - t0) * 1000)
    _report("VER round trip (3 B)", ver_ms, "← pure host↔Pico overhead")

    # 2. A real DATA-sized transmit: framing plus ~8 ms of airtime.
    tx_ms = []
    for _ in range(n):
        t0 = time.perf_counter()
        await t.send_command(CMD_TX, b"\xa5" * 245, timeout=5.0)
        tx_ms.append((time.perf_counter() - t0) * 1000)
    _report("TX 245 B (DATA frame size)", tx_ms)

    # 3. The turnaround that actually decides the protocol: how long between a
    #    transmit finishing and the radio being armed to listen.  Measured as the
    #    time to issue a zero-length RX window, i.e. everything except waiting.
    turn_ms = []
    for _ in range(n):
        await t.send_command(CMD_TX, b"\xa5" * 245, timeout=5.0)
        t0 = time.perf_counter()
        await t.send_command(CMD_RX, (1).to_bytes(2, "little"), timeout=4.0)
        turn_ms.append((time.perf_counter() - t0) * 1000 - 1.0)  # minus the 1 ms window
    turn = _report("TX → RX armed (turnaround)", turn_ms, "← must beat ~30 ms")

    # 4. Two commands back to back, the pattern the ARQ actually runs.
    pair_ms = []
    for _ in range(n):
        t0 = time.perf_counter()
        await t.send_command(CMD_STATUS, timeout=3.0)
        await t.send_command(CMD_STATUS, timeout=3.0)
        pair_ms.append((time.perf_counter() - t0) * 1000 / 2)
    _report("STATUS, per command in a pair", pair_ms)

    print()
    if turn > 25:
        print(f"  [!!!] turnaround {turn:.0f} ms — the peer ACKs about 30 ms after a\n"
              f"        frame lands, so this host is still deaf when the ACK arrives.\n"
              f"        Expect this host to fail as TRANSMITTER while receiving fine.")
    else:
        print(f"  turnaround {turn:.0f} ms — inside the ~30 ms the peer takes to ACK.")
    await t.close()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("--port", help="serial port (default: auto-detect)")
    p.add_argument("--count", type=int, default=20, help="samples per measurement")
    args = p.parse_args()
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
