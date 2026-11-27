#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PTAC — Complete Test Suite
===========================

Unit tests, integration tests, and end-to-end tests for all 4 layers.
Run with: python -m pytest tests/ -v
"""

import asyncio
import hashlib
import json
import os
import sqlite3
import struct
import sys
import tempfile
import time
import unittest

# Ensure project root is on path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ptac.config import (
    CRC_INIT,
    CRC_POLY,
    INTERLEAVE_DEPTH,
    PAYLOAD_MAX_SIZE,
    RS_MAX_CORRECT,
    RS_NDATA,
    RS_NSymbols,
    RS_PARITY,
    ErrorCode,
    FrameType,
    SessionInfo,
    TransferMetrics,
)
from ptac.exceptions import (
    CRCCheckError,
    CompressionError,
    FECDecodeError,
    IntegrityError,
    InterleaveError,
    TransportError,
)


# ═══════════════════════════════════════════════════════════════════════════════
#  Layer 2 — Link Layer Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestCRC16(unittest.TestCase):
    """CRC-16-CCITT tests."""

    def test_known_value(self):
        from ptac.link.codec import crc16
        data = b"PTAC-TEST-DATA"
        crc = crc16(data)
        self.assertIsInstance(crc, int)
        self.assertGreater(crc, 0)
        self.assertLessEqual(crc, 0xFFFF)

    def test_crc_append_check(self):
        from ptac.link.codec import crc16_append, crc16_check
        data = b"Hello PTAC World!"
        wrapped = crc16_append(data)
        self.assertEqual(len(wrapped), len(data) + 2)
        self.assertTrue(crc16_check(wrapped))

    def test_crc_detects_corruption(self):
        from ptac.link.codec import crc16_append, crc16_check
        data = b"Critical payload"
        wrapped = crc16_append(data)
        # Corrupt one byte
        corrupted = bytearray(wrapped)
        corrupted[5] ^= 0xFF
        self.assertFalse(crc16_check(bytes(corrupted)))

    def test_crc_empty_data(self):
        from ptac.link.codec import crc16, crc16_append, crc16_check
        data = b""
        crc = crc16(data)
        self.assertEqual(crc, CRC_INIT)  # CRC of empty data = init value
        wrapped = crc16_append(data)
        self.assertTrue(crc16_check(wrapped))

    def test_crc_short_data_rejected(self):
        from ptac.link.codec import crc16_check
        self.assertFalse(crc16_check(b"ab"))  # Too short (< 3 bytes)


class TestReedSolomon(unittest.TestCase):
    """Reed-Solomon RS(240,178) tests — shortened RS(255,193)."""

    def setUp(self):
        try:
            from ptac.link.codec import ReedSolomonCodec
            self.rs = ReedSolomonCodec(nsym=RS_PARITY)
        except ImportError:
            self.skipTest("reedsolo not installed")

    def test_encode_decode_clean(self):
        """Round-trip with no errors."""
        data = b"PTAC" * 44 + b"XY"  # 178 bytes = RS_NDATA exactly
        self.assertEqual(len(data), RS_NDATA)
        encoded = self.rs.encode(data)
        self.assertEqual(len(encoded), RS_NSymbols)  # 240 bytes
        decoded = self.rs.decode(encoded)
        self.assertEqual(decoded, data)

    def test_correct_10_errors(self):
        """Correct 10 random byte errors (well within t=31)."""
        data = b"A" * RS_NDATA
        encoded = self.rs.encode(data)
        corrupted = bytearray(encoded)
        # Corrupt 10 bytes at specific positions (spread over the codeword)
        for i in range(10):
            corrupted[i * 20] ^= 0xFF
        decoded = self.rs.decode(bytes(corrupted))
        self.assertEqual(decoded, data)

    def test_correct_31_errors(self):
        """Correct exactly 31 byte errors (maximum t=31)."""
        data = b"B" * RS_NDATA
        encoded = self.rs.encode(data)
        corrupted = bytearray(encoded)
        # Corrupt exactly 31 bytes, spread across the 240-byte codeword
        step = len(encoded) // RS_MAX_CORRECT  # 240 // 31 = 7
        for i in range(RS_MAX_CORRECT):
            corrupted[i * step] ^= 0xAA
        decoded = self.rs.decode(bytes(corrupted))
        self.assertEqual(decoded, data)

    def test_too_many_errors_raises(self):
        """32+ errors should raise FECDecodeError."""
        data = b"C" * RS_NDATA
        encoded = self.rs.encode(data)
        corrupted = bytearray(encoded)
        # Corrupt 32 bytes (exceeds t=31)
        for i in range(32):
            corrupted[i * 7] ^= 0xFF
        with self.assertRaises(FECDecodeError):
            self.rs.decode(bytes(corrupted))

    def test_oversized_message_rejected(self):
        """Messages longer than one RS block must fail loudly (no silent split)."""
        data = b"D" * (RS_NDATA + 1)
        with self.assertRaises(ValueError):
            self.rs.encode(data)

    def test_invalid_codeword_length_raises(self):
        """Truncated codewords surface as FECDecodeError, never IndexError."""
        with self.assertRaises(FECDecodeError):
            self.rs.decode(b"x" * RS_PARITY)  # too short: no info bytes
        with self.assertRaises(FECDecodeError):
            self.rs.decode(b"x" * (RS_NSymbols + 10))  # too long

    def test_short_payload_padding(self):
        """Short payloads are NOT padded to RS_NDATA: the codeword is simply
        shortened (len(data) + RS_PARITY) and round-trips unchanged."""
        data = b"SHORT"
        encoded = self.rs.encode(data)
        self.assertEqual(len(encoded), len(data) + RS_PARITY)
        decoded = self.rs.decode(encoded)
        # Decoded comes back unpadded — exactly the original short data
        self.assertTrue(decoded.startswith(b"SHORT"))

    def test_max_correctable_property(self):
        self.assertEqual(self.rs.max_correctable, RS_MAX_CORRECT)


class TestInterleaver(unittest.TestCase):
    """Block interleaver tests."""

    def test_round_trip(self):
        from ptac.link.codec import Interleaver
        il = Interleaver(depth=INTERLEAVE_DEPTH)
        data = b"ABCDEFGH" * 24  # 192 bytes
        interleaved = il.interleave(data)
        deinterleaved = il.deinterleave(interleaved)
        self.assertEqual(deinterleaved, data)

    def test_various_sizes(self):
        """No header, no padding: output length == input length, exact round trip."""
        from ptac.link.codec import Interleaver
        il = Interleaver(depth=16)
        for size in [1, 15, 16, 17, 64, 100, 193, 239, 240, 255]:
            data = os.urandom(size)
            interleaved = il.interleave(data)
            self.assertEqual(len(interleaved), size)
            self.assertEqual(il.deinterleave(interleaved), data, f"size={size}")

    def test_depth_too_small_raises(self):
        from ptac.link.codec import Interleaver
        with self.assertRaises(InterleaveError):
            Interleaver(depth=1)  # rejected at construction (BUG-12)

    def test_full_codeword_is_exact_16x15_matrix(self):
        """240 B = 16 rows x 15 cols: row-write / column-read, and a 16-byte
        burst on air lands as exactly one byte in each row."""
        from ptac.link.codec import Interleaver
        il = Interleaver(depth=16)
        data = bytes(range(240))
        out = il.interleave(data)
        for k in range(240):
            col, row = divmod(k, 16)
            self.assertEqual(out[k], data[row * 15 + col])
        hit = bytearray(out)
        for k in range(32, 48):  # 16 contiguous bytes on air
            hit[k] ^= 0xFF
        bad = [i for i, (a, b) in enumerate(zip(il.deinterleave(bytes(hit)), data)) if a != b]
        self.assertEqual(sorted(i // 15 for i in bad), list(range(16)))

    def test_unprotected_envelope_bytes_cannot_discard_a_frame(self):
        """SOH and len travel outside RS: corrupting all three plus 31 codeword
        bytes (t=31) must still decode.  Before, one bad byte in the 5-byte
        header discarded the frame (100% of losses at 1-5% byte errors)."""
        from ptac.link.codec import LinkFrame
        payload = os.urandom(RS_NDATA - 2)
        wire = bytearray(LinkFrame(FrameType.DATA, 0, b"").encode_for_tx(payload))
        self.assertEqual(len(wire), 3 + RS_NSymbols)  # 243 B, no interleave header
        for i in (0, 1, 2):
            wire[i] ^= 0xA5
        for i in range(3 + 50, 3 + 50 + RS_MAX_CORRECT):
            wire[i] ^= 0x5A
        _, clean = LinkFrame.decode_from_rx(bytes(wire))
        self.assertEqual(clean, payload)
        # Beyond t the frame is still rejected, never delivered as garbage.
        wire[3 + 50 + RS_MAX_CORRECT] ^= 0x5A
        with self.assertRaises((FECDecodeError, CRCCheckError)):
            LinkFrame.decode_from_rx(bytes(wire))


class TestLinkFrame(unittest.TestCase):
    """LinkFrame serialisation tests."""

    def test_round_trip(self):
        from ptac.link.codec import LinkFrame
        frame = LinkFrame(frame_type=FrameType.DATA, seq=42, payload=b"PAYLOAD")
        raw = frame.to_bytes()
        parsed = LinkFrame.from_bytes(raw)
        self.assertEqual(parsed.frame_type, FrameType.DATA)
        self.assertEqual(parsed.seq, 42)
        self.assertEqual(parsed.payload, b"PAYLOAD")

    def test_all_frame_types(self):
        from ptac.link.codec import LinkFrame
        for ft in FrameType:
            frame = LinkFrame(frame_type=ft, seq=0, payload=b"test")
            raw = frame.to_bytes()
            parsed = LinkFrame.from_bytes(raw)
            self.assertEqual(parsed.frame_type, ft)

    def test_max_seq(self):
        from ptac.link.codec import LinkFrame
        frame = LinkFrame(frame_type=FrameType.DATA, seq=0xFFFF, payload=b"x")
        raw = frame.to_bytes()
        parsed = LinkFrame.from_bytes(raw)
        self.assertEqual(parsed.seq, 0xFFFF)

    def test_corrupted_frame_raises(self):
        from ptac.link.codec import LinkFrame
        frame = LinkFrame(frame_type=FrameType.DATA, seq=1, payload=b"test")
        raw = bytearray(frame.to_bytes())
        raw[3] ^= 0xFF  # Corrupt
        with self.assertRaises(CRCCheckError):
            LinkFrame.from_bytes(bytes(raw))


# ═══════════════════════════════════════════════════════════════════════════════
#  Layer 3 — Transport Layer Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestARQFrame(unittest.TestCase):
    """ARQFrame serialisation tests."""

    def test_round_trip(self):
        from ptac.transport.arq import ARQFrame
        frame = ARQFrame(
            frame_type=FrameType.DATA,
            seq=42,
            payload=b"HELLO",
            session_id="sess1",
        )
        raw = frame.to_bytes()
        parsed = ARQFrame.from_bytes(raw)
        self.assertEqual(parsed.frame_type, FrameType.DATA)
        self.assertEqual(parsed.seq, 42)
        self.assertEqual(parsed.payload, b"HELLO")
        self.assertEqual(parsed.session_id, "sess1")

    def test_no_session_id(self):
        from ptac.transport.arq import ARQFrame
        frame = ARQFrame(frame_type=FrameType.ACK, seq=0, payload=b"OK")
        raw = frame.to_bytes()
        parsed = ARQFrame.from_bytes(raw)
        self.assertEqual(parsed.session_id, "")

    def test_too_short_raises(self):
        from ptac.transport.arq import ARQFrame
        with self.assertRaises(TransportError):
            ARQFrame.from_bytes(b"\x01\x00")

    def test_canonical_session_id_travels_as_16_bytes(self):
        """Card #69: a 32-hex ID costs 16 B on air, not 32, and round-trips exactly."""
        import os
        from ptac.transport.arq import ARQFrame
        sid = os.urandom(16).hex()
        raw = ARQFrame(FrameType.DATA, 7, b"HELLO", sid).to_bytes()
        self.assertEqual(len(raw), 6 + 16 + 5)
        self.assertEqual(raw[3], 0x80 | 16)
        self.assertIn(bytes.fromhex(sid), raw)
        self.assertEqual(ARQFrame.from_bytes(raw).session_id, sid)

    def test_non_canonical_session_ids_stay_text(self):
        """Uppercase / odd-length / non-hex IDs would not survive .hex(): keep them as UTF-8."""
        from ptac.transport.arq import ARQFrame
        for sid in ("ABCDEF", "abc", "sess-1", "ñandú", "0" * 31):
            raw = ARQFrame(FrameType.ACK, 1, b"", sid).to_bytes()
            self.assertEqual(raw[3], len(sid.encode()), sid)  # no binary flag
            self.assertEqual(ARQFrame.from_bytes(raw).session_id, sid)

    def test_session_id_too_long_for_header_is_refused(self):
        from ptac.transport.arq import ARQFrame
        with self.assertRaises(TransportError):
            ARQFrame(FrameType.ACK, 1, b"", "x" * 128).to_bytes()

    def test_worst_case_frame_fits_the_rs_block(self):
        """PAYLOAD_MAX_SIZE is derived assuming the compact ID: a full DATA frame + CRC = RS_NDATA."""
        import os
        from ptac import config
        from ptac.transport.arq import ARQFrame
        from ptac.sessions.manager import generate_session_id
        raw = ARQFrame(FrameType.DATA, 0, b"x" * config.PAYLOAD_MAX_SIZE,
                       generate_session_id()).to_bytes()
        self.assertEqual(len(raw) + config.CRC_BYTES, config.RS_NDATA)


class TestFlowController(unittest.TestCase):
    """FlowController fragmentation and EWMA tests."""

    def test_fragment_exact(self):
        from ptac.transport.arq import FlowController
        fc = FlowController()
        data = b"A" * 193
        chunks = fc.fragment(data, max_payload=193)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0], data)

    def test_fragment_multiple(self):
        from ptac.transport.arq import FlowController
        fc = FlowController()
        data = b"A" * 500
        chunks = fc.fragment(data, max_payload=193)
        self.assertEqual(len(chunks), 3)  # 193 + 193 + 114
        self.assertEqual(len(chunks[0]), 193)
        self.assertEqual(len(chunks[1]), 193)
        self.assertEqual(len(chunks[2]), 114)
        self.assertEqual(b"".join(chunks), data)

    def test_fragment_one_byte(self):
        from ptac.transport.arq import FlowController
        fc = FlowController()
        chunks = fc.fragment(b"X", max_payload=193)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0], b"X")


class TestSelectiveRepeatARQ(unittest.TestCase):
    """Selective-Repeat ARQ loopback tests."""

    def test_loopback_transfer(self):
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ
        from ptac.exceptions import ARQTimeoutError

        tx_queue = asyncio.Queue()
        rx_queue = asyncio.Queue()

        async def send_tx(data):
            await tx_queue.put(data)

        async def recv_tx(timeout_ms):
            try:
                return await asyncio.wait_for(rx_queue.get(), timeout=timeout_ms / 1000)
            except asyncio.TimeoutError:
                raise ARQTimeoutError("timeout")

        async def send_rx(data):
            await rx_queue.put(data)

        async def recv_rx(timeout_ms):
            try:
                return await asyncio.wait_for(tx_queue.get(), timeout=timeout_ms / 1000)
            except asyncio.TimeoutError:
                raise ARQTimeoutError("timeout")

        sender = SelectiveRepeatARQ(
            send_callback=send_tx, recv_callback=recv_tx,
            window_size=4, max_retries=3, ack_timeout=2.0,
        )
        receiver = SelectiveRepeatARQ(
            send_callback=send_rx, recv_callback=recv_rx,
            window_size=4, max_retries=3, ack_timeout=2.0,
        )

        payloads = [f"CHUNK-{i}".encode() for i in range(5)]

        async def run():
            send_task = asyncio.create_task(sender.send(payloads, session_id="test"))
            received = await receiver.receive(timeout_per_frame=5.0, session_id="test")
            await send_task
            return received

        received = asyncio.run(run())
        self.assertEqual(len(received), len(payloads))
        for i, chunk in enumerate(received):
            self.assertEqual(chunk, payloads[i])


# ═══════════════════════════════════════════════════════════════════════════════
#  Layer 4 — Application Layer Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestCompression(unittest.TestCase):
    """LZ4 compression tests."""

    def setUp(self):
        try:
            import lz4.frame
        except ImportError:
            self.skipTest("lz4 not installed")

    def test_compress_decompress(self):
        from ptac.app.file_transfer import compress, decompress
        original = b"PTAC " * 2000
        compressed = compress(original)
        self.assertLess(len(compressed), len(original))
        decompressed = decompress(compressed)
        self.assertEqual(decompressed, original)

    def test_random_data(self):
        from ptac.app.file_transfer import compress, decompress
        original = os.urandom(10000)
        compressed = compress(original)
        decompressed = decompress(compressed)
        self.assertEqual(decompressed, original)

    def test_empty_data(self):
        from ptac.app.file_transfer import compress, decompress
        original = b""
        compressed = compress(original)
        decompressed = decompress(compressed)
        self.assertEqual(decompressed, original)


class TestSHA256(unittest.TestCase):
    """SHA-256 integrity tests."""

    def test_compute_hash(self):
        from ptac.app.file_transfer import compute_hash
        data = b"PTAC integrity test"
        h = compute_hash(data)
        self.assertEqual(len(h), 64)  # Hex digest length
        self.assertEqual(h, hashlib.sha256(data).hexdigest())

    def test_verify_hash_correct(self):
        from ptac.app.file_transfer import compute_hash, verify_hash
        data = b"test data"
        h = compute_hash(data)
        self.assertTrue(verify_hash(data, h))

    def test_verify_hash_mismatch(self):
        from ptac.app.file_transfer import verify_hash
        with self.assertRaises(IntegrityError):
            verify_hash(b"data", "0" * 64)

    def test_file_hash(self):
        from ptac.app.file_transfer import compute_file_hash, compute_hash
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"file content for hashing")
            path = f.name
        try:
            fh = compute_file_hash(path)
            expected = compute_hash(b"file content for hashing")
            self.assertEqual(fh, expected)
        finally:
            os.unlink(path)


class TestFileMetadata(unittest.TestCase):
    """FileMetadata serialisation tests."""

    def test_from_file(self):
        from ptac.app.file_transfer import FileMetadata
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
            f.write(b"Test content")
            path = f.name
        try:
            meta = FileMetadata.from_file(path)
            self.assertTrue(meta.name.endswith(".txt"))
            self.assertEqual(meta.size, 12)
            self.assertNotEqual(meta.sha256, "")
        finally:
            os.unlink(path)

    def test_json_round_trip(self):
        from ptac.app.file_transfer import FileMetadata
        meta = FileMetadata(
            name="test.pdf",
            size=1024,
            mime_type="application/pdf",
            sha256="abc123",
        )
        data = meta.to_bytes()
        parsed = FileMetadata.from_bytes(data)
        self.assertEqual(parsed.name, "test.pdf")
        self.assertEqual(parsed.size, 1024)
        self.assertEqual(parsed.sha256, "abc123")


# ═══════════════════════════════════════════════════════════════════════════════
#  Session / Database Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestSessionManager(unittest.TestCase):
    """SQLite session manager tests."""

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        from ptac.sessions.manager import SessionManager
        self.sm = SessionManager(db_path=self.tmp.name)

    def tearDown(self):
        self.sm.close()
        os.unlink(self.tmp.name)

    def test_create_session(self):
        info = self.sm.create_session("sess-001", "peer-1")
        self.assertEqual(info.session_id, "sess-001")
        self.assertEqual(info.peer_address, "peer-1")
        self.assertEqual(info.status, "open")

    def test_get_session(self):
        self.sm.create_session("sess-002", "peer-2")
        fetched = self.sm.get_session("sess-002")
        self.assertEqual(fetched.session_id, "sess-002")

    def test_update_session(self):
        self.sm.create_session("sess-003", "peer-3")
        self.sm.update_session(
            "sess-003",
            file_name="map.pdf",
            file_size=5000,
            file_hash="deadbeef" * 8,
        )
        fetched = self.sm.get_session("sess-003")
        self.assertEqual(fetched.file_name, "map.pdf")
        self.assertEqual(fetched.file_size, 5000)

    def test_close_session(self):
        self.sm.create_session("sess-004", "peer-4")
        self.sm.close_session("sess-004", status="completed")
        fetched = self.sm.get_session("sess-004")
        self.assertEqual(fetched.status, "completed")

    def test_session_status_vocabulary(self):
        """BUG-45: one canonical success string; no 'complete' alias."""
        import inspect
        import main as ptac_main
        import ptac.sessions.manager as mgr_mod

        allowed = {"open", "transferring", "completed", "failed"}
        src = inspect.getsource(mgr_mod.SessionManager.close_session)
        self.assertIn('status: str = "completed"', src)
        self.assertNotIn('status: str = "complete"', src)
        # Production writers in main.py must not invent a fifth spelling.
        main_src = inspect.getsource(ptac_main.PTACNode)
        for bad in ('status="complete"', "status='complete'"):
            self.assertNotIn(bad, main_src)
        self.assertIn('status="completed"', main_src)
        self.assertTrue(allowed >= {"completed", "failed", "transferring", "open"})

    def test_list_sessions(self):
        self.sm.create_session("s1", "p1")
        self.sm.create_session("s2", "p2")
        sessions = self.sm.list_sessions()
        self.assertEqual(len(sessions), 2)

    def test_list_sessions_by_status(self):
        self.sm.create_session("s1", "p1")
        self.sm.create_session("s2", "p2")
        self.sm.close_session("s1", status="completed")
        completed = self.sm.list_sessions(status="completed")
        self.assertEqual(len(completed), 1)
        self.assertEqual(completed[0].session_id, "s1")

    def test_log_frame(self):
        self.sm.create_session("s-log", "p-log")
        for i in range(5):
            self.sm.log_frame("s-log", i, "DATA", "TX", f"chunk {i}")
        # Verify logs exist in the DB
        rows = self.sm._query(
            "SELECT COUNT(*) as cnt FROM transfer_logs WHERE session_id = ?",
            ("s-log",),
        )
        self.assertEqual(rows[0]["cnt"], 5)

    def test_save_and_get_metrics(self):
        self.sm.create_session("s-met", "p-met")
        metrics = TransferMetrics(
            session_id="s-met",
            frames_sent=100,
            frames_acked=98,
            frames_retransmitted=2,
            bytes_sent=25500,
            bytes_payload=19300,
            start_time=1000.0,
            end_time=1010.0,
            fer=0.02,
            pdr=0.98,
            throughput_bps=15440.0,
            latency_ms=100.0,
        )
        self.sm.save_metrics(metrics)
        fetched = self.sm.get_metrics("s-met")
        self.assertEqual(fetched.frames_sent, 100)
        self.assertAlmostEqual(fetched.pdr, 0.98, places=4)

    def test_db_schema(self):
        """Verify the DB schema matches PTAC.md specification."""
        conn = sqlite3.connect(self.tmp.name)
        cur = conn.execute("PRAGMA table_info(sessions)")
        columns = {row[1]: row[2] for row in cur.fetchall()}
        self.assertIn("session_id", columns)
        self.assertIn("peer_address", columns)
        self.assertIn("started_at", columns)
        self.assertIn("file_name", columns)
        self.assertIn("file_size", columns)
        self.assertIn("file_hash", columns)
        self.assertIn("status", columns)

        cur = conn.execute("PRAGMA table_info(transfer_logs)")
        columns = {row[1]: row[2] for row in cur.fetchall()}
        self.assertIn("log_id", columns)
        self.assertIn("session_id", columns)
        self.assertIn("frame_seq", columns)
        self.assertIn("frame_type", columns)
        self.assertIn("direction", columns)
        self.assertIn("timestamp", columns)
        self.assertIn("notes", columns)

        cur = conn.execute("PRAGMA table_info(metrics)")
        columns = {row[1]: row[2] for row in cur.fetchall()}
        self.assertIn("session_id", columns)
        self.assertIn("frames_sent", columns)
        self.assertIn("frames_acked", columns)
        self.assertIn("frames_retransmitted", columns)
        self.assertIn("bytes_sent", columns)
        self.assertIn("bytes_payload", columns)
        self.assertIn("start_time", columns)
        self.assertIn("end_time", columns)
        self.assertIn("fer", columns)
        self.assertIn("pdr", columns)
        self.assertIn("throughput_bps", columns)
        self.assertIn("latency_ms", columns)
        conn.close()

    def test_wal_mode(self):
        """Verify WAL mode is enabled."""
        conn = sqlite3.connect(self.tmp.name)
        cur = conn.execute("PRAGMA journal_mode")
        mode = cur.fetchone()[0]
        self.assertEqual(mode.lower(), "wal")
        conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
