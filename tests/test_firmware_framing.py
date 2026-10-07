#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Contract tests for the host<->Pico binary framing in ``firmware/main.py`` (BUG-40).

Runs the firmware command loop under CPython against a fake USB-CDC that
reproduces the two RP2040/MicroPython behaviours the real framing has to
survive:

  1. **The interrupt char is filtered out of stdin.**  MicroPython drops the
     byte matching the interrupt char (0x03 by default) and schedules a
     ``KeyboardInterrupt`` instead of buffering it.  A binary protocol must
     therefore disable it with ``micropython.kbd_intr(-1)``; otherwise every
     frame containing 0x03 loses that byte and the stream desyncs.
  2. **``sys.stdin.buffer.read(n)`` blocks until all n bytes arrive.**  It
     ignores any deadline the caller computed, so asking for more bytes than
     are available is an unrecoverable hang on hardware.  The fake CDC raises
     ``_Wedged`` (a BaseException, so the firmware's ``except Exception``
     cannot hide it) instead of hanging the test suite.

Frames are fed request/response style — the next command is only handed over
once the firmware answered the previous one — and a single command may be
split across chunks, mirroring a frame straddling two USB packets.
"""

import importlib.util
import os
import struct
import sys
import types
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

FIRMWARE = os.path.join(PROJECT_ROOT, "firmware", "main.py")

# Harness state shared by the stubbed time / uselect modules.
_H = {"cdc": None, "ms": 0, "script": [], "tx_seen": 0}


class _Wedged(BaseException):
    """The firmware asked for bytes that can never arrive — a hang on HW."""


class _Starved(BaseException):
    """The firmware stopped consuming the scripted input — a hang on HW."""


# ── Fake USB-CDC ────────────────────────────────────────────────────────────

class FakeCDC:
    """MicroPython's view of the RP2040 USB-CDC stdin/stdout."""

    def __init__(self):
        self.rx = bytearray()
        self.tx = bytearray()
        self.interrupt_char = 3  # MicroPython default (Ctrl-C)
        self._pending_kbd = False

    # host -> device, as the TinyUSB RX callback does it
    def feed(self, data: bytes) -> None:
        for b in data:
            if self.interrupt_char != -1 and b == self.interrupt_char:
                self._pending_kbd = True  # byte is DROPPED, not buffered
            else:
                self.rx.append(b)

    def check_kbd(self) -> None:
        if self._pending_kbd:
            self._pending_kbd = False
            raise KeyboardInterrupt

    # device side
    def read(self, n):
        self.check_kbd()
        # Real stdin blocks until the bytes arrive: hand over the rest of a
        # frame the host already sent (split across USB packets).  Bytes that
        # will never come are still the hang this fake exists to catch.
        while n > len(self.rx) and _H["script"] and _H["script"][0]:
            self.feed(_H["script"][0].pop(0))
        if n > len(self.rx):
            raise _Wedged(
                f"read({n}) with only {len(self.rx)} byte(s) buffered: "
                f"stdin.buffer.read() blocks until all n arrive"
            )
        out = bytes(self.rx[:n])
        del self.rx[:n]
        return out

    def write(self, data):
        self.tx += data
        return len(data)

    def frames(self):
        """Decode the response stream into [(status, payload), ...]."""
        out, buf = [], bytes(self.tx)
        while len(buf) >= 3:
            status, length = struct.unpack("<BH", buf[:3])
            out.append((status, buf[3:3 + length]))
            buf = buf[3 + length:]
        return out


class FakeUART(FakeCDC):
    """machine.UART as the firmware sees it (card #68).

    Unlike stdin.buffer, it has ``any()`` and ``read(n)`` returns *up to* n
    bytes without blocking.  No interrupt char: a UART carries raw bytes.
    """

    def __init__(self):
        super().__init__()
        self.interrupt_char = -1
        self.reads = []  # every n the firmware passed to read()

    def any(self):
        return len(self.rx)

    def read(self, n=None):
        self.reads.append(n)
        if not self.rx:
            return None
        out = bytes(self.rx[:n])
        del self.rx[:n]
        return out


def _feed_next(cdc) -> bool:
    """Hand the firmware the next scripted chunk, if it has earned it."""
    script = _H["script"]
    while script:
        chunks = script[0]
        if chunks:
            cdc.feed(chunks.pop(0))
            return True
        # Command fully delivered: wait for its response before the next one.
        if len(cdc.tx) <= _H["tx_seen"]:
            return False
        _H["tx_seen"] = len(cdc.tx)
        script.pop(0)
    return False


