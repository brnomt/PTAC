# -*- coding: utf-8 -*-
"""
PTAC — CC1101 Radio Driver (Host side)

Communicates with the Pi Pico firmware via UART serial.
Implements CC1101RadioBase abstract interface for the protocol stack.

Cross-platform: works on Linux, Windows, and macOS.
Uses synchronous pyserial + asyncio.to_thread() for maximum compatibility.
"""

import asyncio
import logging
import sys
import time
from abc import ABC, abstractmethod

from ptac.exceptions import (
    RadioError,
    RadioTimeoutError,
    RadioPicoError,
    RadioInitError,
)
from ptac.config import PICO_UART_PORT, PICO_UART_BAUDRATE, PICO_UART_TIMEOUT

logger = logging.getLogger(__name__)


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
      - macOS:   /dev/cu.usbmodem*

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
    elif sys.platform == "darwin":
        return "/dev/cu.usbmodem1101"
    else:
        return "/dev/ttyACM0"


# ═══════════════════════════════════════════════════════════════════════════════
#  Serial Transport (cross-platform, sync pyserial + asyncio.to_thread)
# ═══════════════════════════════════════════════════════════════════════════════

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
        self._lock = None

    def _get_lock(self):
        """Lazily create the asyncio lock (must be called within a running event loop)."""
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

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
        ser.open()

        # The Pico prints "READY" once at boot. If we connect later,
        # that message is already gone. Additionally, stale bytes from
        # previous sessions may be sitting in both the Pico's and the
        # host's serial buffers.
        #
        # Strategy:
        #   1. Send a bare newline to flush any partial command in Pico's RX buffer
        #   2. Wait briefly for the Pico to respond with "ERR empty command"
        #   3. Flush the host's input buffer to discard all stale data
        #   4. Send "VER\n" and read the response
        ser.write(b"\n")
        ser.flush()
        time.sleep(0.15)
        ser.reset_input_buffer()

        # BUG-30: resend the VER probe on *every* attempt and only give up
        # after N consecutive real timeouts.  Previously the loop broke on
        # the first empty readline(), so a slow-booting Pico (USB just
        # enumerated, firmware still starting) produced a false negative.
        line = ""
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            ser.write(b"VER\n")
            ser.flush()
            line = ser.readline().decode("utf-8", errors="replace").strip()
            if "OK VER" in line or "READY" in line:
                self._port = port  # Save the resolved port
                return ser, line
            if line:
                # Stale/async output (e.g. a late boot banner) — log it and
                # probe again; it does not count as a Pico answer.
                logger.debug("VER probe attempt %d/%d got unexpected line: %r",
                             attempt, max_attempts, line)
            else:
                logger.debug("VER probe attempt %d/%d timed out (5 s)",
                             attempt, max_attempts)

        ser.close()
        raise RadioInitError(
            f"Pico not responding on {port} after {max_attempts} VER probes. "
            f"Last response: '{line}'. "
            f"Check USB cable and verify firmware is flashed."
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
            logger.info("Pico connected: %s", line)
        except RadioInitError:
            raise
        except Exception as e:
            raise RadioInitError(f"Pico connection failed: {e}")

    # Firmware command responses always start with one of these prefixes;
    # anything else (boot banner, "READY", debug output) is asynchronous.
    _RESPONSE_PREFIXES = ("OK", "ERR")
    # Bound on async lines discarded per command — protects against a
    # firmware fault flooding garbage, which would otherwise look like a
    # hang until the per-command deadline.
    _MAX_DISCARDED_LINES = 32

    def _blocking_send_command(self, cmd: str, timeout: float) -> str:
        """Send a command and read the response. Runs in a worker thread.

        BUG-24: the old code read exactly one line, so a single async
        firmware line (debug output, a late "READY" after a brownout)
        permanently desynchronised the host — every command would read
        the *previous* command's response.  Now the input buffer is
        flushed before transmitting and lines are read until a real
        response prefix (``OK``/``ERR``) shows up; async lines are
        discarded with a warning.  The per-command *timeout* is a hard
        deadline for the whole resync loop.
        """
        self._serial.reset_input_buffer()
        self._serial.write((cmd + "\n").encode("utf-8"))
        self._serial.flush()
        deadline = time.monotonic() + timeout
        discarded = 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return ""  # caller maps empty response to TimeoutError
            self._serial.timeout = remaining
            line = self._serial.readline().decode("utf-8", errors="replace").strip()
            if not line:
                return ""  # readline hit the deadline
            if line.startswith(self._RESPONSE_PREFIXES):
                if discarded:
                    logger.warning(
                        "UART resync: discarded %d async firmware line(s) "
                        "before response to %r", discarded, cmd,
                    )
                return line
            discarded += 1
            logger.debug("Discarding async firmware line: %r", line)
            if discarded >= self._MAX_DISCARDED_LINES:
                raise RadioPicoError(
                    f"Pico emitted {discarded} non-protocol lines after {cmd!r} "
                    f"— firmware may be misbehaving"
                )

    async def send_command(self, cmd, timeout=PICO_UART_TIMEOUT):
        """Send a command and read the response (async)."""
        async with self._get_lock():
            response = await asyncio.to_thread(self._blocking_send_command, cmd, timeout)
            if not response:
                raise asyncio.TimeoutError(f"No response from Pico for command: {cmd}")
            return response

    async def close(self):
        """Close serial connection."""
        if self._serial and self._serial.is_open:
            await asyncio.to_thread(self._serial.close)
            self._serial = None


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

    async def initialize(self):
        """Initialize Pico connection and CC1101 configuration."""
        await self._transport.connect()
        resp = await self._transport.send_command("INIT")
        if resp.startswith("OK INIT"):
            self._initialized = True
            parts = resp.split()
            info = {}
            for p in parts[2:]:
                if "=" in p:
                    k, v = p.split("=", 1)
                    info[k] = v
            logger.info("CC1101 initialized: %s", info)

            # Validate that the CC1101 chip is actually responding via SPI
            version = info.get("version", "0x00")
            if version == "0x00":
                logger.warning(
                    "CC1101 version=0x00 — SPI communication may have failed. "
                    "Check wiring: MISO(GP4), MOSI(GP3), SCLK(GP2), CSN(GP5), VCC(3V3)."
                )

            return info
        else:
            raise RadioInitError(resp)

    async def send(self, data):
        """Transmit raw bytes via CC1101."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        hex_data = data.hex()
        resp = await self._transport.send_command(f"TX:{hex_data}", timeout=2.0)
        if resp.startswith("OK TX"):
            self._tx_count += 1
            logger.debug("TX %d bytes OK", len(data))
        else:
            self._tx_errors += 1
            raise RadioPicoError(resp)

    async def receive(self, timeout_ms=2000):
        """Receive raw bytes from CC1101."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        resp = await self._transport.send_command(
            f"RX:{timeout_ms}", timeout=(timeout_ms / 1000) + 1.0
        )
        if resp.startswith("OK RX"):
            # BUG-28: a bare "OK RX" (no payload) used to crash with a
            # naked IndexError that escaped the radio-layer exception
            # contract.  Validate the shape and fail with RadioPicoError.
            parts = resp.split(" ", 2)
            if len(parts) < 3 or not parts[2]:
                self._rx_errors += 1
                raise RadioPicoError(f"Malformed RX response (no payload): {resp!r}")
            try:
                data = bytes.fromhex(parts[2])
            except ValueError as exc:
                self._rx_errors += 1
                raise RadioPicoError(f"Malformed RX hex payload: {resp!r}") from exc
            self._rx_count += 1
            logger.debug("RX %d bytes OK", len(data))
            return data
        elif "timeout" in resp.lower():
            self._rx_errors += 1
            raise RadioTimeoutError(resp)
        else:
            self._rx_errors += 1
            raise RadioPicoError(resp)

    async def get_rssi(self):
        """Get current RSSI in dBm, or ``None`` if unavailable (BUG-29).

        The old code returned the sentinel ``-120.0`` on a parse failure —
        indistinguishable from a genuine very-weak signal, which polluted
        RSSI metrics.  ``None`` lets the UI render "N/A" instead of
        recording a fake measurement.
        """
        resp = await self._transport.send_command("RSSI")
        if resp.startswith("OK RSSI"):
            parts = resp.split()
            for p in parts[2:]:
                if "=" in p:
                    k, v = p.split("=", 1)
                    if k == "dbm":
                        try:
                            return float(v)
                        except ValueError:
                            break
        logger.warning("Could not parse RSSI from firmware response %r", resp)
        return None

    async def get_stats(self):
        """Get radio statistics."""
        resp = await self._transport.send_command("STATUS")
        return {
            "tx_count": self._tx_count,
            "rx_count": self._rx_count,
            "tx_errors": self._tx_errors,
            "rx_errors": self._rx_errors,
            "status": resp,
        }

    async def close(self):
        """Close serial connection to Pico."""
        try:
            await self._transport.send_command("SLEEP")
        except Exception:
            pass  # Don't fail if Pico is already disconnected
        await self._transport.close()
        self._initialized = False

    async def reset(self):
        """Reset the CC1101 radio via Pico firmware."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        resp = await self._transport.send_command("RESET")
        if resp.startswith("OK RESET"):
            logger.info("CC1101 reset OK")
        else:
            raise RadioPicoError(resp)

    async def wake(self):
        """Wake the CC1101 from sleep mode."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        resp = await self._transport.send_command("WAKE")
        if resp.startswith("OK WAKE"):
            logger.info("CC1101 wake OK")
        else:
            raise RadioPicoError(resp)

    async def send_morse(self, callsign: str):
        """Send a callsign via Morse CW by commanding the Pico."""
        if not self._initialized:
            raise RadioError("Radio not initialized")
        # Morse command can take several seconds depending on length
        # Approximate 5 seconds max for a typical callsign at 20WPM
        resp = await self._transport.send_command(f"MORSE:{callsign}", timeout=10.0)
        if resp.startswith("OK MORSE"):
            logger.info("Morse ID sent successfully")
        else:
            raise RadioPicoError(resp)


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