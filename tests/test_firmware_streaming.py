#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Contract tests for the CC1101 MicroPython firmware driver (BUG-37).

Runs ``firmware/cc1101_spi.py`` under CPython with stubbed ``machine`` /
``time`` modules and a simulated 64-byte FIFO, verifying:

  - ``send()`` prepends the packet-length byte (variable-length mode)
  - ``send()`` streams payloads larger than the 64-byte FIFO without
    ever overflowing it
  - ``receive()`` reassembles packets larger than the FIFO by draining
    it while the packet arrives
  - CRC failure / FIFO overflow / truncation surface as loss-class
    ``ValueError`` (the host maps them to frame loss, not a crash)
"""

import importlib.util
import os
import sys
import time as real_time
import types
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

FIRMWARE = os.path.join(PROJECT_ROOT, "firmware", "cc1101_spi.py")


def _load_firmware():
    """Import cc1101_spi.py with MicroPython-only modules stubbed out."""
    fake_machine = types.ModuleType("machine")

    class _Pin:
        IN = 1
        OUT = 2

        def __init__(self, *args, **kwargs):
            self._v = 0

        def value(self, v=None):
            if v is None:
                return self._v
            self._v = v

    class _SPI:
        def __init__(self, *args, **kwargs):
            pass

        def write(self, b):
            pass

        def read(self, n, *args):
            return bytes(n)

        def write_readinto(self, w, r):
            pass

        def deinit(self):
            pass

    fake_machine.Pin = _Pin
    fake_machine.SPI = _SPI

    fake_time = types.ModuleType("time")
    fake_time.ticks_ms = lambda: int(real_time.monotonic() * 1000)
    fake_time.ticks_us = lambda: int(real_time.monotonic() * 1_000_000)
    fake_time.ticks_diff = lambda a, b: a - b
    fake_time.sleep_ms = lambda ms: real_time.sleep(ms / 1000.0)
    fake_time.sleep_us = lambda us: real_time.sleep(us / 1_000_000.0)

    saved = {name: sys.modules.get(name) for name in ("machine", "time")}
    sys.modules["machine"] = fake_machine
    sys.modules["time"] = fake_time
    try:
        spec = importlib.util.spec_from_file_location("cc1101_spi_fw", FIRMWARE)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        for name, old in saved.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old
    return mod


class _SimulatedCC1101:
    """Minimal CC1101 model: 64-byte TX/RX FIFOs drained/filled per poll.

    TX: bytes written to the FIFO are drained ``tx_drain_per_poll`` bytes
    per TXBYTES/MARCSTATE read (simulating airtime).  TX completes (radio
    back to IDLE) once every streamed byte has left the FIFO.
    RX: the on-air packet is fed into the RX FIFO ``rx_feed_per_poll``
    bytes per RXBYTES read, starting when SRX is strobed.  GDO0 is high
    while packet bytes remain undelivered.
    """

    FIFO = 64

    def __init__(self, fw, rx_packet=b"", deliver=True,
                 rx_feed_per_poll=10, tx_drain_per_poll=16):
        self.fw = fw
        self.deliver = deliver
        self.rx_feed_per_poll = rx_feed_per_poll
        self.tx_drain_per_poll = tx_drain_per_poll

        self.tx_fifo = bytearray()
        self.tx_written = bytearray()
        self.tx_expected = None
        self.tx_overflowed = False
        self.tx_active = False
        self.cut_on_air = 0  # IDLE/flush/sleep strobed with a frame still airing
        self.done_state = fw.MARCSTATE_IDLE  # MARCSTATE once a TX has finished

        self.rx_unfed = bytearray(rx_packet)
        self.rx_fifo = bytearray()
        self.rx_started = False
        self.rx_overflow = False

        self.strobes = []

    # ── driver touchpoints ────────────────────────────────────────────

    def strobe(self, s):
        self.strobes.append(s)
        if (s in (self.fw.CC1101_SIDLE, self.fw.CC1101_SFTX, self.fw.CC1101_SPWD)
                and self.tx_active and self.tx_fifo):
            self.cut_on_air += 1
        if s == self.fw.CC1101_SFTX:
            self.tx_fifo.clear()
            self.tx_written.clear()
            self.tx_expected = None
        elif s == self.fw.CC1101_SFRX:
            self.rx_fifo.clear()
        elif s == self.fw.CC1101_STX:
            self.tx_active = True
        elif s == self.fw.CC1101_SRX:
            if self.deliver:
                self.rx_started = True
        elif s == self.fw.CC1101_SIDLE:
            self.tx_active = False

    def write_burst(self, addr, data):
        assert addr == self.fw.CC1101_FIFO_WR, f"unexpected burst addr {addr:#x}"
        if self.tx_expected is None and data:
            self.tx_expected = 1 + data[0]  # first byte on air = length
        if len(self.tx_fifo) + len(data) > self.FIFO:
            self.tx_overflowed = True
        self.tx_fifo.extend(data)
        self.tx_written.extend(data)

    def read_burst(self, addr, n):
        assert addr == self.fw.CC1101_FIFO_RD, f"unexpected burst addr {addr:#x}"
        out = bytes(self.rx_fifo[:n])
        del self.rx_fifo[:n]
        return out

    def read_into(self, dest):
        """Allocation-free FIFO read: fills *dest* (a memoryview) exactly."""
        n = len(dest)
        assert n <= len(self.rx_fifo), "driver read more bytes than the FIFO holds"
        dest[:] = self.rx_fifo[:n]
        del self.rx_fifo[:n]

    def _drain_tx(self):
        if self.tx_active and self.tx_fifo:
            del self.tx_fifo[:self.tx_drain_per_poll]

    def read_status(self, addr, stable=True):
        if addr == self.fw.CC1101_TXBYTES:
            self._drain_tx()
            return len(self.tx_fifo)
        if addr == self.fw.CC1101_RXBYTES:
            if self.rx_started and self.rx_unfed and len(self.rx_fifo) < self.FIFO:
                n = min(self.rx_feed_per_poll, len(self.rx_unfed),
                        self.FIFO - len(self.rx_fifo))
                self.rx_fifo.extend(self.rx_unfed[:n])
                del self.rx_unfed[:n]
            return len(self.rx_fifo) | (0x80 if self.rx_overflow else 0)
        if addr == self.fw.CC1101_MARCSTATE:
            self._drain_tx()
            done = (self.tx_expected is not None
                    and len(self.tx_written) >= self.tx_expected
                    and not self.tx_fifo)
            if self.tx_active and not done:
                return self.fw.MARCSTATE_TX
            return self.done_state if self.tx_active else self.fw.MARCSTATE_IDLE
        if addr == self.fw.CC1101_PKTSTATUS:
            # Bit 3 = SFD: sync word found, de-asserts at end of packet.  This
            # is what RX keys off now instead of a GDO pin, because on the real
            # boards GDO0 is not wired to the pin the driver was given.
            return 0x08 if (self.rx_started and self.rx_unfed) else 0x00
        return 0

    def gdo0_value(self):
        if not self.rx_started:
            return 0
        return 1 if self.rx_unfed else 0


class _DeadGDOPin:
    """A GDO pin that is not wired — reading it is a bug, so it fails loudly.

    Measured on the PTAC boards: forcing IOCFG0 high moves neither GP6 nor GP7,
    while forcing IOCFG2 high moves GP6.  The driver must therefore never key
    reception off a GDO pin, or nothing longer than the 64-byte FIFO can ever
    be received (the CRC-OK line GP6 really carries never asserts for those).
    """

    def value(self):
        raise AssertionError(
            "receive() read a GDO pin: on real hardware GDO0 is unconnected, "
            "so RX must be driven over SPI (RXBYTES / PKTSTATUS SFD)"
        )


def _make_driver(fw, sim):
    """A CC1101 instance bypassing __init__, wired to the simulation."""
    drv = fw.CC1101.__new__(fw.CC1101)
    drv._initialized = True
    drv._command_strobe = sim.strobe
    drv._spi_write_burst = sim.write_burst
    drv._spi_read_burst = sim.read_burst
    drv._spi_read_status = sim.read_status
    drv._fifo_write_fast = lambda data: sim.write_burst(fw.CC1101_FIFO_WR, data)
    drv._fifo_read_into = sim.read_into
    drv._txbytes_fast = lambda: sim.read_status(fw.CC1101_TXBYTES)
    drv.abort_to_idle = lambda: None
    # __init__ is bypassed, so build the pre-allocated frame buffers and RX
    # queue it would have (the driver must never allocate on the hot paths).
    drv._alloc_rx()
    drv._gdo0 = _DeadGDOPin()
    drv._gdo2 = _DeadGDOPin()
    return drv


class TestFirmwareTXStreaming(unittest.TestCase):
    """BUG-37 (TX): length byte + FIFO streaming."""

    @classmethod
    def setUpClass(cls):
        cls.fw = _load_firmware()

    def test_send_prepends_length_and_streams_long_packet(self):
        payload = os.urandom(245)  # full PTAC wire frame
        sim = _SimulatedCC1101(self.fw)
        drv = _make_driver(self.fw, sim)

        drv.send(payload)

        self.assertEqual(bytes(sim.tx_written), bytes([len(payload)]) + payload)
        self.assertFalse(sim.tx_overflowed,
                         "TX FIFO overflowed: streaming is not respecting 64 B")
        self.assertIn(self.fw.CC1101_SFTX, sim.strobes)
        self.assertIn(self.fw.CC1101_STX, sim.strobes)

    def test_send_short_packet_single_fifo_write(self):
        payload = os.urandom(10)
        sim = _SimulatedCC1101(self.fw)
        drv = _make_driver(self.fw, sim)

        drv.send(payload)

        self.assertEqual(bytes(sim.tx_written), bytes([10]) + payload)
        self.assertFalse(sim.tx_overflowed)

    def test_send_rejects_oversize_and_empty(self):
        sim = _SimulatedCC1101(self.fw)
        drv = _make_driver(self.fw, sim)
        with self.assertRaises(ValueError):
            drv.send(os.urandom(256))
        with self.assertRaises(ValueError):
            drv.send(b"")


class TestFirmwareRXStreaming(unittest.TestCase):
    """BUG-37 (RX): drain the FIFO while the packet arrives."""

    @classmethod
    def setUpClass(cls):
        cls.fw = _load_firmware()

    @staticmethod
    def _on_air(payload: bytes, crc_ok: bool = True) -> bytes:
        status = bytes([0x55, 0x80 if crc_ok else 0x00])  # RSSI, LQI|CRC_OK
        return bytes([len(payload)]) + payload + status

    def test_receive_streams_long_packet(self):
        payload = os.urandom(245)
        sim = _SimulatedCC1101(self.fw, rx_packet=self._on_air(payload))
        drv = _make_driver(self.fw, sim)

        self.assertEqual(drv.receive(timeout_ms=1000), payload)

    def test_receive_short_packet(self):
        payload = os.urandom(12)
        sim = _SimulatedCC1101(self.fw, rx_packet=self._on_air(payload))
        drv = _make_driver(self.fw, sim)

        self.assertEqual(drv.receive(timeout_ms=1000), payload)

    def test_receive_crc_failure_keeps_the_payload_for_the_fec(self):
        """A bad radio CRC must not destroy the bytes.

        The link layer above carries RS(240,178) plus its own CRC-16, so it can
        repair the frame and decide whether the repair held.  Dropping it here
        threw away precisely the frames that FEC was paid for — on a marginal
        link (measured: 8 dB of extra path loss took 229-byte frames from 97%
        to 0%) that is the difference between transferring and not.
        """
        payload = os.urandom(60)
        sim = _SimulatedCC1101(self.fw, rx_packet=self._on_air(payload, crc_ok=False))
        drv = _make_driver(self.fw, sim)

        with self.assertRaises(self.fw.CRCError) as caught:
            drv.receive(timeout_ms=1000)
        # Still a ValueError, so existing loss-class handling keeps working.
        self.assertIsInstance(caught.exception, ValueError)
        self.assertEqual(caught.exception.payload, payload)

    def test_receive_fifo_overflow_is_loss_class(self):
        payload = os.urandom(100)
        sim = _SimulatedCC1101(self.fw, rx_packet=self._on_air(payload))
        sim.rx_overflow = True
        drv = _make_driver(self.fw, sim)

        with self.assertRaises(ValueError):
            drv.receive(timeout_ms=1000)

    def test_receive_truncated_packet_is_loss_class(self):
        payload = os.urandom(200)
        wire = self._on_air(payload)
        truncated = wire[:100]  # packet "ends" early on air
        sim = _SimulatedCC1101(self.fw, rx_packet=truncated)
        drv = _make_driver(self.fw, sim)

        with self.assertRaises(ValueError):
            drv.receive(timeout_ms=1000)

    def test_receive_timeout_without_sync(self):
        sim = _SimulatedCC1101(self.fw, deliver=False)
        drv = _make_driver(self.fw, sim)

        with self.assertRaises(self.fw.TimeoutError):
            drv.receive(timeout_ms=50)


class TestContinuousRX(unittest.TestCase):
    """Speed plan point 3: the radio keeps listening between host commands."""

    @classmethod
    def setUpClass(cls):
        cls.fw = _load_firmware()

    _on_air = staticmethod(TestFirmwareRXStreaming._on_air)

    def test_back_to_back_packets_are_not_merged(self):
        """In continuous RX the next packet lands right behind the last one.

        Reading "everything the FIFO holds" would swallow the head of packet B
        into packet A's buffer, losing both.
        """
        a, b = os.urandom(200), os.urandom(120)
        sim = _SimulatedCC1101(self.fw, rx_packet=self._on_air(a) + self._on_air(b),
                               rx_feed_per_poll=40)
        drv = _make_driver(self.fw, sim)

        self.assertEqual(drv.receive(timeout_ms=1000), a)
        self.assertEqual(drv.receive(timeout_ms=1000), b)

    def test_radio_stays_in_rx_between_receives(self):
        """No IDLE after a packet and no re-arm per call: no deaf window."""
        sim = _SimulatedCC1101(self.fw, rx_packet=self._on_air(os.urandom(100)))
        drv = _make_driver(self.fw, sim)

        drv.receive(timeout_ms=1000)
        after_first = list(sim.strobes)
        with self.assertRaises(self.fw.TimeoutError):
            drv.receive(timeout_ms=20)

        self.assertEqual(after_first.count(self.fw.CC1101_SRX), 1)
        self.assertNotIn(self.fw.CC1101_SIDLE, after_first[after_first.index(self.fw.CC1101_SRX):])
        self.assertEqual(sim.strobes, after_first, "re-armed (or idled) on a quiet RX")

    def test_packet_heard_between_commands_waits_in_the_queue(self):
        """The main loop banks it; the next CMD_RX returns it at once."""
        payload = os.urandom(150)
        # deliver=False: arming RX does not start the packet; we start the
        # "air" by hand, after the host's CMD_RX has already timed out.
        sim = _SimulatedCC1101(self.fw, rx_packet=self._on_air(payload), deliver=False)
        drv = _make_driver(self.fw, sim)
        self.assertFalse(drv.service_rx(), "listened before the host asked")

        with self.assertRaises(self.fw.TimeoutError):
            drv.receive(timeout_ms=0)  # host starts listening; nothing yet
        sim.rx_started = True
        while drv._rxq_count == 0:
            self.assertTrue(drv.service_rx())
        sim.rx_started = False  # the air goes quiet: only the queue can answer

        self.assertEqual(drv.receive(timeout_ms=0), payload)

    def test_quality_belongs_to_the_packet_returned(self):
        """With a queue, "last heard" is not the packet handed out."""
        good, bad = os.urandom(90), os.urandom(90)
        sim = _SimulatedCC1101(
            self.fw, rx_packet=self._on_air(good) + self._on_air(bad, crc_ok=False),
        )
        drv = _make_driver(self.fw, sim)
        drv._listen = True
        while drv._rxq_count < 2:
            drv.service_rx()

        self.assertEqual(drv.receive(timeout_ms=0), good)
        self.assertTrue(drv.last_crc_ok)
        with self.assertRaises(self.fw.CRCError):
            drv.receive(timeout_ms=0)
        self.assertFalse(drv.last_crc_ok)

    def test_tx_always_starts_from_idle(self):
        """STX straight from RX was tried (0.5.0) and wedged on hardware.

        A packet starting to land between the check and the strobe made the
        radio ignore STX and overflow in RX: "FIFO stalled (RXFIFO_OVERFLOW)".
        """
        sim = _SimulatedCC1101(self.fw)
        drv = _make_driver(self.fw, sim)
        drv._listen = drv._armed = True

        for _ in range(4):
            sim.strobes.clear()
            drv.send(os.urandom(100))
            stx = sim.strobes.index(self.fw.CC1101_STX)
            self.assertIn(self.fw.CC1101_SIDLE, sim.strobes[:stx])
        drv._tx_wait()
        self.assertTrue(drv._armed, "a listening radio must be back in RX after TX")

    def test_tx_takes_the_idle_path_while_a_packet_is_landing(self):
        """STX from RX mid-packet would cut it in half; flush it instead."""
        sim = _SimulatedCC1101(self.fw, rx_packet=self._on_air(os.urandom(100)))
        sim.rx_started = True
        drv = _make_driver(self.fw, sim)
        drv._listen = drv._armed = True

        drv.send(os.urandom(50))
        self.assertIn(self.fw.CC1101_SIDLE, sim.strobes)
        self.assertIn(self.fw.CC1101_SFRX, sim.strobes)


class TestTxPipelining(unittest.TestCase):
    """0.7.0: CMD_TX answers once the frame is in the FIFO, not off the air.

    The tail (≤64 B, ~2 ms) overlaps reading the host's next command.  The
    hard rule it must not break: one packet on the air at a time, never cut.
    """

    @classmethod
    def setUpClass(cls):
        cls.fw = _load_firmware()

    def test_send_returns_with_the_tail_still_on_air(self):
        payload = os.urandom(245)
        sim = _SimulatedCC1101(self.fw)
        drv = _make_driver(self.fw, sim)

        drv.send(payload)

        self.assertEqual(bytes(sim.tx_written), bytes([245]) + payload, "frame not fully loaded")
        self.assertTrue(sim.tx_fifo, "waited for the tail: nothing left to overlap")
        self.assertTrue(drv._tx_pending)

    def test_back_to_back_sends_never_cut_a_frame(self):
        sim = _SimulatedCC1101(self.fw)
        drv = _make_driver(self.fw, sim)
        drv._listen = True

        for _ in range(6):
            drv.send(os.urandom(245))
        drv._tx_wait()

        self.assertEqual(sim.cut_on_air, 0, "a new TX flushed the previous frame mid-air")
        self.assertEqual(sim.strobes.count(self.fw.CC1101_STX), 6)
        self.assertFalse(drv._tx_pending)

    def test_service_rx_notices_the_end_without_waiting_for_it(self):
        sim = _SimulatedCC1101(self.fw)
        drv = _make_driver(self.fw, sim)
        drv._listen = True
        drv.send(os.urandom(245))

        self.assertTrue(drv.service_rx(), "a TX tail must keep the main loop polling fast")
        self.assertTrue(drv._tx_pending, "service_rx() blocked until the tail was off the air")
        for _ in range(16):
            if not drv._tx_pending:
                break
            drv.service_rx()
        self.assertFalse(drv._tx_pending)
        self.assertTrue(drv._armed, "a listening radio must be back in RX after TX")
        self.assertEqual(sim.cut_on_air, 0)

    def test_not_listening_radio_idles_once_the_tail_is_done(self):
        sim = _SimulatedCC1101(self.fw)
        drv = _make_driver(self.fw, sim)
        drv.send(os.urandom(245))

        while drv.service_rx():
            pass
        self.assertFalse(drv._tx_pending)
        self.assertEqual(sim.strobes[-1], self.fw.CC1101_SIDLE)
        self.assertEqual(sim.cut_on_air, 0)

    def test_receive_and_sleep_let_the_frame_finish(self):
        """CMD_RX (the ACK turnaround) and CMD_SLEEP (after a last FILE_ACK)."""
        for finish in ("receive", "sleep"):
            sim = _SimulatedCC1101(self.fw, deliver=False)
            drv = _make_driver(self.fw, sim)
            drv.send(os.urandom(245))
            if finish == "receive":
                with self.assertRaises(self.fw.TimeoutError):
                    drv.receive(timeout_ms=1)
            else:
                drv.sleep()
                self.assertEqual(sim.strobes[-1], self.fw.CC1101_SPWD)
            self.assertEqual(sim.cut_on_air, 0, finish)
            self.assertFalse(drv._tx_pending, finish)

    def test_rx_overflow_seen_late_is_rearmed(self):
        """A GC pause can delay noticing the end until RX has overflowed."""
        sim = _SimulatedCC1101(self.fw)
        sim.done_state = self.fw.MARCSTATE_RXFIFO_OVERFLOW
        drv = _make_driver(self.fw, sim)
        drv._listen = True
        drv.send(os.urandom(100))

        drv._tx_wait()
        self.assertFalse(drv._armed, "an overflowed FIFO counted as listening")
        sim.strobes.clear()
        drv.service_rx()
        self.assertIn(self.fw.CC1101_SRX, sim.strobes)
        self.assertTrue(drv._armed)

    def test_stuck_tx_is_aborted_not_waited_on_forever(self):
        sim = _SimulatedCC1101(self.fw, tx_drain_per_poll=0)
        drv = _make_driver(self.fw, sim)
        drv.send(os.urandom(10))  # fits the FIFO: never drains, radio stays in TX
        drv._tx_t0 = self.fw.time.ticks_ms() - 1000

        with self.assertRaises(self.fw.TimeoutError):
            drv.send(os.urandom(10))
        self.assertFalse(drv._tx_pending, "the next command would wait on it again")


if __name__ == "__main__":
    unittest.main(verbosity=2)



class TestVolatileRegisters(unittest.TestCase):
    """0.5.0 regression: in continuous RX, FREQEST/RSSI never sit still.

    The errata double-read waits for two equal reads; with the radio left in
    RX the FOC keeps re-estimating on noise, the reads never agree, and the
    driver raised "SPI status read unstable (CC1101 wiring?)" mid-transfer.
    """

    @classmethod
    def setUpClass(cls):
        cls.fw = _load_firmware()

    def test_drifting_freqest_does_not_kill_reception(self):
        payload = os.urandom(120)
        sim = _SimulatedCC1101(
            self.fw, rx_packet=TestFirmwareRXStreaming._on_air(payload))
        drv = _make_driver(self.fw, sim)
        counter = iter(range(10**6))
        base = sim.read_status

        def strict(addr, stable=True):
            if addr in (self.fw.CC1101_FREQEST, self.fw.CC1101_RSSI):
                if stable:  # what the errata double-read does on a moving value
                    raise RuntimeError("SPI status read unstable (CC1101 wiring?)")
                return next(counter) & 0xFF  # different on every read
            return base(addr, stable)

        drv._spi_read_status = strict
        self.assertEqual(drv.receive(timeout_ms=1000), payload)
        drv.get_rssi()  # CMD_RSSI while listening must not raise either
