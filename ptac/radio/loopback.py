# -*- coding: utf-8 -*-
"""
PTAC — LoopbackRadio (Software Radio for Testing)

Simulates the CC1101 radio link entirely in software using asyncio queues
(in-process) or TCP sockets (inter-process).

In-process usage:
    channel_a_to_b = asyncio.Queue()
    channel_b_to_a = asyncio.Queue()

    radio_a = LoopbackRadio(tx_queue=channel_a_to_b, rx_queue=channel_b_to_a)
    radio_b = LoopbackRadio(tx_queue=channel_b_to_a, rx_queue=channel_a_to_b)

    await radio_a.initialize()
    await radio_b.initialize()

    await radio_a.send(b"hello")
    data = await radio_b.receive(timeout_ms=1000)
    assert data == b"hello"

Inter-process usage (TCP):
    # Terminal 1 (server / RX):
    radio = TCPLoopbackRadio(port=17012, server=True)
    await radio.initialize()   # waits for client to connect

    # Terminal 2 (client / TX):
    radio = TCPLoopbackRadio(port=17012, server=False)
    await radio.initialize()   # connects to server
"""

import asyncio
import logging
import random
import struct
import time
from typing import Optional

from ptac.radio.cc1101 import CC1101RadioBase
from ptac.exceptions import RadioTimeoutError, RadioError

logger = logging.getLogger(__name__)


class LoopbackRadio(CC1101RadioBase):
    """Software-only radio that simulates CC1101 via asyncio queues.

    Parameters
    ----------
    tx_queue : asyncio.Queue
        Queue where transmitted packets are placed.
    rx_queue : asyncio.Queue
        Queue from which received packets are read.
    error_rate : float
        Probability [0.0 – 1.0] of injecting a random byte error
        into each received packet (for testing FEC).
    burst_error_len : int
        If > 0, simulates burst errors of this length when errors
        are injected.
    latency_ms : float
        Simulated one-way propagation delay in milliseconds.
    name : str
        Human-readable name for logging.
    """

    def __init__(
        self,
        tx_queue: Optional[asyncio.Queue] = None,
        rx_queue: Optional[asyncio.Queue] = None,
        error_rate: float = 0.0,
        burst_error_len: int = 0,
        latency_ms: float = 0.0,
        name: str = "LoopbackRadio",
    ) -> None:
        self._tx_queue = tx_queue or asyncio.Queue()
        self._rx_queue = rx_queue or asyncio.Queue()
        self._error_rate = error_rate
        self._burst_error_len = burst_error_len
        self._latency_ms = latency_ms
        self._name = name
        self._initialized = False
        self._tx_count = 0
        self._rx_count = 0
        self._tx_errors = 0
        self._rx_errors = 0
        self._rssi = -50.0  # Simulated RSSI (dBm)

    async def initialize(self):
        """Simulate radio initialization."""
        self._initialized = True
        logger.info("[%s] Initialized (loopback mode)", self._name)
        return {
            "partnum": 0x00,
            "version": 0x14,
            "marcstate": "IDLE",
            "mode": "loopback",
        }

    async def send(self, data: bytes) -> None:
        """Transmit data through the loopback channel."""
        if not self._initialized:
            raise RadioError(f"[{self._name}] Radio not initialized")
        if len(data) > 255:
            raise RadioError(f"[{self._name}] Packet too large: {len(data)} > 255")

        # Simulate propagation delay
        if self._latency_ms > 0:
            await asyncio.sleep(self._latency_ms / 1000.0)

        await self._tx_queue.put(data)
        self._tx_count += 1
        logger.debug("[%s] TX %d bytes", self._name, len(data))

    async def receive(self, timeout_ms: int = 2000) -> bytes:
        """Receive data from the loopback channel."""
        if not self._initialized:
            raise RadioError(f"[{self._name}] Radio not initialized")

        try:
            data = await asyncio.wait_for(
                self._rx_queue.get(), timeout=timeout_ms / 1000.0
            )
        except asyncio.TimeoutError:
            self._rx_errors += 1
            raise RadioTimeoutError(
                f"[{self._name}] RX timeout after {timeout_ms}ms"
            )

        # Simulate channel errors
        if self._error_rate > 0 and random.random() < self._error_rate:
            data = self._inject_errors(data)

        self._rx_count += 1
        logger.debug("[%s] RX %d bytes", self._name, len(data))
        return data

    def _inject_errors(self, data: bytes) -> bytes:
        """Inject random byte errors to simulate a noisy channel."""
        corrupted = bytearray(data)
        if len(corrupted) == 0:
            return bytes(corrupted)  # Cannot inject errors into empty packet
        
        if self._burst_error_len > 0:
            # Burst error: corrupt a contiguous block
            start = random.randint(0, max(0, len(corrupted) - self._burst_error_len))
            for i in range(start, min(start + self._burst_error_len, len(corrupted))):
                corrupted[i] ^= random.randint(1, 255)
            logger.debug(
                "[%s] Injected burst error: %d bytes at offset %d",
                self._name,
                self._burst_error_len,
                start,
            )
        else:
            # Single random byte error
            pos = random.randint(0, len(corrupted) - 1)
            corrupted[pos] ^= random.randint(1, 255)
            logger.debug("[%s] Injected 1-byte error at offset %d", self._name, pos)
        return bytes(corrupted)

    async def get_rssi(self) -> float:
        """Return simulated RSSI value."""
        # Add some noise to the simulated RSSI
        return self._rssi + random.gauss(0, 2.0)

    async def get_stats(self) -> dict:
        """Return radio statistics."""
        return {
            "tx_count": self._tx_count,
            "rx_count": self._rx_count,
            "tx_errors": self._tx_errors,
            "rx_errors": self._rx_errors,
            "mode": "loopback",
            "name": self._name,
        }

    async def send_morse(self, callsign: str):
        """Simulate sending Morse code ID."""
        if not self._initialized:
            raise RadioError(f"[{self._name}] Radio not initialized")
        logger.info("[%s] Simulating Morse CW for %s", self._name, callsign)
        # Just sleep a bit to simulate transmission time
        await asyncio.sleep(0.5)

    async def close(self):
        """Shut down the loopback radio."""
        self._initialized = False
        logger.info("[%s] Closed", self._name)

    @property
    def is_initialized(self) -> bool:
        return self._initialized


