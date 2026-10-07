#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Card #69, phase 1: LQI / RSSI / FREQEST of each received frame reach
TransferMetrics, SQLite and the summary.  Before this, CMD_RXINFO existed in the
firmware but nothing on the data path ever called it.
"""

import asyncio
import os
import sqlite3
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ptac.config import RxQualityStats, TransferMetrics  # noqa: E402
from ptac.radio import cc1101  # noqa: E402

# Exactly what firmware/main.py cmd_rxinfo() sends.
RXINFO = b"RXINFO rssi_raw=200 lqi=12 crc_ok=1 freqest=-3 foff_hz=-4761"


class ParseRxinfoTest(unittest.TestCase):

    def test_parses_the_firmware_reply(self):
        q = cc1101.parse_rxinfo(RXINFO)
        self.assertEqual((q["lqi"], q["crc_ok"], q["freqest"], q["foff_hz"]),
                         (12, True, -3, -4761))
        # raw 200 is negative in 8-bit two's complement: (200-256)/2 - 74
        self.assertEqual(q["rssi_dbm"], -102.0)

    def test_positive_raw_rssi(self):
        self.assertEqual(cc1101.parse_rxinfo(RXINFO.replace(b"200", b"100"))["rssi_dbm"], -24.0)

    def test_garbage_is_none_not_an_exception(self):
        for bad in (b"", b"RXINFO no packet heard yet", b"RXINFO lqi=x", b"\xff\xfe"):
            self.assertIsNone(cc1101.parse_rxinfo(bad), bad)


class _FakeTransport:
    def __init__(self, reply):
        self.reply, self.cmds = reply, []

    async def send_command(self, cmd, payload=b"", timeout=0, wait=True):
        self.cmds.append(cmd)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class RadioProbeTest(unittest.TestCase):

    def _probe(self, reply):
        radio = cc1101.PicoCC1101Radio.__new__(cc1101.PicoCC1101Radio)
        radio._transport = _FakeTransport(reply)
        return asyncio.run(radio.get_rx_quality()), radio._transport.cmds

    def test_asks_firmware_for_rxinfo(self):
        q, cmds = self._probe((cc1101.ST_OK, RXINFO))
        self.assertEqual(cmds, [cc1101.CMD_RXINFO])
        self.assertEqual(q["lqi"], 12)

    def test_a_failed_probe_loses_the_sample_never_the_frame(self):
        self.assertIsNone(self._probe((cc1101.ST_ERR, b"RXINFO no packet heard yet"))[0])
        self.assertIsNone(self._probe(asyncio.TimeoutError())[0])
        self.assertIsNone(self._probe(cc1101.RadioPicoError("uart write failed"))[0])


class StatsTest(unittest.TestCase):

    def test_aggregate(self):
        s = RxQualityStats()
        for lqi, rssi, foff in ((10, -60.0, 1000), (30, -80.0, -3000)):
            s.add({"lqi": lqi, "rssi_dbm": rssi, "foff_hz": foff})
        m = s.fill(TransferMetrics())
        self.assertEqual(
            (m.rx_quality_frames, m.lqi_avg, m.lqi_max, m.rssi_avg_dbm, m.foff_avg_hz),
            (2, 20.0, 30, -70.0, -1000.0),
        )

    def test_no_telemetry_leaves_zeros_and_zero_frames(self):
        m = RxQualityStats().fill(TransferMetrics())
        self.assertEqual((m.rx_quality_frames, m.lqi_avg), (0, 0.0))


class PersistenceTest(unittest.TestCase):

    def _metrics(self):
        return TransferMetrics(
            session_id="a" * 32, rx_quality_frames=9, lqi_avg=14.5, lqi_max=40,
            rssi_avg_dbm=-71.5, foff_avg_hz=-2500.0,
        )

    def test_roundtrip_through_sqlite_and_json(self):
        from ptac.sessions.manager import SessionManager
        with tempfile.TemporaryDirectory() as tmp, SessionManager(os.path.join(tmp, "s.db")) as sm:
            sm.create_session("a" * 32, "RF")
            sm.save_metrics(self._metrics())
            got = sm.get_metrics("a" * 32)
        self.assertEqual(got.to_dict(), self._metrics().to_dict())  # metrics/*.json is to_dict()

    def test_database_created_by_an_older_ptac_is_migrated(self):
        from ptac.sessions.manager import SessionManager, _QUALITY_COLUMNS
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "old.db")
            with SessionManager(path) as sm:
                sm.create_session("old", "RF")
                sm.save_metrics(TransferMetrics(session_id="old", frames_sent=7))
            with sqlite3.connect(path) as con:  # back to the pre-#69 schema
                for col, _ in _QUALITY_COLUMNS:
                    con.execute(f"ALTER TABLE metrics DROP COLUMN {col}")
            with SessionManager(path) as sm:
                old = sm.get_metrics("old")
                self.assertEqual((old.frames_sent, old.rx_quality_frames), (7, 0))
                sm.save_metrics(TransferMetrics(session_id="old", lqi_max=9))  # new columns writable
                self.assertEqual(sm.get_metrics("old").lqi_max, 9)


class SummaryTest(unittest.TestCase):

    def test_summary_shows_quality_only_when_there_is_telemetry(self):
        from ptac import ui
        has = ui.format_transfer_summary(PersistenceTest()._metrics())
        self.assertIn("LQI 14.5", has)
        self.assertIn("-71.5 dBm", has)
        self.assertNotIn("LQI", ui.format_transfer_summary(TransferMetrics()))


class NodeDataPathTest(unittest.TestCase):
    """The real PTACNode over the loopback radio, with a probe bolted on."""

    def test_metrics_of_a_transfer_carry_the_frames_heard(self):
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        async def probe():
            return {"lqi": 20, "rssi_dbm": -65.0, "crc_ok": True, "freqest": 1, "foff_hz": 1587}

        with tempfile.TemporaryDirectory() as tmp:
            radio_tx, radio_rx = create_loopback_pair()
            radio_tx.get_rx_quality = radio_rx.get_rx_quality = probe
            node_tx = ptac_main.PTACNode(radio=radio_tx, db_path=":memory:", receive_dir=tmp)
            node_rx = ptac_main.PTACNode(radio=radio_rx, db_path=":memory:", receive_dir=tmp)
            src = os.path.join(tmp, "q.bin")
            with open(src, "wb") as f:
                f.write(os.urandom(1500))

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                return await asyncio.gather(
                    node_tx.send_file(src), node_rx.receive_file(output_dir=tmp, timeout_s=15.0))

            try:
                tx_metrics, _ = asyncio.run(run())
                rx_metrics = node_rx.session_mgr.get_metrics(tx_metrics.session_id)
            finally:
                node_tx.close()
                node_rx.close()

        for m in (tx_metrics, rx_metrics):  # TX hears ACKs, RX hears DATA
            self.assertGreater(m.rx_quality_frames, 0)
            self.assertEqual((m.lqi_avg, m.lqi_max, m.rssi_avg_dbm, m.foff_avg_hz),
                             (20.0, 20, -65.0, 1587.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)



class QualityInRxReplyTest(unittest.TestCase):
    """Firmware >= 0.5.2 appends quality to the CMD_RX reply (ST_QUALITY).

    A separate CMD_RXINFO after every frame cut hardware throughput from
    14.5 to 4.7 kbps, so the frame and its quality now travel together.
    """

    def test_tail_is_stripped_and_decoded(self):
        from ptac.radio import cc1101 as c

        class _T:
            async def send_command(self, cmd, payload=b"", timeout=0, wait=True):
                # RSSI raw 0x40, LQI 47 + CRC ok, FREQEST -48
                return c.ST_OK | c.ST_QUALITY, b"FRAME" + bytes([0x40, 0x80 | 47, 256 - 48])

        radio = c.PicoCC1101Radio.__new__(c.PicoCC1101Radio)
        radio.__init__(port="unused")
        radio._transport = _T()
        radio._initialized = True

        self.assertEqual(asyncio.run(radio.receive(100)), b"FRAME")
        q = radio.last_rx_quality
        self.assertEqual((q["lqi"], q["crc_ok"], q["freqest"]), (47, True, -48))
        self.assertEqual(q["foff_hz"], -48 * 1587)
        self.assertEqual(q["rssi_dbm"], 0x40 / 2.0 - 74.0)
