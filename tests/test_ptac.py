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
                return received

            pa = [f"A{i}".encode() * 3 for i in range(5)]
            pb = [f"B{i}".encode() * 3 for i in range(5)]
            ra, rb = await asyncio.wait_for(
                asyncio.gather(transfer("sess-A", pa), transfer("sess-B", pb)),
                timeout=60,
            )
            return ra, pa, rb, pb

        ra, pa, rb, pb = asyncio.run(run())
        self.assertEqual(ra, pa)
        self.assertEqual(rb, pb)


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

    async def send_command(self, cmd, payload=b"", timeout: float = 5.0):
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
        """Serve the next response frame's bytes, one read() call at a time."""
        if self._frames:
            frame = self._frames[0]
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
        fake_serial_module = types.SimpleNamespace(Serial=lambda: fake)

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
        fake_serial_module = types.SimpleNamespace(Serial=lambda: fake)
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
            # 41 'ñ' used to blow the 138 B budget (342 B) and crash mid-send.
            self._transfer(tmpdir, "ñ" * 41 + ".bin")

    def test_accented_and_emoji_name(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self._transfer(tmpdir, "informe_médico_víctimas_🚑_terremoto.pdf")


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
            # corruption / buggy sender): decompression returns extra bytes
            # so the SHA-256 comparison cannot match.
            orig_decompress = ptac_main.decompress_data

            def corrupting_decompress(data, algo="lz4"):
                return orig_decompress(data, algo) + b"CORRUPTED"

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                tx = aio.create_task(node_tx.send_file(src))
                rx = aio.create_task(
                    node_rx.receive_file(output_dir=out_dir, timeout_s=15.0)
                )
                return await aio.gather(tx, rx, return_exceptions=True)

            try:
                ptac_main.decompress_data = corrupting_decompress
                tx_res, rx_res = aio.run(run())
            finally:
                ptac_main.decompress_data = orig_decompress
                node_tx.close()
                node_rx.close()

            # RX: integrity failure, file discarded.
            self.assertIsInstance(rx_res, IntegrityError)
            self.assertFalse(
                os.path.exists(os.path.join(out_dir, "corrupt.bin")),
                "corrupted file must never be written to disk",
            )
            # TX: no FILE_ACK arrives, so it must NOT record success.
            # _answer_file_end_retries exhausts file_end_max_retries → TransportError.
            self.assertIsInstance(tx_res, TransportError)
            self.assertIn("FILE_END", str(tx_res))


# ═══════════════════════════════════════════════════════════════════════════════
#  Run
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    unittest.main(verbosity=2)
