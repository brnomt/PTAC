# -*- coding: utf-8 -*-
"""
PTAC — LoopbackRadio (Software Radio for Testing)

Simulates the CC1101 radio link entirely in software using asyncio queues.
Two LoopbackRadio instances share a common channel (asyncio.Queue pair)
so that data sent by one is received by the other.

Usage:
    channel_a_to_b = asyncio.Queue()
    channel_b_to_a = asyncio.Queue()

    radio_a = LoopbackRadio(tx_queue=channel_a_to_b, rx_queue=channel_b_to_a)
    radio_b = LoopbackRadio(tx_queue=channel_b_to_a, rx_queue=channel_a_to_b)

    await radio_a.initialize()
    await radio_b.initialize()

    await radio_a.send(b"hello")
    data = await radio_b.receive(timeout_ms=1000)
    assert data == b"hello"
"""

import asyncio
import logging
import random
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
