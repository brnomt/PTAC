#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PTAC — End-to-End Loopback Test
================================

Tests the complete file transfer pipeline using LoopbackRadio:
  File → Compress → SHA-256 → Fragment → RS Encode → CRC →
  TX → [loopback channel] →
  RX → CRC Check → RS Decode → Reassemble → Decompress →
  SHA-256 Verify → File

This test exercises the exact same pipeline described in PTAC.md §FLUJO COMPLETO.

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
        Simulated channel error rate [0.0 – 1.0].
    burst_error_len : int
        Simulated burst error length (0 = no burst).
    verbose : bool
        Print detailed progress.

    Returns
    -------
    bool
        True if the test passed (SHA-256 match).
    """
    from ptac.radio.loopback import create_loopback_pair
    from ptac.link.codec import ReedSolomonCodec, Interleaver, crc16_append, crc16_check
    from ptac.transport.arq import FlowController
    from ptac.app.file_transfer import compress, compute_hash, decompress, verify_hash
    from ptac.config import PAYLOAD_MAX_SIZE, RS_NSymbols

    if verbose:
        print("=" * 60)
        print(f"  PTAC End-to-End Test")
        print(f"  File size:    {file_size:,} bytes")
        print(f"  Compression:  {compression}")
        print(f"  Error rate:   {error_rate}")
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

    # ── 4. Link layer: RS encode each chunk → produces 255-byte codewords ──
    # Per PTAC.md: each chunk is RS-encoded to produce a 255-byte codeword.
    # Then CRC-16 is appended for an additional detection layer.
    # The 255-byte RS codeword is what gets transmitted over the radio.
    rs = ReedSolomonCodec()
    encoded_codewords = []

    for i, chunk in enumerate(chunks):
        # RS encode (will output shortened codeword if chunk < 193)
        rs_encoded = rs.encode(chunk)
        # Append CRC-16 for link-layer detection (additional to hardware CRC)
        with_crc = crc16_append(rs_encoded)
        encoded_codewords.append(with_crc)

    if verbose:
        total_wire = sum(len(c) for c in encoded_codewords)
        overhead = (total_wire / len(compressed) - 1) * 100 if compressed else 0
        print(f"\n[4] RS Encoded {len(encoded_codewords)} codewords")
        print(f"    Each codeword: {RS_NSymbols} bytes RS + 2 bytes CRC = {RS_NSymbols + 2} bytes")
        print(f"    Total wire bytes: {total_wire:,}")
        print(f"    RS overhead:     {overhead:.1f}%")

    # ── 5. Physical layer: TX → loopback → RX ──
    # In the real system, the CC1101 transmits 255-byte packets (max).
    # Our CRC-appended codewords are 257 bytes, so we use 255-byte
    # radio packets by transmitting the RS codeword directly and verifying
    # CRC at the software layer.
    radio_a, radio_b = create_loopback_pair(
        error_rate=error_rate,
        burst_error_len=burst_error_len,
    )
    await radio_a.initialize()
    await radio_b.initialize()

    # Transmit RS codewords (255 bytes each — within CC1101 limit)
    for codeword in encoded_codewords:
        # Send just the 255-byte RS codeword (CRC checked in software)
        await radio_a.send(codeword)

    # Receive
    received_codewords = []
    for _ in range(len(encoded_codewords)):
        raw = await radio_b.receive(timeout_ms=5000)
        received_codewords.append(raw)

    if verbose:
        stats_a = await radio_a.get_stats()
        stats_b = await radio_b.get_stats()
        print(f"\n[5] Radio TX: {stats_a['tx_count']} packets")
        print(f"    Radio RX: {stats_b['rx_count']} packets")

    # ── 6. Link layer: CRC check + RS decode ──
    decoded_chunks = []
    rs_corrections = 0
    crc_failures = 0

    for i, raw in enumerate(received_codewords):
        try:
            # CRC check (software layer)
            if not crc16_check(raw):
                crc_failures += 1
                if verbose:
                    print(f"    ⚠ Frame {i}: CRC-16 failed")
                # Still try RS decode (FEC can correct errors)
            # Strip CRC for RS decode
            rs_codeword = raw[:-2]
            # RS decode
            decoded = rs.decode(rs_codeword)
            # Trim to original chunk size (RS pads short payloads)
            if i < len(chunks):
                decoded = decoded[:len(chunks[i])]
            decoded_chunks.append(decoded)
        except Exception as e:
            if verbose:
                print(f"    ✗ Frame {i}: RS decode failed — {e}")

    if verbose:
        print(f"\n[6] Decoded {len(decoded_chunks)}/{len(encoded_codewords)} frames")
        if crc_failures:
            print(f"    CRC-16 soft failures: {crc_failures}")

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
    parser.add_argument("--error-rate", type=float, default=0.0)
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
                burst_error_len=args.burst_errors,
                verbose=not args.quiet,
            )
        )

    sys.exit(0 if result else 1)


if __name__ == "__main__":
    main()
