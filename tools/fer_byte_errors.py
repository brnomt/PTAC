#!/usr/bin/env python3
"""Link-layer FER under random byte errors — reproducible simulation.

Runs the real ``LinkFrame.encode_for_tx`` / ``decode_from_rx`` pipeline on a
full-size frame, corrupts every wire byte independently with probability p
(a random non-zero XOR), and reports the fraction of frames that are not
delivered intact.  Seeded, so a given (seed, frames) reproduces exactly.

    python tools/fer_byte_errors.py [--frames 1500] [--seed 1]

This is a software simulation of the link layer only: no RF, no ARQ.
"""

import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ptac.config import RS_NDATA, FrameType  # noqa: E402
from ptac.link.codec import LinkFrame  # noqa: E402


def fer(p: float, frames: int, rng: random.Random) -> float:
    payload = bytes(rng.randrange(256) for _ in range(RS_NDATA - 2))
    wire = LinkFrame(FrameType.DATA, 0, b"").encode_for_tx(payload)
    lost = 0
    for _ in range(frames):
        b = bytearray(wire)
        for i in range(len(b)):
            if rng.random() < p:
                b[i] ^= rng.randint(1, 255)
        try:
            ok = LinkFrame.decode_from_rx(bytes(b))[1] == payload
        except Exception:  # noqa: BLE001 — any rejection is a lost frame
            ok = False
        lost += not ok
    return lost / frames


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--frames", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    n = len(LinkFrame(FrameType.DATA, 0, b"").encode_for_tx(bytes(RS_NDATA - 2)))
    print(f"frame = {n} B, frames/point = {args.frames}, seed = {args.seed}")
    print("p(byte error)  mean errors/frame  FER")
    for p in (0.01, 0.03, 0.05, 0.08, 0.10):
        print(f"{p:>12.2f}  {p * n:>17.1f}  {fer(p, args.frames, rng):6.1%}")


if __name__ == "__main__":
    main()
