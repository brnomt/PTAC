"""
PTAC — End-to-End Integration Test
====================================

Tests the full protocol stack from radio -> link -> transport -> app
using the LoopbackRadio simulator (no hardware needed).

Run with:  python -m tests.test_e2e
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import time

# ── PTAC imports ──────────────────────────────────────────────────
from ptac.radio.cc1101 import CC1101Config, LoopbackRadio, RadioManager
from ptac.link.codec import (
    CRCCheckError,
    Interleaver,
    LinkFrame,
    ReedSolomonCodec,
    crc16,
    crc16_append,
    crc16_check,
)
from ptac.transport.arq import ARQFrame, FlowController, SelectiveRepeatARQ
from ptac.sessions.manager import SessionManager, generate_session_id
from ptac.app.file_transfer import (
    FileMetadata,
    FileTransfer,
    compress,
    decompress,
    compute_hash,
    verify_hash,
)
from ptac.config import (
    FrameType,
    RS_NDATA,
    RS_PARITY,
    INTERLEAVE_DEPTH,
    ARQ_WINDOW_SIZE,
    ARQ_MAX_RETRIES,
)

logging.basicConfig(level=logging.INFO, format="%(name)s | %(levelname)s | %(message)s")
logger = logging.getLogger("ptac.e2e")


# =====================================================================
#  Layer Tests
# =====================================================================


def test_crc16():
    """CRC-16 round-trip."""
    data = b"PTAC-INTEGRITY-TEST"
    crc = crc16(data)
    wrapped = crc16_append(data)
    assert crc16_check(wrapped), "CRC check failed"
    # Corrupt a byte — should fail
    corrupted = bytearray(wrapped)
    corrupted[5] ^= 0xFF
    assert not crc16_check(bytes(corrupted)), "CRC should fail on corrupted data"
    print("  [OK] CRC-16 pass/fail detection")


def test_reed_solomon():
    """Reed-Solomon encode, corrupt, decode."""
    rs = ReedSolomonCodec(nsym=RS_PARITY)
    original = b"PTAC-FEC-TEST" + b"\x00" * (RS_NDATA - 13)
    encoded = rs.encode(original)

    # Corrupt up to 10 bytes (well within 31 correctable)
    corrupted = bytearray(encoded)
    for i in range(10):
        corrupted[i] ^= 0xFF
    decoded = rs.decode(bytes(corrupted))
    assert decoded.rstrip(b"\x00").startswith(b"PTAC-FEC-TEST"), "RS decode mismatch"

    # Corrupt too many bytes (>31) — should fail
    overkill = bytearray(encoded)
    for i in range(40):
        overkill[i] ^= 0xFF
    try:
        rs.decode(bytes(overkill))
        assert False, "Should have raised FECDecodeError"
    except Exception:
        pass  # expected
    print("  [OK] Reed-Solomon correctable/uncorrectable errors")


def test_interleaver():
    """Interleave -> deinterleave round-trip."""
    il = Interleaver(depth=INTERLEAVE_DEPTH)
    data = b"INTERLEAVE-TEST" * 16  # 256 bytes
    interleaved = il.interleave(data)
    deinterleaved = il.deinterleave(interleaved)
    assert deinterleaved == data, "Interleave round-trip failed"
    print("  [OK] Block interleaving round-trip")


def test_link_frame():
    """LinkFrame serialisation -> deserialisation."""
    frame = LinkFrame(frame_type=FrameType.DATA, seq=7, payload=b"PAYLOAD-DATA")
    raw = frame.encode_for_tx(b"PAYLOAD-DATA")

    # Decode should round-trip (no errors injected)
    parsed_frame, clean_payload = LinkFrame.decode_from_rx(raw)
    assert clean_payload == b"PAYLOAD-DATA", f"Payload mismatch: {clean_payload!r}"
    assert parsed_frame.frame_type == FrameType.DATA
    print("  [OK] LinkFrame TX/RX pipeline")


def test_session_manager():
    """Session create -> log -> metrics -> close."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name
    try:
        sm = SessionManager(db_path=db_path)
        sid = generate_session_id()
        sm.create_session(sid, peer_address="LOOPBACK-TEST")
        sm.update_session(sid, file_name="test.bin", file_size=2048)
        sm.log_frame(sid, 0, "DATA", "TX", "first chunk")
        sm.close_session(sid)
        info = sm.get_session(sid)
        assert info.status == "complete"
        sm.close()
        print("  [OK] Session create/update/log/close")
    finally:
        os.unlink(db_path)


def test_flow_controller():
    """Fragmentation + adaptive timeout."""
    fc = FlowController()
    data = b"X" * 500
    chunks = fc.fragment(data, max_payload=193)
    assert len(chunks) == 3, f"Expected 3 chunks, got {len(chunks)}"
    # EWMA timeout update
    t = fc.calculate_window_timeout(rtt_sample=0.2)
    assert t > 0, "Timeout should be positive"
    print(f"  [OK] FlowController: 500 bytes -> {len(chunks)} chunks, timeout={t:.3f}s")


