# -*- coding: utf-8 -*-
"""
PTAC — CC1101 Radio Driver (Pi Zero 2W side)

Communicates with the Pi Pico firmware via UART serial.
Implements CC1101RadioBase abstract interface for the protocol stack.
"""

import asyncio
import logging
from abc import ABC, abstractmethod

# serial_asyncio is only needed for real hardware (PicoCC1101Radio).
# Imported lazily so testing with LoopbackRadio works without it.
try:
    import serial_asyncio
except ImportError:
    serial_asyncio = None  # type: ignore[assignment]

from ptac.exceptions import (
    RadioError,
    RadioTimeoutError,
    RadioPicoError,
    RadioInitError,
)
from ptac.config import PICO_UART_PORT, PICO_UART_BAUDRATE, PICO_UART_TIMEOUT

logger = logging.getLogger(__name__)


class PicoSerialTransport:
    """Async serial transport to the Pi Pico running PTAC firmware.
    
    Uses asyncio.to_thread + synchronous PySerial to bypass the numerous
    bugs with pyserial-asyncio on Windows (ProactorEventLoop).
    """

    def __init__(self, port=PICO_UART_PORT, baudrate=PICO_UART_BAUDRATE):
        self._port = port
        self._baudrate = baudrate
        self._serial = None
        self._lock = asyncio.Lock()

    def _blocking_connect(self):
        import serial
        import time
        # Open serial port
        ser = serial.Serial()
        ser.port = self._port
        ser.baudrate = self._baudrate
        ser.timeout = 5.0
        ser.open()
        
        # Send a newline to flush any garbage in Pico's RX buffer (prevents 'unknown command: READVER' type errors)
        ser.write(b"\n")
        ser.flush()
        time.sleep(0.1)
        
        # Flush PC's input buffer
        ser.reset_input_buffer()
        ser.reset_output_buffer()
        
        # Send VER probe
        ser.write(b"VER\n")
        ser.flush()
        
        line = ser.readline().decode('utf-8', errors='replace').strip()
        # Ignore empty lines or the error from the newline we just sent
        while not line or "empty command" in line:
            line = ser.readline().decode('utf-8', errors='replace').strip()
            
        if "OK VER" not in line and "READY" not in line:
            ser.close()
            raise RadioInitError(f"Pico not responding properly: {line}")
            
        return ser, line

    async def connect(self):
        """Open serial connection to Pico."""
        try:
            import serial
        except ImportError:
            raise ImportError("pyserial is required. Install with: pip install pyserial")
            
        try:
            self._serial, line = await asyncio.to_thread(self._blocking_connect)
            logger.info("Pico connected: %s", line)
        except Exception as e:
            raise RadioInitError(f"Pico connection failed: {e}")

    def _blocking_send_command(self, cmd: str, timeout: float) -> str:
        self._serial.timeout = timeout
        self._serial.write((cmd + "\n").encode('utf-8'))
        self._serial.flush()
        return self._serial.readline().decode('utf-8', errors='replace').strip()

    async def send_command(self, cmd, timeout=PICO_UART_TIMEOUT):
        """Send a command and read the response."""
        async with self._lock:
            # Handle empty responses or timeouts inside blocking call
            response = await asyncio.to_thread(self._blocking_send_command, cmd, timeout)
            if not response:
                raise asyncio.TimeoutError()
            return response

    async def close(self):
        """Close serial connection."""
        if self._serial:
            await asyncio.to_thread(self._serial.close)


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
                k, v = p.split("=")
                info[k] = v
            logger.info("CC1101 initialized: %s", info)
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
            hex_data = resp.split(" ", 2)[2]
            self._rx_count += 1
            data = bytes.fromhex(hex_data)
            logger.debug("RX %d bytes OK", len(data))
            return data
        elif "timeout" in resp.lower():
            self._rx_errors += 1
            raise RadioTimeoutError(resp)
        else:
            self._rx_errors += 1
            raise RadioPicoError(resp)

    async def get_rssi(self):
        """Get current RSSI in dBm."""
        resp = await self._transport.send_command("RSSI")
        if resp.startswith("OK RSSI"):
            parts = resp.split()
            for p in parts[2:]:
                k, v = p.split("=")
                if k == "dbm":
                    return float(v)
        return -120.0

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
        await self._transport.send_command("SLEEP")
        await self._transport.close()
        self._initialized = False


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