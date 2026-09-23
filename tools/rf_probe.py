#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Raw RF probe — CMD_TX / CMD_RX straight at the Pico, no ARQ, no link codec.

Answers the question BUG-40 took days to answer: is the RF link dead, or is
the protocol stack on top of it?  Run one node in each mode:

    python3 tools/rf_probe.py rx            # node A: listen and print packets
    python3 tools/rf_probe.py tx            # node B: send a counter every 1 s

It prints the firmware version first, because a node still running 0.3.2
answers CMD_RX (now 0x13) with "unknown command: 19" and looks exactly like a
dead antenna.  On every RX timeout it also prints RSSI, so a silent link and a
noisy one are distinguishable.
"""

import argparse
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ptac.radio.cc1101 import (  # noqa: E402
    ST_CRCFAIL,
    CMD_INIT,
    CMD_RXINFO,
    CMD_RSSI,
    CMD_RX,
    CMD_TX,
    CMD_VER,
    ST_OK,
    ST_TIMEOUT,
    PicoSerialTransport,
)

EXPECTED_FW = "0.4.1"


def log(msg: str) -> None:
    """Wall-clock stamped line — the two nodes' logs have to be cross-readable
    to tell "my TX stopped radiating" from "your RX stopped hearing"."""
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def _text(payload: bytes) -> str:
    return payload.decode("utf-8", errors="replace")


async def _rssi(t) -> str:
    try:
        status, payload = await t.send_command(CMD_RSSI, timeout=3.0)
        return _text(payload) if status == ST_OK else f"RSSI err: {_text(payload)}"
    except Exception as exc:
        return f"RSSI unavailable: {exc}"


async def _rxinfo(t) -> str:
    """Quality of the last packet: LQI and carrier offset, not just power."""
    try:
        status, payload = await t.send_command(CMD_RXINFO, timeout=3.0)
        return _text(payload) if status == ST_OK else ""
    except Exception:
        return ""


async def _rx_loop(t, args, stats) -> None:
    """Listen back-to-back, classifying every outcome."""
    n = 0
    while args.count == 0 or n < args.count:
        n += 1
        window = int(args.interval * 1000) or 1000
        status, payload = await t.send_command(
            CMD_RX, window.to_bytes(2, "little"), timeout=window / 1000.0 + 2.5
        )
        if status == ST_OK:
            stats["ok"] += 1
            stats["sizes"].add(len(payload))
            log(f"[rx {n:4d}] {len(payload)} bytes OK   {await _rxinfo(t)}")
        elif status == ST_CRCFAIL:
            stats["crc"] += 1
            log(f"[rx {n:4d}] {len(payload)} bytes CRC {await _rxinfo(t)}")
        elif status == ST_TIMEOUT:
            stats["silent"] += 1
        else:
            stats["err"] += 1
            log(f"[rx {n:4d}] ERR {_text(payload)}")


async def _tx_loop(t, args, stats) -> None:
    n = 0
    sizes = [max(13, min(255, int(s))) for s in args.size.split(",")]
    while args.count == 0 or n < args.count:
        n += 1
        size = sizes[(n - 1) % len(sizes)]
        if args.mix and n % 2 == 0:
            data = b"PROBE %04d RD" % n + os.urandom(max(0, size - 13))
        else:
            data = (b"PROBE %04d A5" % n).ljust(size, b"\xa5")
        status, _ = await t.send_command(CMD_TX, data, timeout=5.0)
        stats["sent"] += 1
        if status != ST_OK:
            stats["tx_err"] += 1
        await asyncio.sleep(args.interval)


async def run_both(args) -> int:
    """Drive both nodes from one host: no human coordination, no clock skew.

    The receiver is armed before the transmitter starts, and every outcome is
    classified, so one command measures one direction end to end.  Swap
    --tx-port and --rx-port to measure the other.
    """
    tx = PicoSerialTransport(port=args.tx_port)
    rx = PicoSerialTransport(port=args.rx_port)
    for name, t in (("tx", tx), ("rx", rx)):
        await t.connect()
        status, payload = await t.send_command(CMD_VER, timeout=3.0)
        version = _text(payload)
        log(f"[{name} ] {t._port} version={version!r}")
        if status != ST_OK or EXPECTED_FW not in version:
            print(f"[!!!] {name} node is not on firmware {EXPECTED_FW}")
        status, payload = await t.send_command(CMD_INIT, timeout=5.0)
        log(f"[{name} ] init status={status} {_text(payload)}")
        if status != ST_OK:
            return 1

    stats = {"sent": 0, "tx_err": 0, "ok": 0, "crc": 0, "silent": 0, "err": 0,
             "sizes": set()}
    rx_task = asyncio.create_task(_rx_loop(rx, args, stats))
    await asyncio.sleep(0.2)  # arm the receiver first
    await _tx_loop(tx, args, stats)
    await asyncio.sleep(args.interval + 0.5)
    rx_task.cancel()
    try:
        await rx_task
    except asyncio.CancelledError:
        pass

    heard = stats["ok"] + stats["crc"]
    print("\n" + "─" * 58)
    print(f"  TX {args.tx_port} → RX {args.rx_port}   sizes={args.size}")
    print(f"  sent            {stats['sent']:4d}   (tx errors {stats['tx_err']})")
    print(f"  received clean  {stats['ok']:4d}   sizes={sorted(stats['sizes'])}")
    print(f"  bad CRC (→FEC)  {stats['crc']:4d}")
    print(f"  no sync         {stats['silent']:4d}")
    if heard:
        print(f"  of the frames that reached the demodulator, "
              f"{100 * stats['ok'] / heard:.0f}% were bit-perfect")
    print("─" * 58)
    await tx.close()
    await rx.close()
    return 0


async def run(args) -> int:
    t = PicoSerialTransport(port=args.port) if args.port else PicoSerialTransport()
    await t.connect()

    status, payload = await t.send_command(CMD_VER, timeout=3.0)
    version = _text(payload)
    log(f"[fw ] version={version!r}")
    if status != ST_OK or EXPECTED_FW not in version:
        log(
            f"[!!!] expected firmware {EXPECTED_FW}. An older build does not know "
            f"CMD_RX=0x13 and will never listen — reflash with firmware/flash.sh."
        )

    status, payload = await t.send_command(CMD_INIT, timeout=5.0)
    log(f"[init] status={status} {_text(payload)}")
    if status != ST_OK:
        return 1
    log(f"[rssi] idle {await _rssi(t)}")

    n = 0
    sizes = [max(13, min(255, int(s))) for s in args.size.split(",")]
    while args.count == 0 or n < args.count:
        n += 1
        if args.mode == "tx":
            # Ramp the payload size: 10-byte packets fit the 64-byte FIFO in one
            # shot, anything past it exercises the streaming refill / RX drain
            # paths — which is where the real protocol (149-229 B) lives.
            size = sizes[(n - 1) % len(sizes)]
            if args.mix and n % 2 == 0:
                # Random padding stands in for the real protocol's RS-coded,
                # near-random bytes.  0xA5 is an alternating pattern that
                # flatters clock recovery, so a link that only carries 0xA5 is
                # a link that depends on the data pattern — which is what data
                # whitening (PKTCTRL0 bit 6, currently off) exists to fix.
                data = b"PROBE %04d RD" % n + os.urandom(max(0, size - 13))
            else:
                data = (b"PROBE %04d A5" % n).ljust(size, b"\xa5")
            status, payload = await t.send_command(CMD_TX, data, timeout=5.0)
            log(f"[tx {n:4d}] status={status} {_text(payload)} size={len(data)} "
                f"pad={'rand' if (args.mix and n % 2 == 0) else 'a5'}")
            await asyncio.sleep(args.interval)
        else:
            window = int(args.interval * 1000) or 1000
            status, payload = await t.send_command(
                CMD_RX, window.to_bytes(2, "little"), timeout=window / 1000.0 + 2.5
            )
            if status == ST_OK:
                head = bytes(payload[:13])
                log(f"[rx {n:4d}] {len(payload)} bytes {head!r}…  {await _rssi(t)}")
            elif status == ST_CRCFAIL:
                # Bad radio CRC, payload kept: the real stack feeds these to
                # RS(240,178).  Counting them separately shows how much of the
                # loss the FEC actually gets a shot at.
                head = bytes(payload[:13])
                log(f"[rx {n:4d}] CRC fail, {len(payload)} bytes kept for FEC "
                    f"{head!r}…  {await _rssi(t)}")
            elif status == ST_TIMEOUT:
                # The firmware answers ST_TIMEOUT both for "no sync word" and
                # for loss-class decode failures (CRC / FIFO overflow /
                # truncation, BUG-37), and only the text tells them apart:
                # no sync = the transmitter put garbage on the air, a decode
                # failure = sync was fine and the RX drain path is at fault.
                log(f"[rx {n:4d}] {_text(payload)} — {await _rssi(t)}")
            else:
                log(f"[rx {n:4d}] ERR {_text(payload)}")
    await t.close()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("mode", choices=("tx", "rx", "both"))
    p.add_argument("--port", help="serial port (default: auto-detect)")
    p.add_argument("--tx-port", help="both: port of the transmitting node")
    p.add_argument("--rx-port", help="both: port of the receiving node")
    p.add_argument("--interval", type=float, default=1.0,
                   help="tx: seconds between packets; rx: listen window (s)")
    p.add_argument("--count", type=int, default=0, help="stop after N iterations (0 = forever)")
    p.add_argument("--mix", action="store_true",
                   help="tx: alternate 0xA5 padding with random padding, so a "
                        "data-pattern-dependent link shows up as every other "
                        "packet arriving")
    p.add_argument("--size", default="10",
                   help="tx: payload size(s) in bytes, comma-separated to ramp "
                        "(e.g. 10,60,120,180,240). 64 B is the FIFO boundary.")
    args = p.parse_args()
    if args.mode == "both" and not (args.tx_port and args.rx_port):
        p.error("both needs --tx-port and --rx-port")
    try:
        return asyncio.run(run_both(args) if args.mode == "both" else run(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"[!!!] {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