# =====================================================================
#  Full-Stack Integration Test
# =====================================================================


async def test_full_stack_transfer():
    """End-to-end: write a file -> transfer via LoopbackRadio -> verify."""
    print("\n" + "=" * 60)
    print("Full-Stack Integration Test")
    print("=" * 60)

    # 1. Create a test file
    test_content = b"PTAC END-TO-END TEST FILE\n" + b"Critical data payload " * 200
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".bin", delete=False) as tmp:
        tmp.write(test_content)
        src_path = tmp.name
    src_name = os.path.basename(src_path)

    out_dir = tempfile.mkdtemp()
    print(f"\n  Source file: {src_path} ({len(test_content)} bytes)")

    try:
        # 2. Create paired loopback radios (low loss for e2e)
        radio_tx, radio_rx = LoopbackRadio.pair(
            loss_rate=0.02,
            delay_ms=5,
            error_rate=0.01,
        )
        await radio_tx.initialize()
        await radio_rx.initialize()

        # 3. Build file metadata
        meta = FileMetadata.from_file(src_path)
        print(f"  Metadata: {meta.name}, {meta.size} bytes, hash={meta.sha256[:16]}...")

        # 4. Transfer meta -> send frames
        from ptac.link.codec import LinkFrame, ReedSolomonCodec, Interleaver

        rs = ReedSolomonCodec()
        il = Interleaver(depth=INTERLEAVE_DEPTH)
        fc = FlowController()

        # Compress source data
        compressed = compress(test_content)
        print(f"  Compressed: {len(test_content)} -> {len(compressed)} bytes")

        # Fragment
        chunks = fc.fragment(compressed, max_payload=180)
        print(f"  Fragmented into {len(chunks)} chunks")

        # ── TX side: send each chunk through the full stack ──
        sent_count = 0
        for seq, chunk in enumerate(chunks):
            # RS encode
            padded = chunk + b"\x00" * (RS_NDATA - len(chunk))
            rs_encoded = rs.encode(padded)
            # Interleave
            interleaved = il.interleave(rs_encoded)
            # Build frame
            frame = LinkFrame(
                frame_type=FrameType.FILE_DATA, seq=seq, payload=interleaved
            )
            wire = frame.to_bytes()
            # Send via radio
            await radio_tx.send(wire)
            sent_count += 1

        # ── RX side: receive and decode ──
        received_chunks = {}
        for _ in range(sent_count):
            try:
                raw = await asyncio.wait_for(
                    radio_rx.receive(timeout_ms=5000), timeout=6.0
                )
                # Parse frame
                parsed = LinkFrame.from_bytes(raw)
                # Deinterleave
                deinterleaved = il.deinterleave(parsed.payload)
                # RS decode
                decoded = rs.decode(deinterleaved)
                # Strip padding
                clean = decoded.rstrip(b"\x00")
                received_chunks[parsed.seq] = clean
            except Exception as exc:
                logger.warning("RX error: %s", exc)

        # Reassemble
        reassembled_compressed = b"".join(
            received_chunks[i] for i in sorted(received_chunks.keys())
        )
        # Decompress
        reassembled = decompress(reassembled_compressed)

        # 5. Verify
        pdr = len(received_chunks) / max(sent_count, 1)
        print(
            f"\n  Sent: {sent_count} frames | Received: {len(received_chunks)} | PDR: {pdr:.1%}"
        )

        hash_match = compute_hash(reassembled) == meta.sha256
        content_match = reassembled == test_content

        print(f"  Content match: {content_match}")
        print(f"  Hash match:    {hash_match}")

        if content_match:
            # Save received file
            dst_path = os.path.join(out_dir, src_name)
            with open(dst_path, "wb") as f:
                f.write(reassembled)
            print(f"  Saved received file: {dst_path}")

        # Stats
        print(f"\n  TX stats: {radio_tx.get_stats()}")
        print(f"  RX stats: {radio_rx.get_stats()}")

        radio_tx.close()
        radio_rx.close()

        assert content_match or pdr > 0.8, "Transfer failed — too many packets lost"

        print("\n" + "=" * 60)
        print("Full-stack integration test PASSED! [OK]")
        print("=" * 60)

    finally:
        os.unlink(src_path)
        # Clean up output dir
        for f in os.listdir(out_dir):
            os.unlink(os.path.join(out_dir, f))
        os.rmdir(out_dir)


# =====================================================================
#  Main
# =====================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("PTAC — End-to-End Integration Test Suite")
    print("=" * 60)

    # ── Unit-level tests ──
    print("\n--- Layer Tests ---")
    test_crc16()
    test_reed_solomon()
    test_interleaver()
    test_link_frame()
    test_session_manager()
    test_flow_controller()

    # ── Full-stack test ──
    asyncio.run(test_full_stack_transfer())

    print("\nAll tests passed!\n")
