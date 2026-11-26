# -*- coding: utf-8 -*-
"""
PTAC — CC1101 Radio Driver (Host side)

Communicates with the Pi Pico firmware via UART serial using the PTAC
*binary* command protocol (v0.3.0+).  The old text/hex protocol (<=0.2.0)
carried every payload as hex ASCII (~2x bytes) and was the throughput
bottleneck; the binary framing is:

  host -> Pico:  [CMD:1][LEN:2 LE][PAYLOAD:LEN]
  Pico -> host:  [STATUS:1][LEN:2 LE][PAYLOAD:LEN]
     STATUS: 0x00 OK, 0x01 ERR, 0x02 TIMEOUT (RX loss-class, BUG-37)

Implements CC1101RadioBase abstract interface for the protocol stack.

Cross-platform: works on Linux (Ubuntu, Raspberry Pi OS) and Windows.
Uses synchronous pyserial + asyncio.to_thread() for maximum compatibility.
"""

import asyncio
import logging
import struct
import sys
import threading
import time
from abc import ABC, abstractmethod
from collections import deque

from ptac.exceptions import (
    RadioError,
    RadioTimeoutError,
    RadioPicoError,
    RadioInitError,
)
from ptac.config import PICO_UART_PORT, PICO_UART_BAUDRATE, PICO_UART_TIMEOUT

logger = logging.getLogger(__name__)

# ── PTAC binary UART protocol (matches firmware/main.py) ────────────────────
CMD_INIT = 0x01
CMD_TX = 0x02
# 0x13, not 0x03 (BUG-40): MicroPython eats 0x03 as Ctrl-C on the Pico's stdin,
# so an RX command never arrived intact and desynced the whole binary stream.
CMD_RX = 0x13
CMD_RSSI = 0x04
CMD_STATUS = 0x05
CMD_RESET = 0x06
CMD_SLEEP = 0x07
CMD_WAKE = 0x08
CMD_VER = 0x09
CMD_MORSE = 0x0A
CMD_REPL = 0x0B  # firmware leaves its loop so the REPL is usable
CMD_RXINFO = 0x0C  # RSSI/LQI/CRC/FREQEST of the last packet heard
CMD_FREQOFF = 0x0D  # static carrier correction (FSCTRL0), signed byte
CMD_ECHO = 0x0E  # firmware replies with the payload (host<->Pico link BER test)

ST_OK = 0x00
ST_ERR = 0x01
ST_TIMEOUT = 0x02
# Payload arrived with a bad CC1101 CRC.  Not a loss: the link layer carries
# RS(240,178) to repair it and its own CRC-16 to verify the repair, so the
# radio's CRC is advisory and the link layer is authoritative.
ST_CRCFAIL = 0x03
# Flag on ST_OK / ST_CRCFAIL from CMD_RX (firmware >= 0.5.2): the payload ends
# with [RSSI raw][LQI | CRC_OK<<7][FREQEST] of that packet, so link quality no
# longer needs a CMD_RXINFO round trip per frame (it cut throughput ~3x).
ST_QUALITY = 0x80


class PipelinedTxError(RadioPicoError):
    """A CMD_TX whose reply was read late (pipelined) had failed.

    Raised only once every reply the call needed is in, so the stream is in
    step; ``reply`` is the call's own reply (``None`` for a pipelined call).
    """

    def __init__(self, message, reply=None):
        super().__init__(message)
        self.reply = reply


def _rssi_dbm(raw: int) -> float:
    # CC1101 datasheet §17.3, same formula as the firmware's get_rssi().
    return (raw - 256 if raw >= 128 else raw) / 2.0 - 74.0


def parse_quality_tail(tail: bytes) -> dict:
    """Decode the 3 quality bytes an ST_QUALITY reply carries (same keys as
    :func:`parse_rxinfo`)."""
    rssi_raw, lqi_crc, freqest = tail[0], tail[1], tail[2]
    freqest = freqest - 256 if freqest > 127 else freqest
    return {
        "lqi": lqi_crc & 0x7F,
        "rssi_dbm": _rssi_dbm(rssi_raw),
        "crc_ok": bool(lqi_crc & 0x80),
        "freqest": freqest,
        "foff_hz": int(freqest * 1587),
    }