#  LoopbackRadio Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestLoopbackRadio(unittest.TestCase):
    """LoopbackRadio tests."""

    def test_create_pair(self):
        from ptac.radio.loopback import create_loopback_pair

        async def run():
            a, b = create_loopback_pair()
            await a.initialize()
            await b.initialize()
            self.assertTrue(a.is_initialized)
            self.assertTrue(b.is_initialized)
            await a.close()
            await b.close()

        asyncio.run(run())

    def test_send_receive(self):
        from ptac.radio.loopback import create_loopback_pair

        async def run():
            a, b = create_loopback_pair()
            await a.initialize()
            await b.initialize()
            await a.send(b"hello")
            data = await b.receive(timeout_ms=1000)
            self.assertEqual(data, b"hello")
            await a.close()
            await b.close()

        asyncio.run(run())

    def test_bidirectional(self):
        from ptac.radio.loopback import create_loopback_pair

        async def run():
            a, b = create_loopback_pair()
            await a.initialize()
            await b.initialize()
            await a.send(b"ping")
            data = await b.receive(timeout_ms=1000)
            self.assertEqual(data, b"ping")
            await b.send(b"pong")
            data = await a.receive(timeout_ms=1000)
            self.assertEqual(data, b"pong")
            await a.close()
            await b.close()

        asyncio.run(run())

    def test_timeout(self):
        from ptac.radio.loopback import create_loopback_pair
        from ptac.exceptions import RadioTimeoutError

        async def run():
            a, b = create_loopback_pair()
            await a.initialize()
            await b.initialize()
            with self.assertRaises(RadioTimeoutError):
                await b.receive(timeout_ms=100)
            await a.close()
            await b.close()

        asyncio.run(run())

    def test_stats(self):
        from ptac.radio.loopback import create_loopback_pair

        async def run():
            a, b = create_loopback_pair()
            await a.initialize()
            await b.initialize()
            await a.send(b"data1")
            await a.send(b"data2")
            await b.receive(timeout_ms=1000)
            await b.receive(timeout_ms=1000)
            stats_a = await a.get_stats()
            stats_b = await b.get_stats()
            self.assertEqual(stats_a["tx_count"], 2)
            self.assertEqual(stats_b["rx_count"], 2)
            await a.close()
            await b.close()

        asyncio.run(run())


# ═══════════════════════════════════════════════════════════════════════════════
#  Config Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestConfig(unittest.TestCase):
    """Configuration tests."""

    def test_constants(self):
        """Verify key constants match the deployed configuration."""
        from ptac import config
        self.assertEqual(config.RF_FREQUENCY_HZ, 433_950_000)
        self.assertEqual(config.RF_DATA_RATE_BPS, 250_000)
        self.assertEqual(config.RS_NSymbols, 240)   # shortened RS(255,193)
        self.assertEqual(config.RS_NDATA, 178)
        self.assertEqual(config.RS_PARITY, 62)
        self.assertEqual(config.RS_MAX_CORRECT, 31)
        self.assertEqual(config.CRC_POLY, 0x1021)
        self.assertEqual(config.CRC_INIT, 0xFFFF)
        self.assertEqual(config.INTERLEAVE_DEPTH, 16)
        self.assertEqual(config.ARQ_WINDOW_SIZE, 16)  # = one block-ACK block (ARQ_ACK_EVERY)
        self.assertEqual(config.ARQ_MAX_RETRIES, 5)
        self.assertEqual(config.LZ4_BLOCK_SIZE, 65536)

    def test_payload_size_derived(self):
        """BUG-05: PAYLOAD_MAX_SIZE derives from RS params + ARQ overhead."""
        from ptac import config
        expected = (
            config.RS_NDATA
            - config.CRC_BYTES
            - config.ARQ_HEADER_BYTES
            - config.SESSION_ID_BYTES
        )
        self.assertEqual(config.PAYLOAD_MAX_SIZE, expected)
        self.assertEqual(config.PAYLOAD_MAX_SIZE, 162)
        # The worst-case wire packet must fit the CC1101 packet limit
        worst = config.LINK_ENVELOPE_BYTES + config.RS_NSymbols  # 243
        self.assertLessEqual(worst, config.MAX_PACKET_SIZE)

    def test_validate_config_rejects_bad_values(self):
        """BUG-14: out-of-range values raise descriptive ValueError."""
        from ptac import config
        saved = config.ARQ_WINDOW_SIZE
        try:
            config.ARQ_WINDOW_SIZE = 0
            with self.assertRaises(ValueError) as ctx:
                config.validate_config()
            self.assertIn("ARQ_WINDOW_SIZE", str(ctx.exception))
        finally:
            config.ARQ_WINDOW_SIZE = saved
        config.validate_config()  # restored — must pass

    def test_frame_types(self):
        """Verify FrameType enum matches spec."""
        self.assertEqual(FrameType.DATA, 0x01)
        self.assertEqual(FrameType.ACK, 0x02)
        self.assertEqual(FrameType.NACK, 0x03)
        self.assertEqual(FrameType.SESSION_OPEN, 0x10)
        self.assertEqual(FrameType.FILE_META, 0x20)
        self.assertEqual(FrameType.FILE_DATA, 0x21)
        self.assertEqual(FrameType.FILE_END, 0x22)
        self.assertEqual(FrameType.ABORT, 0xFF)

    def test_error_codes(self):
        """Verify ErrorCode enum matches PTAC.md."""
        self.assertEqual(ErrorCode.SUCCESS, 0x00)
        self.assertEqual(ErrorCode.TIMEOUT_SYN_ACK, 0x01)
        self.assertEqual(ErrorCode.TIMEOUT_END_ACK, 0x02)
        self.assertEqual(ErrorCode.MAX_RETRANSMISSIONS, 0x03)
        self.assertEqual(ErrorCode.RS_IRREPARABLE, 0x04)
        self.assertEqual(ErrorCode.SHA256_MISMATCH, 0x05)
        self.assertEqual(ErrorCode.HMAC_INVALID, 0x06)
        self.assertEqual(ErrorCode.SESSION_ABORTED, 0x07)
        self.assertEqual(ErrorCode.BUFFER_FULL, 0x08)
        self.assertEqual(ErrorCode.UNKNOWN, 0xFF)

    def test_generate_config(self):
        """Test config file generation."""
        from ptac.config import generate_default_config
        with tempfile.NamedTemporaryFile(suffix=".yaml", delete=False) as f:
            path = f.name
        try:
            generate_default_config(path)
            self.assertTrue(os.path.isfile(path))
            with open(path) as f:
                content = f.read()
            self.assertIn("433950000", content)
            self.assertIn("2-GFSK", content)
        finally:
            os.unlink(path)


# ═══════════════════════════════════════════════════════════════════════════════
#  HMAC Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestHMAC(unittest.TestCase):
    """HMAC-SHA256/64 tests."""

    def test_hmac_compute_verify(self):
        sys.path.insert(0, PROJECT_ROOT)
        from main import compute_hmac, verify_hmac
        key = b"pre-shared-key-ptac"
        data = b"Critical file content"
        tag = compute_hmac(data, key)
        self.assertEqual(len(tag), 8)  # 64 bits
        self.assertTrue(verify_hmac(data, tag, key))

    def test_hmac_wrong_key(self):
        from main import compute_hmac, verify_hmac
        key1 = b"correct-key"
        key2 = b"wrong-key"
        data = b"payload"
        tag = compute_hmac(data, key1)
        self.assertFalse(verify_hmac(data, tag, key2))

    def test_hmac_tampered_data(self):
        from main import compute_hmac, verify_hmac
        key = b"key"
        data = b"original"
        tag = compute_hmac(data, key)
        self.assertFalse(verify_hmac(b"tampered", tag, key))


# ═══════════════════════════════════════════════════════════════════════════════
#  Compression Algorithm Selection Tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestCompressionAlgo(unittest.TestCase):
    """Test compression algorithm selection."""

    def test_none_compression(self):
        from main import compress_data, decompress_data
        data = b"test data " * 100
        compressed = compress_data(data, algo="none")
        self.assertEqual(compressed, data)
        decompressed = decompress_data(compressed, algo="none")
        self.assertEqual(decompressed, data)

    def test_lz4_compression(self):
        try:
            import lz4.frame
        except ImportError:
            self.skipTest("lz4 not installed")
        from main import compress_data, decompress_data
        data = b"repeated pattern " * 500
        compressed = compress_data(data, algo="lz4")
        self.assertLess(len(compressed), len(data))
        decompressed = decompress_data(compressed, algo="lz4")
        self.assertEqual(decompressed, data)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-22 — FILE_END handshake (TX retries + RX contiguity + FILE_ACK grace)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug22FileEndHandshake(unittest.TestCase):
    """FILE_END must not be a single point of failure."""

    def _make_arq_pair(self, ack_timeout=0.3):
        """Two ARQ instances wired through queues; returns (tx, rx, q_tx2rx, q_rx2tx)."""
        from ptac.transport.arq import SelectiveRepeatARQ
        q_tx2rx: asyncio.Queue = asyncio.Queue()
        q_rx2tx: asyncio.Queue = asyncio.Queue()

        async def tx_send(b): await q_tx2rx.put(b)
        async def tx_recv(t): return await asyncio.wait_for(q_rx2tx.get(), timeout=t / 1000)
        async def rx_send(b): await q_rx2tx.put(b)
        async def rx_recv(t): return await asyncio.wait_for(q_tx2rx.get(), timeout=t / 1000)

        tx = SelectiveRepeatARQ(tx_send, tx_recv, window_size=4, ack_timeout=ack_timeout,
                                max_retries=5, file_end_max_retries=3)
        rx = SelectiveRepeatARQ(rx_send, rx_recv, window_size=4, ack_timeout=ack_timeout,
                                max_retries=5, file_end_max_retries=3)
        return tx, rx, q_tx2rx, q_rx2tx

    def test_file_end_loss_recovered_by_contiguity_and_retry(self):
        """Drop the FIRST FILE_END: RX completes by contiguity, answers the
        retransmitted FILE_END from the grace loop, TX completes."""
        from ptac.transport.arq import ARQFrame

        async def run():
            tx, rx, q_tx2rx, _ = self._make_arq_pair()
            dropped = {"done": False}
            orig_put = q_tx2rx.put

            async def filtering_put(data):
                # Drop exactly one FILE_END frame TX→RX
                try:
                    f = ARQFrame.from_bytes(data)
                    if f.frame_type == FrameType.FILE_END and not dropped["done"]:
                        dropped["done"] = True
                        return
                except TransportError:
                    pass
                await orig_put(data)

            q_tx2rx.put = filtering_put  # type: ignore[assignment]

            payloads = [f"chunk{i}".encode() for i in range(5)]
            send_task = asyncio.create_task(tx.send(payloads, session_id="s22"))
            received = await rx.receive(session_id="s22", expected_total=5)
            await asyncio.wait_for(send_task, timeout=10)
            return received, payloads, dropped["done"]

        received, payloads, dropped = asyncio.run(run())
        self.assertTrue(dropped, "test must actually drop a FILE_END")
        self.assertEqual(received, payloads)

    def test_file_ack_loss_recovered_by_retransmit(self):
        """Drop the FIRST FILE_ACK: TX retransmits FILE_END, RX grace loop
        answers it, both sides complete."""
        from ptac.transport.arq import ARQFrame

        async def run():
            tx, rx, _, q_rx2tx = self._make_arq_pair()
            dropped = {"done": False}
            orig_put = q_rx2tx.put

            async def filtering_put(data):
                try:
                    f = ARQFrame.from_bytes(data)
                    if f.frame_type == FrameType.FILE_ACK and not dropped["done"]:
                        dropped["done"] = True
                        return
                except TransportError:
                    pass
                await orig_put(data)

            q_rx2tx.put = filtering_put  # type: ignore[assignment]

            payloads = [f"chunk{i}".encode() for i in range(3)]
            send_task = asyncio.create_task(tx.send(payloads, session_id="s22"))
            received = await rx.receive(session_id="s22", expected_total=3)
            await asyncio.wait_for(send_task, timeout=10)
            return received, payloads, dropped["done"]

        received, payloads, dropped = asyncio.run(run())
        self.assertTrue(dropped, "test must actually drop a FILE_ACK")
        self.assertEqual(received, payloads)

    def test_file_end_retries_exhausted_raises(self):
        """A receiver that ACKs data but never answers FILE_END must make
        send() fail after bounded FILE_END retries — not hang, not succeed."""
        from ptac.transport.arq import SelectiveRepeatARQ, ARQFrame

        async def run():
            q_tx2rx: asyncio.Queue = asyncio.Queue()
            q_rx2tx: asyncio.Queue = asyncio.Queue()

            async def tx_send(b): await q_tx2rx.put(b)
            async def tx_recv(t): return await asyncio.wait_for(q_rx2tx.get(), timeout=t / 1000)

            async def deaf_receiver():
                """ACKs every DATA frame; swallows FILE_END silently."""
                while True:
                    raw = await q_tx2rx.get()
                    try:
                        f = ARQFrame.from_bytes(raw)
                    except TransportError:
                        continue
                    if f.frame_type == FrameType.DATA:
                        ack = ARQFrame(FrameType.ACK, f.seq, b"OK",
                                       session_id=f.session_id)
                        await q_rx2tx.put(ack.to_bytes())
                    # FILE_END: never answered

            arq = SelectiveRepeatARQ(tx_send, tx_recv, window_size=2,
                                     ack_timeout=0.1, max_retries=3,
                                     file_end_max_retries=3)
            rx_task = asyncio.create_task(deaf_receiver())
            try:
                t0 = time.monotonic()
                with self.assertRaises(TransportError):
                    await arq.send([b"one", b"two"], session_id="s22")
                return time.monotonic() - t0
            finally:
                rx_task.cancel()

        elapsed = asyncio.run(run())
        # 3 FILE_END attempts × 2×0.1 s wait ≈ 0.6 s — bounded, not a hang
        self.assertLess(elapsed, 10, "must fail in bounded time, not hang")

    def test_empty_payload_list_completes(self):
        """Zero-chunk transfer must not hang (regression: _ack_listener used
        to exit instantly, leaving _send_done unset forever)."""
        async def run():
            tx, rx, _, _ = self._make_arq_pair()
            send_task = asyncio.create_task(tx.send([], session_id="s22"))
            received = await rx.receive(session_id="s22", expected_total=0)
            await asyncio.wait_for(send_task, timeout=10)
            return received

        received = asyncio.run(run())
        self.assertEqual(received, [])


class TestRxDataPhaseTiming(unittest.TestCase):
    """RX rates must be billed for the data phase, not the whole session.

    receive_file() spans the idle wait for SYN/FILE_META before the data and
    the FILE_END linger after it.  Dividing bytes by that whole span reported
    ~1/3 of the rate the sender logged for the same transfer (measured on
    hardware: 4.6 kbps on RX against 31 kbps on TX for one 4 KB file).
    """

    def test_rx_data_seconds_is_zero_before_receive_runs(self):
        from ptac.transport.arq import SelectiveRepeatARQ

        async def send(b): pass
        async def recv(t): raise asyncio.TimeoutError

        arq = SelectiveRepeatARQ(send, recv, window_size=4, ack_timeout=0.2)
        self.assertEqual(arq.rx_data_seconds, 0.0)
        self.assertEqual(arq.get_metrics()["rx_data_seconds"], 0.0)

    def test_rx_data_seconds_covers_only_the_data_phase(self):
        """The FILE_END linger must not be billed to the link."""
        from ptac.transport.arq import SelectiveRepeatARQ, ARQFrame

        async def run():
            q: asyncio.Queue = asyncio.Queue()

            async def send(b): pass
            async def recv(t): return await asyncio.wait_for(q.get(), timeout=t / 1000)

            arq = SelectiveRepeatARQ(send, recv, window_size=4, ack_timeout=0.2,
                                     max_retries=3)
            # One chunk, then FILE_END: the data phase ends at the FILE_END
            # break, well before the linger that follows it.
            await q.put(ARQFrame(FrameType.DATA, 0, b"X", session_id="s1").to_bytes())
            await q.put(ARQFrame(FrameType.FILE_END, 1, b"", session_id="s1").to_bytes())
            received = await arq.receive(session_id="s1", expected_total=1)
            return arq, received

        arq, received = asyncio.run(run())
        self.assertEqual(received, [b"X"])
        data_s = arq.rx_data_seconds
        self.assertGreater(data_s, 0.0)
        # The linger alone is max(2.5*ack_timeout, 1.0) = 1.0 s here.
        self.assertLess(data_s, 1.0, f"data phase ({data_s:.3f}s) absorbed the linger")
        self.assertAlmostEqual(arq.get_metrics()["rx_data_seconds"], data_s, places=6)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-23 — Session filtering (multi-node cross-talk)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug23SessionFiltering(unittest.TestCase):
    """Frames from foreign sessions must be ignored everywhere."""

    def test_receive_drops_foreign_session_frames(self):
        """A foreign DATA frame with the right seq must not be accepted."""
        from ptac.transport.arq import SelectiveRepeatARQ, ARQFrame

        async def run():
            q: asyncio.Queue = asyncio.Queue()

            async def send(b): pass
            async def recv(t): return await asyncio.wait_for(q.get(), timeout=t / 1000)

            arq = SelectiveRepeatARQ(send, recv, window_size=4, ack_timeout=0.2,
                                     max_retries=3)
            foreign = ARQFrame(FrameType.DATA, 0, b"EVIL", session_id="theirs")
            legit = ARQFrame(FrameType.DATA, 0, b"GOOD", session_id="ours")
            await q.put(foreign.to_bytes())
            await q.put(legit.to_bytes())
            received = await arq.receive(session_id="ours", expected_total=1)
            return received

        received = asyncio.run(run())
        self.assertEqual(received, [b"GOOD"])

    def test_ack_listener_drops_foreign_acks(self):
        """Foreign ACKs must not mark TX frames as acknowledged."""
        from ptac.transport.arq import SelectiveRepeatARQ, ARQFrame

        async def run():
            q_tx2rx: asyncio.Queue = asyncio.Queue()
            q_rx2tx: asyncio.Queue = asyncio.Queue()

            async def tx_send(b): await q_tx2rx.put(b)
            async def tx_recv(t): return await asyncio.wait_for(q_rx2tx.get(), timeout=t / 1000)
            async def rx_send(b): await q_rx2tx.put(b)
            async def rx_recv(t): return await asyncio.wait_for(q_tx2rx.get(), timeout=t / 1000)

            tx = SelectiveRepeatARQ(tx_send, tx_recv, window_size=4, ack_timeout=0.3,
                                    max_retries=5, file_end_max_retries=3)
            rx = SelectiveRepeatARQ(rx_send, rx_recv, window_size=4, ack_timeout=0.3,
                                    max_retries=5, file_end_max_retries=3)

            async def inject_foreign():
                # Flood the TX with foreign ACKs for seq 0..3 — must be ignored
                for _ in range(3):
                    for seq in range(4):
                        f = ARQFrame(FrameType.ACK, seq, b"", session_id="theirs")
                        await q_rx2tx.put(f.to_bytes())
                    await asyncio.sleep(0.05)

            payloads = [f"c{i}".encode() for i in range(4)]
            send_task = asyncio.create_task(tx.send(payloads, session_id="ours"))
            flood_task = asyncio.create_task(inject_foreign())
            received = await rx.receive(session_id="ours", expected_total=4)
            await asyncio.wait_for(send_task, timeout=10)
            flood_task.cancel()
            # All real frames must have been ACKed by the real receiver,
            # not by the foreign flood
            return received, payloads, tx.frames_acked

        received, payloads, acked = asyncio.run(run())
        self.assertEqual(received, payloads)
        self.assertGreaterEqual(acked, len(payloads))

    def test_two_sessions_share_medium_without_crosstalk(self):
        """Two concurrent transfers on one SharedMedium, different sessions:
        both complete with intact data (BUG-23 acceptance scenario)."""
        from ptac.radio.loopback import SharedMedium
        from ptac.transport.arq import SelectiveRepeatARQ

        async def run():
            medium = SharedMedium(data_rate_bps=250_000, latency_ms=1.0)

            def make_node():
                rx_q = medium.attach()

                async def send(b): await medium.transmit(b, rx_q)
                async def recv(t): return await asyncio.wait_for(rx_q.get(), timeout=t / 1000)
                return send, recv

            async def transfer(session, payloads):
                tx_send, tx_recv = make_node()
                rx_send, rx_recv = make_node()
                tx = SelectiveRepeatARQ(tx_send, tx_recv, window_size=4,
                                        ack_timeout=0.5, max_retries=6,
                                        file_end_max_retries=4)
                rx = SelectiveRepeatARQ(rx_send, rx_recv, window_size=4,
                                        ack_timeout=0.5, max_retries=6,
                                        file_end_max_retries=4)
                send_task = asyncio.create_task(tx.send(payloads, session_id=session))
                # 0.5 s × 20 = 10 s no-progress budget: a livelocked or dead
                # peer must surface well before the 60 s test bound.
                received = await rx.receive(timeout_per_frame=0.5,
                                            max_consecutive_timeouts=20,
                                            session_id=session,
                                            expected_total=len(payloads))
                await asyncio.wait_for(send_task, timeout=20)
                return received, rx.frames_foreign_dropped

            pa = [f"A{i}".encode() * 3 for i in range(5)]
            pb = [f"B{i}".encode() * 3 for i in range(5)]
            (ra, fa), (rb, fb) = await asyncio.wait_for(
                asyncio.gather(transfer("sess-A", pa), transfer("sess-B", pb)),
                timeout=60,
            )
            return ra, pa, rb, pb, fa + fb

        ra, pa, rb, pb, foreign = asyncio.run(run())
        self.assertEqual(ra, pa)
        self.assertEqual(rb, pb)
        # Card #71: the collision is now observable, not silent.
        self.assertGreater(foreign, 0)


