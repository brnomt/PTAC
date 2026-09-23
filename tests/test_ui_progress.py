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


if __name__ == "__main__":
    unittest.main(verbosity=2)