def parse_rxinfo(payload: bytes):
    """Parse the firmware's ``RXINFO rssi_raw=.. lqi=.. foff_hz=..`` reply.

    Returns ``{"lqi", "rssi_dbm", "crc_ok", "freqest", "foff_hz"}`` or ``None``
    if the text is not a well-formed RXINFO (telemetry must never be fatal).
    """
    try:
        kv = dict(p.split("=", 1) for p in payload.decode("ascii").split() if "=" in p)
        raw = int(kv["rssi_raw"])
        # CC1101 datasheet §17.3, same formula as the firmware's get_rssi().
        rssi_dbm = (raw - 256 if raw >= 128 else raw) / 2.0 - 74.0
        return {
            "lqi": int(kv["lqi"]),
            "rssi_dbm": rssi_dbm,
            "crc_ok": kv["crc_ok"] == "1",
            "freqest": int(kv["freqest"]),
            "foff_hz": int(kv["foff_hz"]),
        }
    except (KeyError, ValueError, UnicodeDecodeError):
        return None


# ═══════════════════════════════════════════════════════════════════════════════
#  Port Auto-Detection
# ═══════════════════════════════════════════════════════════════════════════════

def detect_pico_port() -> str:
    """Auto-detect the serial port where a Raspberry Pi Pico is connected.

    Scans all available serial ports and returns the first one that looks
    like a Pico (USB VID:PID 2E8A:0005 for MicroPython CDC).

    Falls back to platform-appropriate defaults if no Pico is found:
      - Linux:   /dev/ttyACM0
      - Windows: COM3

    Returns
    -------
    str
        The serial port path (e.g. '/dev/ttyACM0' or 'COM3').
    """
    try:
        import serial.tools.list_ports
        ports = list(serial.tools.list_ports.comports())

        # Raspberry Pi Pico MicroPython USB VID:PID
        PICO_VID = 0x2E8A
        PICO_PIDS = {0x0005, 0x000A}  # CDC and composite

        for port in ports:
            if port.vid == PICO_VID and port.pid in PICO_PIDS:
                logger.info("Auto-detected Pico on %s (%s)", port.device, port.description)
                return port.device

        # Fallback: look for any ACM/USB-serial device
        for port in ports:
            desc = (port.description or "").lower()
            if "usb" in desc or "acm" in desc or "serial" in desc:
                logger.info("Using serial port %s (%s)", port.device, port.description)
                return port.device

    except ImportError:
        pass

    # Platform-based fallback
    if sys.platform == "win32":
        return "COM3"
    else:
        return "/dev/ttyACM0"


# ═══════════════════════════════════════════════════════════════════════════════
#  Serial Transport (cross-platform, sync pyserial + asyncio.to_thread)
# ═══════════════════════════════════════════════════════════════════════════════

_READ_SLICE_S = 0.05  # pyserial read timeout, set once; deadlines are looped