# ═══════════════════════════════════════════════════════════════════════════════
#  TCP Loopback Radio (inter-process)
# ═══════════════════════════════════════════════════════════════════════════════

class TCPLoopbackRadio(CC1101RadioBase):
    """Loopback radio that communicates over a TCP socket between processes.

    One instance acts as the *server* (binds and accepts), the other as
    the *client* (connects).  A single full-duplex TCP connection carries
    length-prefixed frames in both directions.

    Parameters
    ----------
    port : int
        TCP port to bind/connect to.
    server : bool
        ``True`` = bind and accept; ``False`` = connect to server.
    error_rate : float
        Probability [0.0–1.0] of injecting a random byte error.
    burst_error_len : int
        If > 0, simulates burst errors.
    latency_ms : float
        Simulated one-way delay.
    name : str
        Human-readable name.
    """

    def __init__(
        self,
        port: int = 17012,
        server: bool = True,
        error_rate: float = 0.0,
        burst_error_len: int = 0,
        latency_ms: float = 0.0,
        name: str = "TCPLoopback",
    ) -> None:
        self._port = port
        self._server = server
        self._error_rate = error_rate
        self._burst_error_len = burst_error_len
        self._latency_ms = latency_ms
        self._name = name
        self._initialized = False
        self._tx_count = 0
        self._rx_count = 0
        self._tx_errors = 0
        self._rx_errors = 0
        self._rssi = -50.0
        self._writer: Optional[asyncio.StreamWriter] = None
        self._reader: Optional[asyncio.StreamReader] = None
        self._server_sock: Optional[asyncio.AbstractServer] = None
        self._send_lock: Optional[asyncio.Lock] = None

    async def initialize(self):
        """Open TCP connection (server: bind + accept; client: connect)."""
        self._send_lock = asyncio.Lock()

        if self._server:
            self._server_sock = await asyncio.start_server(
                self._handle_client, "127.0.0.1", self._port
            )
            logger.info(
                "[%s] TCP server listening on 127.0.0.1:%d — waiting for peer…",
                self._name, self._port,
            )
            # Wait until a client connects (_handle_client sets reader/writer)
            deadline = time.monotonic() + 60.0
            while self._reader is None and time.monotonic() < deadline:
                await asyncio.sleep(0.1)
            if self._reader is None:
                raise RadioError(f"[{self._name}] No client connected within 60s")
            logger.info("[%s] Client connected", self._name)
        else:
            deadline = time.monotonic() + 60.0
            last_err = None
            while time.monotonic() < deadline:
                try:
                    self._reader, self._writer = await asyncio.wait_for(
                        asyncio.open_connection("127.0.0.1", self._port),
                        timeout=30.0,
                    )
                    break
                except (ConnectionRefusedError, OSError, asyncio.TimeoutError) as exc:
                    last_err = exc
                    logger.debug(
                        "[%s] Server not ready yet, retrying… (%s)",
                        self._name, exc,
                    )
                    await asyncio.sleep(0.5)
            else:
                raise RadioError(
                    f"[{self._name}] Could not connect to 127.0.0.1:{self._port}: {last_err}"
                )
            logger.info("[%s] Connected to server", self._name)

        self._initialized = True
        return {
            "partnum": 0x00,
            "version": 0x14,
            "marcstate": "IDLE",
            "mode": "loopback-tcp",
            "role": "server" if self._server else "client",
            "port": self._port,
        }

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Callback when a client connects to the server."""
        self._reader = reader
        self._writer = writer
        try:
            while True:
                await asyncio.sleep(1.0)
                writer.write(b"")
                await writer.drain()
                if reader.at_eof():
                    break
        except (ConnectionError, ConnectionResetError, asyncio.IncompleteReadError):
            pass
        except asyncio.CancelledError:
            pass
        finally:
            if self._reader is reader:
                self._reader = None
            if self._writer is writer:
                self._writer = None

    async def send(self, data: bytes) -> None:
        """Transmit data through the TCP channel."""
        if not self._initialized:
            raise RadioError(f"[{self._name}] Radio not initialized")
        if len(data) > 65535:
            raise RadioError(f"[{self._name}] Packet too large: {len(data)} > 65535")

        if self._latency_ms > 0:
            await asyncio.sleep(self._latency_ms / 1000.0)

        # Length-prefixed frame: [len:2 BE][data]
        frame = struct.pack(">H", len(data)) + data

        async with self._send_lock:
            self._writer.write(frame)
            await self._writer.drain()

        self._tx_count += 1
        logger.debug("[%s] TX %d bytes", self._name, len(data))

    async def receive(self, timeout_ms: int = 2000) -> bytes:
        """Receive data from the TCP channel."""
        if not self._initialized:
            raise RadioError(f"[{self._name}] Radio not initialized")

        try:
            # Read 2-byte length prefix
            len_bytes = await asyncio.wait_for(
                self._reader.readexactly(2), timeout=timeout_ms / 1000.0
            )
            pkt_len = struct.unpack(">H", len_bytes)[0]
            # Read the payload
            data = await asyncio.wait_for(
                self._reader.readexactly(pkt_len), timeout=timeout_ms / 1000.0
            )
        except asyncio.TimeoutError:
            self._rx_errors += 1
            raise RadioTimeoutError(
                f"[{self._name}] RX timeout after {timeout_ms}ms"
            )
        except asyncio.IncompleteReadError:
            self._rx_errors += 1
            raise RadioError(f"[{self._name}] Connection closed by peer")

        # Simulate channel errors
        if self._error_rate > 0 and random.random() < self._error_rate:
            data = self._inject_errors(data)

        self._rx_count += 1
        logger.debug("[%s] RX %d bytes", self._name, len(data))
        return data

    def _inject_errors(self, data: bytes) -> bytes:
        """Inject random byte errors to simulate a noisy channel."""
        corrupted = bytearray(data)
        if len(corrupted) == 0:
            return bytes(corrupted)  # Cannot inject errors into empty packet
        
        if self._burst_error_len > 0:
            start = random.randint(0, max(0, len(corrupted) - self._burst_error_len))
            for i in range(start, min(start + self._burst_error_len, len(corrupted))):
                corrupted[i] ^= random.randint(1, 255)
        else:
            pos = random.randint(0, len(corrupted) - 1)
            corrupted[pos] ^= random.randint(1, 255)
        return bytes(corrupted)

    async def get_rssi(self) -> float:
        return self._rssi + random.gauss(0, 2.0)

    async def get_stats(self) -> dict:
        return {
            "tx_count": self._tx_count,
            "rx_count": self._rx_count,
            "tx_errors": self._tx_errors,
            "rx_errors": self._rx_errors,
            "mode": "loopback-tcp",
            "name": self._name,
        }

    async def send_morse(self, callsign: str):
        if not self._initialized:
            raise RadioError(f"[{self._name}] Radio not initialized")
        logger.info("[%s] Simulating Morse CW for %s", self._name, callsign)
        await asyncio.sleep(0.5)

    async def close(self):
        """Shut down the TCP loopback radio."""
        self._initialized = False
        if self._writer:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except Exception:
                pass
        if self._server_sock:
            self._server_sock.close()
            await self._server_sock.wait_closed()
        logger.info("[%s] Closed", self._name)

    @property
    def is_initialized(self) -> bool:
        return self._initialized


def create_loopback_pair(
    error_rate: float = 0.0,
    burst_error_len: int = 0,
    latency_ms: float = 0.0,
) -> tuple:
    """Create a pair of linked LoopbackRadio instances.

    Returns
    -------
    (radio_a, radio_b) : tuple[LoopbackRadio, LoopbackRadio]
        Two radios wired together so that A's TX feeds B's RX and vice versa.
    """
    ch_a_to_b: asyncio.Queue = asyncio.Queue()
    ch_b_to_a: asyncio.Queue = asyncio.Queue()

    radio_a = LoopbackRadio(
        tx_queue=ch_a_to_b,
        rx_queue=ch_b_to_a,
        error_rate=error_rate,
        burst_error_len=burst_error_len,
        latency_ms=latency_ms,
        name="Node-A",
    )
    radio_b = LoopbackRadio(
        tx_queue=ch_b_to_a,
        rx_queue=ch_a_to_b,
        error_rate=error_rate,
        burst_error_len=burst_error_len,
        latency_ms=latency_ms,
        name="Node-B",
    )
    return radio_a, radio_b
