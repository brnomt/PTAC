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
        """Short payloads should be padded to RS_NDATA."""
        data = b"SHORT"
        encoded = self.rs.encode(data)
        self.assertEqual(len(encoded), len(data) + RS_PARITY)
        decoded = self.rs.decode(encoded)
        # Decoded should be padded to RS_NDATA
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

    def test_burst_error_dispersal(self):
        """Burst errors should be dispersed across multiple RS blocks."""
        from ptac.link.codec import Interleaver
        il = Interleaver(depth=16)
        data = bytes(range(256)) * 2  # 512 bytes
        interleaved = il.interleave(data)
        # The interleaved data should be different from input
        self.assertNotEqual(interleaved[2:], data[:len(interleaved) - 2])
        # Round-trip should recover original
        recovered = il.deinterleave(interleaved)
        self.assertEqual(recovered, data)

    def test_various_sizes(self):
        from ptac.link.codec import Interleaver
        il = Interleaver(depth=16)
        for size in [1, 15, 16, 17, 100, 193, 255, 500, 1000]:
            data = os.urandom(size)
            interleaved = il.interleave(data)
            recovered = il.deinterleave(interleaved)
            # Recovered may have padding, but should start with original
            self.assertTrue(recovered[:size] == data, f"Failed for size={size}")

    def test_depth_too_small_raises(self):
        from ptac.link.codec import Interleaver
        with self.assertRaises(InterleaveError):
            Interleaver(depth=1)  # rejected at construction (BUG-12)

    def test_truncated_matrix_raises(self):
        """A deinterleave matrix not divisible by depth must fail (BUG-12)."""
        from ptac.link.codec import Interleaver
        il = Interleaver(depth=INTERLEAVE_DEPTH)
        good = il.interleave(b"A" * 100)
        truncated = good[:-1]  # matrix no longer a multiple of depth
        with self.assertRaises(InterleaveError):
            il.deinterleave(truncated)

    def test_corrupted_length_header_raises(self):
        """Stored original length exceeding the matrix size must fail (BUG-12)."""
        from ptac.link.codec import Interleaver
        il = Interleaver(depth=INTERLEAVE_DEPTH)
        good = bytearray(il.interleave(b"B" * 64))
        good[0] = 0xFF
        good[1] = 0xFF  # original_len = 65535 >> matrix size
        with self.assertRaises(InterleaveError):
            il.deinterleave(bytes(good))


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

    def test_ewma_timeout(self):
        from ptac.transport.arq import FlowController
        fc = FlowController()
        # Initial timeout
        t0 = fc.calculate_window_timeout()
        # After a fast RTT sample
        t1 = fc.calculate_window_timeout(rtt_sample=0.1)
        self.assertGreater(t1, 0)
        # After a much slower RTT sample — should increase timeout
        t2 = fc.calculate_window_timeout(rtt_sample=5.0)
        self.assertGreater(t2, t1)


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
            received = await receiver.receive(timeout_per_frame=5.0)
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
        self.assertEqual(config.ARQ_WINDOW_SIZE, 8)
        self.assertEqual(config.ARQ_MAX_RETRIES, 5)
        self.assertEqual(config.LZ4_BLOCK_SIZE, 65536)

    def test_payload_size_derived(self):
        """BUG-05: PAYLOAD_MAX_SIZE derives from RS params + ARQ overhead."""
        from ptac import config
        expected = (
            config.RS_NDATA
            - config.CRC_BYTES
            - config.ARQ_HEADER_BYTES
            - config.SESSION_ID_BYTES * 2
        )
        self.assertEqual(config.PAYLOAD_MAX_SIZE, expected)
        self.assertEqual(config.PAYLOAD_MAX_SIZE, 138)
        # The worst-case wire packet must fit the CC1101 packet limit
        worst = (
            config.LINK_ENVELOPE_BYTES
            + 2  # interleave length header
            + config.RS_NSymbols
        )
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
#  Run
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    unittest.main(verbosity=2)