class FakePoll:
    """``uselect.poll`` over the fake CDC, with a virtual clock."""

    def __init__(self):
        self._empty = 0

    def register(self, obj, mask=0):
        pass

    def poll(self, timeout_ms=0):
        cdc = _H["cdc"]
        cdc.check_kbd()
        if not cdc.rx:
            _feed_next(cdc)
        if cdc.rx:
            self._empty = 0
            return [(None, 1)]
        self._empty += 1
        if self._empty > 50 and any(_H["script"]):
            raise _Starved("firmware stopped consuming input with script left")
        _H["ms"] += max(int(timeout_ms or 0), 1)
        return []

    def ipoll(self, timeout_ms=0, flags=0):
        """Allocation-free variant the firmware uses on the hot path."""
        return self.poll(timeout_ms)


# ── Firmware loader ─────────────────────────────────────────────────────────

def _load_firmware():
    """Import firmware/main.py with the MicroPython-only modules stubbed."""
    machine = types.ModuleType("machine")

    class _Pin:
        IN, OUT = 1, 2

        def __init__(self, *a, **kw):
            self._v = 0

        def value(self, v=None):
            if v is None:
                return self._v
            self._v = v

        def toggle(self):
            self._v = 0 if self._v else 1

    machine.Pin = _Pin

    fake_time = types.ModuleType("time")
    fake_time.ticks_ms = lambda: _H["ms"]
    fake_time.ticks_add = lambda t, d: t + d
    fake_time.ticks_diff = lambda a, b: a - b
    fake_time.sleep_ms = lambda ms: _H.__setitem__("ms", _H["ms"] + int(ms))
    fake_time.sleep_us = lambda us: None

    fake_uselect = types.ModuleType("uselect")
    fake_uselect.POLLIN = 1
    fake_uselect.poll = lambda: FakePoll()

    fake_micropython = types.ModuleType("micropython")
    fake_micropython.kbd_intr_calls = []

    def _kbd_intr(char):
        fake_micropython.kbd_intr_calls.append(char)
        if _H["cdc"] is not None:
            _H["cdc"].interrupt_char = char

    fake_micropython.kbd_intr = _kbd_intr

    fake_radio = types.ModuleType("cc1101_spi")

    class _TimeoutError(Exception):
        pass

    class _CRCError(ValueError):
        def __init__(self, payload):
            super().__init__("CRC check failed on received packet")
            self.payload = payload

    class _CC1101:
        def __init__(self, **kw):
            self.sent = []
            self.aborts = 0

        def initialize(self):
            return {"partnum": 0, "version": 0x14, "marcstate": "IDLE"}

        def send(self, payload):
            self.sent.append(bytes(payload))

        def receive(self, timeout_ms=2000):
            raise _TimeoutError("RX timeout: no sync word detected")

        def service_rx(self):
            return False  # not listening: main loop keeps its relaxed poll

        def abort_to_idle(self):
            self.aborts += 1

    fake_radio.CC1101 = _CC1101
    fake_radio.TimeoutError = _TimeoutError
    fake_radio.CRCError = _CRCError

    stubs = {
        "machine": machine,
        "time": fake_time,
        "uselect": fake_uselect,
        "micropython": fake_micropython,
        "cc1101_spi": fake_radio,
    }
    saved = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    try:
        spec = importlib.util.spec_from_file_location("ptac_fw_main", FIRMWARE)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        for name, old in saved.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old
    mod.micropython = fake_micropython
    return mod


def _frame(cmd: int, payload: bytes = b"") -> bytes:
    return struct.pack("<BH", cmd, len(payload)) + payload


class FirmwareFramingTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.fw = _load_firmware()

    def setUp(self):
        self.cdc = FakeCDC()
        _H.update({"cdc": self.cdc, "ms": 0, "script": [], "tx_seen": 0})
        self.fw._stdin_poll = None
        self.fw.micropython.kbd_intr_calls.clear()
        # main.py does `import sys`; swap only the firmware's view of it.
        self.fw.sys = types.SimpleNamespace(
            stdin=types.SimpleNamespace(buffer=self.cdc),
            stdout=types.SimpleNamespace(buffer=self.cdc),
        )

    def test_rx_opcode_is_not_the_interrupt_char(self):
        """0x03 as an opcode is unusable: MicroPython eats it off stdin."""
        from ptac.radio import cc1101 as host

        self.assertNotEqual(self.fw.CMD_RX, 0x03)
        self.assertEqual(self.fw.CMD_RX, host.CMD_RX, "host/firmware opcode drift")

    def test_exchange_survives_a_cdc_that_filters_the_interrupt_char(self):
        """The whole point of BUG-40: 0x03 anywhere must not break the stream.

        Runs the real ``main()`` loop over: an RX command (whose opcode used to
        be 0x03), a TX command whose payload carries 0x03 bytes and arrives
        split across two chunks, and CMD_REPL to leave the loop.
        """
        tx_payload = bytes([0x01, 0x03, 0x02, 0x03, 0xFF])  # 0x03 = ARQ NACK
        tx_frame = _frame(self.fw.CMD_TX, tx_payload)
        _H["script"] = [
            [_frame(self.fw.CMD_RX, struct.pack("<H", 2000))],
            [tx_frame[:4], tx_frame[4:]],  # frame straddling two USB packets
            [_frame(self.fw.CMD_REPL)],
        ]

        self.fw.main()

        self.assertFalse(any(_H["script"]), "firmware did not consume every frame")
        self.assertEqual(
            self.cdc.frames(),
            [
                # The RX reason is forwarded verbatim, not flattened to
                # b"RX timeout": "no sync word" and "packet stream stalled"
                # point at opposite ends of the link.
                (self.fw.ST_TIMEOUT, b"RX timeout: no sync word detected"),
                (self.fw.ST_OK, b"TX 5 bytes"),
                (self.fw.ST_OK, b"REPL"),
            ],
        )
        # Not one byte of the payload may be lost on the way to the radio.
        self.assertEqual(self.fw.radio.sent, [tx_payload])
        # Ctrl-C disabled for the binary loop, handed back for the REPL.
        self.assertEqual(self.fw.micropython.kbd_intr_calls, [-1, 3])

    def test_pipelined_commands_are_answered_in_order(self):
        """0.7.0 host: CMD_TX N+1 and CMD_RX are written before N's OK is read.

        They wait in the USB buffer; the firmware must answer each, in order,
        with no byte of either frame lost.
        """
        a, b = bytes(range(245)), bytes(range(10, 255))
        _H["script"] = [
            [_frame(self.fw.CMD_TX, a) + _frame(self.fw.CMD_TX, b)
             + _frame(self.fw.CMD_RX, struct.pack("<H", 5))],
            [_frame(self.fw.CMD_REPL)],
        ]

        self.fw.main()

        self.assertEqual(
            self.cdc.frames(),
            [
                (self.fw.ST_OK, b"TX 245 bytes"),
                (self.fw.ST_OK, b"TX 245 bytes"),
                (self.fw.ST_TIMEOUT, b"RX timeout: no sync word detected"),
                (self.fw.ST_OK, b"REPL"),
            ],
        )
        self.assertEqual(self.fw.radio.sent, [a, b])

    def test_bogus_length_resyncs_instead_of_blocking(self):
        """A desynced header used to park the firmware in read(53248) forever."""
        self.cdc.interrupt_char = -1  # loop already running, kbd_intr disabled
        _H["script"] = [[b"\x02\x00\xd0"]]  # CMD_TX, length = 0xD000

        self.assertIsNone(self.fw.read_command(timeout_ms=50))
        status, payload = self.cdc.frames()[0]
        self.assertEqual(status, self.fw.ST_ERR)
        self.assertIn(b"out of range", payload)

    def test_stalled_frame_is_dropped_whole(self):
        """UART: a header with no payload behind it times out, not half-parse.

        (USB-CDC reads the payload in one read(n) since 0.6.0 — see
        test_cdc_payload_is_read_in_one_call.)
        """
        uart = self._use_uart()
        _H["script"] = [[_frame(self.fw.CMD_TX, b"xyz")[:3]]]  # header only

        self.assertIsNone(self.fw.read_command(timeout_ms=50))
        self.assertEqual(uart.frames(), [])
        self.assertEqual(len(uart.rx), 0, "partial frame left to desync the next")

    def test_cdc_payload_is_read_in_one_call(self):
        """0.6.0: one read(n) for the payload, not poll+read(1) per byte.

        Per byte it measured 126 µs — 31 ms of a 245 B DATA frame, the largest
        cost of a frame.  The length is validated first, so read(n) can only
        wait for bytes the host is already sending.
        """
        self.cdc.interrupt_char = -1
        reads = []
        real_read = self.cdc.read

        def spy(n):
            reads.append(n)
            return real_read(n)

        self.cdc.read = spy
        payload = bytes(range(245))
        _H["script"] = [[_frame(self.fw.CMD_ECHO, payload)]]

        cmd, body = self.fw.read_command(timeout_ms=50)
        self.assertEqual(body, payload)
        self.assertEqual(reads, [1, 1, 1, 245])  # header byte-by-byte, payload once

    def test_echo_returns_payload_verbatim(self):
        """CMD_ECHO is the host<->Pico BER probe: every byte must come back."""
        self.cdc.interrupt_char = -1
        data = bytes(range(256)) * 2  # every byte value, 0x03 and 0x04 included
        _H["script"] = [[_frame(self.fw.CMD_ECHO, data)]]

        cmd, payload = self.fw.read_command(timeout_ms=50)
        self.fw.dispatch(cmd, payload)

        self.assertEqual(self.cdc.frames(), [(self.fw.ST_OK, data)])

    # ── Hardware-UART host link (card #68) ──────────────────────────────────

    def _use_uart(self):
        """Point the firmware at a FakeUART, as main() does when a baud is set."""
        uart = FakeUART()
        _H["cdc"] = uart
        self.fw._uart = uart
        self.addCleanup(setattr, self.fw, "_uart", None)
        return uart

    def test_uart_reads_whole_chunks_never_byte_by_byte(self):
        """DoD #68: no read(1) in the data path — one read per header, one per payload."""
        uart = self._use_uart()
        tx_payload = bytes([0x01, 0x03, 0x02, 0x03, 0xFF]) * 49  # 245 B, 0x03 inside
        _H["script"] = [
            [_frame(self.fw.CMD_TX, tx_payload)],
            [_frame(self.fw.CMD_VER)],
            [_frame(self.fw.CMD_REPL)],
        ]
        self.fw.HOST_UART_BAUD = 921600
        self.fw._open_uart = lambda: uart
        self.addCleanup(setattr, self.fw, "HOST_UART_BAUD", 0)

        self.fw.main()

        self.assertEqual(
            uart.frames(),
            [
                (self.fw.ST_OK, b"TX 245 bytes"),
                (self.fw.ST_OK, self.fw.FIRMWARE_VERSION.encode()),
                (self.fw.ST_OK, b"REPL"),
            ],
        )
        self.assertEqual(self.fw.radio.sent, [tx_payload])
        self.assertEqual(uart.reads, [3, 245, 3, 3])  # hdr+payload, hdr, hdr
        self.assertNotIn(1, uart.reads)
        # USB stdin is not the protocol channel in this mode: Ctrl-C stays alive
        # for mpremote, and is only "handed back" on the way out.
        self.assertEqual(self.fw.micropython.kbd_intr_calls, [3])

    def test_uart_frame_split_across_chunks_is_reassembled(self):
        """A frame arriving in pieces must still come out intact and in order."""
        uart = self._use_uart()
        payload = bytes([0x01, 0x03, 0x02, 0x03, 0xFF])
        frame = _frame(self.fw.CMD_ECHO, payload)
        _H["script"] = [[frame[:4], frame[4:7], frame[7:]]]

        cmd, body = self.fw.read_command(timeout_ms=50)
        self.fw.dispatch(cmd, body)

        self.assertEqual(uart.frames(), [(self.fw.ST_OK, payload)])

    def test_uart_bogus_length_resyncs_instead_of_blocking(self):
        uart = self._use_uart()
        _H["script"] = [[b"\x02\x00\xd0"]]  # CMD_TX, length = 0xD000

        self.assertIsNone(self.fw.read_command(timeout_ms=50))
        status, payload = uart.frames()[0]
        self.assertEqual(status, self.fw.ST_ERR)
        self.assertIn(b"out of range", payload)
        self.assertEqual(len(uart.rx), 0)

    def test_uart_stalled_frame_times_out_and_is_dropped(self):
        """Header with no payload behind it: the deadline fires, the link drains."""
        uart = self._use_uart()
        _H["script"] = [[_frame(self.fw.CMD_TX, b"xyz")[:3]]]  # header only

        self.assertIsNone(self.fw.read_command(timeout_ms=50))
        self.assertEqual(uart.frames(), [])
        self.assertGreaterEqual(_H["ms"], self.fw.FRAME_TIMEOUT_MS)
        self.assertEqual(len(uart.rx), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