class _HighResolutionTimer:
    """Hold Windows' system timer at 1 ms while a transfer is running.

    Windows rounds every ``sleep``/``select``/``WaitForSingleObject`` to the
    system tick, which is **15.625 ms** by default (raised only while some
    process asks for it with ``timeBeginPeriod``).  The ARQ is built out of
    sleeps far shorter than that tick — ``_sender_blocked()`` polls at 2 ms,
    the ACK listener at 5 ms, the loopback's Pico emulation at 2-7 ms — so on
    a default-resolution host each of those waits a full tick instead.

    Measured on a default-resolution Windows box with the repo's own
    timing-faithful loopback (``PicoTiming``, same 3 KB transfer):

        default timer        17.1 s   1.40 kbps   (oversleep = 13% of wall time)
        timeBeginPeriod(1)    6.7 s   3.55 kbps   (oversleep ≈ 0)
        ratio                 2.5x, reproducible over 3 alternating runs

    That is the "same TX, same hardware, but one host does a fraction of the
    speed" symptom: it is not the radio and not the protocol, it is how long
    the host's own scheduler stretches every short wait on the half-duplex
    turnaround path.  No-op everywhere except Windows.

    The period is a per-process global on Windows, so it must be released on
    the way out; :meth:`stop` is idempotent and safe from any thread.
    """

    def __init__(self) -> None:
        self._winmm = None
        self._active = False
        self._lock = threading.Lock()

    @property
    def active(self) -> bool:
        return self._active

    @staticmethod
    def _load_winmm():
        """The ``winmm`` DLL.  Split out so a test can inject a fake."""
        import ctypes

        return ctypes.WinDLL("winmm")

    def start(self) -> bool:
        """Ask Windows for a 1 ms timer.  Returns True if it was granted."""
        with self._lock:
            if self._active or sys.platform != "win32":
                return self._active
            try:
                if self._winmm is None:
                    self._winmm = self._load_winmm()
                # 1 ms: the finest the scheduler offers; MMCSS could go finer
                # still, but 1 ms is already 15x better and needs no session.
                if self._winmm.timeBeginPeriod(1) != 0:
                    self._winmm = None
                    return False
                self._active = True
                logger.info(
                    "Windows timer raised to 1 ms for the transfer "
                    "(default 15.6 ms rounds every ARQ sleep)"
                )
            except Exception as exc:  # noqa: BLE001 — an optimisation, never fatal
                logger.debug("timeBeginPeriod unavailable: %s", exc)
                self._winmm = None
                self._active = False
            return self._active

    def stop(self) -> None:
        with self._lock:
            if not self._active or self._winmm is None:
                return
            try:
                self._winmm.timeEndPeriod(1)
            except Exception:  # noqa: BLE001
                pass
            finally:
                self._winmm = None
                self._active = False

    def __enter__(self) -> "_HighResolutionTimer":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


