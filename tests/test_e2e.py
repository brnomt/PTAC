#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PTAC — End-to-End Loopback Test
================================

Tests the complete file transfer pipeline using LoopbackRadio:
  File → Compress → SHA-256 → Fragment → CRC(in-block) → RS Encode →
  Interleave → TX → [loopback channel] →
  RX → Deinterleave → RS Decode (corrects) → CRC Check → Reassemble →
  Decompress → SHA-256 Verify → File

This test exercises the exact same link-layer pipeline described in
PTAC.md §FLUJO COMPLETO, using the real ``LinkFrame.encode_for_tx`` /
``decode_from_rx`` (post BUG-01: RS corrects BEFORE the CRC validates).

Run with: python3 tests/test_e2e.py
"""

import asyncio
import hashlib
import os
import sys
import tempfile
import time

# Ensure project root is on path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


async def run_e2e_test(
    file_size: int = 5000,
    compression: str = "lz4",
    error_rate: float = 0.0,
    burst_error_len: int = 0,
    ber: float = 0.0,
    verbose: bool = True,
) -> bool:
    """Run a complete end-to-end loopback test.

    Parameters
    ----------
    file_size : int
        Size of the test file in bytes.
    compression : str
        "lz4" or "none".
    error_rate : float
        Packet corruption rate [0.0 – 1.0] — probability of corrupting
        one byte (or burst) per packet.  NOT a bit error rate (BUG-25).
    burst_error_len : int
        Simulated burst error length (0 = no burst).
    ber : float
        True bit error rate [0.0 – 1.0]: each received bit is flipped
        independently with this probability.
    verbose : bool
        Print detailed progress.

    Returns
    -------
    bool
        True if the test passed (SHA-256 match).
    """
    from ptac.radio.loopback import create_loopback_pair
    from ptac.link.codec import LinkFrame
    from ptac.transport.arq import FlowController
    from ptac.app.file_transfer import compress, compute_hash, decompress, verify_hash
    from ptac.config import FrameType, MAX_PACKET_SIZE, PAYLOAD_MAX_SIZE

    if verbose:
        print("=" * 60)
        print(f"  PTAC End-to-End Test")
        print(f"  File size:    {file_size:,} bytes")
        print(f"  Compression:  {compression}")
        print(f"  Packet corruption rate: {error_rate}")
        print(f"  Bit error rate (BER):   {ber}")
        print(f"  Burst errors: {burst_error_len}")
        print("=" * 60)

    # ── 1. Create test file ──
    content = os.urandom(file_size)
    original_hash = hashlib.sha256(content).hexdigest()

    if verbose:
        print(f"\n[1] Test data: {file_size} bytes")
        print(f"    SHA-256: {original_hash[:32]}…")

    # ── 2. Application layer: compress + hash ──
    start = time.time()
    if compression == "lz4":
        try:
            compressed = compress(content)
        except Exception:
            compressed = content
    else:
        compressed = content

    file_hash = compute_hash(content)

    if verbose:
        ratio = len(compressed) / len(content) * 100 if content else 0
        print(f"\n[2] Compressed: {len(content)} → {len(compressed)} bytes ({ratio:.1f}%)")

    # ── 3. Transport layer: fragment ──
    fc = FlowController()
    chunks = fc.fragment(compressed, max_payload=PAYLOAD_MAX_SIZE)

    if verbose:
        print(f"\n[3] Fragmented into {len(chunks)} chunks (≤{PAYLOAD_MAX_SIZE} B each)")

    # ── 4. Link layer: CRC(in-block) → RS(240,178) → interleave → envelope ──
    # Post BUG-01 pipeline: the CRC-16 rides INSIDE the FEC block so that on
    # reception Reed-Solomon repairs channel errors BEFORE the CRC validates.
    wire_packets = []

    for i, chunk in enumerate(chunks):
        frame = LinkFrame(frame_type=FrameType.DATA, seq=i & 0xFFFF, payload=b"")
        wire_packets.append(frame.encode_for_tx(chunk))

    if verbose:
        total_wire = sum(len(p) for p in wire_packets)
        overhead = (total_wire / len(compressed) - 1) * 100 if compressed else 0
        print(f"\n[4] Encoded {len(wire_packets)} FEC-protected packets")
        print(f"    Max wire packet: {max(len(p) for p in wire_packets)} bytes"
              f" (CC1101 limit: {MAX_PACKET_SIZE})")
        print(f"    Total wire bytes: {total_wire:,}")
        print(f"    Link overhead:    {overhead:.1f}%")

    # ── 5. Physical layer: TX → loopback → RX ──
    radio_a, radio_b = create_loopback_pair(
        error_rate=error_rate,
        burst_error_len=burst_error_len,
        ber=ber,
    )
    await radio_a.initialize()
    await radio_b.initialize()

    for packet in wire_packets:
        await radio_a.send(packet)

    # Receive
    received_packets = []
    for _ in range(len(wire_packets)):
        raw = await radio_b.receive(timeout_ms=5000)
        received_packets.append(raw)

    if verbose:
        stats_a = await radio_a.get_stats()
        stats_b = await radio_b.get_stats()
        print(f"\n[5] Radio TX: {stats_a['tx_count']} packets")
        print(f"    Radio RX: {stats_b['rx_count']} packets")

    # ── 6. Link layer: deinterleave → RS decode (corrects) → CRC validates ──
    decoded_chunks = []
    frames_lost = 0

    for i, raw in enumerate(received_packets):
        try:
            _, clean_payload = LinkFrame.decode_from_rx(raw)
            decoded_chunks.append(clean_payload)
        except Exception as e:
            frames_lost += 1
            if verbose:
                print(f"    ✗ Frame {i}: unrecoverable ({type(e).__name__}) — "
                      f"in production the ARQ layer retransmits it")

    if verbose:
        print(f"\n[6] Decoded {len(decoded_chunks)}/{len(wire_packets)} frames")
        if frames_lost:
            print(f"    Frames lost beyond FEC capacity: {frames_lost}")

    # ── 7. Transport layer: reassemble ──
    reassembled = b"".join(decoded_chunks)

    if verbose:
        print(f"\n[7] Reassembled: {len(reassembled)} bytes")

    # ── 8. Application layer: decompress + verify ──
    if compression == "lz4":
        try:
            decompressed = decompress(reassembled)
        except Exception:
            decompressed = reassembled
    else:
        decompressed = reassembled

    received_hash = hashlib.sha256(decompressed).hexdigest()
    hash_match = received_hash == original_hash

    elapsed = time.time() - start
    throughput = (len(content) * 8) / elapsed if elapsed > 0 else 0

    if verbose:
        print(f"\n[8] Decompressed: {len(decompressed)} bytes")
        print(f"    SHA-256 original: {original_hash[:32]}…")
        print(f"    SHA-256 received: {received_hash[:32]}…")
        print(f"    Match: {'✓ YES' if hash_match else '✗ NO'}")
        print(f"\n    Duration:   {elapsed:.3f}s")
        print(f"    Throughput: {throughput / 1000:.1f} kbps")

    # Cleanup
    await radio_a.close()
    await radio_b.close()

    if verbose:
        print("\n" + "=" * 60)
        if hash_match:
            print("  ✅ END-TO-END TEST PASSED — File integrity verified!")
        else:
            print("  ❌ END-TO-END TEST FAILED — SHA-256 mismatch!")
        print("=" * 60)

    return hash_match


async def run_test_suite():
    """Run multiple E2E tests with different configurations."""
    results = []

    configs = [
        {"file_size": 500, "compression": "lz4", "error_rate": 0.0, "label": "Small file, clean channel"},
        {"file_size": 5000, "compression": "lz4", "error_rate": 0.0, "label": "Medium file, LZ4, clean"},
        {"file_size": 5000, "compression": "none", "error_rate": 0.0, "label": "Medium file, no compression"},
        {"file_size": 10000, "compression": "lz4", "error_rate": 0.0, "label": "10 KB file, LZ4, clean"},
        {"file_size": 50000, "compression": "lz4", "error_rate": 0.0, "label": "50 KB file, LZ4, clean"},
        # BUG-01 regression: FEC must repair a noisy channel WITHOUT ARQ.
        # BUG-25: honest labels — error_rate is a *packet* corruption rate,
        # not a BER; the old "1% BER" case was really BER ≈ 5×10⁻⁶.
        {"file_size": 5000, "compression": "lz4", "error_rate": 0.05, "label": "5 KB, 5% packet corruption — FEC repairs"},
        {"file_size": 5000, "compression": "lz4", "ber": 0.001, "label": "5 KB, true BER 1e-3 — FEC repairs"},
        {"file_size": 5000, "compression": "lz4", "ber": 0.003, "label": "5 KB, true BER 3e-3 (harsh) — FEC repairs"},
        {"file_size": 5000, "compression": "lz4", "error_rate": 0.0, "burst_error_len": 20, "label": "5 KB, 20 B bursts — interleaver"},
    ]

    print("\n" + "=" * 60)
    print("  PTAC End-to-End Test Suite")
    print("=" * 60)

    for cfg in configs:
        label = cfg.pop("label")
        print(f"\n  ── {label} ──")
        try:
            passed = await run_e2e_test(**cfg, verbose=False)
            status = "✅ PASS" if passed else "❌ FAIL"
            results.append((label, passed))
            print(f"  {status}")
        except Exception as e:
            results.append((label, False))
            print(f"  ❌ ERROR: {e}")

    print("\n" + "=" * 60)
    print("  Summary")
    print("=" * 60)
    passed_count = sum(1 for _, p in results if p)
    for label, passed in results:
        print(f"  {'✅' if passed else '❌'} {label}")
    print(f"\n  {passed_count}/{len(results)} tests passed")
    print("=" * 60)

    return all(p for _, p in results)


def main():
    """Run the E2E test suite."""
    import argparse

    parser = argparse.ArgumentParser(description="PTAC End-to-End Test")
    parser.add_argument("--size", type=int, default=5000, help="Test file size")
    parser.add_argument("--compression", choices=["lz4", "none"], default="lz4")
    parser.add_argument("--error-rate", type=float, default=0.0,
                        help="Packet corruption rate [0-1] (NOT a BER)")
    parser.add_argument("--ber", type=float, default=0.0,
                        help="True bit error rate [0-1] — flips each bit independently")
    parser.add_argument("--burst-errors", type=int, default=0)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--suite", action="store_true", help="Run full test suite")
    args = parser.parse_args()

    if args.suite:
        result = asyncio.run(run_test_suite())
    else:
        result = asyncio.run(
            run_e2e_test(
                file_size=args.size,
                compression=args.compression,
                error_rate=args.error_rate,
                ber=args.ber,
                burst_error_len=args.burst_errors,
                verbose=not args.quiet,
            )
        )

    sys.exit(0 if result else 1)


if __name__ == "__main__":
    main()