class TestCard71SessionIdMatchesAfterTxRestart(unittest.TestCase):
    """Card #71: a TX that dies after its SYN must not leave the RX bound to
    the dead session id.  The restarted TX's SYN re-binds the RX, and TX and
    RX end up recording the SAME session id for the transfer."""

    # ── ARQ-level session boundary (card #71) ─────────────────────────────

    @staticmethod
    def _rx_pair():
        """An RX ARQ fed from a queue, recording everything it transmits."""
        from ptac.transport.arq import SelectiveRepeatARQ
        q: asyncio.Queue = asyncio.Queue()
        sent: list = []

        async def send(b): sent.append(b)
        async def recv(t): return await asyncio.wait_for(q.get(), timeout=t / 1000)

        arq = SelectiveRepeatARQ(send, recv, window_size=8, ack_timeout=0.2, max_retries=3)
        return arq, q, sent

    def test_receive_requires_session_id(self):
        """The fail-open default is gone: no id, or an empty one, is refused."""
        arq, _, _ = self._rx_pair()
        with self.assertRaises(TypeError):
            asyncio.run(arq.receive(expected_total=1))
        with self.assertRaises(ValueError):
            asyncio.run(arq.receive(session_id="", expected_total=1))

    def test_foreign_frames_not_buffered_not_acked_not_progress(self):
        """A channel busy with someone else's traffic must not mask a dead
        sender: foreign frames never reach the buffer, never get an ACK, never
        reset the no-progress budget — and they are counted."""
        from ptac.transport.arq import ARQFrame
        from ptac.exceptions import TransportError as PTACTransportError

        arq, q, sent = self._rx_pair()

        async def run():
            async def flood():
                seq = 0
                while True:
                    await q.put(ARQFrame(FrameType.DATA, seq % 4, b"EVIL", "theirs").to_bytes())
                    seq += 1
                    await asyncio.sleep(0.02)

            flooder = asyncio.create_task(flood())
            try:
                t0 = time.monotonic()
                with self.assertRaises(PTACTransportError):
                    # no-progress budget = 0.2 s × 3 = 0.6 s
                    await arq.receive(timeout_per_frame=0.2, max_consecutive_timeouts=3,
                                      session_id="ours", expected_total=4)
                return time.monotonic() - t0
            finally:
                flooder.cancel()

        elapsed = asyncio.run(run())
        self.assertLess(elapsed, 3.0, "foreign traffic kept a dead session alive")
        self.assertEqual(sent, [], "a foreign frame was ACKed/NACKed")
        self.assertEqual(arq._recv_buffer, {})
        self.assertGreater(arq.frames_foreign_dropped, 0)
        self.assertEqual(arq.get_metrics()["frames_foreign_dropped"], arq.frames_foreign_dropped)

    def test_foreign_frame_after_n_does_not_complete(self):
        """N legit frames, then a foreign one with seq N: RX keeps waiting for
        the same N-th frame, and only the real one completes the transfer."""
        from ptac.transport.arq import ARQFrame

        arq, q, _ = self._rx_pair()

        async def run():
            for s in range(3):
                await q.put(ARQFrame(FrameType.DATA, s, f"ok{s}".encode(), "ours").to_bytes())
            await q.put(ARQFrame(FrameType.DATA, 3, b"EVIL", "theirs").to_bytes())
            task = asyncio.create_task(
                arq.receive(timeout_per_frame=0.5, session_id="ours", expected_total=4)
            )
            await asyncio.sleep(0.3)
            self.assertFalse(task.done(), "a foreign frame completed the transfer")
            self.assertEqual(arq._recv_expected, 3)
            await q.put(ARQFrame(FrameType.DATA, 3, b"ok3", "ours").to_bytes())
            return await asyncio.wait_for(task, timeout=5)

        self.assertEqual(asyncio.run(run()), [b"ok0", b"ok1", b"ok2", b"ok3"])
        self.assertEqual(arq.frames_foreign_dropped, 1)

    def test_reused_instance_inherits_nothing_after_tx_restart(self):
        """TX dies mid-transfer (session A leaves out-of-order chunks and a
        FILE_END id behind); the SAME ARQ instance then serves sessions B and
        C.  Not one fragment or id of an earlier session may survive."""
        from ptac.transport.arq import ARQFrame
        from ptac.exceptions import TransportError as PTACTransportError

        arq, q, sent = self._rx_pair()

        async def session(sid, n, die_after=None):
            frames = [ARQFrame(FrameType.DATA, s, f"{sid}{s}".encode(), sid) for s in range(n)]
            if die_after is not None:
                frames = [frames[0], frames[2]]  # seq 1 lost, seq 2 buffered OOO
            for f in frames:
                await q.put(f.to_bytes())
            if die_after is None:
                await q.put(ARQFrame(FrameType.FILE_END, n, b"", sid).to_bytes())
            return await arq.receive(timeout_per_frame=0.2, max_consecutive_timeouts=2,
                                     session_id=sid, expected_total=-1 if die_after is None else n)

        async def run():
            with self.assertRaises(PTACTransportError):
                await session("A", 4, die_after=2)
            self.assertIn(2, arq._recv_buffer)  # residue really exists here
            arq._file_end_session_id = "A"     # as if A's FILE_END had landed
            arq.reset_session()
            self.assertEqual((arq._recv_buffer, arq._recv_expected, arq._rx_session_id,
                              arq._file_end_session_id, arq.frames_foreign_dropped),
                             ({}, 0, "", "", 0))
            out = []
            for sid in ("B", "C"):
                got = await session(sid, 3)
                out.append(got)
                self.assertEqual(arq._rx_session_id, sid)
                self.assertEqual(arq._file_end_session_id, sid)
            return out

        b, c = asyncio.run(run())
        self.assertEqual(b, [b"B0", b"B1", b"B2"])
        self.assertEqual(c, [b"C0", b"C1", b"C2"])

    # ── End-to-end over one radio pair (card #71) ─────────────────────────

    def test_three_successive_transfers_keep_one_id_end_to_end(self):
        """3 transfers back-to-back on the same radio pair: each gets a fresh
        id, and EVERY frame either side puts on air carries that transfer's id
        — so TX and RX agree on it for all N frames."""
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair
        from ptac.transport.arq import ARQFrame

        with tempfile.TemporaryDirectory() as tmpdir:
            radio_tx, radio_rx = create_loopback_pair()
            node_tx = ptac_main.PTACNode(radio=radio_tx, db_path=":memory:", receive_dir=tmpdir)
            node_rx = ptac_main.PTACNode(radio=radio_rx, db_path=":memory:", receive_dir=tmpdir)
            on_air: list = []

            def tap(node, side):
                link, raw = node._send_link_frame, node._radio_send

                async def tap_link(frame):
                    on_air.append((side, frame.session_id))
                    await link(frame)

                async def tap_raw(data):
                    on_air.append((side, ARQFrame.from_bytes(data).session_id))
                    await raw(data)

                node._send_link_frame, node._radio_send = tap_link, tap_raw

            tap(node_tx, "TX")
            tap(node_rx, "RX")
            src = os.path.join(tmpdir, "succ.bin")
            with open(src, "wb") as f:
                f.write(os.urandom(1500))

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                ids = []
                for _ in range(3):
                    on_air.clear()
                    metrics, _ = await asyncio.gather(
                        node_tx.send_file(src),
                        node_rx.receive_file(output_dir=tmpdir, timeout_s=15.0),
                    )
                    sides = {side for side, _ in on_air}
                    self.assertEqual(sides, {"TX", "RX"})
                    self.assertEqual({sid for _, sid in on_air}, {metrics.session_id},
                                     "a frame carried a different session id")
                    self.assertGreater(len(on_air), 5)
                    ids.append(metrics.session_id)
                return ids

            try:
                ids = asyncio.run(run())
                self.assertEqual(len(set(ids)), 3)
                rx_ids = {s.session_id for s in node_rx.session_mgr.list_sessions(status="completed")}
                self.assertEqual(rx_ids, set(ids))
                self.assertEqual(node_rx.session_mgr.get_metrics(ids[0]).frames_foreign_dropped, 0)
            finally:
                node_tx.close()
                node_rx.close()

    def test_new_syn_before_meta_rebinds_rx(self):
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair
        from ptac.transport.arq import ARQFrame

        with tempfile.TemporaryDirectory() as tmpdir:
            radio_tx, radio_rx = create_loopback_pair()
            node_tx = ptac_main.PTACNode(radio=radio_tx, db_path=":memory:", receive_dir=tmpdir)
            node_rx = ptac_main.PTACNode(radio=radio_rx, db_path=":memory:", receive_dir=tmpdir)
            content = os.urandom(2048)
            src = os.path.join(tmpdir, "restart.bin")
            with open(src, "wb") as f:
                f.write(content)
            dead = "d" * 32

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                rx_task = asyncio.create_task(
                    node_rx.receive_file(output_dir=tmpdir, timeout_s=15.0)
                )
                # TX #1: one SYN, then dies.  Drain the SYN-ACK it never reads.
                await node_tx._send_link_frame(
                    ARQFrame(FrameType.SESSION_OPEN, 0, dead.encode(), dead)
                )
                await node_tx._receive_link_frame(timeout_ms=2000)
                metrics = await node_tx.send_file(src)  # TX #2, fresh session
                return metrics, await rx_task

            try:
                metrics, outpath = asyncio.run(run())
                with open(outpath, "rb") as f:
                    self.assertEqual(f.read(), content)
                rx_ok = [s.session_id for s in node_rx.session_mgr.list_sessions(status="completed")]
                self.assertEqual(rx_ok, [metrics.session_id])
                self.assertNotEqual(metrics.session_id, dead)
            finally:
                node_tx.close()
                node_rx.close()


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-26 — Immediate retransmission on NACK
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug26ImmediateNackRetransmit(unittest.TestCase):

    def test_nack_retransmits_immediately(self):
        from ptac.transport.arq import SelectiveRepeatARQ, ARQFrame

        async def run():
            sent: list[bytes] = []

            async def send(b): sent.append(b)
            async def recv(t):
                await asyncio.sleep(t / 1000)
                raise asyncio.TimeoutError()

            arq = SelectiveRepeatARQ(send, recv, window_size=4, ack_timeout=10.0,
                                     max_retries=3)
            frame = ARQFrame(FrameType.DATA, 5, b"payload", session_id="s26")
            # Outstanding tuple shape: (frame, retries, sent_at)
            arq._outstanding[5] = (frame, 0, time.monotonic() - 0.5)
            await arq._handle_nack(5)
            return sent, arq._outstanding[5][1]

        sent, retries = asyncio.run(run())
        self.assertEqual(len(sent), 1, "NACK must trigger an immediate retransmission")
        self.assertEqual(retries, 1, "retry counter must be incremented on NACK resend")


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-27 — unique_output_path (no silent overwrite)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug27UniqueOutputPath(unittest.TestCase):

    def test_no_overwrite_existing_file(self):
        from ptac.app.file_transfer import unique_output_path
        with tempfile.TemporaryDirectory() as tmp:
            # Free name → returned as-is
            p1 = unique_output_path(tmp, "data.bin")
            self.assertEqual(p1, os.path.join(tmp, "data.bin"))
            with open(p1, "wb") as f:
                f.write(b"original")
            # Taken name → numeric suffix
            p2 = unique_output_path(tmp, "data.bin")
            self.assertNotEqual(p2, p1)
            self.assertTrue(p2.endswith("data_1.bin"))
            with open(p2, "wb") as f:
                f.write(b"second")
            p3 = unique_output_path(tmp, "data.bin")
            self.assertTrue(p3.endswith("data_2.bin"))
            # Original content untouched
            with open(p1, "rb") as f:
                self.assertEqual(f.read(), b"original")

    def test_traversal_still_rejected(self):
        """safe_output_path clamps to basename and raises IntegrityError on
        degenerate names; unique_output_path inherits that behaviour."""
        from ptac.app.file_transfer import unique_output_path
        from ptac.exceptions import IntegrityError
        with tempfile.TemporaryDirectory() as tmp:
            # Directory components are stripped (basename clamping)
            self.assertEqual(unique_output_path(tmp, "../evil.bin"),
                             os.path.join(tmp, "evil.bin"))
            self.assertEqual(unique_output_path(tmp, "sub/dir.bin"),
                             os.path.join(tmp, "dir.bin"))
            # Degenerate names are rejected outright
            for bad in ("", "..", ".", "  "):
                with self.assertRaises(IntegrityError, msg=f"name={bad!r}"):
                    unique_output_path(tmp, bad)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-28 / BUG-29 — CC1101 receive() and get_rssi() robustness
# ═══════════════════════════════════════════════════════════════════════════════

class _StubTransport:
    """Minimal transport stub returning a fixed (status, payload) frame."""

    def __init__(self, status: int, payload: bytes = b""):
        self.status = status
        self.payload = payload

    async def send_command(self, cmd, payload=b"", timeout: float = 5.0, wait=True):
        return (self.status, self.payload)


class TestBug28Bug29RadioRobustness(unittest.TestCase):

    def _radio(self, status: int, payload: bytes = b""):
        from ptac.radio.cc1101 import PicoCC1101Radio
        r = PicoCC1101Radio(port="/dev/null", baudrate=921600)
        r._transport = _StubTransport(status, payload)
        r._initialized = True
        return r

    def test_receive_err_status_raises_radio_error(self):
        from ptac.exceptions import RadioError
        radio = self._radio(0x01, b"RX something went wrong")
        with self.assertRaises(RadioError):
            asyncio.run(radio.receive(timeout_ms=100))

    def test_receive_timeout_status_raises_timeout(self):
        from ptac.exceptions import RadioTimeoutError
        radio = self._radio(0x02, b"RX timeout")
        with self.assertRaises(RadioTimeoutError):
            asyncio.run(radio.receive(timeout_ms=100))

    def test_receive_valid_payload(self):
        radio = self._radio(0x00, b"\xde\xad\xbe\xef")
        data = asyncio.run(radio.receive(timeout_ms=100))
        self.assertEqual(data, b"\xde\xad\xbe\xef")

    def test_get_rssi_parse_failure_returns_none(self):
        radio = self._radio(0x00, b"RSSI raw=512 dbm=garbage")
        self.assertIsNone(asyncio.run(radio.get_rssi()))

    def test_get_rssi_valid(self):
        radio = self._radio(0x00, b"RSSI raw=512 dbm=-55.5")
        self.assertAlmostEqual(asyncio.run(radio.get_rssi()), -55.5)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-24 / BUG-30 — UART resync and Pico connect retries
# ═══════════════════════════════════════════════════════════════════════════════

def _frame(status: int, payload: bytes = b"") -> bytes:
    """Encode a binary response frame: [STATUS:1][LEN:2 LE][PAYLOAD]."""
    import struct
    return struct.pack("<BH", status, len(payload)) + payload


class _FakeSerial:
    """Minimal pyserial stand-in driven by a script of binary frame bytes."""

    def __init__(self, frames: list):
        self._frames = list(frames)
        self.writes: list = []
        self.reset_count = 0
        self.port = None
        self.baudrate = None
        self.timeout = None
        self.write_timeout = None
        self.opened = False

    def open(self):
        self.opened = True

    def close(self):
        self.opened = False

    @property
    def is_open(self):
        return self.opened

    def write(self, data):
        self.writes.append(bytes(data))

    def flush(self):
        pass

    def reset_input_buffer(self):
        self.reset_count += 1

    def read(self, n: int):
        """Serve the next response frame's bytes, one read() call at a time.

        A scripted ``b""`` entry stands for "the Pico stayed silent until the
        caller's deadline".  Real pyserial returns b"" per poll slice until the
        deadline passes; this fake has no clock, so it ends the read with the
        same observable result (no frame) by raising OSError.
        """
        if self._frames:
            frame = self._frames[0]
            if not frame:
                self._frames.pop(0)
                raise OSError("silent until deadline")
            chunk = frame[:n]
            self._frames[0] = frame[n:]
            if not self._frames[0]:
                self._frames.pop(0)
            return chunk
        return b""


class TestBug24Bug30UartRobustness(unittest.TestCase):

    def test_send_command_returns_binary_frame(self):
        """A valid ST_OK frame is returned as (status, payload) bytes."""
        from ptac.radio.cc1101 import PicoSerialTransport
        fake = _FakeSerial([_frame(0x00, b"0.3.0")])
        transport = PicoSerialTransport(port="/dev/null", baudrate=921600)
        transport._serial = fake
        resp = transport._blocking_send_command(0x09, b"", timeout=5.0)
        self.assertEqual(resp, (0x00, b"0.3.0"))
        self.assertEqual(fake.reset_count, 1, "input buffer must be reset before TX")
        self.assertEqual(fake.writes[0], b"\x09\x00\x00", "VER cmd frame expected")

    def test_send_command_reads_frame_payload_in_pieces(self):
        """Payload split across read() calls must still be assembled."""
        from ptac.radio.cc1101 import PicoSerialTransport
        frame = _frame(0x00, b"0123456789")
        # Serve header + payload byte-by-byte
        fake = _FakeSerial([frame[0:1], frame[1:2], frame[2:3], frame[3:]])
        transport = PicoSerialTransport(port="/dev/null", baudrate=921600)
        transport._serial = fake
        resp = transport._blocking_send_command(0x02, b"\xaa", timeout=5.0)
        self.assertEqual(resp, (0x00, b"0123456789"))

    def test_reads_do_not_reconfigure_the_port(self):
        """Assigning ser.timeout reconfigures the port (on Windows a full
        SetCommState, forwarded to the Pico over USB).  It must happen at most
        once, not on every read of every command."""
        from ptac.radio.cc1101 import PicoSerialTransport

        class Counting(_FakeSerial):
            sets = 0

            def __setattr__(self, k, v):
                if k == "timeout" and getattr(self, "opened", None) is not None:
                    type(self).sets += 1
                object.__setattr__(self, k, v)

        frames = [_frame(0x00, b"x" * 10) for _ in range(20)]
        fake = Counting(frames)
        Counting.sets = 0
        transport = PicoSerialTransport(port="/dev/null", baudrate=921600)
        transport._serial = fake
        for _ in range(20):
            self.assertEqual(transport._blocking_send_command(0x02, b"\xaa", timeout=1.0),
                             (0x00, b"x" * 10))
        self.assertLessEqual(Counting.sets, 1)

    def test_send_command_timeout_returns_none(self):
        """No response at all must map to None (caller -> TimeoutError)."""
        from ptac.radio.cc1101 import PicoSerialTransport
        fake = _FakeSerial([])
        transport = PicoSerialTransport(port="/dev/null", baudrate=921600)
        transport._serial = fake
        resp = transport._blocking_send_command(0x09, b"", timeout=0.05)
        self.assertIsNone(resp)

    def test_blocking_connect_retries_ver_probe(self):
        """Empty VER then in-place reset; boot banner accepted."""
        import types
        from unittest import mock
        from ptac.radio.cc1101 import PicoSerialTransport

        fake = _FakeSerial(
            [b"", b"", _frame(0x00, b"PTAC Pico Firmware v0.3.1")]
        )
        fake_serial_module = types.SimpleNamespace(Serial=lambda: fake, SerialException=OSError)

        transport = PicoSerialTransport(port="/dev/ttyFAKE0", baudrate=921600)
        with mock.patch.dict(sys.modules, {"serial": fake_serial_module}):
            with mock.patch("ptac.radio.cc1101.time.sleep"):
                ser, line = transport._blocking_connect()
        self.assertIn("PTAC Pico Firmware", line)
        self.assertIn(b"\x04", b"".join(fake.writes), "in-place Ctrl-D expected")

    def test_blocking_connect_gives_up_after_max_attempts(self):
        import types
        from unittest import mock
        from ptac.radio.cc1101 import PicoSerialTransport
        from ptac.exceptions import RadioInitError

        fake = _FakeSerial([])  # read() always b""
        fake_serial_module = types.SimpleNamespace(Serial=lambda: fake, SerialException=OSError)
        transport = PicoSerialTransport(port="/dev/ttyFAKE0", baudrate=921600)
        with mock.patch.dict(sys.modules, {"serial": fake_serial_module}):
            with mock.patch.object(
                PicoSerialTransport, "_wait_boot_banner", return_value=""
            ), mock.patch("ptac.radio.cc1101.time.sleep"):
                with self.assertRaises(RadioInitError):
                    transport._blocking_connect()
        ver_probes = [w for w in fake.writes if w == b"\x09\x00\x00"]
        # 2 pre-reset + 3 post-reset
        self.assertEqual(len(ver_probes), 5)

    def test_read_frame_rejects_repl_ascii_desync(self):
        """REPL \\r\\n must not be treated as a multi-kilobyte binary frame."""
        from ptac.radio.cc1101 import PicoSerialTransport
        # status=0x0D ('\\r'), length from '\\nm' would be huge — reject
        fake = _FakeSerial([b"\r\nmachine"])
        transport = PicoSerialTransport(port="/dev/null", baudrate=921600)
        self.assertIsNone(transport._blocking_read_frame(fake, timeout=2.0))