class PicoSerialTransport:
    """Async serial transport to the Pi Pico running PTAC firmware.

    Uses synchronous pyserial wrapped in asyncio.to_thread() for maximum
    cross-platform compatibility. This avoids all the known issues with
    pyserial-asyncio on Windows (ProactorEventLoop, DTR resets, OSError 995).
    """

    def __init__(self, port=PICO_UART_PORT, baudrate=PICO_UART_BAUDRATE):
        self._port = port
        self._baudrate = baudrate
        self._serial = None
        self.version = ""  # firmware version reported at connect()
        self._lock = None
        # Per-reply timeouts of commands written but not yet answered (at most
        # one pipelined CMD_TX).  The thread lock keeps a worker orphaned by a
        # cancelled await from interleaving with the next command's worker.
        self._pending = deque()
        self._io_lock = threading.Lock()
        self._hires = _HighResolutionTimer()

    def _get_lock(self):
        """Lazily create the asyncio lock (must be called within a running event loop)."""
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    @staticmethod
    def _inplace_soft_reset(ser) -> None:
        """CMD_REPL, then Ctrl-C / Ctrl-D on the *open* port — never close the FD.

        CMD_REPL first because the running firmware disables Ctrl-C handling
        (micropython.kbd_intr(-1), BUG-40): a bare ``\\x03\\x03`` would be read
        as command bytes, and ``\\x02 \\x03 \\x03`` parses as CMD_TX with
        length 0x0303 — which is exactly the desync that used to wedge the Pico.
        Only once the firmware has left its loop is the REPL listening for
        Ctrl-C / Ctrl-D.

        Closing + reopening after Ctrl-D races Board-in-FS-mode USB re-enum
        and often leaves no /dev/ttyACM* until a physical unplug.
        """
        try:
            ser.write(struct.pack("<BH", CMD_REPL, 0))
            ser.flush()
            time.sleep(0.3)
            ser.reset_input_buffer()
            ser.write(b"\r\x03\x03")
            ser.flush()
            time.sleep(0.2)
            ser.reset_input_buffer()
            ser.write(b"\x04")
            ser.flush()
        except Exception:
            pass

    def _probe_ver(self, ser, attempts: int = 3) -> str:
        """Send CMD_VER; return version/banner text on ST_OK, else ''."""
        line = ""
        for attempt in range(1, attempts + 1):
            try:
                ser.reset_input_buffer()
                ser.write(b"\x09\x00\x00")  # CMD_VER, len=0
                ser.flush()
            except Exception:
                pass
            resp = self._blocking_read_frame(ser, timeout=2.0)
            if resp is None:
                logger.debug("VER probe attempt %d/%d timed out", attempt, attempts)
                continue
            status, payload = resp
            line = payload.decode("utf-8", errors="replace")
            if status == ST_OK and ("PTAC Pico Firmware" in line or "0." in line):
                return line
            logger.debug(
                "VER probe attempt %d/%d got: status=%d payload=%r",
                attempt, attempts, status, payload,
            )
        return line

    def _wait_boot_banner(self, ser, timeout: float = 3.0) -> str:
        """Read until PTAC boot ST_OK frame or *timeout* (seconds)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            resp = self._blocking_read_frame(ser, timeout=min(0.4, remaining))
            if resp is not None:
                status, payload = resp
                if status == ST_OK:
                    text = payload.decode("utf-8", errors="replace")
                    if "PTAC Pico Firmware" in text or text.startswith("0."):
                        return text
            else:
                time.sleep(0.05)
        return ""

    def _blocking_connect(self):
        """Open the serial port and verify the Pico is responding.

        This runs in a worker thread via asyncio.to_thread().
        """
        import serial

        port = self._port
        # Auto-detect if port is the Pi Zero default and we're not on a Pi
        if port == "/dev/serial0" and not _is_raspberry_pi():
            port = detect_pico_port()
            logger.info("Auto-detected port: %s", port)

        ser = serial.Serial()
        ser.port = port
        ser.baudrate = self._baudrate
        ser.timeout = 5.0
        ser.write_timeout = 5.0
        try:
            ser.open()
        except Exception as exc:
            raise RadioInitError(
                f"Cannot open {port}: {exc}. "
                f"Unplug/replug the Pico (no /dev/ttyACM* or COMx means CDC is dead)."
            ) from exc

        # 1) Fast VER — firmware already running
        ser.reset_input_buffer()
        time.sleep(0.2)
        line = self._probe_ver(ser, attempts=2)
        if line and ("PTAC Pico Firmware" in line or "0." in line):
            self._port = port
            return ser, line

        # 2) In-place soft reset (keep FD open — safer for FS-mode CDC)
        logger.info(
            "Pico not answering VER on %s — in-place soft reset (Ctrl-D, keep port open)",
            port,
        )
        self._inplace_soft_reset(ser)
        banner = self._wait_boot_banner(ser, timeout=3.5)
        if banner:
            self._port = port
            return ser, banner
        line = self._probe_ver(ser, attempts=3)
        if line and ("PTAC Pico Firmware" in line or "0." in line):
            self._port = port
            return ser, line

        try:
            ser.close()
        except Exception:
            pass
        raise RadioInitError(
            f"Pico not responding on {port} after in-place soft reset. "
            f"Last response: '{line}'. "
            f"Unplug the USB cable for 5s, plug back in, wait for /dev/ttyACM0 "
            f"(or COMx), then retry. Avoid mpremote/flash until ACM is back."
        )

    async def connect(self):
        """Open serial connection to Pico."""
        try:
            import serial  # noqa: F401
        except ImportError:
            raise ImportError(
                "pyserial is required for hardware radio. "
                "Install with: pip install pyserial"
            )

        try:
            self._serial, line = await asyncio.to_thread(self._blocking_connect)
            self._pending.clear()  # a reply owed on the old port never comes
            self.version = line
            logger.info("Pico connected: %s", line)
            # Every command below runs against a 15.6 ms scheduler tick on a
            # default Windows box, while the ARQ's turnaround budget is
            # measured in single milliseconds.  Hold the timer at 1 ms for the
            # life of the connection; released by close().
            self._hires.start()
        except RadioInitError:
            raise
        except Exception as e:
            raise RadioInitError(f"Pico connection failed: {e}")

    @staticmethod
    def _blocking_read_frame(ser, timeout: float):
        """Read one binary response frame. Returns (status, payload) or None.

        Runs in a worker thread.  A frame is ``[STATUS:1][LEN:2 LE][PAYLOAD]``.
        Reads loop until the full header and payload arrive or *timeout*
        expires, since serial drivers may deliver partial reads.  Returns
        ``None`` on timeout or if the stream is unusable.
        """
        import serial as serial_mod

        try:
            deadline = time.monotonic() + timeout

            def _read_n(n: int):
                buf = b""
                while len(buf) < n:
                    if time.monotonic() >= deadline:
                        return None
                    # Fixed poll slice, set once.  Assigning ser.timeout makes
                    # pyserial reconfigure the port: on Windows that is
                    # SetCommTimeouts + a full SetCommState, which usbser.sys
                    # forwards to the Pico as USB control transfers — on every
                    # read, twice per command.  It sat on the half-duplex
                    # turnaround path (TX done → RX armed for the ACK) only on
                    # Windows, matching the Windows→Ubuntu-only failure.
                    if ser.timeout != _READ_SLICE_S:
                        ser.timeout = _READ_SLICE_S
                    buf += ser.read(n - len(buf))
                return buf

            header = _read_n(3)
            if header is None:
                return None
            status = header[0]
            length = struct.unpack("<H", header[1:3])[0]
            # REPL ASCII (e.g. \\r\\n after Tab on \\x09) looks like a huge
            # length and burned the full timeout → empty Last response.
            if (status & ~ST_QUALITY) not in (ST_OK, ST_ERR, ST_TIMEOUT, ST_CRCFAIL) or length > 512:
                return None
            payload = b""
            if length:
                payload = _read_n(length)
                if payload is None:
                    return None
            return status, payload
        except (serial_mod.SerialException, OSError, ValueError):
            return None

    def _blocking_send_command(self, cmd: int, payload: bytes, timeout: float,
                               wait: bool = True):
        """Send a binary command and read the response. Runs in a worker thread.

        Returns ``(status, payload_bytes)`` where payload_bytes is the raw
        binary response payload (never decoded to text, so RX packets with
        arbitrary bytes survive intact).

        BUG-24 (adapted to binary): the input buffer is flushed before
        transmitting and the response is read as a framed binary message,
        so a stray boot banner (an ST_OK frame) can never desynchronise the
        host.  Each reply read has its own command's *timeout* as deadline.

        Pipelining (firmware >= 0.7.0): with ``wait=False`` this command's
        reply is left owed and the call returns once every *earlier* reply is
        in.  For CMD_TX that means frame N+1 is written while frame N is still
        on the air, and sits in the Pico's USB buffer the moment the radio is
        free — the host round trip leaves the per-frame critical path.  The
        firmware answers in command order, so the next call reads the owed
        reply first.  If an owed reply was not ST_OK, every reply this call
        needed is still read (the stream stays in step), then
        :class:`PipelinedTxError` is raised.

        Returns the reply, ``True`` for ``wait=False``, ``None`` on timeout.
        """
        import serial as serial_mod

        with self._io_lock:
            if not self._pending:
                # Only with no reply owed: flushing then would eat that reply.
                self._serial.reset_input_buffer()
            frame = struct.pack("<BH", cmd, len(payload)) + payload
            try:
                self._serial.write(frame)
                self._serial.flush()
            except (serial_mod.SerialException, OSError) as exc:
                self._pending.clear()
                raise RadioPicoError(f"UART write failed for cmd={cmd:#x}: {exc}") from exc
            self._pending.append(timeout)

            resp = failed = None
            while len(self._pending) > (0 if wait else 1):
                resp = self._blocking_read_frame(self._serial, timeout=self._pending.popleft())
                if resp is None:
                    self._pending.clear()  # out of step: the next command flushes
                    return None  # caller maps None to TimeoutError
                if self._pending and resp[0] != ST_OK and failed is None:
                    failed = resp  # an earlier, pipelined reply
            if failed is not None:
                text = failed[1].decode("utf-8", errors="replace")
                raise PipelinedTxError(text or f"TX failed (status={failed[0]})",
                                       reply=resp if wait else None)
            return resp if wait else True

    async def send_command(self, cmd, payload=b"", timeout=PICO_UART_TIMEOUT, wait=True):
        """Send a binary command and read the response (async).

        Returns ``(status, payload_bytes)``; ``None`` with ``wait=False``
        (pipelined, see :meth:`_blocking_send_command`).  Raises
        :class:`asyncio.TimeoutError` if the Pico does not answer in time.
        """
        async with self._get_lock():
            resp = await asyncio.to_thread(
                self._blocking_send_command, cmd, payload, timeout, wait
            )
            if resp is None:
                raise asyncio.TimeoutError(f"No response from Pico for cmd={cmd:#x}")
            return resp if wait else None

    async def close(self):
        """Close serial connection."""
        try:
            if self._serial and self._serial.is_open:
                await asyncio.to_thread(self._serial.close)
                self._serial = None
        finally:
            # Release the 1 ms system timer even if the port was already gone:
            # it is process-global on Windows and must not outlive the link.
            self._hires.stop()


def _is_raspberry_pi() -> bool:
    """Check if we're running on a Raspberry Pi."""
    try:
        with open("/proc/device-tree/model", "r") as f:
            return "raspberry pi" in f.read().lower()
    except (FileNotFoundError, PermissionError):
        return False


