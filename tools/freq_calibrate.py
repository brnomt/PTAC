#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calibrate the carrier offset between two PTAC nodes, both on this host.

Why this exists: the two boards' crystals disagree by tens of kHz. At 250 kbps
the deviation is 127 kHz, so a 50 kHz error is a large fraction of it and shifts
the demodulator's decision threshold until bits flip wholesale — measured as
LQI 127 (the worst possible value) and 0% of frames bit-perfect at -55 dBm,
while the opposite direction was flawless. Signal strength never explained it.

FSCTRL0 (FREQOFF) is the register for exactly this: a static correction in the
same 1587 Hz units FREQEST reports. One synthesiser serves both TX and RX, so
correcting a board pulls both of its directions toward nominal.

    python3 tools/freq_calibrate.py --node-a /dev/ttyACM0 --node-b /dev/ttyACM1

It sweeps the correction on node B, measures both directions at each step, and
prints the value that maximises bit-perfect frames overall.
"""

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ptac.radio.cc1101 import (  # noqa: E402
    CMD_FREQOFF,
    CMD_INIT,
    CMD_RX,
    CMD_RXINFO,
    CMD_TX,
    CMD_VER,
    ST_CRCFAIL,
    ST_OK,
    ST_QUALITY,
    PicoSerialTransport,
)


def _text(p: bytes) -> str:
    return p.decode("utf-8", errors="replace")


async def measure(tx, rx, count: int, size: int, window_ms: int = 400):
    """Send *count* frames one way; return (clean, corrupt, lqi, freqest)."""
    clean = corrupt = 0
    lqis, offs = [], []
    for n in range(count):
        rx_task = asyncio.create_task(rx.send_command(
            CMD_RX, window_ms.to_bytes(2, "little"), timeout=window_ms / 1000 + 2.5))
        await asyncio.sleep(0.05)  # let the receiver arm
        await tx.send_command(CMD_TX, (b"CAL %04d " % n).ljust(size, b"\xa5"),
                              timeout=5.0)
        status, payload = await rx_task
        status &= ~ST_QUALITY  # fw >= 0.5.2 ORs 0x80 into OK/CRCFAIL on CMD_RX
        if status in (ST_OK, ST_CRCFAIL):
            clean += status == ST_OK
            corrupt += status == ST_CRCFAIL
            st, info = await rx.send_command(CMD_RXINFO, timeout=3.0)
            if st == ST_OK:
                fields = dict(
                    kv.split("=", 1) for kv in _text(info).split()[1:] if "=" in kv
                )
                lqis.append(int(fields.get("lqi", 0)))
                offs.append(int(fields.get("freqest", 0)))
    avg = lambda xs: (sum(xs) / len(xs)) if xs else float("nan")  # noqa: E731
    return clean, corrupt, avg(lqis), avg(offs)


async def run(args) -> int:
    a = PicoSerialTransport(port=args.node_a)
    b = PicoSerialTransport(port=args.node_b)
    for name, t in (("A", a), ("B", b)):
        await t.connect()
        _, ver = await t.send_command(CMD_VER, timeout=3.0)
        status, info = await t.send_command(CMD_INIT, timeout=5.0)
        print(f"node {name}: {t._port} fw={_text(ver)} init={_text(info)}")
        if status != ST_OK:
            return 1

    print(f"\n{'B FREQOFF':>10} {'Hz':>8} │ {'A→B ok':>7} {'bad':>4} "
          f"{'lqi':>5} {'foff':>6} │ {'B→A ok':>7} {'bad':>4} {'lqi':>5} {'foff':>6}")
    print("─" * 78)
    best, best_score = None, -1
    for off in range(args.start, args.stop + 1, args.step):
        st, msg = await b.send_command(CMD_FREQOFF, bytes([off & 0xFF]), timeout=3.0)
        if st != ST_OK:
            print(f"  FREQOFF {off} rejected: {_text(msg)}")
            continue
        ab = await measure(a, b, args.count, args.size)
        ba = await measure(b, a, args.count, args.size)
        score = ab[0] + ba[0]
        print(f"{off:>10} {off * 1587:>8} │ {ab[0]:>7} {ab[1]:>4} {ab[2]:>5.0f} "
              f"{ab[3]:>6.0f} │ {ba[0]:>7} {ba[1]:>4} {ba[2]:>5.0f} {ba[3]:>6.0f}")
        if score > best_score:
            best, best_score = off, score
    print("─" * 78)
    print(f"best FREQOFF for node B: {best} ({best and best * 1587} Hz) — "
          f"{best_score} of {2 * args.count} frames bit-perfect")
    if args.apply and best is not None:
        st, msg = await b.send_command(
            CMD_FREQOFF, bytes([best & 0xFF, 1]), timeout=3.0)
        print(f"applied: {_text(msg)}" if st == ST_OK else f"apply failed: {_text(msg)}")
    await a.close()
    await b.close()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("--node-a", required=True)
    p.add_argument("--node-b", required=True)
    p.add_argument("--start", type=int, default=-40)
    p.add_argument("--stop", type=int, default=40)
    p.add_argument("--step", type=int, default=8)
    p.add_argument("--count", type=int, default=6, help="frames per direction per step")
    p.add_argument("--size", type=int, default=229, help="payload bytes (protocol uses 229)")
    p.add_argument("--apply", action="store_true",
                   help="persist the winning correction on node B (freqoff.txt)")
    args = p.parse_args()
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
