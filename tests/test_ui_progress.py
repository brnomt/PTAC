#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests for live transfer progress reporting and the dashboard contract.

These exist because the dashboard used to be decorative: neither send_file nor
receive_file accepted a progress callback, so both sides only learned the
outcome after the whole transfer returned.  The receiving panel sat on
"WAITING / 0 B / 1 B" while a transfer ran to completion, which actively
misled a live debugging session — the panel claimed it was still waiting for
the SYN when the handshake had long finished.

Covered:
  - the ARQ fires on_progress as frames are ACKed (sender) and as chunks are
    buffered (receiver)
  - a callback that raises cannot sink a transfer
  - the receiver's dashboard adopts the real file details once FILE_META
    arrives, instead of keeping its 1-byte placeholder
  - an unknown metric is reported instead of silently dropped
"""

import asyncio
import logging
import os
import sys
import time
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ptac.config import FrameType  # noqa: E402
from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ  # noqa: E402
from ptac.ui import TransferDisplayFallback  # noqa: E402


def _arq(on_progress=None):
    async def _send(_data):
        return None

    async def _recv(_timeout_ms):
        return b""

    return SelectiveRepeatARQ(
        send_callback=_send, recv_callback=_recv, on_progress=on_progress
    )


class ARQProgressTest(unittest.TestCase):

    def test_sender_reports_each_acknowledged_frame(self):
        seen = []
        arq = _arq(on_progress=lambda done, total: seen.append((done, total)))
        arq._total_frames = 3
        for seq in range(3):
            # Pretend the frame is in flight, then acknowledge it.
            arq._outstanding[seq] = (
                ARQFrame(FrameType.DATA, seq, b"x", "s" * 16), 0, 0.0,
            )
            arq._handle_ack(seq)

        self.assertEqual(seen, [(1, 3), (2, 3), (3, 3)])

    def test_receiver_reports_each_buffered_chunk(self):
        seen = []
        arq = _arq(on_progress=lambda done, total: seen.append((done, total)))
        arq._total_frames = 2

        async def drive():
            for seq in range(2):
                await arq._process_received_frame(
                    ARQFrame(FrameType.DATA, seq, b"payload", "s" * 16), 1.0,
                )

        asyncio.run(drive())
        self.assertEqual(seen, [(1, 2), (2, 2)])

    def test_a_broken_callback_cannot_sink_the_transfer(self):
        """A dashboard bug must never be able to kill a file transfer."""
        def boom(_done, _total):
            raise RuntimeError("dashboard exploded")

        arq = _arq(on_progress=boom)
        arq._total_frames = 1
        arq._outstanding[0] = (ARQFrame(FrameType.DATA, 0, b"x", "s" * 16), 0, 0.0)
        arq._handle_ack(0)  # must not raise
        self.assertEqual(arq.frames_acked, 1)


class DisplayContractTest(unittest.TestCase):

    def test_receiver_adopts_the_real_file_details(self):
        d = TransferDisplayFallback(
            mode="RX", file_name="(waiting…)", file_size=1, total_frames=1,
        )
        d.update_target(file_name="map.pdf", file_size=20000, total_frames=146)
        self.assertEqual((d.file_name, d.file_size, d.total_frames),
                         ("map.pdf", 20000, 146))

    def test_update_target_ignores_empty_values(self):
        """Partial information must not wipe what is already known."""
        d = TransferDisplayFallback(
            mode="RX", file_name="map.pdf", file_size=20000, total_frames=146,
        )
        d.update_target(file_name="", file_size=0, total_frames=None)
        self.assertEqual((d.file_name, d.file_size, d.total_frames),
                         ("map.pdf", 20000, 146))

    def test_unknown_metric_is_reported_not_swallowed(self):
        try:
            from ptac.ui import TransferDisplay, RICH_AVAILABLE
        except ImportError:  # pragma: no cover
            self.skipTest("rich not installed")
        if not RICH_AVAILABLE:  # pragma: no cover
            self.skipTest("rich not installed")

        d = TransferDisplay(mode="TX", file_name="f", file_size=1, total_frames=1)
        with self.assertLogs("ptac.ui", level=logging.WARNING) as caught:
            d.update_stats(throughput=123)  # real key is throughput_bps
        self.assertIn("throughput", caught.output[0])
        # And a correct key still lands.
        d.update_stats(throughput_bps=456)
        self.assertEqual(d._stats["throughput_bps"], 456)

    def test_refresh_keeps_the_dashboard_live(self):
        """_refresh() used to Live.update() a static Layout, freezing the panel."""
        try:
            from ptac.ui import TransferDisplay, RICH_AVAILABLE
        except ImportError:  # pragma: no cover
            self.skipTest("rich not installed")
        if not RICH_AVAILABLE:  # pragma: no cover
            self.skipTest("rich not installed")
        import io
        from rich.console import Console

        d = TransferDisplay(mode="TX", file_name="f", file_size=1, total_frames=1)
        d._console = Console(file=io.StringIO())
        d.start()
        try:
            live_renderable = d._live._renderable
            d.set_status("CONNECTING")
            d.update_stats(retransmissions=3)
            self.assertIs(d._live._renderable, live_renderable,
                          "the self-rebuilding renderable was replaced")
        finally:
            d.stop()


class DualDashboardTest(unittest.TestCase):
    """Compact A↔B dashboard for in-process loopback runs.

    Both ends of a simulated link live in one process, so the operator can see
    what a real pair shows on two screens — one panel per node — on one
    terminal, in a layout that fits an 80x24 window.
    """

    def _dual(self):
        try:
            from ptac.ui import DualTransferDisplay, RICH_AVAILABLE
        except ImportError:  # pragma: no cover
            self.skipTest("rich not installed")
        if not RICH_AVAILABLE:  # pragma: no cover
            self.skipTest("rich not installed")
        return DualTransferDisplay(label="test")

    def test_both_nodes_fit_one_terminal(self):
        from rich.console import Console

        d = self._dual()
        a, b = d.node("A"), d.node("B")
        self.assertEqual((a.mode, b.mode), ("TX", "RX"))
        for n in (a, b):
            n.update_target(file_name="f.bin", file_size=50000, total_frames=309)
            n.update_progress(25000, 150)
            n.set_status("TRANSFERRING")
        a.update_stats(frames_sent=155, frames_acked=150, retransmissions=5,
                       pdr=0.968, throughput_bps=40000, payload_bps=18000)
        b.update_stats(frames_sent=150, frames_acked=150, nacks=1, pdr=0.99)

        console = Console(width=80, height=24, record=True)
        console.print(d._build_layout())
        text = console.export_text()
        self.assertIn("Node A · TX", text)
        self.assertIn("Node B · RX", text)
        self.assertIn("50%", text)   # both bars at halfway

    def test_receiver_fer_is_dash_not_zero(self):
        """RX cannot measure frame loss, so its FER must not read 0.000."""
        from rich.console import Console

        d = self._dual()
        b = d.node("B")
        b.update_stats(fer=None)
        console = Console(width=80, height=24, record=True)
        console.print(d._build_node(b))
        self.assertIn("—", console.export_text())

    def test_unknown_metric_is_reported(self):
        d = self._dual()
        with self.assertLogs("ptac.ui", level=logging.WARNING) as caught:
            d.node("A").update_stats(bogus_metric=1)
        self.assertIn("bogus_metric", caught.output[0])

    def test_node_logs_are_prefixed_with_the_node(self):
        d = self._dual()
        d.node("B").add_log("FILE_META received")
        self.assertTrue(any("B: FILE_META received" in line for line in d._logs))

    def test_fallback_has_the_same_contract(self):
        from ptac.ui import DualTransferDisplayFallback

        d = DualTransferDisplayFallback()
        for key in ("A", "B"):
            d.node(key).update_target(file_name="f", file_size=10, total_frames=2)
            d.node(key).update_progress(10, 2)
            d.node(key).set_status("COMPLETE")
        self.assertEqual(d.node("A").status, "COMPLETE")
        self.assertEqual(d.node("B").frames_done, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)



class CumulativeAckTest(unittest.TestCase):
    """Half-duplex recovery: one surviving ACK must drain the whole window.

    Reproduces the collapse measured on hardware with a 2 MB transfer. The
    healthy phase is self-clocked — transmit a frame, hear its ACK 30 ms later,
    transmit the next — but the radio is half-duplex and the firmware
    single-threaded, so the sender is deaf while it talks. One lost ACK put two
    frames in flight; from then on the sender transmitted bursts and heard
    exactly one ACK per burst, so the 8-frame window never drained and the
    transfer died on "Frame seq=55 exceeded max retries" while the receiver was
    re-ACKing duplicates with every byte already in hand (expected=63).
    """

    def _sender_with_window(self, n):
        arq = _arq()
        arq._total_frames = n
        for seq in range(n):
            arq._outstanding[seq] = (
                ARQFrame(FrameType.DATA, seq, b"x", "s" * 16), 0, 0.0,
            )
        return arq

    def test_one_ack_with_a_high_water_mark_retires_the_backlog(self):
        arq = self._sender_with_window(8)
        # The receiver has everything through seq 6 and is ACKing seq 6.
        arq._handle_ack(6, b"OK" + (7).to_bytes(2, "little"))

        self.assertEqual(sorted(arq._outstanding), [7], "window did not drain")
        self.assertEqual(arq.frames_acked, 7)
        self.assertEqual(arq._send_base, 7)

    def test_duplicate_re_ack_also_rescues_a_stalled_window(self):
        """The rescue path in the real failure: a re-ACK for an old duplicate."""
        arq = self._sender_with_window(8)
        arq._handle_ack(1, b"DUP" + (8).to_bytes(2, "little"))
        self.assertEqual(arq._outstanding, {}, "re-ACK did not clear the window")
        self.assertEqual(arq.frames_acked, 8)

    def test_ack_without_a_mark_keeps_the_old_behaviour(self):
        """An old peer sends no mark: only the named frame is retired."""
        arq = self._sender_with_window(8)
        arq._handle_ack(3, b"OK")
        self.assertEqual(arq.frames_acked, 1)
        self.assertNotIn(3, arq._outstanding)
        self.assertIn(0, arq._outstanding)

    def test_receiver_ack_reports_its_high_water_mark(self):
        arq = _arq()

        async def drive():
            # Frames 0 and 1 arrive in order, 3 arrives out of order.
            for seq in (0, 1, 3):
                await arq._process_received_frame(
                    ARQFrame(FrameType.DATA, seq, b"payload", "s" * 16), 1.0,
                )

        asyncio.run(drive())
        # Contiguous through 1, so the mark is 2 — the hole at 2 is not claimed.
        self.assertEqual(arq._ack_payload(), b"OK" + (2).to_bytes(2, "little"))

    def test_retransmission_is_one_frame_per_pass(self):
        """Bursting retransmissions is what made the sender deaf to the ACKs."""
        arq = self._sender_with_window(8)
        sent = []

        async def _send(data):
            sent.append(ARQFrame.from_bytes(data).seq)

        arq._send = _send
        arq.ack_timeout = 0.0  # everything is expired
        asyncio.run(arq._retransmit_expired())
        self.assertEqual(sent, [0], "retransmitted a burst instead of one frame")


    def test_cumulative_path_still_feeds_the_adaptive_timeout(self):
        """RTT sampling must survive the cumulative sweep.

        With in-order delivery the mark covers the frame the ACK names, so the
        frame-specific path finds nothing to retire — measured on hardware as
        1350 of 1350 ACKs taking the cumulative path. Sampling the RTT there and
        not before the sweep silently disabled the adaptive ACK timeout.
        """
        arq = self._sender_with_window(4)
        arq.ack_timeout = 5.0
        before = arq.ack_timeout
        # Frame 0 was sent 20 ms ago and is acknowledged with a mark covering it.
        arq._outstanding[0] = (
            ARQFrame(FrameType.DATA, 0, b"x", "s" * 16), 0, time.monotonic() - 0.02,
        )
        arq._handle_ack(0, b"OK" + (1).to_bytes(2, "little"))

        self.assertNotIn(0, arq._outstanding)
        self.assertLess(arq.ack_timeout, before,
                        "the RTT sample never reached the adaptive timeout")



class LogPanelBridgeTest(unittest.TestCase):
    """Warnings must be readable, not painted over by the live display.

    While a rich Live owns the screen, anything the ordinary StreamHandler writes
    to stdout is overwritten by the next refresh — so the messages that matter
    ("FILE_META attempt 3/5 not acknowledged", "Retransmit seq=…") flashed for a
    fraction of a second and were unreadable. And because the Live is transient,
    tearing it down erased the panel too.
    """

    class _SpyDisplay:
        def __init__(self):
            self.logs = []

        def add_log(self, message, level="INFO"):
            self.logs.append((level, message))

    def setUp(self):
        from ptac.ui import attach_log_panel, detach_log_panel
        self._attach, self._detach = attach_log_panel, detach_log_panel
        self.root = logging.getLogger()
        self._original = list(self.root.handlers)
        self.stream = logging.StreamHandler(sys.stdout)
        self.root.handlers = [self.stream]

    def tearDown(self):
        self.root.handlers = self._original

    def test_records_reach_the_panel_and_stdout_is_detached(self):
        spy = self._SpyDisplay()
        handler = self._attach(spy)

        self.assertNotIn(self.stream, self.root.handlers,
                         "stdout handler still fighting the live display")
        logging.getLogger("ptac.test").warning("FILE_META attempt 3/5")
        self.assertEqual(spy.logs, [("WARNING", "FILE_META attempt 3/5")])

        self._detach(handler)
        self.assertIn(self.stream, self.root.handlers,
                      "stdout handler was not restored after the display closed")

    def test_warnings_survive_the_transient_teardown(self):
        import io
        import contextlib

        spy = self._SpyDisplay()
        handler = self._attach(spy)
        log = logging.getLogger("ptac.test")
        log.info("this one is not worth replaying")
        log.warning("SYN-ACK timeout")
        log.error("Send failed: max retries")
        self._detach(handler)

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            handler.replay_warnings()
        printed = out.getvalue()

        self.assertIn("SYN-ACK timeout", printed)
        self.assertIn("Send failed: max retries", printed)
        self.assertNotIn("not worth replaying", printed,
                         "INFO noise should not be replayed, only warnings up")
        self.assertIn("2 warning(s)/error(s)", printed)

    def test_a_display_that_raises_cannot_break_logging(self):
        class _Exploding:
            def add_log(self, *_a, **_kw):
                raise RuntimeError("panel exploded")

        handler = self._attach(_Exploding())
        try:
            logging.getLogger("ptac.test").warning("must not propagate")
        finally:
            self._detach(handler)



class ARQTaskDeathTest(unittest.TestCase):
    """A radio error inside an ARQ task must fail send(), never hang it.

    Observed on hardware: a CMD_TX error raised from _retransmit_expired killed
    the ACK listener; _send_done was never set and the session timeout lived in
    the dead task, so send() waited forever with nothing in the log.
    """

    def test_send_raises_when_the_radio_fails_mid_transfer(self):
        from ptac.exceptions import ARQTimeoutError, TransportError

        calls = {"n": 0}

        async def _send(_data):
            calls["n"] += 1
            if calls["n"] > 2:  # first frames fine, then the radio breaks
                raise RuntimeError("TX timeout: FIFO stalled while streaming")

        async def _recv(_timeout_ms):
            await asyncio.sleep(0.01)
            raise ARQTimeoutError("nothing heard")

        arq = SelectiveRepeatARQ(send_callback=_send, recv_callback=_recv,
                                 ack_timeout=0.05)

        async def drive():
            await asyncio.wait_for(
                arq.send([b"x"] * 4, session_id="s" * 16), timeout=10)

        with self.assertRaises(TransportError) as caught:
            asyncio.run(drive())
        self.assertIn("FIFO stalled", str(caught.exception))



class BlockAckTest(unittest.TestCase):
    """Block ACK (0.6): one ACK per ack_every frames on the half-duplex link.

    Per-frame ACK paid a full radio turnaround for every 162 B and capped the
    hardware link at ~40 kbps once host<->Pico framing was fast.
    """

    def _rx(self):
        sent = []

        async def _send(data):
            sent.append(ARQFrame.from_bytes(data))

        async def _recv(_t):
            return b""

        return SelectiveRepeatARQ(send_callback=_send, recv_callback=_recv,
                                  ack_every=8), sent

    def test_receiver_answers_only_at_the_block_end(self):
        rx, sent = self._rx()

        async def drive():
            for seq in range(8):
                await rx._process_received_frame(
                    ARQFrame(FrameType.DATA, seq, b"p", "s" * 16), 1.0)

        asyncio.run(drive())
        acks = [f for f in sent if f.frame_type == FrameType.ACK]
        self.assertEqual([a.seq for a in acks], [7], "ACKed mid-block")
        self.assertEqual(acks[0].payload, b"OK" + (8).to_bytes(2, "little"))

    def test_lost_block_end_is_covered_by_the_deferred_ack(self):
        rx, sent = self._rx()

        async def drive():
            for seq in range(5):  # 5..7 never arrive
                await rx._process_received_frame(
                    ARQFrame(FrameType.DATA, seq, b"p", "s" * 16), 1.0)
            self.assertEqual(sent, [])
            self.assertIsNotNone(rx._ack_pending)
            await rx._flush_deferred_ack()

        asyncio.run(drive())
        self.assertEqual([(f.frame_type, f.seq) for f in sent], [(FrameType.ACK, 4)])

    def test_repair_is_answered_at_once(self):
        """A frame filling a hole is a retransmission: the sender is listening."""
        rx, sent = self._rx()

        async def drive():
            for seq in (0, 2, 3):
                await rx._process_received_frame(
                    ARQFrame(FrameType.DATA, seq, b"p", "s" * 16), 1.0)
            await rx._process_received_frame(
                ARQFrame(FrameType.DATA, 1, b"p", "s" * 16), 1.0)

        asyncio.run(drive())
        self.assertEqual([f.seq for f in sent if f.frame_type == FrameType.ACK], [1])

    def test_sender_holds_at_the_block_boundary(self):
        arq = _arq()
        arq.ack_every = 8
        arq._next_seq = 8
        arq._send_base = 7  # window has room; only the block boundary holds it
        arq._outstanding[7] = (ARQFrame(FrameType.DATA, 7, b"x", "s" * 16), 0, 0.0)
        self.assertTrue(arq._sender_blocked())
        arq._outstanding.clear()  # block ACKed
        arq._send_base = 8
        self.assertFalse(arq._sender_blocked())


class TestPayloadVsEffectiveRate(unittest.TestCase):
    """The dashboard must not hide the compression behind one "Throughput".

    A 37 kbps link carrying a 2.6x-compressible file reported ~98 kbps in the
    panel, and that single number was read as the radio's rate.  Payload (what
    crossed the air) and Effective (file rate, LZ4 included) are now separate
    rows on both nodes, and the final summary prints both.
    """

    def test_stats_panel_shows_both_rates(self):
        try:
            from rich.console import Console
            from ptac.ui import TransferDisplay, RICH_AVAILABLE
        except ImportError:  # pragma: no cover
            self.skipTest("rich not installed")
        if not RICH_AVAILABLE:  # pragma: no cover
            self.skipTest("rich not installed")

        d = TransferDisplay(mode="TX", file_name="f.bin", file_size=858322,
                            total_frames=2043)
        d.update_stats(throughput_bps=101_810, payload_bps=39_200)
        self.assertEqual(d._stats["payload_bps"], 39_200)

        console = Console(width=118, record=True)
        console.print(d._build_stats_table())
        text = console.export_text()
        self.assertIn("Payload", text)
        self.assertIn("39.20 kbps", text, "payload rate must be on the panel")
        self.assertIn("Effective (LZ4)", text)
        self.assertIn("101.81 kbps", text)

    def test_summary_shows_both_rates(self):
        from ptac.config import TransferMetrics
        from ptac.ui import format_transfer_summary

        m = TransferMetrics(
            session_id="s", frames_sent=2070, frames_acked=2044,
            frames_retransmitted=25, bytes_sent=331053, bytes_payload=858322,
            start_time=0.0, end_time=75.74, throughput_bps=90657.0,
            latency_ms=37.07, fer=0.0121, pdr=0.9874,
        )
        text = format_transfer_summary(m, mode="TX")
        self.assertIn("Payload throughput", text)
        self.assertIn("34.97 kbps", text)   # 331 053 B over 75.74 s
        self.assertIn("Effective (LZ4)", text)
        self.assertIn("90.66 kbps", text)

    def test_payload_key_is_known(self):
        """`payload_bps` must land, not be reported as an unknown metric."""
        try:
            from ptac.ui import TransferDisplay, RICH_AVAILABLE
        except ImportError:  # pragma: no cover
            self.skipTest("rich not installed")
        if not RICH_AVAILABLE:  # pragma: no cover
            self.skipTest("rich not installed")

        d = TransferDisplay(mode="RX", file_name="f", file_size=1, total_frames=1)
        with self.assertNoLogs("ptac.ui", level=logging.WARNING):
            d.update_stats(payload_bps=1234.0)
        self.assertEqual(d._stats["payload_bps"], 1234.0)