class TestWindowsHighResolutionTimer(unittest.TestCase):
    """The ARQ's timing budget is measured in single milliseconds, but Windows
    rounds every sleep to its system tick (15.625 ms by default).  On a
    default-resolution host each short wait on the half-duplex turnaround path
    costs a whole tick, which is why the *same* TX and the *same* hardware did
    a fraction of the throughput on one host and not the other.

    Measured with the repo's timing-faithful loopback (3 KB, PicoTiming):
    1.31-1.43 kbps at the default tick vs a stable 3.56 kbps at 1 ms, over
    alternating runs.  These tests pin the contract, not the machine speed.
    """

    def test_is_noop_off_windows(self):
        from unittest import mock

        from ptac.radio.cc1101 import _HighResolutionTimer
        t = _HighResolutionTimer()
        with mock.patch.object(sys, "platform", "linux"):
            self.assertFalse(t.start())
        self.assertFalse(t.active)

    def test_start_is_idempotent_and_stop_releases(self):
        from unittest import mock

        from ptac.radio.cc1101 import _HighResolutionTimer

        winmm = mock.Mock()
        winmm.timeBeginPeriod.return_value = 0
        t = _HighResolutionTimer()
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(_HighResolutionTimer, "_load_winmm",
                                  return_value=winmm):
            self.assertTrue(t.start())
            self.assertTrue(t.active)
            self.assertTrue(t.start())          # second call must not raise
            t.stop()
            self.assertFalse(t.active)
            t.stop()                             # idempotent
        winmm.timeBeginPeriod.assert_called_once_with(1)
        winmm.timeEndPeriod.assert_called_once_with(1)
        self.assertIsNone(t._winmm)

    def test_failed_time_begin_period_is_not_fatal(self):
        """A machine that refuses the request must degrade to the old
        behaviour, never break the link."""
        from unittest import mock

        from ptac.radio.cc1101 import _HighResolutionTimer

        winmm = mock.Mock()
        winmm.timeBeginPeriod.return_value = 1  # TIMERR_NOERROR is 0
        t = _HighResolutionTimer()
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(_HighResolutionTimer, "_load_winmm",
                                  return_value=winmm):
            self.assertFalse(t.start())
        self.assertFalse(t.active)
        winmm.timeEndPeriod.assert_not_called()


class TestTxPipeline(unittest.TestCase):
    """CMD_TX pipelining (firmware 0.7.0): one TX reply owed at a time.

    The host writes frame N+1 before reading N's OK, so the next frame is in
    the Pico's buffer when the radio frees up.  Replies arrive in command
    order; the transport must read exactly the owed ones, never flush them,
    and keep the stream in step when one of them is a failure.
    """

    @staticmethod
    def _transport(frames):
        from ptac.radio.cc1101 import PicoSerialTransport
        t = PicoSerialTransport(port="/dev/null", baudrate=921600)
        t._serial = _FakeSerial(frames)
        return t

    def test_pipelined_tx_leaves_its_reply_owed(self):
        t = self._transport([_frame(0x00, b"TX 1 bytes"), _frame(0x00, b"TX 1 bytes")])
        self.assertIs(t._blocking_send_command(0x02, b"\x01", 5.0, wait=False), True)
        self.assertEqual(len(t._serial._frames), 2, "read a reply nobody owed yet")
        self.assertIs(t._blocking_send_command(0x02, b"\x02", 5.0, wait=False), True)
        self.assertEqual(len(t._serial._frames), 1, "frame N's reply must be read, N+1's left owed")
        self.assertEqual(t._serial.reset_count, 1, "flushed the input with a reply owed")
        self.assertEqual(len(t._pending), 1)

    def test_next_command_reads_the_owed_reply_first(self):
        t = self._transport([_frame(0x00, b"TX 1 bytes"), _frame(0x02, b"RX timeout")])
        t._blocking_send_command(0x02, b"\x01", 5.0, wait=False)
        self.assertEqual(t._blocking_send_command(0x13, b"\x05\x00", 5.0), (0x02, b"RX timeout"))
        self.assertFalse(t._pending)
        self.assertEqual(t._serial.writes, [b"\x02\x01\x00\x01", b"\x13\x02\x00\x05\x00"])

    def test_failed_owed_reply_raises_with_the_stream_in_step(self):
        from ptac.radio.cc1101 import PipelinedTxError
        t = self._transport([_frame(0x01, b"TX TX FIFO underflow"), _frame(0x00, b"STATUS x"),
                             _frame(0x00, b"0.7.0")])
        t._blocking_send_command(0x02, b"\x01", 5.0, wait=False)
        with self.assertRaises(PipelinedTxError) as caught:
            t._blocking_send_command(0x05, b"", 5.0)
        self.assertIn("underflow", str(caught.exception))
        self.assertEqual(caught.exception.reply, (0x00, b"STATUS x"), "own reply was not read")
        self.assertFalse(t._pending)
        self.assertEqual(t._blocking_send_command(0x09, b"", 5.0), (0x00, b"0.7.0"))

    def test_timeout_on_an_owed_reply_forgets_it(self):
        t = self._transport([])
        t._blocking_send_command(0x02, b"\x01", 0.05, wait=False)
        self.assertIsNone(t._blocking_send_command(0x02, b"\x02", 0.05, wait=False))
        self.assertFalse(t._pending, "a lost reply would be awaited forever")

    def test_reconnect_forgets_a_reply_owed_on_the_old_port(self):
        import types
        from unittest import mock
        t = self._transport([])
        t._blocking_send_command(0x02, b"\x01", 5.0, wait=False)  # session ends owing it
        fake = _FakeSerial([_frame(0x00, b"INIT")])
        t._blocking_connect = lambda: (fake, "0.7.0")
        with mock.patch.dict(sys.modules, {"serial": types.ModuleType("serial")}):
            asyncio.run(t.connect())
        self.assertEqual(t._blocking_send_command(0x01, b"", 0.5), (0x00, b"INIT"))


class _PipeTransport:
    """Transport double that answers like the 0.7.0 firmware, replies in order."""

    def __init__(self, replies):
        self.replies = list(replies)  # one (status, payload) per command, in order
        self.calls = []
        self.owed = 0

    async def send_command(self, cmd, payload=b"", timeout=5.0, wait=True):
        from ptac.radio.cc1101 import PipelinedTxError
        self.calls.append((cmd, wait))
        self.owed += 1
        failed = own = None
        while self.owed > (0 if wait else 1):
            self.owed -= 1
            own = self.replies.pop(0)
            if self.owed and own[0] != 0x00:
                failed = own
        if failed:
            raise PipelinedTxError(failed[1].decode(), reply=own if wait else None)
        return own if wait else None


