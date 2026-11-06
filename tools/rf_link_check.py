#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Link check for two PTAC nodes on this host: frames bit-perfect / CRC-bad / lost
in each direction, with RSSI-independent counts. No ARQ, no codec.

    python3 tools/rf_link_check.py --node-a /dev/ttyACM0 --node-b /dev/ttyACM1

Healthy bench (2026-11-06, FSCTRL1=0x0C): 100/100 in both directions.
Below ~95/100, see docs/engineering/rf_recalibration.md.
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from freq_calibrate import measure  # noqa: E402  (same dir; fixed for the 0x80 flag)
from ptac.radio.cc1101 import CMD_INIT, CMD_VER, ST_OK, PicoSerialTransport  # noqa: E402


async def run(args) -> int:
    nodes = {}
    for name, port in (("A", args.node_a), ("B", args.node_b)):
        t = PicoSerialTransport(port=port)
        await t.connect()
        _, ver = await t.send_command(CMD_VER, timeout=3.0)
        st, _ = await t.send_command(CMD_INIT, timeout=5.0)
        print(f"node {name}: {port} fw={ver.decode(errors='replace')} init={'ok' if st == ST_OK else 'FAIL'}")
        nodes[name] = t
    worst = args.count
    for src, dst in (("A", "B"), ("B", "A")):
        clean, bad, lqi, foff = await measure(nodes[src], nodes[dst], args.count, args.size)
        lost = args.count - clean - bad
        worst = min(worst, clean)
        print(f"{src}->{dst}: clean={clean} crc_bad={bad} lost={lost} lqi={lqi:.0f} freqest={foff:+.1f}")
    for t in nodes.values():
        await t.close()
    return 0 if worst >= 0.95 * args.count else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("--node-a", required=True)
    p.add_argument("--node-b", required=True)
    p.add_argument("--count", type=int, default=100)
    p.add_argument("--size", type=int, default=229)
    raise SystemExit(asyncio.run(run(p.parse_args())))