# ═══════════════════════════════════════════════════════════════════════════════
#  Abstract Radio Interface
# ═══════════════════════════════════════════════════════════════════════════════

class CC1101RadioBase(ABC):
    """Abstract interface for CC1101 radio implementations."""

    @abstractmethod
    async def initialize(self):
        ...

    @abstractmethod
    async def send(self, data):
        ...

    @abstractmethod
    async def receive(self, timeout_ms=2000):
        ...

    @abstractmethod
    async def close(self):
        ...

    @abstractmethod
    async def get_rssi(self):
        ...

    @abstractmethod
    async def get_stats(self):
        ...

    @abstractmethod
    async def send_morse(self, callsign: str):
        ...


# ═══════════════════════════════════════════════════════════════════════════════
#  PicoCC1101Radio — Hardware Radio Driver
# ═══════════════════════════════════════════════════════════════════════════════

class PicoCC1101Radio(CC1101RadioBase):
    """CC1101 radio driver that communicates with Pi Pico firmware via UART."""

    def __init__(self, port=PICO_UART_PORT, baudrate=PICO_UART_BAUDRATE):
        self._transport = PicoSerialTransport(port=port, baudrate=baudrate)
        self._initialized = False
        self._tx_count = 0
        self._rx_count = 0
        self._tx_errors = 0
        self._rx_errors = 0
        self._rx_crc_repairs = 0   # frames handed to the FEC despite a bad CRC
        self.last_rx_quality = None  # quality of the frame receive() returned (>= 0.5.2)
        self.continuous_rx = False   # firmware >= 0.5.2, set by initialize()
        # Firmware >= 0.7.0, set by initialize(); clear it to A/B against
        # stop-and-wait on the same firmware.
        self.tx_pipeline = False

    async def _command(self, cmd, payload=b"", timeout=PICO_UART_TIMEOUT,
                       wait=True, strict=False):
        """One exchange with the Pico — the only way this driver talks to it.

        Any command may be the one that reads a pipelined CMD_TX's late reply,
        so a failed TX is recovered here, wherever it is noticed.  *strict*
        callers (send/receive: a transfer is running) then raise, as an
        immediate TX failure always did; others carry on with their own reply.
        """
        try:
            return await self._transport.send_command(cmd, payload, timeout=timeout, wait=wait)
        except PipelinedTxError as exc:
            self._tx_count -= 1  # counted when handed off
            self._tx_errors += 1
            logger.warning("Pipelined TX failed: %s — re-initialising the radio", exc)
            await self._recover()
            if strict:
                raise
            return exc.reply

    async def _recover(self):
        """Best-effort radio recovery so the next frame is not wedged."""
        try:
            # INIT, not RESET: firmware RESET is a bare SRES that leaves the
            # CC1101 unconfigured ("not initialized") — every command after
            # the "recovery" failed, so one TX error killed the session.
            await self._transport.send_command(CMD_INIT, timeout=5.0)
        except Exception:
            pass

    async def initialize(self):
        """Initialize Pico connection and CC1101 configuration."""
        await self._transport.connect()
        # Firmware >= 0.5.2 keeps the radio in RX between commands, so a reply
        # can land the instant this node stops transmitting: the host-side
        # reply guard (sized for re-arming RX over USB) is then pure dead time.
        try:
            ver = tuple(int(x) for x in str(getattr(self._transport, "version", "")).split(".")[:3])
        except ValueError:
            ver = ()
        self.continuous_rx = ver >= (0, 5, 2)
        self.tx_pipeline = ver >= (0, 7, 0)
        status, payload = await self._command(CMD_INIT, timeout=5.0)
        if status == ST_OK:
            self._initialized = True
            text = payload.decode("utf-8", errors="replace")
            info = {}
            for p in text.split():
                if "=" in p:
                    k, v = p.split("=", 1)
                    info[k] = v
            logger.info("CC1101 initialized: %s", info)

            # Floating MISO → version=0x00; continuing lets CMD_RX hang the Pico.
            version = info.get("version", "0x00")
            if version == "0x00":
                self._initialized = False
                raise RadioInitError(
                    "CC1101 VERSION=0x00 — SPI dead. Check wiring: "
                    "MISO(GP4), MOSI(GP3), SCLK(GP2), CSN(GP5), VCC(3V3)."
                )

            return info
        else:
            text = payload.decode("utf-8", errors="replace")
            raise RadioInitError(text)

    async def send(self, data):
        """Transmit raw bytes via CC1101.

        With ``tx_pipeline`` this returns once the frame is written to the Pico
        and the *previous* frame's OK is in: the caller encodes the next frame
        while this one is on the air, and the Pico finds it already buffered.
        A failure of this frame then surfaces from the next radio call, after
        the same INIT recovery.  One frame is ever owed, so the radio still
        transmits one packet at a time, in order.
        """
        if not self._initialized:
            raise RadioError("Radio not initialized")
        # Streaming TX on the Pico can take hundreds of ms for long frames;
        # 2 s was too tight when SPI refill raced RF and the MCU stalled.
        if self.tx_pipeline:
            await self._command(CMD_TX, bytes(data), timeout=5.0, wait=False, strict=True)
            self._tx_count += 1
            logger.debug("TX %d bytes handed off (pipelined)", len(data))
            return
        status, payload = await self._command(CMD_TX, bytes(data), timeout=5.0, strict=True)
        if status == ST_OK:
            self._tx_count += 1
            logger.debug("TX %d bytes OK", len(data))
        else:
            self._tx_errors += 1
            text = payload.decode("utf-8", errors="replace")
            await self._recover()
            raise RadioPicoError(text or f"TX failed (status={status})")

    async def receive(self, timeout_ms=2000):
        """Receive raw bytes from CC1101."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        cmd_payload = struct.pack("<H", timeout_ms)
        # With a TX owed, CMD_RX queues behind it on the Pico, which listens
        # the instant that frame is off the air (the ACK turnaround).
        status, payload = await self._command(
            CMD_RX, cmd_payload, timeout=(timeout_ms / 1000.0) + 2.5, strict=True
        )
        self.last_rx_quality = None
        if status & ST_QUALITY and len(payload) >= 3:
            self.last_rx_quality = parse_quality_tail(payload[-3:])
            payload = payload[:-3]
            status &= ~ST_QUALITY
        if status == ST_OK:
            self._rx_count += 1
            logger.debug("RX %d bytes OK", len(payload))
            return payload
        elif status == ST_CRCFAIL:
            # The radio's CRC failed, but RS(240,178) upstream repairs up to 31
            # wrong bytes per block and its CRC-16 decides whether the repair
            # held.  Handing the bytes up is what makes that FEC worth its 26%
            # overhead on a marginal link; dropping them here discarded exactly
            # the frames it was bought for.  A frame RS cannot fix is rejected
            # by the link layer and becomes a normal loss for ARQ.
            self._rx_count += 1
            self._rx_crc_repairs += 1
            logger.debug("RX %d bytes with bad radio CRC — handing to FEC",
                         len(payload))
            return payload
        elif status == ST_TIMEOUT:
            # Loss-class: CRC fail, FIFO overflow, truncation, or no sync.
            # Report as timeout so ARQ treats the frame as lost (BUG-37).
            self._rx_errors += 1
            reason = payload.decode("utf-8", errors="replace") or "RX timeout"
            if "no sync" not in reason:
                # Heard something and lost it (overflow, truncation, stall) —
                # the case that looks like silence to every caller above.
                logger.debug("RX loss: %s", reason)
            raise RadioTimeoutError(reason)
        else:
            self._rx_errors += 1
            text = payload.decode("utf-8", errors="replace")
            await self._recover()
            raise RadioPicoError(text or f"RX failed (status={status})")

    async def get_rssi(self):
        """Get current RSSI in dBm, or ``None`` if unavailable (BUG-29).

        The old code returned the sentinel ``-120.0`` on a parse failure —
        indistinguishable from a genuine very-weak signal, which polluted
        RSSI metrics.  ``None`` lets the UI render "N/A" instead of
        recording a fake measurement.
        """
        status, payload = await self._command(CMD_RSSI)
        if status == ST_OK:
            text = payload.decode("utf-8", errors="replace")
            for p in text.split():
                if "=" in p:
                    k, v = p.split("=", 1)
                    if k == "dbm":
                        try:
                            return float(v)
                        except ValueError:
                            break
        logger.warning("Could not parse RSSI from firmware response %r", payload)
        return None

    async def get_rx_quality(self):
        """LQI/RSSI/FREQEST of the frame :meth:`receive` just returned, or ``None``.

        Must be awaited right after ``receive()``: CMD_RXINFO reports the *last*
        packet the Pico heard.  Never raises — a failed probe loses one sample,
        it must not lose the frame (BITACORA §3.1: RSSI alone said -55 dBm on a
        dead link, so this is the LQI/FREQEST the live-register get_rssi() isn't).
        """
        try:
            status, payload = await self._command(CMD_RXINFO, timeout=1.0)
        except (asyncio.TimeoutError, RadioError):
            return None
        return parse_rxinfo(payload) if status == ST_OK else None

    async def get_stats(self):
        """Get radio statistics."""
        status, payload = await self._command(CMD_STATUS)
        text = payload.decode("utf-8", errors="replace")
        return {
            "tx_count": self._tx_count,
            "rx_count": self._rx_count,
            "tx_errors": self._tx_errors,
            "rx_errors": self._rx_errors,
            "rx_crc_repairs": self._rx_crc_repairs,
            "status": text,
        }

    async def close(self):
        """Close serial connection to Pico."""
        try:
            await self._command(CMD_SLEEP)
        except Exception:
            pass  # Don't fail if Pico is already disconnected
        await self._transport.close()
        self._initialized = False

    async def reset(self):
        """Reset the CC1101 radio via Pico firmware."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        status, payload = await self._command(CMD_RESET)
        if status == ST_OK:
            logger.info("CC1101 reset OK")
        else:
            text = payload.decode("utf-8", errors="replace")
            raise RadioPicoError(text or "RESET failed")

    async def wake(self):
        """Wake the CC1101 from sleep mode."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        status, payload = await self._command(CMD_WAKE)
        if status == ST_OK:
            logger.info("CC1101 wake OK")
        else:
            text = payload.decode("utf-8", errors="replace")
            raise RadioPicoError(text or "WAKE failed")

    async def send_morse(self, callsign: str):
        """Send a callsign via Morse CW by commanding the Pico."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        # Morse command can take several seconds depending on length
        # Approximate 5 seconds max for a typical callsign at 20WPM
        status, payload = await self._command(
            CMD_MORSE, callsign.encode("utf-8"), timeout=10.0
        )
        if status == ST_OK:
            logger.info("Morse ID sent successfully")
        else:
            text = payload.decode("utf-8", errors="replace")
            raise RadioPicoError(text or "MORSE failed")


# ═══════════════════════════════════════════════════════════════════════════════
#  Radio Manager (convenience wrapper)
# ═══════════════════════════════════════════════════════════════════════════════

class RadioManager:
    """Orchestrates the radio + link + transport layers for PTAC."""

    def __init__(self, radio):
        self.radio = radio
        self._initialized = False

    async def initialize(self):
        """Initialize the full radio stack."""
        info = await self.radio.initialize()
        self._initialized = True
        return info

    async def send_raw(self, data):
        """Send raw bytes over the radio."""
        await self.radio.send(data)

    async def recv_raw(self, timeout_ms=2000):
        """Receive raw bytes from the radio."""
        return await self.radio.receive(timeout_ms=timeout_ms)

    async def close(self):
        """Shut down the radio stack."""
        await self.radio.close()
        self._initialized = False