class TestTxPipelineRadio(unittest.TestCase):

    def _radio(self, replies):
        from ptac.radio.cc1101 import PicoCC1101Radio
        r = PicoCC1101Radio(port="/dev/null", baudrate=921600)
        r._transport = _PipeTransport(replies)
        r._initialized = r.tx_pipeline = True
        return r

    def test_initialize_enables_pipelining_from_firmware_0_7_0(self):
        from ptac.radio.cc1101 import PicoCC1101Radio
        for version, expected in (("0.6.0", False), ("0.7.0", True), ("0.10.1", True)):
            r = PicoCC1101Radio(port="/dev/null", baudrate=921600)
            r._transport = _PipeTransport([(0x00, b"INIT partnum=0x00 version=0x14")])
            r._transport.connect = lambda: asyncio.sleep(0)
            r._transport.version = version
            asyncio.run(r.initialize())
            self.assertIs(r.tx_pipeline, expected, version)

    def test_sends_are_handed_off_without_waiting_for_their_own_ok(self):
        r = self._radio([(0x00, b"TX")] * 3 + [(0x00, b"STATUS")])

        async def run():
            for _ in range(3):
                await r.send(b"\xa5" * 245)
            return await r.get_stats()

        stats = asyncio.run(run())
        self.assertEqual([c for c in r._transport.calls if c[0] == 0x02], [(0x02, False)] * 3)
        self.assertEqual((stats["tx_count"], stats["tx_errors"]), (3, 0))

    def test_a_late_tx_failure_recovers_and_fails_the_next_send(self):
        from ptac.exceptions import RadioPicoError
        from ptac.radio.cc1101 import CMD_INIT
        r = self._radio([(0x01, b"TX TX FIFO underflow"), (0x00, b"TX"), (0x00, b"INIT")])

        async def run():
            await r.send(b"frame N")
            await r.send(b"frame N+1")

        with self.assertRaises(RadioPicoError):
            asyncio.run(run())
        self.assertEqual(r._transport.calls[-1], (CMD_INIT, True), "radio left unrecovered")
        self.assertEqual(r._transport.owed, 0, "stream out of step after recovery")
        self.assertEqual((r._tx_count, r._tx_errors), (0, 1))

    def test_a_late_tx_failure_seen_by_receive_fails_it(self):
        from ptac.exceptions import RadioPicoError
        r = self._radio([(0x01, b"TX boom"), (0x00, b"pkt"), (0x00, b"INIT")])

        async def run():
            await r.send(b"ack")
            await r.receive(timeout_ms=50)

        with self.assertRaises(RadioPicoError):
            asyncio.run(run())

    def test_a_late_tx_failure_does_not_break_unrelated_commands(self):
        r = self._radio([(0x01, b"TX boom"), (0x00, b"STATUS marcstate=RX"), (0x00, b"INIT")])

        async def run():
            await r.send(b"last FILE_ACK")
            return await r.get_stats()

        stats = asyncio.run(run())
        self.assertEqual(stats["status"], "STATUS marcstate=RX")
        self.assertEqual(stats["tx_errors"], 1)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-25 — Honest loopback error models (BER + SharedMedium)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug25LoopbackFidelity(unittest.TestCase):

    def test_inject_bit_errors_deterministic_extremes(self):
        from ptac.radio.loopback import inject_bit_errors
        data = bytes(range(256))
        self.assertEqual(inject_bit_errors(data, 0.0), data)
        flipped = inject_bit_errors(data, 1.0)
        self.assertEqual(len(flipped), len(data))
        for a, b in zip(data, flipped):
            self.assertEqual(a ^ b, 0xFF, "ber=1.0 must flip every bit")
        self.assertEqual(inject_bit_errors(b"", 1.0), b"")

    def test_shared_medium_delivers_to_others_not_self(self):
        from ptac.radio.loopback import SharedMedium

        async def run():
            m = SharedMedium(data_rate_bps=1_000_000, latency_ms=0.1)
            qa = m.attach()
            qb = m.attach()
            await m.transmit(b"hello", qa)
            got_b = await asyncio.wait_for(qb.get(), timeout=2)
            self.assertEqual(got_b, b"hello")
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(qa.get(), timeout=0.2)

        asyncio.run(run())

    def test_shared_medium_collision_loses_both_frames(self):
        from ptac.radio.loopback import SharedMedium

        async def run():
            # 80 B frame at 800 bps = 0.8 s airtime — overlap guaranteed
            m = SharedMedium(data_rate_bps=800, latency_ms=0.0)
            qa = m.attach()
            qb = m.attach()
            t1 = asyncio.create_task(m.transmit(b"A" * 80, qa))
            await asyncio.sleep(0.05)
            t2 = asyncio.create_task(m.transmit(b"B" * 80, qb))
            await asyncio.gather(t1, t2)
            self.assertGreaterEqual(m.collisions, 1)
            for q in (qa, qb):
                with self.assertRaises(asyncio.TimeoutError):
                    await asyncio.wait_for(q.get(), timeout=0.3)

        asyncio.run(run())

    def test_create_loopback_pair_half_duplex(self):
        from ptac.radio.loopback import create_loopback_pair
        from ptac.exceptions import RadioTimeoutError

        async def run():
            a, b = create_loopback_pair(half_duplex=True, ber=0.0,
                                        data_rate_bps=1_000_000)
            await a.initialize()
            await b.initialize()
            await a.send(b"ping")
            got = await b.receive(timeout_ms=2000)
            self.assertEqual(got, b"ping")
            # A half-duplex node must never hear its own transmission
            with self.assertRaises(RadioTimeoutError):
                await a.receive(timeout_ms=200)
            await a.close()
            await b.close()

        asyncio.run(run())


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-31: FILE_META handshake (META → META-ACK with bounded retries)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug31FileMetaHandshake(unittest.TestCase):
    """FILE_META must not be a single point of failure: one lost META — or
    one lost META-ACK — must not kill the transfer."""

    def _make_nodes(self, tmpdir):
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        radio_tx, radio_rx = create_loopback_pair()
        node_tx = ptac_main.PTACNode(
            radio=radio_tx, db_path=":memory:", skip_syn=True,
            meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
        )
        node_rx = ptac_main.PTACNode(
            radio=radio_rx, db_path=":memory:", skip_syn=True,
            meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
        )
        return node_tx, node_rx, radio_tx, radio_rx

    def _run_transfer(self, node_tx, node_rx, radio_tx, radio_rx, tmpdir):
        content = os.urandom(2048)
        src = os.path.join(tmpdir, "meta_test.bin")
        with open(src, "wb") as f:
            f.write(content)

        async def run():
            await radio_tx.initialize()
            await radio_rx.initialize()
            tx_task = asyncio.create_task(node_tx.send_file(src))
            rx_task = asyncio.create_task(
                node_rx.receive_file(output_dir=tmpdir, timeout_s=15.0)
            )
            return await asyncio.gather(tx_task, rx_task)

        _, outpath = asyncio.run(run())
        with open(outpath, "rb") as f:
            self.assertEqual(f.read(), content)

    def test_meta_loss_recovered_by_retransmit(self):
        """Drop the FIRST FILE_META on air: TX must retransmit until the
        RX acknowledges, and the file must arrive intact."""
        with tempfile.TemporaryDirectory() as tmpdir:
            node_tx, node_rx, radio_tx, radio_rx = self._make_nodes(tmpdir)
            orig_send = node_tx._send_link_frame
            state = {"dropped": False, "meta_sends": 0}

            async def filtering_send(frame):
                if frame.frame_type == FrameType.FILE_META:
                    state["meta_sends"] += 1
                    if not state["dropped"]:
                        state["dropped"] = True
                        return  # swallowed on air
                await orig_send(frame)

            node_tx._send_link_frame = filtering_send
            try:
                self._run_transfer(node_tx, node_rx, radio_tx, radio_rx, tmpdir)
            finally:
                node_tx.close()
                node_rx.close()
            self.assertGreaterEqual(state["meta_sends"], 2)

    def test_meta_ack_loss_recovered_by_dup_meta_answer(self):
        """Drop the FIRST META-ACK: TX retransmits META while the RX is
        already in the ARQ data phase; the ARQ loop must re-answer the
        duplicate META so the sender can proceed."""
        with tempfile.TemporaryDirectory() as tmpdir:
            node_tx, node_rx, radio_tx, radio_rx = self._make_nodes(tmpdir)
            orig_rx_send = node_rx._send_link_frame
            orig_tx_send = node_tx._send_link_frame
            state = {"ack_dropped": False, "meta_sends": 0}

            async def rx_filtering_send(frame):
                if (frame.frame_type == FrameType.ACK
                        and frame.payload == b"META-ACK"
                        and not state["ack_dropped"]):
                    state["ack_dropped"] = True
                    return  # META-ACK swallowed on air
                await orig_rx_send(frame)

            async def tx_counting_send(frame):
                if frame.frame_type == FrameType.FILE_META:
                    state["meta_sends"] += 1
                await orig_tx_send(frame)

            node_rx._send_link_frame = rx_filtering_send
            node_tx._send_link_frame = tx_counting_send
            try:
                self._run_transfer(node_tx, node_rx, radio_tx, radio_rx, tmpdir)
            finally:
                node_tx.close()
                node_rx.close()
            self.assertTrue(state["ack_dropped"])
            self.assertGreaterEqual(state["meta_sends"], 2)

    def test_meta_retries_exhausted_raises(self):
        """If every FILE_META is lost, send_file must fail with
        TransportError after the bounded retry budget — not hang, and not
        burn the ARQ retry budget on DATA the RX is dropping."""
        from ptac.exceptions import TransportError as PTACTransportError

        with tempfile.TemporaryDirectory() as tmpdir:
            node_tx, _, radio_tx, _ = self._make_nodes(tmpdir)
            src = os.path.join(tmpdir, "lost.bin")
            with open(src, "wb") as f:
                f.write(os.urandom(1024))

            orig_send = node_tx._send_link_frame

            async def filtering_send(frame):
                if frame.frame_type == FrameType.FILE_META:
                    return  # all META frames swallowed on air
                await orig_send(frame)

            node_tx._send_link_frame = filtering_send

            async def run():
                await radio_tx.initialize()
                await node_tx.send_file(src)

            try:
                with self.assertRaises(PTACTransportError):
                    asyncio.run(run())
            finally:
                node_tx.close()


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-33: non-ASCII filename must not overflow the metadata payload
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug33NonAsciiFilename(unittest.TestCase):
    """A filename with ñ/tildes/emoji is truncated by BYTES, not chars, and
    serialised with ensure_ascii=False — so the metadata frame always fits one
    ARQ payload and the transfer completes instead of crashing encode_for_tx."""

    def _transfer(self, tmpdir, file_name):
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        radio_tx, radio_rx = create_loopback_pair()
        node_tx = ptac_main.PTACNode(
            radio=radio_tx, db_path=":memory:", skip_syn=True,
            meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
        )
        node_rx = ptac_main.PTACNode(
            radio=radio_rx, db_path=":memory:", skip_syn=True,
            meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
        )
        content = os.urandom(2048)
        src = os.path.join(tmpdir, file_name)
        with open(src, "wb") as f:
            f.write(content)

        async def run():
            await radio_tx.initialize()
            await radio_rx.initialize()
            tx = asyncio.create_task(node_tx.send_file(src))
            rx = asyncio.create_task(node_rx.receive_file(output_dir=tmpdir, timeout_s=15.0))
            return await asyncio.gather(tx, rx)

        try:
            _, outpath = asyncio.run(run())
        finally:
            node_tx.close()
            node_rx.close()
        with open(outpath, "rb") as f:
            self.assertEqual(f.read(), content)  # SHA-256-equivalent byte match

    def test_long_enye_name(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # 41 'ñ' used to blow the PAYLOAD_MAX_SIZE budget (342 B) and crash mid-send.
            self._transfer(tmpdir, "ñ" * 41 + ".bin")

    def test_accented_and_emoji_name(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self._transfer(tmpdir, "informe_médico_víctimas_🚑_terremoto.pdf")


# ═══════════════════════════════════════════════════════════════════════════════
#  Long filename must keep its extension (no more untyped "song" on the RX)
# ═══════════════════════════════════════════════════════════════════════════════

class TestFilenameExtensionPreserved(unittest.TestCase):
    """An over-long filename is shortened but keeps its suffix.

    The metadata budget forced a *tail* cut, so a long name arrived as "song"
    instead of "song.mp3" and the operator had to add the extension by hand on
    the receiver. ``fit_filename`` now truncates the stem and keeps the suffix.
    """

    def test_unit_keeps_extension_within_budget(self):
        from ptac.app.file_transfer import fit_filename
        out = fit_filename("a_very_long_song_title_that_overflows_the_budget.mp3", 24)
        self.assertTrue(out.endswith(".mp3"), out)
        self.assertLessEqual(len(out.encode("utf-8")), 24)
        self.assertGreater(len(out), len(".mp3"))  # keeps some stem, not just the dot

    def test_unit_short_name_is_untouched(self):
        from ptac.app.file_transfer import fit_filename
        self.assertEqual(fit_filename("map.pdf", 60), "map.pdf")

    def test_unit_cuts_on_utf8_bytes_not_chars(self):
        from ptac.app.file_transfer import fit_filename
        out = fit_filename("ñ" * 40 + ".pdf", 20)
        self.assertTrue(out.endswith(".pdf"), out)
        self.assertLessEqual(len(out.encode("utf-8")), 20)

    def test_unit_no_extension_falls_back_to_tail_cut(self):
        from ptac.app.file_transfer import fit_filename
        self.assertEqual(fit_filename("x" * 50, 10), "x" * 10)

    def test_unit_rejects_nonpositive_budget(self):
        from ptac.app.file_transfer import fit_filename
        with self.assertRaises(ValueError):
            fit_filename("a.bin", 0)

    def test_end_to_end_long_mp3_name_arrives_with_extension(self):
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        long_name = ("una_cancion_con_un_nombre_demasiado_largo_que_no_cabe_en_"
                     "un_payload_de_prueba.mp3")
        self.assertGreater(len(long_name.encode("utf-8")), 66)  # > filename budget

        with tempfile.TemporaryDirectory() as tmpdir:
            radio_tx, radio_rx = create_loopback_pair()
            node_tx = ptac_main.PTACNode(
                radio=radio_tx, db_path=":memory:", skip_syn=True,
                meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
            )
            node_rx = ptac_main.PTACNode(
                radio=radio_rx, db_path=":memory:", skip_syn=True,
                meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
            )
            content = os.urandom(2048)
            src = os.path.join(tmpdir, long_name)
            with open(src, "wb") as f:
                f.write(content)

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                return await asyncio.gather(
                    node_tx.send_file(src),
                    node_rx.receive_file(output_dir=tmpdir, timeout_s=15.0),
                )

            try:
                _, outpath = asyncio.run(run())
            finally:
                node_tx.close()
                node_rx.close()

            basename = os.path.basename(outpath)
            self.assertTrue(basename.endswith(".mp3"), basename)
            self.assertLess(len(basename), len(long_name))  # it was shortened
            with open(outpath, "rb") as f:
                self.assertEqual(f.read(), content)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-36: --timeout must bound the DATA phase too
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug36TimeoutBoundsDataPhase(unittest.TestCase):
    """The RX --timeout used to govern only SYN/FILE_META waits; the DATA
    phase then ran on its own 10 s x 50 = 500 s no-progress budget.  A sender
    dying mid-DATA was detected at 500 s even with --timeout 300.  The budget
    must now be derived from the deadline remaining when DATA starts."""

    def test_sender_death_detected_within_configured_timeout(self):
        import asyncio as aio
        import functools
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair
        from ptac.transport.arq import SelectiveRepeatARQ

        with tempfile.TemporaryDirectory() as tmpdir:
            radio_tx, radio_rx = create_loopback_pair()
            node_tx = ptac_main.PTACNode(
                radio=radio_tx, db_path=":memory:", skip_syn=True,
                meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
            )
            node_rx = ptac_main.PTACNode(
                radio=radio_rx, db_path=":memory:", skip_syn=True,
                meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
            )
            # Fast TX ARQ timers so the suite does not wait out the
            # production 2 s ACK timeout x 5 retries while the RX budget
            # (the thing under test) runs.
            node_tx._SelectiveRepeatARQ = functools.partial(
                SelectiveRepeatARQ, ack_timeout=0.2, max_retries=2,
            )
            src = os.path.join(tmpdir, "stalled.bin")
            with open(src, "wb") as f:
                f.write(os.urandom(1024))

            # Simulate a sender that dies right after the FILE_META
            # handshake: every DATA frame is swallowed on air.
            async def dead_sender_send(data: bytes) -> None:
                return

            node_tx._radio_send = dead_sender_send

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                tx = aio.create_task(node_tx.send_file(src))
                rx = aio.create_task(
                    node_rx.receive_file(output_dir=tmpdir, timeout_s=4.0)
                )
                return await aio.gather(tx, rx, return_exceptions=True)

            start = time.time()
            try:
                tx_res, rx_res = aio.run(run())
            finally:
                node_tx.close()
                node_rx.close()
            elapsed = time.time() - start

            # RX must fail on the no-progress budget derived from --timeout,
            # not the old fixed 500 s budget.
            self.assertIsInstance(rx_res, TransportError)
            self.assertIn("no progress", str(rx_res))
            # Generous margin over the 4 s budget, but far under 500 s.
            self.assertLess(elapsed, 30.0)
            # TX also fails (its DATA never gets ACKed) — never "completed".
            self.assertIsInstance(tx_res, TransportError)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-38: FILE_ACK withheld when SHA-256 fails — TX must not record success
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug38FileAckWithheldOnHashMismatch(unittest.TestCase):
    """If the decompressed payload fails SHA-256, the RX must discard the
    file, mark the session failed, and withhold FILE_ACK — so the TX dies on
    its FILE_END retry budget instead of recording a completed transfer."""

    def test_hash_mismatch_fails_both_sides_and_discards_file(self):
        import asyncio as aio
        import functools
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair
        from ptac.transport.arq import SelectiveRepeatARQ

        with tempfile.TemporaryDirectory() as tmpdir:
            radio_tx, radio_rx = create_loopback_pair()
            node_tx = ptac_main.PTACNode(
                radio=radio_tx, db_path=":memory:", skip_syn=True,
                meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
            )
            node_rx = ptac_main.PTACNode(
                radio=radio_rx, db_path=":memory:", skip_syn=True,
                meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
            )
            # Make the TX give up on its withheld FILE_ACK quickly instead
            # of burning the production 5 x 4 s FILE_END retry budget.
            node_tx._SelectiveRepeatARQ = functools.partial(
                SelectiveRepeatARQ, ack_timeout=0.2, file_end_max_retries=2,
            )

            content = os.urandom(1024)
            src_dir = os.path.join(tmpdir, "src")
            out_dir = os.path.join(tmpdir, "out")
            os.makedirs(src_dir)
            os.makedirs(out_dir)
            src = os.path.join(src_dir, "corrupt.bin")
            with open(src, "wb") as f:
                f.write(content)

            # Corrupt the payload after transport (simulates memory
            # corruption / buggy sender): decompression yields extra bytes
            # so the SHA-256 comparison cannot match.
            import ptac.app.file_transfer as ft
            orig_decompress = ft.decompress_file

            def corrupting_decompress(src, dst, algo, max_size, updaters=(), **kw):
                n = orig_decompress(src, dst, algo, max_size, updaters, **kw)
                for u in updaters:
                    u.update(b"CORRUPTED")
                return n

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                tx = aio.create_task(node_tx.send_file(src))
                rx = aio.create_task(
                    node_rx.receive_file(output_dir=out_dir, timeout_s=15.0)
                )
                return await aio.gather(tx, rx, return_exceptions=True)

            try:
                ft.decompress_file = corrupting_decompress
                tx_res, rx_res = aio.run(run())
            finally:
                ft.decompress_file = orig_decompress
                node_tx.close()
                node_rx.close()

            # RX: integrity failure, file discarded.
            self.assertIsInstance(rx_res, IntegrityError)
            self.assertFalse(
                os.path.exists(os.path.join(out_dir, "corrupt.bin")),
                "corrupted file must never be written to disk",
            )
            # Card #73: only the compressed .part survives — no decompressed
            # staging file, nothing under the final name.
            left = os.listdir(out_dir)
            self.assertEqual(len(left), 1, left)
            self.assertTrue(left[0].endswith(".part"), left)
            # TX: no FILE_ACK arrives, so it must NOT record success.
            # _answer_file_end_retries exhausts file_end_max_retries → TransportError.
            self.assertIsInstance(tx_res, TransportError)
            self.assertIn("FILE_END", str(tx_res))


# ═══════════════════════════════════════════════════════════════════════════════
#  Card #73 — Crash-safe staging + chunk-to-disk receive
# ═══════════════════════════════════════════════════════════════════════════════

class TestCard73Staging(unittest.TestCase):
    """Atomic staging, chunk sink, and block map (card #73)."""

    def test_out_of_order_offsets_reassemble_correctly(self):
        """Chunks delivered out of order land at the right seq offset."""
        from ptac.app.file_transfer import ChunkFileSink
        chunk = 138
        payloads = {
            0: b"A" * chunk,
            1: b"B" * chunk,
            2: b"C" * chunk,
            3: b"D" * 50,  # short final chunk
        }
        with tempfile.TemporaryDirectory() as d:
            part = os.path.join(d, "s.part")
            final = os.path.join(d, "out.bin")
            sink = ChunkFileSink(part, final, chunk_size=chunk)
            for seq in (0, 2, 1, 3):  # deliberately scrambled
                sink.write_chunk(seq, payloads[seq])
            sink.promote()
            with open(final, "rb") as f:
                got = f.read()
            expected = payloads[0] + payloads[1] + payloads[2] + payloads[3]
            self.assertEqual(got, expected)
            self.assertEqual(
                hashlib.sha256(got).hexdigest(),
                hashlib.sha256(expected).hexdigest(),
            )
            self.assertFalse(os.path.exists(part), ".part consumed by promote")

    def test_promote_appears_only_after_write_and_is_atomic(self):
        """The final name is created only by promote(), via os.replace."""
        from ptac.app.file_transfer import ChunkFileSink
        with tempfile.TemporaryDirectory() as d:
            part = os.path.join(d, "s.part")
            final = os.path.join(d, "out.bin")
            sink = ChunkFileSink(part, final, chunk_size=10)
            sink.write_chunk(0, b"0123456789")
            sink.write_chunk(1, b"abcde")
            # Before promote: only the .part exists, never the final name.
            self.assertTrue(os.path.exists(part))
            self.assertFalse(os.path.exists(final))
            sink.promote()
            self.assertTrue(os.path.exists(final))
            with open(final, "rb") as f:
                self.assertEqual(f.read(), b"0123456789abcde")

    def test_abort_preserves_part_without_final(self):
        """A simulated crash (abort before promote) leaves the .part, not the final."""
        from ptac.app.file_transfer import ChunkFileSink
        with tempfile.TemporaryDirectory() as d:
            part = os.path.join(d, "s.part")
            final = os.path.join(d, "out.bin")
            sink = ChunkFileSink(part, final, chunk_size=10)
            sink.write_chunk(0, b"0123456789")
            sink.write_chunk(1, b"XY")
            sink.abort()  # power-cut analogue: never promoted
            self.assertFalse(os.path.exists(final), "final name must not appear")
            self.assertTrue(os.path.exists(part), ".part must survive for inspection")
            with open(part, "rb") as f:
                # Bytes received so far are preserved at their offsets.
                self.assertEqual(f.read()[:12], b"0123456789XY")

    def test_promote_unique_never_clobbers_even_in_a_race(self):
        """BUG-27 through the atomic promotion: an existing name is never
        overwritten, even if it appears between the free-name check and the
        rename (another RX on the same directory)."""
        import ptac.app.file_transfer as ft
        with tempfile.TemporaryDirectory() as d:
            existing = os.path.join(d, "out.bin")
            with open(existing, "wb") as f:
                f.write(b"OLD")
            staging = os.path.join(d, "s.part.out")
            with open(staging, "wb") as f:
                f.write(b"NEW")
            real = ft.unique_output_path
            calls = {"n": 0}

            def racy(output_dir, name):  # 1st answer is stale: the name was just taken
                calls["n"] += 1
                return existing if calls["n"] == 1 else real(output_dir, name)

            ft.unique_output_path = racy
            try:
                final = ft.promote_unique(staging, d, "out.bin")
            finally:
                ft.unique_output_path = real
            self.assertEqual(final, os.path.join(d, "out_1.bin"))
            with open(existing, "rb") as f:
                self.assertEqual(f.read(), b"OLD", "existing file was clobbered")
            with open(final, "rb") as f:
                self.assertEqual(f.read(), b"NEW")
            self.assertFalse(os.path.exists(staging))

    def test_cut_just_before_rename_leaves_no_final(self):
        """Power cut at the very last step: the final name never appears and
        the staging file still holds every byte."""
        import ptac.app.file_transfer as ft
        with tempfile.TemporaryDirectory() as d:
            staging = os.path.join(d, "s.part.out")
            with open(staging, "wb") as f:
                f.write(b"all-the-bytes")

            def cut(*a, **k):
                raise KeyboardInterrupt("power cut")

            orig_link, orig_replace = ft.os.link, ft.os.replace
            ft.os.link = ft.os.replace = cut
            try:
                with self.assertRaises(KeyboardInterrupt):
                    ft.promote_unique(staging, d, "out.bin")
            finally:
                ft.os.link, ft.os.replace = orig_link, orig_replace
            self.assertFalse(os.path.exists(os.path.join(d, "out.bin")))
            with open(staging, "rb") as f:
                self.assertEqual(f.read(), b"all-the-bytes")

    def test_decompress_file_streams_with_bounded_ram(self):
        """Streaming decompress+hash: peak Python allocation stays O(chunk),
        not O(file) — the same bound for a 1 MiB and an 8 MiB file."""
        import tracemalloc
        from ptac.app.file_transfer import compress, decompress_file
        peaks = []
        with tempfile.TemporaryDirectory() as d:
            for mib in (1, 8):
                data = os.urandom(256 * 1024) * (4 * mib)  # compressible, mib MiB
                src = os.path.join(d, f"{mib}.lz4")
                with open(src, "wb") as f:
                    f.write(compress(data))
                del data
                h = hashlib.sha256()
                tracemalloc.start()
                n = decompress_file(src, os.path.join(d, f"{mib}.out"), "lz4",
                                    max_size=mib << 20, updaters=(h,))
                peaks.append(tracemalloc.get_traced_memory()[1])
                tracemalloc.stop()
                self.assertEqual(n, mib << 20)
                with open(os.path.join(d, f"{mib}.out"), "rb") as f:
                    self.assertEqual(hashlib.sha256(f.read()).hexdigest(), h.hexdigest())
        self.assertLess(peaks[1], 1 << 20, f"peak {peaks[1]} B scales with the file")
        self.assertLess(peaks[1], peaks[0] * 2 + (256 << 10))

    def test_decompress_file_rejects_bomb_and_truncation(self):
        from ptac.app.file_transfer import compress, decompress_file
        from ptac.exceptions import CompressionError
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "c.lz4")
            blob = compress(b"Z" * 100_000)
            with open(src, "wb") as f:
                f.write(blob)
            with self.assertRaises(IntegrityError):  # inflates past declared size
                decompress_file(src, os.path.join(d, "o"), "lz4", max_size=1000)
            with open(src, "wb") as f:
                f.write(blob[: len(blob) // 2])
            with self.assertRaises(CompressionError):
                decompress_file(src, os.path.join(d, "o"), "lz4", max_size=100_000)

    def test_block_map_and_part_after_cut(self):
        """N chunks expected, cut after 0,1,2,4 arrive: the block map names
        exactly those, and the .part holds them at their offsets."""
        from ptac.app.file_transfer import ChunkFileSink
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ
        from ptac.exceptions import TransportError as PTACTransportError

        q: asyncio.Queue = asyncio.Queue()

        async def send(b): pass
        async def recv(t): return await asyncio.wait_for(q.get(), timeout=t / 1000)

        rx = SelectiveRepeatARQ(send, recv, window_size=8, ack_timeout=0.2)
        chunk = 10
        with tempfile.TemporaryDirectory() as d:
            part = os.path.join(d, "sid.part")
            sink = ChunkFileSink(part, "", chunk_size=chunk)

            async def run():
                for s in (0, 1, 2, 4):
                    await q.put(ARQFrame(FrameType.DATA, s, bytes([65 + s]) * chunk, "sid").to_bytes())
                with self.assertRaises(PTACTransportError):  # sender died
                    await rx.receive(timeout_per_frame=0.2, max_consecutive_timeouts=2,
                                     session_id="sid", expected_total=6, on_chunk=sink.write_chunk)

            asyncio.run(run())
            sink.abort()
            bm = rx.received_block_map()
            got = [s for s in range(6) if bm[s >> 3] & (1 << (s & 7))]
            self.assertEqual(got, [0, 1, 2, 4])
            self.assertEqual(rx._recv_buffer, {}, "sink path must not keep chunks in RAM")
            with open(part, "rb") as f:
                blob = f.read()
            self.assertEqual(len(blob), 5 * chunk)
            self.assertEqual(blob[:3 * chunk], b"A" * chunk + b"B" * chunk + b"C" * chunk)
            self.assertEqual(blob[4 * chunk:], b"E" * chunk)

    def _nodes(self, tmpdir, **kw):
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair
        a, b = create_loopback_pair()
        tx = ptac_main.PTACNode(radio=a, db_path=":memory:", receive_dir=tmpdir, **kw)
        rx = ptac_main.PTACNode(radio=b, db_path=":memory:", receive_dir=tmpdir, **kw)
        return tx, rx, a, b

    def test_rf_cut_keeps_part_and_never_creates_final(self):
        """Integration: the sender goes off-air after K DATA frames.  The RX
        fails, the .part holds exactly the first K chunks, no final name —
        and a restarted transfer of the same file resumes at chunk K."""
        K = 4
        with tempfile.TemporaryDirectory() as tmpdir:
            out = os.path.join(tmpdir, "out")
            node_tx, node_rx, a, b = self._nodes(tmpdir, compression="none")
            content = os.urandom(PAYLOAD_MAX_SIZE * 10)
            src = os.path.join(tmpdir, "cut.bin")
            with open(src, "wb") as f:
                f.write(content)
            from ptac.transport.arq import ARQFrame
            raw = node_tx._radio_send

            async def off_air_after_k(data):
                f = ARQFrame.from_bytes(data)
                if f.frame_type == FrameType.DATA and f.seq >= K:
                    return  # RF cut
                await raw(data)

            node_tx._radio_send = off_air_after_k

            async def run():
                await a.initialize()
                await b.initialize()
                tx = asyncio.create_task(node_tx.send_file(src))
                try:
                    with self.assertRaises(Exception):
                        await node_rx.receive_file(output_dir=out, timeout_s=4.0)
                finally:
                    tx.cancel()
                    await asyncio.gather(tx, return_exceptions=True)

            try:
                asyncio.run(run())
                left = sorted(os.listdir(out))
                self.assertEqual(len(left), 2, left)  # the .part and its chunk map
                part = next(n for n in left if n.endswith(".part"))
                self.assertIn(part + ".map", left)
                with open(os.path.join(out, part), "rb") as f:
                    self.assertEqual(f.read(), content[: K * PAYLOAD_MAX_SIZE])
                self.assertEqual([s.status for s in node_rx.session_mgr.list_sessions()], ["failed"])
            finally:
                node_tx.close()
                node_rx.close()

            # ── Resume across restarts: a fresh TX (new process, new session id)
            # and a fresh RX pick up at chunk K; nothing below K goes on air. ──
            node_tx, node_rx, a, b = self._nodes(tmpdir, compression="none")
            raw2 = node_tx._radio_send
            sent_seqs = []

            async def tap(data):
                f = ARQFrame.from_bytes(data)
                if f.frame_type == FrameType.DATA:
                    sent_seqs.append(f.seq)
                await raw2(data)

            node_tx._radio_send = tap

            async def resume():
                await a.initialize()
                await b.initialize()
                return await asyncio.gather(
                    node_tx.send_file(src),
                    node_rx.receive_file(output_dir=out, timeout_s=15.0),
                )

            try:
                metrics, outpath = asyncio.run(resume())
                with open(outpath, "rb") as f:
                    self.assertEqual(f.read(), content)
                self.assertTrue(sent_seqs)
                self.assertEqual(min(sent_seqs), K, "chunks the RX already held were re-sent")
                self.assertEqual(os.listdir(out), ["cut.bin"], "staging residue left behind")
            finally:
                node_tx.close()
                node_rx.close()

    def test_concurrent_same_name_sessions_and_no_residue(self):
        """Two pairs deliver the same file name into one directory at the same
        time: per-session staging keeps them apart, both arrive intact under
        distinct names, and no .part/.out residue is left."""
        with tempfile.TemporaryDirectory() as tmpdir:
            out = os.path.join(tmpdir, "out")
            pairs = [self._nodes(tmpdir) for _ in range(2)]
            contents = [os.urandom(3000), os.urandom(3000)]
            srcs = []
            for i, c in enumerate(contents):
                os.makedirs(os.path.join(tmpdir, str(i)))
                srcs.append(os.path.join(tmpdir, str(i), "same.bin"))
                with open(srcs[-1], "wb") as f:
                    f.write(c)

            async def run():
                jobs = []
                for (tx, rx, a, b), src in zip(pairs, srcs):
                    await a.initialize()
                    await b.initialize()
                    jobs += [tx.send_file(src), rx.receive_file(output_dir=out, timeout_s=15.0)]
                return await asyncio.gather(*jobs)

            try:
                res = asyncio.run(run())
                paths = [res[1], res[3]]
                self.assertNotEqual(paths[0], paths[1])
                for p, c in zip(paths, contents):
                    with open(p, "rb") as f:
                        self.assertEqual(f.read(), c)
                self.assertEqual(sorted(os.listdir(out)), ["same.bin", "same_1.bin"])
            finally:
                for tx, rx, _, _ in pairs:
                    tx.close()
                    rx.close()

    def test_arq_sink_receives_out_of_order_and_tracks_block_map(self):
        """arq.receive(on_chunk=...) streams chunks out of order and sets the bitmap."""
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ
        from ptac.exceptions import ARQTimeoutError

        tx_q, rx_q = asyncio.Queue(), asyncio.Queue()

        async def send_rx(data):  # RX → TX (ACKs)
            await rx_q.put(data)

        async def recv_rx(timeout_ms):
            try:
                return await asyncio.wait_for(tx_q.get(), timeout=timeout_ms / 1000)
            except asyncio.TimeoutError:
                raise ARQTimeoutError("timeout")

        rx = SelectiveRepeatARQ(
            send_callback=send_rx, recv_callback=recv_rx,
            window_size=8, ack_timeout=1.0,
        )
        written: dict[int, bytes] = {}

        async def feed():
            # Deliver 0,1,3,4 then 2 (gap filled late), out of contiguity order.
            for seq in (0, 1, 3, 4, 2):
                frame = ARQFrame(FrameType.DATA, seq, b"P%03d" % seq, session_id="s")
                await tx_q.put(frame.to_bytes())
            # Then FILE_END to complete.
            await tx_q.put(ARQFrame(FrameType.FILE_END, 5, b"", session_id="s").to_bytes())

        async def run():
            feeder = asyncio.create_task(feed())
            result = await rx.receive(
                timeout_per_frame=2.0, session_id="s", expected_total=5,
                on_chunk=lambda seq, payload: written.__setitem__(seq, payload),
            )
            await feeder
            return result

        result = asyncio.run(run())
        self.assertEqual(result, [], "sink path returns no in-RAM list")
        self.assertEqual(set(written), {0, 1, 2, 3, 4})
        self.assertEqual(written[2], b"P002")
        # Block map reports exactly the accepted seqs.
        bm = rx.received_block_map()
        for seq in range(5):
            self.assertTrue(bm[seq >> 3] & (1 << (seq & 7)), f"seq {seq} missing from map")





# ═══════════════════════════════════════════════════════════════════════════════
#  Card #72 — Reactive gap NACK
# ═══════════════════════════════════════════════════════════════════════════════

class TestCard72GapNack(unittest.TestCase):
    """Reactive gap NACK: payload codec, RX idle timer, TX multi-gap repair."""

    def test_gap_nack_payload_round_trip(self):
        from ptac.transport.arq import encode_gap_nack, parse_gap_nack
        self.assertEqual(parse_gap_nack(encode_gap_nack([2, 5, 7])), [2, 5, 7])
        # Dedup preserved on encode.
        self.assertEqual(parse_gap_nack(encode_gap_nack([3, 3, 3])), [3])

    def test_gap_nack_parse_is_hardened(self):
        """Malformed/legacy/truncated payloads yield [] — never raise."""
        from ptac.transport.arq import parse_gap_nack, encode_gap_nack
        self.assertEqual(parse_gap_nack(b""), [])
        self.assertEqual(parse_gap_nack(b"OOO"), [])            # legacy window-NACK
        self.assertEqual(parse_gap_nack(b"G\x05\x00\x02"), [])  # claims 5, has 1
        self.assertEqual(parse_gap_nack(b"\xffnonsense"), [])
        # A valid prefix with trailing junk still parses exactly `count` seqs.
        self.assertEqual(parse_gap_nack(encode_gap_nack([9]) + b"junk"), [9])

    def _make_rx(self):
        """A receiver whose outbound frames are captured in a list."""
        from ptac.transport.arq import SelectiveRepeatARQ
        from ptac.exceptions import ARQTimeoutError
        sent: list = []

        async def send_rx(data):
            sent.append(data)

        async def recv_rx(timeout_ms):
            raise ARQTimeoutError("idle")

        rx = SelectiveRepeatARQ(
            send_callback=send_rx, recv_callback=recv_rx,
            window_size=8, ack_timeout=1.0,
        )
        # Make the idle timer fire fast in tests.
        rx._rx_nack_idle = 0.05
        rx._rx_nack_min_interval = 0.0
        return rx, sent

    def test_rx_emits_gap_nack_for_internal_hole(self):
        """Hole at seq 2 (have 0,1,3,4): RX names 2 after idle."""
        from ptac.transport.arq import ARQFrame, parse_gap_nack
        rx, sent = self._make_rx()

        async def run():
            for seq in (0, 1, 3, 4):
                await rx._process_received_frame(
                    ARQFrame(FrameType.DATA, seq, b"x", session_id="s"), 1.0
                )
            await asyncio.sleep(0.06)
            await rx._maybe_send_gap_nack("s")

        asyncio.run(run())
        nacks = [ARQFrame.from_bytes(d) for d in sent
                 if ARQFrame.from_bytes(d).frame_type == FrameType.NACK]
        self.assertTrue(nacks, "RX must emit a gap NACK for an internal hole")
        self.assertIn(2, parse_gap_nack(nacks[-1].payload))
        self.assertNotIn(0, parse_gap_nack(nacks[-1].payload))

    def test_no_advance_invariant_timer_keyed_to_contiguity(self):
        """The most important test: repeated in-window traffic that does NOT
        fill the hole must still let the NACK fire — the idle timer keys off
        contiguity advance, not frame arrival."""
        from ptac.transport.arq import ARQFrame
        rx, sent = self._make_rx()

        async def run():
            await rx._process_received_frame(
                ARQFrame(FrameType.DATA, 0, b"x", session_id="s"), 1.0
            )  # expected advances to 1 — hole at 1
            fired = False
            for _ in range(6):
                for seq in (3, 4, 5, 6, 7):
                    await rx._process_received_frame(
                        ARQFrame(FrameType.DATA, seq, b"x", session_id="s"), 1.0
                    )
                await asyncio.sleep(0.02)
                before = rx.nacks_sent
                await rx._maybe_send_gap_nack("s")
                if rx.nacks_sent > before:
                    fired = True
            return fired

        self.assertTrue(asyncio.run(run()),
                        "NACK must fire despite continuous non-advancing traffic")

    def test_no_nack_when_progress_is_clean(self):
        """A transfer advancing contiguously emits no gap NACK."""
        from ptac.transport.arq import ARQFrame
        rx, sent = self._make_rx()

        async def run():
            for seq in range(5):  # fully contiguous
                await rx._process_received_frame(
                    ARQFrame(FrameType.DATA, seq, b"x", session_id="s"), 1.0
                )
                await asyncio.sleep(0.02)
                await rx._maybe_send_gap_nack("s")

        asyncio.run(run())
        self.assertEqual(rx.nacks_sent, 0, "no hole \u21d2 no reactive NACK")

    def test_rx_nack_budget_bounds_storm(self):
        """RX stops emitting once the per-session budget is spent."""
        from ptac.transport.arq import ARQFrame
        rx, sent = self._make_rx()
        rx._rx_nack_budget = 2

        async def run():
            await rx._process_received_frame(
                ARQFrame(FrameType.DATA, 0, b"x", session_id="s"), 1.0
            )
            await rx._process_received_frame(
                ARQFrame(FrameType.DATA, 2, b"x", session_id="s"), 1.0
            )  # hole at 1
            for _ in range(6):
                await asyncio.sleep(0.02)
                await rx._maybe_send_gap_nack("s")

        asyncio.run(run())
        self.assertEqual(rx.nacks_sent, 2, "budget must cap reactive NACKs")

    def test_rx_names_every_hole(self):
        """Holes at 2 and 5 (have 0,1,3,4,6,7): one NACK names both."""
        from ptac.transport.arq import ARQFrame, parse_gap_nack
        rx, sent = self._make_rx()

        async def run():
            for seq in (0, 1, 3, 4, 6, 7):
                await rx._process_received_frame(ARQFrame(FrameType.DATA, seq, b"x", "s"), 1.0)
            await asyncio.sleep(0.06)
            await rx._maybe_send_gap_nack("s")

        asyncio.run(run())
        nacks = [f for f in map(ARQFrame.from_bytes, sent) if f.frame_type == FrameType.NACK]
        # Block ACK: seq 7 ends a block, so the receiver already NACKs both holes
        # there; the idle path (min interval 0 in this fixture) may repeat it.
        self.assertTrue(nacks)
        for nack in nacks:
            self.assertEqual(parse_gap_nack(nack.payload), [2, 5])

    def test_rx_nack_min_interval_rate_limit(self):
        """Within the min interval a second NACK is suppressed."""
        from ptac.transport.arq import ARQFrame
        rx, _ = self._make_rx()
        rx._rx_nack_min_interval = 10.0

        async def run():
            for seq in (0, 2):
                await rx._process_received_frame(ARQFrame(FrameType.DATA, seq, b"x", "s"), 1.0)
            for _ in range(4):
                await asyncio.sleep(0.06)
                await rx._maybe_send_gap_nack("s")

        asyncio.run(run())
        self.assertEqual(rx.nacks_sent, 1)

    def test_budget_spent_falls_back_to_no_progress_budget(self):
        """Hole, mute sender: RX spends its NACK budget, then the existing
        no-progress budget ends the transfer — no infinite NACK loop."""
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ
        q: asyncio.Queue = asyncio.Queue()
        sent: list = []

        async def send(b): sent.append(b)
        async def recv(t): return await asyncio.wait_for(q.get(), timeout=t / 1000)

        rx = SelectiveRepeatARQ(send, recv, window_size=8, ack_timeout=0.2)
        rx._rx_nack_idle = 0.05
        rx._rx_nack_min_interval = 0.0
        orig_reset = rx.reset_session

        def reset_with_small_budget():
            orig_reset()
            rx._rx_nack_budget = 2

        rx.reset_session = reset_with_small_budget

        async def run():
            for seq in (0, 2):
                await q.put(ARQFrame(FrameType.DATA, seq, b"x", "s").to_bytes())
            with self.assertRaises(TransportError):
                await rx.receive(timeout_per_frame=0.1, max_consecutive_timeouts=8,
                                 session_id="s", expected_total=4)

        asyncio.run(run())
        self.assertEqual(rx.nacks_sent, 2)

    def test_duplicate_seqs_in_nack_retransmit_once(self):
        """A NACK listing the same seq many times must not burn its retry
        budget: each outstanding seq is retransmitted at most once per NACK."""
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ

        async def recv_tx(timeout_ms):
            from ptac.exceptions import ARQTimeoutError
            raise ARQTimeoutError("idle")

        resent: list = []

        async def send_tx(data):
            resent.append(ARQFrame.from_bytes(data).seq)

        tx = SelectiveRepeatARQ(send_callback=send_tx, recv_callback=recv_tx,
                                window_size=8, ack_timeout=1.0, max_retries=3)
        tx._outstanding[2] = (ARQFrame(FrameType.DATA, 2, b"d", "s"), 0, 0.0)
        hostile = b"G\x05" + struct.pack(">H", 2) * 5
        asyncio.run(tx._handle_nack(2, hostile))
        self.assertEqual(resent, [2])
        self.assertIsNone(tx._error)

    def test_single_loss_repaired_by_nack_before_rto(self):
        """End to end over a queue link: DATA seq 2 is lost once.  The RX's
        gap NACK gets it back well before the sender's own RTO, and only seq 2
        is retransmitted."""
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ
        from ptac.exceptions import ARQTimeoutError

        async def run():
            to_rx: asyncio.Queue = asyncio.Queue()
            to_tx: asyncio.Queue = asyncio.Queue()
            seen = {}

            async def tx_send(b):
                f = ARQFrame.from_bytes(b)
                if f.frame_type == FrameType.DATA:
                    seen[f.seq] = seen.get(f.seq, 0) + 1
                    if f.seq == 2 and seen[2] == 1:
                        return  # lost on air
                    if f.seq == 2:
                        seen["repair_at"] = time.monotonic()
                await to_rx.put(b)

            async def rx_send(b): await to_tx.put(b)

            def recv_from(q):
                async def recv(t):
                    try:
                        return await asyncio.wait_for(q.get(), timeout=t / 1000)
                    except asyncio.TimeoutError:
                        raise ARQTimeoutError("idle")
                return recv

            tx = SelectiveRepeatARQ(tx_send, recv_from(to_tx), window_size=8, ack_timeout=3.0)
            rx = SelectiveRepeatARQ(rx_send, recv_from(to_rx), window_size=8, ack_timeout=3.0)
            rx._rx_nack_idle = 0.1
            payloads = [b"p%d" % i for i in range(6)]
            t0 = time.monotonic()
            send = asyncio.create_task(tx.send(payloads, session_id="s"))
            got = await rx.receive(timeout_per_frame=0.05, max_consecutive_timeouts=200,
                                   session_id="s", expected_total=6)
            await asyncio.wait_for(send, timeout=30)
            elapsed = seen.pop("repair_at") - t0  # not receive(): it lingers for FILE_END
            return got, payloads, seen, elapsed, tx.nacks_received

        got, payloads, seen, elapsed, nacks = asyncio.run(run())
        self.assertEqual(got, payloads)
        self.assertEqual({s for s, n in seen.items() if n > 1}, {2}, seen)
        self.assertGreaterEqual(nacks, 1)
        self.assertLess(elapsed, 3.0, "repair waited for the RTO instead of the NACK")

    def test_tx_handles_multi_gap_nack_in_one_pass(self):
        """One NACK naming 2 and 5 repairs both without any RTO: 2 goes out at
        once, 5 on the very next ACK (clocked, never a back-to-back burst)."""
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ, encode_gap_nack
        from ptac.exceptions import ARQTimeoutError

        inbox = [ARQFrame(FrameType.NACK, 2, encode_gap_nack([2, 5]), "s"),
                 ARQFrame(FrameType.ACK, 0, b"OK", "s")]

        async def recv_tx(timeout_ms):
            if inbox:
                return inbox.pop(0).to_bytes()
            await asyncio.sleep(timeout_ms / 1000)
            raise ARQTimeoutError("idle")

        resent: list = []

        async def send_tx(data):
            resent.append(ARQFrame.from_bytes(data).seq)
            if len(resent) == 1:
                self.assertEqual(len(inbox), 1, "5 must wait for the ACK, not burst")

        tx = SelectiveRepeatARQ(send_callback=send_tx, recv_callback=recv_tx,
                                window_size=8, ack_timeout=10.0)
        for seq in (0, 2, 5):
            tx._outstanding[seq] = (ARQFrame(FrameType.DATA, seq, b"d", "s"), 0, time.monotonic())
        tx._send_started_at = time.monotonic()

        async def run():
            listener = asyncio.create_task(tx._ack_listener(99, "s"))
            await asyncio.sleep(0.3)  # ≪ the 10 s RTO
            listener.cancel()
            await asyncio.gather(listener, return_exceptions=True)

        asyncio.run(run())
        self.assertEqual(resent, [2, 5], "both gaps repaired, lowest first, no RTO")
        self.assertEqual(tx.nacks_received, 1)

    def test_rx_idle_timer_not_quantised_by_timeout_per_frame(self):
        """Production listens 10 s per receive call.  With a hole pending, the
        RX must still NACK after ~ARQ_RX_NACK_IDLE_MS, not after 10 s."""
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ
        from ptac.exceptions import ARQTimeoutError
        q: asyncio.Queue = asyncio.Queue()
        sent: list = []

        async def send(b): sent.append(b)

        async def recv(t):
            try:
                return await asyncio.wait_for(q.get(), timeout=t / 1000)
            except asyncio.TimeoutError:
                raise ARQTimeoutError("idle")

        rx = SelectiveRepeatARQ(send, recv, window_size=8, ack_timeout=1.0)
        rx._rx_nack_idle = 0.2

        async def run():
            for seq in (0, 2):
                await q.put(ARQFrame(FrameType.DATA, seq, b"x", "s").to_bytes())
            task = asyncio.create_task(rx.receive(timeout_per_frame=10.0, session_id="s",
                                                  expected_total=4))
            await asyncio.sleep(1.0)
            n = rx.nacks_sent
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return n

        self.assertGreaterEqual(asyncio.run(run()), 1)

    def test_e2e_degraded_half_duplex_channel(self):
        """Integration: 10% frame loss on a half-duplex shared medium.  The
        transfer completes with SHA-256 verified and no max-retries death,
        and the repairs come from gap NACKs."""
        import random
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        random.seed(72)
        with tempfile.TemporaryDirectory() as tmpdir:
            # Real frame loss: drop 10% of what each side hears.  error_rate
            # only flips one byte, which RS repairs — the losses this test used
            # to see were per-frame-ACK collisions, which block ACK removed.
            a, b = create_loopback_pair(half_duplex=True, latency_ms=2)
            for r in (a, b):
                async def lossy(timeout_ms=2000, _o=r.receive):
                    while True:
                        pkt = await _o(timeout_ms=timeout_ms)
                        if random.random() >= 0.1:
                            return pkt
                r.receive = lossy
            tx = ptac_main.PTACNode(radio=a, db_path=":memory:", compression="none", receive_dir=tmpdir)
            rx = ptac_main.PTACNode(radio=b, db_path=":memory:", compression="none", receive_dir=tmpdir)
            content = os.urandom(3000)
            src = os.path.join(tmpdir, "deg.bin")
            with open(src, "wb") as f:
                f.write(content)

            async def run():
                await a.initialize()
                await b.initialize()
                return await asyncio.gather(
                    tx.send_file(src), rx.receive_file(output_dir=tmpdir, timeout_s=120.0)
                )

            try:
                metrics, out = asyncio.run(run())
                with open(out, "rb") as f:
                    self.assertEqual(hashlib.sha256(f.read()).digest(), hashlib.sha256(content).digest())
                self.assertGreater(metrics.nacks_received, 0)
                self.assertGreater(rx.session_mgr.get_metrics(metrics.session_id).nacks_sent, 0)
            finally:
                tx.close()
                rx.close()

    def test_tx_ignores_nacked_seqs_not_outstanding(self):
        """A NACK naming already-acked/bogus seqs retransmits nothing, no crash."""
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ, encode_gap_nack

        async def recv_tx(timeout_ms):
            from ptac.exceptions import ARQTimeoutError
            raise ARQTimeoutError("idle")

        resent: list = []

        async def send_tx(data):
            resent.append(data)

        tx = SelectiveRepeatARQ(send_callback=send_tx, recv_callback=recv_tx,
                                window_size=8, ack_timeout=1.0)

        async def run():
            await tx._handle_nack(0, encode_gap_nack([99, 100]))

        asyncio.run(run())
        self.assertEqual(resent, [], "no retransmission for unknown seqs")


# ═══════════════════════════════════════════════════════════════════════════════
#  Run
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    unittest.main(verbosity=2)



# ═══════════════════════════════════════════════════════════════════════════════
#  Half-duplex timing (Windows→Ubuntu failure, "fast then stalls") + peer name
# ═══════════════════════════════════════════════════════════════════════════════

class TestHalfDuplexTiming(unittest.TestCase):
    """Timing-faithful loopback (PicoTiming): one command at a time per node,
    deaf unless armed in RX, measured Linux command costs."""

    def _transfer(self, size, tx_turn_ms, guard_ms, jitter=False, station=""):
        import random
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair, PicoTiming

        random.seed(7)
        a, b = create_loopback_pair(
            half_duplex=True,
            pico_timing=(PicoTiming(turnaround_ms=tx_turn_ms), PicoTiming()),
        )
        with tempfile.TemporaryDirectory() as d:
            tx = ptac_main.PTACNode(radio=a, db_path=":memory:", compression="none", receive_dir=d)
            rx = ptac_main.PTACNode(radio=b, db_path=":memory:", compression="none",
                                    receive_dir=d, reply_guard_ms=guard_ms)
            if jitter:
                # The sender reaches the radio a little late after each ACK, so
                # the ACK listener can win it first — the race seen on hardware.
                orig = tx._tx

                async def late(w):
                    await asyncio.sleep(random.uniform(0, 0.02))
                    await orig(w)

                tx._tx = late
            src = os.path.join(d, "hd.bin")
            content = os.urandom(size)
            with open(src, "wb") as f:
                f.write(content)

            async def run():
                await a.initialize()
                await b.initialize()
                t0 = time.monotonic()
                m, out = await asyncio.wait_for(asyncio.gather(
                    tx.send_file(src, station=station),
                    rx.receive_file(output_dir=d, timeout_s=60),
                ), timeout=90)
                return m, out, time.monotonic() - t0

            try:
                m, out, elapsed = asyncio.run(run())
                with open(out, "rb") as f:
                    self.assertEqual(f.read(), content)
                peer = rx.session_mgr.get_session(m.session_id).peer_address
                return m, elapsed, peer
            finally:
                tx.close()
                rx.close()

    def test_slow_sender_host_is_covered_by_the_reply_guard(self):
        """A sender whose host needs 35 ms to re-arm RX (the Windows case):
        without a guard every ACK lands while it is deaf; with the default
        guard the transfer is clean."""
        from ptac import config as cfg
        m, elapsed, _ = self._transfer(3000, tx_turn_ms=35, guard_ms=cfg.ARQ_REPLY_GUARD_MS)
        self.assertEqual(m.frames_retransmitted, 0)
        self.assertLess(elapsed, 20)

    def test_ack_listener_never_starves_the_sender(self):
        """With the sender reaching the radio late, an idle ACK listener used to
        hold it for a whole 2×ack_timeout RX window: 'fast for ~8 frames, then
        stops'.  Measured before the fix: 0.99 kbps, 20 stalls, 29 retx on 8 KB."""
        m, elapsed, _ = self._transfer(3000, tx_turn_ms=13.6, guard_ms=0, jitter=True)
        self.assertEqual(m.frames_retransmitted, 0)
        self.assertLess(elapsed, 20)

    def test_receiver_records_sender_station_as_peer(self):
        _, _, peer = self._transfer(500, tx_turn_ms=13.6, guard_ms=0, station="Base-1")
        self.assertEqual(peer, "Base-1")

    def test_hostile_station_name_is_sanitised(self):
        _, _, peer = self._transfer(500, tx_turn_ms=13.6, guard_ms=0, station="\x1b[31mX\n")
        self.assertEqual(peer, "[31mX")



# ═══════════════════════════════════════════════════════════════════════════════
#  Card #73 follow-up — resume an interrupted transfer across restarts
# ═══════════════════════════════════════════════════════════════════════════════

class TestResumeAcrossRestarts(unittest.TestCase):

    def test_meta_ack_payload_round_trip(self):
        from ptac.transport.arq import meta_ack_payload, parse_meta_ack
        self.assertEqual(meta_ack_payload(0), b"META-ACK")  # unchanged when not resuming
        self.assertEqual(parse_meta_ack(meta_ack_payload(0)), 0)
        self.assertEqual(parse_meta_ack(meta_ack_payload(1234)), 1234)
        for junk in (b"SYN-ACK", b"META-ACK\x00", b"META-ACKxyz", b"OK\x00\x00"):
            self.assertIsNone(parse_meta_ack(junk))

    def test_sink_map_survives_restart_and_reports_contiguous_prefix(self):
        from ptac.app.file_transfer import ChunkFileSink
        with tempfile.TemporaryDirectory() as d:
            part, mp = os.path.join(d, "k.part"), os.path.join(d, "k.part.map")
            sink = ChunkFileSink(part, "", chunk_size=4, map_path=mp, total_chunks=20)
            for seq in (0, 1, 2, 3, 5):  # hole at 4
                sink.write_chunk(seq, b"%04d" % seq)
            sink.abort()  # crash analogue: data + map flushed
            again = ChunkFileSink(part, "", chunk_size=4, map_path=mp, total_chunks=20)
            self.assertEqual(again.resume_from(), 4)
            again.write_chunk(4, b"0004")  # reopened r+b: earlier bytes intact
            again.abort()
            with open(part, "rb") as f:
                self.assertEqual(f.read(), b"".join(b"%04d" % i for i in range(6)))
            # Different geometry (another file) → start over, never trust the map.
            other = ChunkFileSink(part, "", chunk_size=4, map_path=mp, total_chunks=99)
            self.assertEqual(other.resume_from(), 0)
            other.forget_progress()
            other.abort()
            self.assertEqual(ChunkFileSink(part, "", 4, map_path=mp, total_chunks=99).resume_from(), 0)

    def test_map_never_claims_unflushed_data(self):
        """The map is written only after the data it describes is fsync'd: a
        crash between checkpoints leaves the map behind the .part, not ahead."""
        from ptac.app.file_transfer import ChunkFileSink
        with tempfile.TemporaryDirectory() as d:
            part, mp = os.path.join(d, "k.part"), os.path.join(d, "k.part.map")
            sink = ChunkFileSink(part, "", chunk_size=4, map_path=mp, total_chunks=100)
            sink.CHECKPOINT_S = 3600
            for seq in range(40):  # one checkpoint at 32, eight chunks after it
                sink.write_chunk(seq, b"abcd")
            # Simulated power cut: no abort(); read what is durable.
            fresh = ChunkFileSink.__new__(ChunkFileSink)
            with open(mp, "rb") as f:
                fresh._map = bytearray(f.read())
            self.assertEqual(fresh.resume_from(), 32)
            self.assertGreaterEqual(os.path.getsize(part), 32 * 4)
            sink.abort()

    def test_arq_resume_when_receiver_already_holds_everything(self):
        """start_seq == total: no DATA at all, just the FILE_END handshake."""
        from ptac.transport.arq import SelectiveRepeatARQ
        from ptac.exceptions import ARQTimeoutError

        async def run():
            to_rx: asyncio.Queue = asyncio.Queue()
            to_tx: asyncio.Queue = asyncio.Queue()

            def recv_from(q):
                async def recv(t):
                    try:
                        return await asyncio.wait_for(q.get(), timeout=t / 1000)
                    except asyncio.TimeoutError:
                        raise ARQTimeoutError("idle")
                return recv

            async def tx_send(b): await to_rx.put(b)
            async def rx_send(b): await to_tx.put(b)

            tx = SelectiveRepeatARQ(tx_send, recv_from(to_tx), ack_timeout=0.3, file_end_max_retries=4)
            rx = SelectiveRepeatARQ(rx_send, recv_from(to_rx), ack_timeout=0.3)
            payloads = [b"c%d" % i for i in range(5)]
            send = asyncio.create_task(tx.send(payloads, session_id="s", start_seq=5))
            await rx.receive(timeout_per_frame=0.3, session_id="s", expected_total=5,
                             on_chunk=lambda seq, p: None, start_seq=5)
            await asyncio.wait_for(send, timeout=10)
            return tx

        tx = asyncio.run(run())
        self.assertEqual(tx.frames_acked, 5)
        self.assertEqual(tx.frames_retransmitted, 0)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-35: 'test' must cancel the sister task instead of waiting out its timeout
# ═══════════════════════════════════════════════════════════════════════════════

def _cmd_test_args():
    """argparse.Namespace with every attribute the 'test' subcommand reads."""
    import argparse
    return argparse.Namespace(
        size=16, error_rate=0.0, ber=0.0, burst_errors=0, latency=0.0,
        half_duplex=False, compression="none",
        telemetry_file="ptac_telemetry.jsonl", telemetry_interval_ms=250,
        no_telemetry=True,
    )


def _run_cmd_test(args):
    """Run cmd_test from a scratch cwd so its temp artifacts never touch the repo."""
    import main as ptac_main
    previous = os.getcwd()
    with tempfile.TemporaryDirectory() as workdir:
        os.chdir(workdir)
        try:
            return asyncio.run(ptac_main.cmd_test(args))
        finally:
            os.chdir(previous)


class TestBug35CmdTestCancelsSisterTask(unittest.TestCase):
    """'main.py test' hung up to 300 s when the TX failed: the results were
    gathered with return_exceptions=True, which waits for both tasks, so the RX
    kept waiting out receive_file's 300 s default timeout long after the sender
    had died.  A failing side's sister task must be cancelled and awaited, and
    cmd_test must come back in seconds."""

    def test_tx_failure_cancels_rx_and_returns_in_seconds(self):
        from unittest import mock
        import main as ptac_main

        state = {}

        async def failing_send(node, filepath):
            raise TransportError("TX died")

        async def hanging_receive(node, output_dir=None, timeout_s=300.0):
            try:
                await asyncio.sleep(300)  # the old 300 s wait, never reached
            except asyncio.CancelledError:
                state["rx_cancelled"] = True
                raise

        with mock.patch.object(ptac_main.PTACNode, "send_file", failing_send), \
                mock.patch.object(ptac_main.PTACNode, "receive_file", hanging_receive):
            start = time.monotonic()
            _run_cmd_test(_cmd_test_args())
            elapsed = time.monotonic() - start

        self.assertLess(elapsed, 20.0)
        self.assertTrue(state.get("rx_cancelled"),
                        "hanging receive_file must be cancelled and awaited")


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-41: 'test' must exit non-zero when the transfer fails
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug41CmdTestExitCode(unittest.TestCase):
    """'main.py test' returned 0 whenever the transfer failed: a TX/RX exception
    was printed as "TX ERROR"/"RX ERROR" but the status fell through to
    return 0 (only the hash mismatch returned 1), so CI saw a false PASS.  A
    failing TX or RX must yield a non-zero status; success stays 0 and the hash
    mismatch keeps its return 1."""

    @staticmethod
    def _metrics():
        import types
        return types.SimpleNamespace(
            frames_sent=1, frames_acked=1, frames_retransmitted=0,
            throughput_bps=1000.0, start_time=0.0, end_time=1.0,
        )

    @staticmethod
    def _run_transfer(fake_send, fake_receive):
        from unittest import mock
        import main as ptac_main
        with mock.patch.object(ptac_main.PTACNode, "send_file", fake_send), \
                mock.patch.object(ptac_main.PTACNode, "receive_file", fake_receive):
            return _run_cmd_test(_cmd_test_args())

    def test_tx_failure_returns_nonzero(self):
        async def failing_send(node, filepath):
            raise TransportError("TX died")

        async def hanging_receive(node, output_dir=None, timeout_s=300.0):
            await asyncio.sleep(300)

        self.assertNotEqual(self._run_transfer(failing_send, hanging_receive), 0)

    def test_rx_failure_returns_nonzero(self):
        async def hanging_send(node, filepath):
            await asyncio.sleep(300)

        async def failing_receive(node, output_dir=None, timeout_s=300.0):
            raise TransportError("RX died")

        self.assertNotEqual(self._run_transfer(hanging_send, failing_receive), 0)

    def test_success_returns_zero(self):
        state = {}

        async def ok_send(node, filepath):
            with open(filepath, "rb") as f:
                state["content"] = f.read()
            return self._metrics()

        # The source lives in cmd_test's scratch cwd; the received copy gets
        # its own temp dir so the sender's input is never taken for its output.
        with tempfile.TemporaryDirectory() as outdir:
            async def ok_receive(node, output_dir=None, timeout_s=300.0):
                rx_path = os.path.join(outdir, "received.bin")
                with open(rx_path, "wb") as f:
                    f.write(state["content"])
                return rx_path

            self.assertEqual(self._run_transfer(ok_send, ok_receive), 0)

    def test_hash_mismatch_returns_one(self):
        state = {}

        async def ok_send(node, filepath):
            with open(filepath, "rb") as f:
                state["content"] = f.read()
            return self._metrics()

        with tempfile.TemporaryDirectory() as outdir:
            async def corrupt_receive(node, output_dir=None, timeout_s=300.0):
                rx_path = os.path.join(outdir, "received.bin")
                with open(rx_path, "wb") as f:
                    f.write(state["content"] + b"corrupted")
                return rx_path

            self.assertEqual(self._run_transfer(ok_send, corrupt_receive), 1)


# ═══════════════════════════════════════════════════════════════════════════════
#  Card #77 — YAML hmac_key must reach the nodes (the config HMAC was a lie)
# ═══════════════════════════════════════════════════════════════════════════════

class TestCard77HmacConfigWiring(unittest.TestCase):
    """A hmac_key in ptac_config.yaml printed "HMAC: enabled" yet every transfer
    ran unsigned and unverified: the only key source was the --hmac-key CLI flag
    and no code path passed cfg.HMAC_KEY to PTACNode.  The effective key must be
    the CLI flag when given and the YAML key otherwise, it must reach every node
    main.py builds (send/receive/test), no key anywhere must keep HMAC off, and
    the config status must never claim "enabled" when nothing will be signed."""

    YAML_KEY_HEX = "a1b2c3d4e5f60718"

    def setUp(self):
        from ptac import config
        self._saved_hmac = (config.HMAC_ENABLED, config.HMAC_KEY)
        config.HMAC_ENABLED = False
        config.HMAC_KEY = b""

    def tearDown(self):
        from ptac import config
        config.HMAC_ENABLED, config.HMAC_KEY = self._saved_hmac

    @staticmethod
    def _load_yaml_app(application_yaml):
        """load_config() with only an 'application:' block, from a scratch file."""
        from ptac import config
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
            f.write("application:\n" + application_yaml)
            path = f.name
        try:
            config.load_config(path)
        finally:
            os.unlink(path)

    @staticmethod
    def _send_args(hmac_key=""):
        import argparse
        return argparse.Namespace(
            loopback=False, port="/dev/null", baudrate=115200,
            loopback_port=0, db=":memory:", compression="none",
            hmac_key=hmac_key, skip_syn=False, no_size_limit=False,
        )

    @staticmethod
    def _receive_args(hmac_key=""):
        import argparse
        return argparse.Namespace(
            loopback=False, port="/dev/null", baudrate=115200,
            loopback_port=0, db=":memory:", compression="none",
            hmac_key=hmac_key, skip_syn=False, output_dir=".",
        )

    @staticmethod
    def _node_key_from_cmd(cmd, args):
        """Run cmd_send/cmd_receive with a PTACNode stand-in that records the
        hmac_key it is built with, then aborts before any transfer starts."""
        from unittest import mock
        import main as ptac_main

        recorded = []

        class _StubRadio:
            async def initialize(self):
                pass

            async def close(self):
                pass

        class _Recorder:
            def __init__(self, **kwargs):
                recorded.append(kwargs.get("hmac_key"))
                raise RuntimeError("stop after node construction")

        with mock.patch.object(ptac_main, "create_radio", lambda **kw: (_StubRadio(), None)), \
                mock.patch.object(ptac_main, "PTACNode", _Recorder):
            asyncio.run(cmd(args))
        return recorded[0]

    @staticmethod
    def _cmd_test_node_keys():
        """Run cmd_test with stub transfers; capture both real nodes' hmac_key."""
        from unittest import mock
        import main as ptac_main

        seen = {}

        async def capture_send(node, filepath):
            seen["tx"] = node.hmac_key
            raise TransportError("stop after node construction")

        async def capture_receive(node, output_dir=None, timeout_s=300.0):
            seen["rx"] = node.hmac_key
            raise TransportError("stop after node construction")

        with mock.patch.object(ptac_main.PTACNode, "send_file", capture_send), \
                mock.patch.object(ptac_main.PTACNode, "receive_file", capture_receive):
            _run_cmd_test(_cmd_test_args())
        return seen

    @staticmethod
    def _hmac_status():
        """First token of the HMAC line cmd_config prints (its real state)."""
        import argparse
        import contextlib
        import io
        import main as ptac_main
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ptac_main.cmd_config(argparse.Namespace(generate=False, path=None))
        line = next(ln for ln in out.getvalue().splitlines() if "HMAC:" in ln)
        return line.split("HMAC:")[1].strip(), line

    def test_yaml_key_reaches_send_and_receive_nodes_without_flags(self):
        import main as ptac_main
        self._load_yaml_app(f'  hmac_key: "{self.YAML_KEY_HEX}"\n')
        expected = bytes.fromhex(self.YAML_KEY_HEX)
        self.assertEqual(self._node_key_from_cmd(ptac_main.cmd_send, self._send_args()), expected)
        self.assertEqual(self._node_key_from_cmd(ptac_main.cmd_receive, self._receive_args()), expected)

    def test_yaml_key_reaches_cmd_test_nodes_without_flags(self):
        self._load_yaml_app(f'  hmac_key: "{self.YAML_KEY_HEX}"\n')
        expected = bytes.fromhex(self.YAML_KEY_HEX)
        seen = self._cmd_test_node_keys()
        self.assertEqual(seen["tx"], expected)
        self.assertEqual(seen["rx"], expected)

    def test_cli_flag_beats_yaml_key(self):
        import main as ptac_main
        self._load_yaml_app(f'  hmac_key: "{self.YAML_KEY_HEX}"\n')
        flag_hex = "0102030405060708"
        self.assertEqual(
            self._node_key_from_cmd(ptac_main.cmd_send, self._send_args(hmac_key=flag_hex)),
            bytes.fromhex(flag_hex))
        self.assertEqual(
            self._node_key_from_cmd(ptac_main.cmd_receive, self._receive_args(hmac_key=flag_hex)),
            bytes.fromhex(flag_hex))

    def test_no_key_anywhere_keeps_hmac_off(self):
        import main as ptac_main
        self._load_yaml_app("  hmac_enabled: true\n")  # claims on, ships no key
        self.assertEqual(self._node_key_from_cmd(ptac_main.cmd_send, self._send_args()), b"")
        seen = self._cmd_test_node_keys()
        self.assertEqual(seen["tx"], b"")
        self.assertEqual(seen["rx"], b"")

    def test_config_status_reports_yaml_key_as_enabled(self):
        self._load_yaml_app(f'  hmac_key: "{self.YAML_KEY_HEX}"\n')
        state, line = self._hmac_status()
        self.assertTrue(state.startswith("enabled"), line)
        self.assertIn("config", line)  # the YAML source is stated, not hidden

    def test_config_status_never_claims_enabled_without_key(self):
        from ptac import config
        self._load_yaml_app("  hmac_enabled: true\n")
        state, line = self._hmac_status()
        self.assertTrue(state.startswith("disabled"), line)
        config.HMAC_ENABLED = False  # plain defaults: still no key, still off
        state, line = self._hmac_status()
        self.assertTrue(state.startswith("disabled"), line)


# ═══════════════════════════════════════════════════════════════════════════════
#  Card #77 (finding 3) — a signed transfer must never be accepted *silently*
#  by a receiver that has no key
# ═══════════════════════════════════════════════════════════════════════════════

class TestCard77UnsignedReceiverWarns(unittest.TestCase):
    """When the sender signs but the receiver holds no HMAC key, the tag was
    dropped by ``hmac_tag_hex = metadata.get("m", "") if self.hmac_key else ""``
    and neither warning branch fired, so the file was accepted with no trace
    that the sender was never authenticated — both operators could believe HMAC
    was in force.  Acceptance stays governed by SHA-256 (the file is delivered),
    but the receiver must warn that the sender is NOT authenticated."""

    KEY_HEX = "a1b2c3d4e5f60718293a4b5c6d7e8f90"

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _run_transfer(self, tx_key, rx_key):
        """Full loopback transfer with independent keys.

        Returns ``(outpath, warning_messages)``; asserts the file was delivered.
        """
        import logging
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        class _Collector(logging.Handler):
            def __init__(self):
                super().__init__(level=logging.WARNING)
                self.messages = []

            def emit(self, record):
                self.messages.append(record.getMessage())

        collector = _Collector()
        root = logging.getLogger()
        root.addHandler(collector)
        radio_tx, radio_rx = create_loopback_pair()
        node_tx = ptac_main.PTACNode(
            radio=radio_tx, db_path=":memory:", skip_syn=True,
            meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=self.tmp.name,
            hmac_key=tx_key,
        )
        node_rx = ptac_main.PTACNode(
            radio=radio_rx, db_path=":memory:", skip_syn=True,
            meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=self.tmp.name,
            hmac_key=rx_key,
        )
        content = os.urandom(512)
        src = os.path.join(self.tmp.name, "payload.bin")
        with open(src, "wb") as f:
            f.write(content)

        async def run():
            await radio_tx.initialize()
            await radio_rx.initialize()
            return await asyncio.gather(
                node_tx.send_file(src),
                node_rx.receive_file(
                    output_dir=os.path.join(self.tmp.name, "recv"),
                    timeout_s=15.0,
                ),
            )

        try:
            _, outpath = asyncio.run(run())
        finally:
            node_tx.close()
            node_rx.close()
            root.removeHandler(collector)
        with open(outpath, "rb") as f:
            self.assertEqual(f.read(), content)  # SHA-256 passed: file delivered
        return outpath, collector.messages

    def test_signed_sender_and_keyless_receiver_accepts_but_warns(self):
        key = bytes.fromhex(self.KEY_HEX)
        _, warnings = self._run_transfer(tx_key=key, rx_key=b"")
        auth_warnings = [w for w in warnings if "authenticated" in w]
        self.assertTrue(auth_warnings, warnings)
        self.assertTrue(any("NOT authenticated" in w for w in auth_warnings),
                        warnings)

    def test_unsigned_transfer_logs_no_authentication_warning(self):
        _, warnings = self._run_transfer(tx_key=b"", rx_key=b"")
        self.assertFalse([w for w in warnings if "authenticated" in w], warnings)


# ═══════════════════════════════════════════════════════════════════════════════
#  Card #77 — 'main.py test' HMAC end-to-end, verify_hmac as the only comparison,
#  malformed "m" → Error 0x06
# ═══════════════════════════════════════════════════════════════════════════════

class TestCard77HmacEndToEnd(unittest.TestCase):
    """Real loopback transfers through cmd_test: same key accepted, different
    RX key discarded with Error 0x06, keyless RX accepted with a warning, and a
    YAML-only key signs and verifies without any flag."""

    KEY_HEX = "a1b2c3d4e5f60718"
    OTHER_HEX = "0102030405060708"

    def setUp(self):
        from ptac import config
        self._saved_hmac = (config.HMAC_ENABLED, config.HMAC_KEY)
        config.HMAC_KEY = b""

    def tearDown(self):
        from ptac import config
        config.HMAC_ENABLED, config.HMAC_KEY = self._saved_hmac

    def _cmd_test(self, **hmac_args):
        """Run the real cmd_test; return (exit_code, stdout, log_messages)."""
        import contextlib
        import io
        import logging

        class _Collector(logging.Handler):
            def __init__(self):
                super().__init__(level=logging.INFO)
                self.messages = []

            def emit(self, record):
                self.messages.append(record.getMessage())

        args = _cmd_test_args()
        for k, v in hmac_args.items():
            setattr(args, k, v)
        collector = _Collector()
        root = logging.getLogger()
        old_level = root.level
        root.setLevel(logging.INFO)
        root.addHandler(collector)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                code = _run_cmd_test(args)
        finally:
            root.removeHandler(collector)
            root.setLevel(old_level)
        return code, out.getvalue(), collector.messages

    def test_same_key_transfers_and_goes_through_verify_hmac(self):
        from unittest import mock
        import main as ptac_main
        with mock.patch.object(ptac_main, "verify_hmac", wraps=ptac_main.verify_hmac) as spy:
            code, out, logs = self._cmd_test(hmac_key=self.KEY_HEX)
        self.assertEqual(code, 0, out)
        self.assertTrue(spy.called)
        self.assertTrue(any("sender authenticated" in m for m in logs), logs)

    def test_different_rx_key_is_rejected_with_0x06(self):
        code, out, _ = self._cmd_test(hmac_key=self.KEY_HEX, rx_hmac_key=self.OTHER_HEX)
        self.assertNotEqual(code, 0)
        self.assertIn("RX ERROR", out)
        self.assertIn("0x06", out)

    def test_keyless_rx_accepts_but_warns(self):
        code, out, logs = self._cmd_test(hmac_key=self.KEY_HEX, rx_hmac_key="")
        self.assertEqual(code, 0, out)
        self.assertTrue(any("NOT authenticated" in m for m in logs), logs)

    def test_yaml_key_signs_and_verifies_without_flags(self):
        TestCard77HmacConfigWiring._load_yaml_app(f'  hmac_key: "{self.KEY_HEX}"\n')
        code, out, logs = self._cmd_test()
        self.assertEqual(code, 0, out)
        self.assertTrue(any("sender authenticated" in m for m in logs), logs)
        # The YAML key really signed: an RX holding another key must reject it.
        code, out, _ = self._cmd_test(rx_hmac_key=self.OTHER_HEX)
        self.assertNotEqual(code, 0)
        self.assertIn("0x06", out)

    def test_invalid_hex_key_flag_rejected_by_parser(self):
        import contextlib
        import io
        import main as ptac_main
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            ptac_main.build_parser().parse_args(["test", "--hmac-key", "zz"])

    def test_verify_hmac_accepts_streaming_context(self):
        import hashlib
        import hmac
        from main import compute_hmac, verify_hmac
        key, data = b"k" * 16, b"payload" * 100
        ctx = hmac.new(key, digestmod=hashlib.sha256)
        ctx.update(data)
        self.assertTrue(verify_hmac(ctx, compute_hmac(data, key), key))
        self.assertFalse(verify_hmac(ctx, compute_hmac(b"other", key), key))


class TestCard77MalformedTagIs0x06(unittest.TestCase):
    """A FILE_META "m" that is not 16 hex chars used to blow up as
    TypeError/ValueError inside verification; it must be Error 0x06."""

    def _receive_with_tag(self, tag_value):
        import types
        from unittest import mock
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        with tempfile.TemporaryDirectory() as tmp:
            radio_tx, radio_rx = create_loopback_pair()
            kw = dict(db_path=":memory:", skip_syn=True, meta_max_retries=2,
                      meta_ack_timeout=0.2, receive_dir=tmp, hmac_key=b"k" * 8)
            node_tx = ptac_main.PTACNode(radio=radio_tx, **kw)
            node_rx = ptac_main.PTACNode(radio=radio_rx, **kw)
            src = os.path.join(tmp, "payload.bin")
            with open(src, "wb") as f:
                f.write(os.urandom(256))
            bad = types.SimpleNamespace(hex=lambda: tag_value)

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                return await asyncio.gather(
                    node_tx.send_file(src),
                    node_rx.receive_file(output_dir=os.path.join(tmp, "recv"),
                                         timeout_s=5.0),
                    return_exceptions=True,
                )

            try:
                with mock.patch.object(ptac_main, "compute_hmac", lambda d, k: bad):
                    return asyncio.run(run())[1]
            finally:
                node_tx.close()
                node_rx.close()

    def test_non_hex_tag(self):
        err = self._receive_with_tag("zzzzzzzzzzzzzzzz")
        self.assertIsInstance(err, IntegrityError)
        self.assertIn("0x06", str(err))

    def test_wrong_type_tag(self):
        err = self._receive_with_tag(12345)
        self.assertIsInstance(err, IntegrityError)
        self.assertIn("0x06", str(err))

    def test_wrong_length_tag(self):
        err = self._receive_with_tag("abcd")
        self.assertIsInstance(err, IntegrityError)
        self.assertIn("0x06", str(err))


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-34: SessionManager.close() must release worker-thread connections
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug34CloseReleasesWorkerConnections(unittest.TestCase):
    """SessionManager.close() only ever released the calling thread's
    connection: sqlite3's default check_same_thread=True made every cross-thread
    conn.close() raise ProgrammingError, which close() swallowed with
    `except sqlite3.Error: pass`, so worker-thread connections stayed live after
    close() — still answering queries and still handed back by _get_conn() —
    while the registry showed nothing left to release.  close() must really
    close worker connections and invalidate every thread's cached handle, so a
    later _get_conn() opens a fresh connection instead of returning a closed
    one (which would wrap 'Cannot operate on a closed database' in SessionError).
    """

    def setUp(self):
        from ptac.sessions.manager import SessionManager
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.unlink(self.db_path)  # SQLite creates the file itself
        self.mgr = SessionManager(db_path=self.db_path)

    def tearDown(self):
        self.mgr.close()
        self.mgr.close()  # atexit repeats close(); it must stay harmless
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.db_path + suffix)
            except OSError:
                pass

    def _close_from_main_with_worker_conn(self, after_close):
        """Worker thread opens its own connection, the main thread calls
        close(), then after_close(conn, mgr, out) runs *inside the worker* on
        that same connection — the thread that owns it, so the result can only        be about close()'s behaviour, never about check_same_thread."""
        import threading

        opened = threading.Event()
        proceed = threading.Event()
        out = {}
        boom = []

        def worker():
            try:
                conn = self.mgr._get_conn()
                out["conn"] = conn
                opened.set()
                proceed.wait()
                after_close(conn, self.mgr, out)
            except BaseException as exc:  # re-raised in the main thread below
                boom.append(exc)
            finally:
                opened.set()

        t = threading.Thread(target=worker)
        t.start()
        self.assertTrue(opened.wait(5.0), "worker never opened its connection")
        self.mgr.close()
        proceed.set()
        t.join(5.0)
        self.assertFalse(t.is_alive(), "worker thread did not finish")
        if boom:
            raise boom[0]
        return out

    def test_close_makes_worker_connection_stop_answering_queries(self):
        """The leak: the worker's connection kept answering queries after
        close().  From inside the worker it must now refuse them."""
        def after_close(conn, mgr, out):
            try:
                conn.execute("SELECT 1").fetchone()
                out["still_alive"] = True
            except sqlite3.ProgrammingError as exc:
                out["still_alive"] = False
                out["error"] = str(exc)

        out = self._close_from_main_with_worker_conn(after_close)
        self.assertFalse(out.get("still_alive"),
                         "worker connection still answered queries after close()")
        self.assertIn("closed", out.get("error", ""))  # closed-DB, not check_same_thread

    def test_get_conn_after_close_reopens_fresh_functional_connection(self):
        """After close(), _get_conn() must reopen a fresh working connection —
        not hand the worker its closed handle back (the aggravating bug)."""
        def after_close(conn, mgr, out):
            fresh = mgr._get_conn()
            out["same_object"] = fresh is conn
            out["select1"] = fresh.execute("SELECT 1").fetchone()[0]

        out = self._close_from_main_with_worker_conn(after_close)
        self.assertFalse(out["same_object"],
                         "_get_conn() returned the closed connection to the worker")
        self.assertEqual(out["select1"], 1)
        # the calling thread's cache is invalidated the same way
        main_conn = self.mgr._get_conn()
        self.assertEqual(main_conn.execute("SELECT 1").fetchone()[0], 1)
        self.mgr.close()

    def test_close_really_closes_worker_connections_without_leak(self):
        """close() must actually close other threads' connections and leave the        registry empty — no swallowed error hiding a leak."""
        def after_close(conn, mgr, out):
            out["registry_after_close"] = list(mgr._all_conns)
            try:
                conn.execute("SELECT 1").fetchone()
                out["worker_conn_closed"] = False
            except sqlite3.ProgrammingError:
                out["worker_conn_closed"] = True

        out = self._close_from_main_with_worker_conn(after_close)
        self.assertTrue(out["worker_conn_closed"],
                        "worker connection leaked past close()")
        self.assertEqual(out["registry_after_close"], [],
                         "registry still holds connections after close()")

    def test_close_is_idempotent_and_later_use_reopens(self):
        """close() is called twice by the atexit safety net; both calls must be
        harmless and a later _get_conn() must still work."""
        before = self.mgr._get_conn()
        self.mgr.close()
        self.mgr.close()
        after = self.mgr._get_conn()
        self.assertIsNot(after, before)
        self.assertEqual(after.execute("SELECT 1").fetchone()[0], 1)
        self.mgr.close()

    def test_single_thread_session_lifecycle_still_works(self):
        """Regression: the normal one-thread create/update/close path is
        unchanged by the cross-thread fix."""
        sid = "bug34-single-thread"
        self.mgr.create_session(sid, peer_address="CC1101-LOCAL")
        self.mgr.update_session(sid, file_name="payload.bin", file_size=8)
        self.assertEqual(self.mgr.get_session(sid).file_name, "payload.bin")
        self.mgr.close_session(sid)  # default must be "completed" (BUG-45)
        self.assertEqual(self.mgr.get_session(sid).status, "completed")
        self.assertEqual([s.session_id for s in self.mgr.list_sessions()], [sid])
        self.mgr.close()
        self.mgr.close()  # idempotent through the normal path too


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-42: FILE_META budget must count JSON escaping, not raw name bytes
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug42FileMetaEscapingBudget(unittest.TestCase):
    """json.dumps *escapes* the filename (a quote or backslash becomes a
    2-byte escape, a control char a 2- or 6-byte \\n / \\u00XX escape), so a
    legal name cost up to 6 wire bytes per raw byte while
    the budget assumed 1:1 and send_file aborted the whole send with
    ValueError instead of truncating (160 '"' = 160 raw bytes that fit the old
    budget, but 320 bytes in the JSON).  The budget must be the real
    serialised length: the name gets truncated — on UTF-8 boundaries and with
    the extension kept (BUG-33) — but always stays valid, sendable and within
    PAYLOAD_MAX_SIZE."""

    def _transfer(self, tmpdir, file_name, station=""):
        """Full loopback transfer; returns (FILE_META wire bytes, outpath)."""
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        radio_tx, radio_rx = create_loopback_pair()
        node_tx = ptac_main.PTACNode(
            radio=radio_tx, db_path=":memory:", skip_syn=True,
            meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
        )
        node_rx = ptac_main.PTACNode(
            radio=radio_rx, db_path=":memory:", skip_syn=True,
            meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
        )
        captured = {}
        orig_send = node_tx._send_link_frame

        async def capturing_send(frame):
            if frame.frame_type == FrameType.FILE_META and "meta" not in captured:
                captured["meta"] = bytes(frame.payload)  # the serialised metadata
            await orig_send(frame)

        node_tx._send_link_frame = capturing_send
        content = os.urandom(1024)
        src = os.path.join(tmpdir, file_name)
        with open(src, "wb") as f:
            f.write(content)

        async def run():
            await radio_tx.initialize()
            await radio_rx.initialize()
            return await asyncio.gather(
                node_tx.send_file(src, station=station),
                node_rx.receive_file(output_dir=os.path.join(tmpdir, "recv"),
                                     timeout_s=15.0),
            )

        try:
            _, outpath = asyncio.run(run())
        finally:
            node_tx.close()
            node_rx.close()
        with open(outpath, "rb") as f:
            self.assertEqual(f.read(), content)
        return captured["meta"], outpath

    def _assert_meta_fits(self, meta_bytes):
        self.assertLessEqual(len(meta_bytes), PAYLOAD_MAX_SIZE)
        return json.loads(meta_bytes.decode("utf-8"))

    def test_160_quotes_name_proceeds_and_meta_fits(self):
        """160 '"' = 160 raw bytes (fit the old byte-equivalent budget) but
        320 bytes after JSON escaping: send_file used to raise ValueError and
        abort the whole send.  It must proceed and the serialised FILE_META
        must fit PAYLOAD_MAX_SIZE."""
        with tempfile.TemporaryDirectory() as tmpdir:
            meta_bytes, _ = self._transfer(tmpdir, '"' * 160)
            meta = self._assert_meta_fits(meta_bytes)
            self.assertTrue(meta["f"], "truncated name must not be empty")
            self.assertLess(len(meta["f"]), 160)  # it was truncated, not sent raw

    def test_backslash_name_proceeds_and_meta_fits(self):
        """Backslashes escape to \\ — same 2x inflation as quotes."""
        with tempfile.TemporaryDirectory() as tmpdir:
            meta_bytes, _ = self._transfer(tmpdir, "\\" * 120 + "respaldo.bin")
            meta = self._assert_meta_fits(meta_bytes)
            self.assertTrue(meta["f"].endswith(".bin"), meta["f"])

    def test_control_char_name_proceeds_and_meta_fits(self):
        """\n and \t cost 2 wire bytes each (\\u00XX costs 6) — the budget must
        count the escaped form, not the raw byte."""
        with tempfile.TemporaryDirectory() as tmpdir:
            meta_bytes, _ = self._transfer(tmpdir, "acta\n\t" * 30)
            meta = self._assert_meta_fits(meta_bytes)
            self.assertTrue(meta["f"].startswith("acta"), meta["f"])

    def test_multibyte_name_keeps_utf8_boundary_and_extension(self):
        """BUG-33 regression: ñ/emoji must never be cut mid-character (no
        U+FFFD in the decoded name) and the extension must survive."""
        name = "informe_médico_🚑_" + "ñ" * 60 + ".pdf"
        with tempfile.TemporaryDirectory() as tmpdir:
            meta_bytes, outpath = self._transfer(tmpdir, name)
            meta = self._assert_meta_fits(meta_bytes)
            self.assertTrue(meta["f"].endswith(".pdf"), meta["f"])
            self.assertNotIn("\ufffd", meta["f"])  # never a split multibyte char
            self.assertLess(len(meta["f"].encode("utf-8")), len(name.encode("utf-8")))
            self.assertTrue(os.path.basename(outpath).endswith(".pdf"))

    def test_plain_name_is_not_truncated(self):
        """A name that fits must travel untouched — the escaping fix may not
        over-truncate the normal case."""
        with tempfile.TemporaryDirectory() as tmpdir:
            meta_bytes, outpath = self._transfer(tmpdir, "mapa_del_terreno.pdf")
            meta = self._assert_meta_fits(meta_bytes)
            self.assertEqual(meta["f"], "mapa_del_terreno.pdf")
            self.assertEqual(os.path.basename(outpath), "mapa_del_terreno.pdf")

    def test_hostile_station_name_keeps_meta_within_budget(self):
        """The optional "o" (station) is escaped too: 16 '"' cost 32 wire
        bytes, not 16.  With a hostile station AND a hostile filename the
        FILE_META must still fit and the send must proceed."""
        with tempfile.TemporaryDirectory() as tmpdir:
            meta_bytes, _ = self._transfer(tmpdir, '"' * 160, station='"' * 16)
            meta = self._assert_meta_fits(meta_bytes)
            self.assertEqual(meta.get("o"), '"' * 16)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-43: RX must validate the peer-declared chunk count at the parse boundary
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug43ChunkCountValidatedAtParse(unittest.TestCase):
    """FILE_META arrives from an unauthenticated RF peer, yet its "c" was
    turned straight into expected_chunks and the ChunkFileSink bitmap with no
    range check: c=10**12 implied ~6.2e9 chunks → a ~770 MB bytearray on a
    512 MB Pi Zero 2W, and a negative c died as a raw ValueError out of
    bytearray().  The RX must reject "c" with MetadataError at the parse
    boundary — integer, 0 < c <= MAX_FILE_SIZE, the same threshold the TX
    enforces — before anything is allocated."""

    def _receive_with_meta(self, tmpdir, meta):
        """Feed one crafted FILE_META to receive_file; it must be rejected with
        MetadataError on the very first frame, before ChunkFileSink is built."""
        import main as ptac_main
        import ptac.app.file_transfer as ft
        from ptac.exceptions import MetadataError, RadioTimeoutError
        from ptac.radio.loopback import create_loopback_pair
        from ptac.transport.arq import ARQFrame

        radio_rx, _radio_tx = create_loopback_pair()
        node_rx = ptac_main.PTACNode(
            radio=radio_rx, db_path=":memory:", skip_syn=True,
            meta_max_retries=1, meta_ack_timeout=0.1, receive_dir=tmpdir,
        )
        payload = json.dumps(meta, separators=(",", ":")).encode("utf-8")
        frame = ARQFrame(FrameType.FILE_META, 0, payload, "evil-session")
        calls = {"n": 0}

        async def fake_recv(timeout_ms=2000):
            calls["n"] += 1
            if calls["n"] == 1:
                return frame
            raise RadioTimeoutError("no more frames")

        node_rx._receive_link_frame = fake_recv

        def sink_bomb(*args, **kwargs):
            raise AssertionError("ChunkFileSink must not be built for a rejected 'c'")

        orig_sink = ft.ChunkFileSink
        ft.ChunkFileSink = sink_bomb
        try:
            async def run():
                await radio_rx.initialize()
                return await asyncio.wait_for(
                    node_rx.receive_file(output_dir=tmpdir, timeout_s=2.0),
                    timeout=10.0,
                )
            with self.assertRaises(MetadataError):
                asyncio.run(run())
        finally:
            ft.ChunkFileSink = orig_sink
            node_rx.close()
        self.assertEqual(calls["n"], 1)  # rejected on the very first frame

    def test_huge_chunk_count_rejected_before_allocation(self):
        """c = 10**12 implied a ~770 MB bitmap on a 512 MB Pi — it must be
        rejected with MetadataError before any allocation happens."""
        base = {"f": "x.bin", "s": 100, "h": "ab" * 32}
        with tempfile.TemporaryDirectory() as tmpdir:
            self._receive_with_meta(tmpdir, {**base, "c": 10**12})

    def test_negative_chunk_count_rejected_cleanly(self):
        """A negative c used to reach bytearray(negative) and die as a raw
        ValueError; it must be a clean MetadataError instead (and c=0 is not
        a legal count either)."""
        base = {"f": "x.bin", "s": 100, "h": "ab" * 32}
        for bad in (-1_000_000, -1, 0):
            with self.subTest(c=bad):
                with tempfile.TemporaryDirectory() as tmpdir:
                    self._receive_with_meta(tmpdir, {**base, "c": bad})

    def test_non_integer_chunk_count_rejected_cleanly(self):
        """string / null / float / bool "c" must be rejected with
        MetadataError, not TypeError or ValueError from downstream arithmetic."""
        base = {"f": "x.bin", "s": 100, "h": "ab" * 32}
        for bad in ("1234", None, 3.5, True):
            with self.subTest(c=bad):
                with tempfile.TemporaryDirectory() as tmpdir:
                    self._receive_with_meta(tmpdir, {**base, "c": bad})

    def test_valid_chunk_count_still_transfers(self):
        """Regression: a well-formed FILE_META (valid "c") still completes a
        normal end-to-end transfer."""
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        with tempfile.TemporaryDirectory() as tmpdir:
            radio_tx, radio_rx = create_loopback_pair()
            node_tx = ptac_main.PTACNode(
                radio=radio_tx, db_path=":memory:", skip_syn=True,
                meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
            )
            node_rx = ptac_main.PTACNode(
                radio=radio_rx, db_path=":memory:", skip_syn=True,
                meta_max_retries=3, meta_ack_timeout=0.3, receive_dir=tmpdir,
            )
            content = os.urandom(512)
            src = os.path.join(tmpdir, "valid_c.bin")
            with open(src, "wb") as f:
                f.write(content)

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                return await asyncio.gather(
                    node_tx.send_file(src),
                    node_rx.receive_file(output_dir=tmpdir, timeout_s=15.0),
                )

            try:
                _, outpath = asyncio.run(run())
            finally:
                node_tx.close()
                node_rx.close()
            with open(outpath, "rb") as f:
                self.assertEqual(f.read(), content)


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-48: chunks_est must be a real ceiling (exact multiples must not +1)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug48ChunksEst(unittest.TestCase):
    """_check_size_limit used file_size // PAYLOAD + 1, which over-counts when
    the size is an exact multiple — rejecting a valid 65535-chunk file."""

    def _node(self):
        import main as ptac_main
        from unittest.mock import MagicMock
        return ptac_main.PTACNode(
            radio=MagicMock(),
            db_path=":memory:",
            enforce_size_limit=False,
        )

    def test_exact_multiple_counts_without_plus_one(self):
        """N * PAYLOAD bytes → N chunks, not N+1 (old formula)."""
        import ptac.config as cfg
        node = self._node()
        try:
            n = 50_000  # > MAX_FILE_SIZE / PAYLOAD, so the chunks path runs
            size = n * cfg.PAYLOAD_MAX_SIZE
            self.assertGreater(size, cfg.MAX_FILE_SIZE)
            node._check_size_limit(size)  # must not raise
            # Ceiling identity: exact multiple yields exactly n
            chunks = (size + cfg.PAYLOAD_MAX_SIZE - 1) // cfg.PAYLOAD_MAX_SIZE
            self.assertEqual(chunks, n)
            self.assertNotEqual(size // cfg.PAYLOAD_MAX_SIZE + 1, n)
        finally:
            node.close()

    def test_65535_chunks_accepted_65536_rejected(self):
        import ptac.config as cfg
        node = self._node()
        try:
            ok = 0xFFFF * cfg.PAYLOAD_MAX_SIZE
            node._check_size_limit(ok)
            with self.assertRaises(ValueError) as cm:
                node._check_size_limit(ok + cfg.PAYLOAD_MAX_SIZE)
            self.assertIn("65536", str(cm.exception))
        finally:
            node.close()


# ═══════════════════════════════════════════════════════════════════════════════
#  BUG-44: every transfer exit path closes the session (card #83)
# ═══════════════════════════════════════════════════════════════════════════════

class TestBug44SessionAlwaysClosed(unittest.TestCase):
    """Only ARQMaxRetriesError used to close the session; any other failure
    (ARQTimeoutError, a disk error while promoting the RX file, …) left it
    stuck in "transferring" with ended_at NULL forever."""

    def _pair(self, tmpdir):
        import functools
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair
        from ptac.transport.arq import SelectiveRepeatARQ
        radio_tx, radio_rx = create_loopback_pair()
        kw = dict(db_path=":memory:", skip_syn=True, meta_max_retries=3,
                  meta_ack_timeout=0.3, receive_dir=tmpdir)
        node_tx = ptac_main.PTACNode(radio=radio_tx, **kw)
        node_rx = ptac_main.PTACNode(radio=radio_rx, **kw)
        # Fail fast on a withheld FILE_ACK instead of the 5 x 4 s production budget.
        node_tx._SelectiveRepeatARQ = functools.partial(
            SelectiveRepeatARQ, ack_timeout=0.2, file_end_max_retries=2,
        )
        return node_tx, node_rx, radio_tx, radio_rx

    @staticmethod
    def _rows(node):
        return [(r["status"], r["ended_at"])
                for r in node.session_mgr._query("SELECT status, ended_at FROM sessions")]

    def _src(self, tmpdir, content):
        src = os.path.join(tmpdir, "bug44.bin")
        with open(src, "wb") as f:
            f.write(content)
        return src

    def _transfer(self, node_tx, node_rx, radio_tx, radio_rx, src, out_dir):
        async def run():
            await radio_tx.initialize()
            await radio_rx.initialize()
            return await asyncio.gather(
                node_tx.send_file(src),
                node_rx.receive_file(output_dir=out_dir, timeout_s=15.0),
                return_exceptions=True,
            )
        return asyncio.run(run())

    def test_arq_timeout_marks_tx_session_failed(self):
        from ptac.exceptions import ARQTimeoutError

        class TimingOutARQ:
            def __init__(self, **kw):
                pass

            async def send(self, *a, **kw):
                raise ARQTimeoutError("forced")

        with tempfile.TemporaryDirectory() as tmpdir:
            node_tx, node_rx, _, _ = self._pair(tmpdir)
            node_rx.close()

            async def meta_acked(*a):
                return 0

            node_tx._send_file_meta = meta_acked
            node_tx._SelectiveRepeatARQ = TimingOutARQ
            try:
                with self.assertRaises(ARQTimeoutError):
                    asyncio.run(node_tx.send_file(self._src(tmpdir, b"x" * 512)))
                rows = self._rows(node_tx)
            finally:
                node_tx.close()
            self.assertEqual(len(rows), 1, rows)
            self.assertEqual(rows[0][0], "failed")
            self.assertIsNotNone(rows[0][1])

    def test_rx_promotion_failure_still_closes_session(self):
        import ptac.app.file_transfer as ft

        def disk_full(*a, **kw):
            raise OSError(28, "No space left on device")

        with tempfile.TemporaryDirectory() as tmpdir:
            node_tx, node_rx, radio_tx, radio_rx = self._pair(tmpdir)
            src = self._src(tmpdir, os.urandom(1024))
            orig = ft.promote_unique
            try:
                ft.promote_unique = disk_full
                tx_res, rx_res = self._transfer(
                    node_tx, node_rx, radio_tx, radio_rx, src, os.path.join(tmpdir, "out"))
                rx_rows, tx_rows = self._rows(node_rx), self._rows(node_tx)
            finally:
                ft.promote_unique = orig
                node_tx.close()
                node_rx.close()
            self.assertIsInstance(rx_res, OSError)
            self.assertIsInstance(tx_res, Exception)  # no FILE_ACK for an unsaved file
            for rows in (rx_rows, tx_rows):
                self.assertEqual(len(rows), 1, rows)
                self.assertEqual(rows[0][0], "failed")
                self.assertIsNotNone(rows[0][1])

    def test_happy_path_ends_completed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            node_tx, node_rx, radio_tx, radio_rx = self._pair(tmpdir)
            content = os.urandom(1024)
            src = self._src(tmpdir, content)
            out_dir = os.path.join(tmpdir, "out")
            try:
                tx_res, rx_res = self._transfer(node_tx, node_rx, radio_tx, radio_rx, src, out_dir)
                rx_rows, tx_rows = self._rows(node_rx), self._rows(node_tx)
            finally:
                node_tx.close()
                node_rx.close()
            self.assertNotIsInstance(tx_res, BaseException, tx_res)
            with open(rx_res, "rb") as f:
                self.assertEqual(f.read(), content)
            for rows in (rx_rows, tx_rows):
                self.assertEqual(len(rows), 1, rows)
                self.assertEqual(rows[0][0], "completed")
                self.assertIsNotNone(rows[0][1])
