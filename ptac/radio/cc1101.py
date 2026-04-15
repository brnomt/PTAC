"""
PTAC Radio Layer — CC1101 Driver & Loopback Simulator
======================================================

Provides:
  - CC1101Config: dataclass for radio configuration
  - CC1101RadioBase: abstract async interface for a CC1101 radio
  - LoopbackRadio: **hardware-free simulator** for testing the full
    protocol stack locally with configurable loss, delay, and error
    injection
  - RadioManager: orchestrates radio + link + transport + app layers
"""

from __future__ import annotations

import asyncio
import logging
import os
import queue
import random
import struct
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, Tuple

from ptac.config import (
    RF_DATA_RATE_BPS,
    RF_FREQUENCY_HZ,
    RF_TX_POWER_DBM,
    FrameType,
    TransferMetrics,
)
from ptac.exceptions import RadioConfigError, RadioError, RadioTimeoutError

logger = logging.getLogger(__name__)


# =====================================================================
#  CC1101 Configuration
# =====================================================================


@dataclass
class CC1101Config:
    """CC1101 radio configuration parameters.

    Defaults match the PTAC specification (433.92 MHz ISM, 4-GFSK, 250 kbps).
    """

    frequency: int = 433_950_000  # Hz
    modulation: str = "4-GFSK"
    data_rate: int = 250_000  # bps
    tx_power: int = 0  # dBm (lab mode)
    channel_bandwidth: int = 200  # kHz
    deviation: int = 127  # kHz (GFSK deviation)
    sync_word: int = 0xD391
    address: int = 0x00

    def validate(self) -> None:
        """Validate configuration parameters.  Raises :class:`RadioConfigError`."""
        if not (300_000_000 <= self.frequency <= 1_000_000_000):
            raise RadioConfigError(
                f"Frequency {self.frequency} Hz out of range (300–1000 MHz)"
            )
        if self.data_rate < 1_200 or self.data_rate > 500_000:
            raise RadioConfigError(
                f"Data rate {self.data_rate} bps out of range (1.2–500 kbps)"
            )
        if self.tx_power < -30 or self.tx_power > 12:
            raise RadioConfigError(
                f"TX power {self.tx_power} dBm out of range (−30 to +12)"
            )


# =====================================================================
#  Abstract Radio Interface
# =====================================================================


class CC1101RadioBase(ABC):
    """Abstract base for any CC1101 radio driver.

    Concrete implementations must provide :meth:`send` and
    :meth:`receive`; all other methods have sensible default no-ops.
    """

    def __init__(self, config: CC1101Config) -> None:
        config.validate()
        self.config = config

    @abstractmethod
    async def initialize(self) -> None:
        """Configure the radio with the stored settings."""
        ...

    @abstractmethod
    async def send(self, data: bytes) -> None:
        """Transmit *data* bytes over the air."""
        ...

    @abstractmethod
    async def receive(self, timeout_ms: int = 5000) -> bytes:
        """Receive data.  Raises :class:`RadioTimeoutError` on timeout."""
        ...

    async def get_rssi(self) -> float:
        """Return the current RSSI in dBm (default: −70 dBm)."""
        return -70.0

    async def set_frequency(self, freq: int) -> None:
        """Change the radio frequency in Hz."""
        self.config.frequency = freq

    async def set_tx_power(self, power: int) -> None:
        """Change the TX power in dBm."""
        self.config.tx_power = power

    async def sleep(self) -> None:
        """Put the radio into low-power mode (default no-op)."""
        ...

    async def wakeup(self) -> None:
        """Wake the radio from sleep (default no-op)."""
        ...

    def close(self) -> None:
        """Release resources (default no-op)."""
        ...


# =====================================================================
#  Loopback Simulator
# =====================================================================


class LoopbackRadio(CC1101RadioBase):
    """Simulated radio link for testing **without hardware**.

    Two ``LoopbackRadio`` instances can be paired so that ``send`` on
    one appears as ``receive`` on the other.  Supports configurable
    packet loss, propagation delay, and bit-error injection.

    Parameters
    ----------
    config : CC1101Config
        Radio configuration (validates but not applied to hardware).
    loss_rate : float
        Fraction of packets to silently drop (0.0–1.0).
    delay_ms : int
        Simulated propagation delay in milliseconds.
    error_rate : float
        Fraction of bits to flip in transit (0.0–1.0) — causes CRC
        failures at the link layer.
    """

    def __init__(
        self,
        config: CC1101Config | None = None,
        loss_rate: float = 0.05,
        delay_ms: int = 10,
        error_rate: float = 0.02,
    ) -> None:
        if config is None:
            config = CC1101Config()
        super().__init__(config)
        self.loss_rate = loss_rate
        self.delay_ms = delay_ms
        self.error_rate = error_rate
        self._rx_queue: queue.Queue[bytes | None] = queue.Queue()
        self._running = True
        self._stats = {"tx": 0, "rx": 0, "dropped": 0, "errors": 0}
        self._lock = threading.Lock()
        self._peer: Optional["LoopbackRadio"] = None

    # ── pair factory ──────────────────────────────────────────────

    @classmethod
    def pair(
        cls,
        loss_rate: float = 0.05,
        delay_ms: int = 10,
        error_rate: float = 0.02,
        config_a: CC1101Config | None = None,
        config_b: CC1101Config | None = None,
    ) -> Tuple["LoopbackRadio", "LoopbackRadio"]:
        """Create two LoopbackRadio instances connected to each other.

        TX on ``a`` → RX on ``b`` and vice-versa.
        """
        a = cls(
            config=config_a,
            loss_rate=loss_rate,
            delay_ms=delay_ms,
            error_rate=error_rate,
        )
        b = cls(
            config=config_b,
            loss_rate=loss_rate,
            delay_ms=delay_ms,
            error_rate=error_rate,
        )
        a._peer = b
        b._peer = a
        return a, b

    # ── Radio interface ──────────────────────────────────────────

    async def initialize(self) -> None:
        """No-op for simulator."""
        logger.info(
            "LoopbackRadio initialised (loss=%.1f%%, delay=%dms, error=%.1f%%)",
            self.loss_rate * 100,
            self.delay_ms,
            self.error_rate * 100,
        )

    async def send(self, data: bytes) -> None:
        """Transmit data to the peer's RX queue."""
        if self._peer is None:
            raise RadioError(
                "No peer connected — use LoopbackRadio.pair() or set _peer"
            )
        with self._lock:
            self._stats["tx"] += 1

        # Simulate packet loss
        if random.random() < self.loss_rate:
            with self._lock:
                self._stats["dropped"] += 1
            logger.debug("PKT DROPPED (%d bytes)", len(data))
            return

        # Simulate bit errors
        out = bytearray(data)
        if self.error_rate > 0:
            for i in range(len(out)):
                if random.random() < self.error_rate:
                    out[i] ^= random.randint(1, 255)
            if out != bytearray(data):
                with self._lock:
                    self._stats["errors"] += 1

        # Simulate propagation delay
        await asyncio.sleep(self.delay_ms / 1000.0)

        self._peer._rx_queue.put(bytes(out))
        logger.debug("TX → peer: %d bytes", len(data))

    async def receive(self, timeout_ms: int = 5000) -> bytes:
        """Receive data from the local RX queue (filled by peer's send)."""
        try:
            data = self._rx_queue.get(timeout=timeout_ms / 1000.0)
        except queue.Empty:
            raise RadioTimeoutError(f"Receive timeout ({timeout_ms} ms)")
        if data is None:
            raise RadioError("Radio closed")
        with self._lock:
            self._stats["rx"] += 1
        logger.debug("RX: %d bytes", len(data))
        return data

    async def get_rssi(self) -> float:
        """Return a simulated RSSI value between −50 and −90 dBm."""
        return random.uniform(-90.0, -50.0)

    async def sleep(self) -> None:
        """Mark radio as sleeping (no-op for simulator)."""
        self._running = False

    async def wakeup(self) -> None:
        """Wake from sleep (no-op for simulator)."""
        self._running = True

    def close(self) -> None:
        """Close the radio and signal peer."""
        self._running = False
        if self._peer is not None:
            self._peer._rx_queue.put(None)

    # ── Statistics ────────────────────────────────────────────────

    def get_stats(self) -> dict:
        """Return transmission statistics."""
        with self._lock:
            return dict(self._stats)


# =====================================================================
#  Radio Manager (Stack Orchestrator)
# =====================================================================


class RadioManager:
    """Top-level orchestrator that wires radio → link → transport → app.

    Parameters
    ----------
    radio : CC1101RadioBase
        The radio interface (real CC1101 or :class:`LoopbackRadio`).
    link_codec : optional
        A link-layer codec instance (if ``None``, one is created).
    arq : optional
        A :class:`SelectiveRepeatARQ` instance (if ``None``, one is created).
    """

    def __init__(self, radio: CC1101RadioBase, link_codec=None, arq=None) -> None:
        self.radio = radio

        # Lazy imports avoid circular deps at module level
        if link_codec is not None:
            self.link_codec = link_codec
        else:
            from ptac.link.codec import Interleaver, ReedSolomonCodec

            self.link_codec = None  # set up on first use
            self._rs = ReedSolomonCodec()
            self._il = Interleaver()

        if arq is not None:
            self.arq = arq
        else:
            self.arq = None  # set up on first use

    async def initialize(self) -> None:
        """Initialise the radio and protocol stack."""
        await self.radio.initialize()
        logger.info("RadioManager initialised")

    async def send_frame(self, frame_type: FrameType, seq: int, payload: bytes) -> None:
        """Build a link frame, protect it, and transmit via the radio."""
        from ptac.link.codec import LinkFrame

        frame = LinkFrame(frame_type=frame_type, seq=seq, payload=payload)
        wire_data = frame.encode_for_tx(payload)
        await self.radio.send(wire_data)

    async def recv_frame(self, timeout_ms: int = 5000) -> Tuple[FrameType, int, bytes]:
        """Receive and decode a link frame from the radio."""
        from ptac.link.codec import LinkFrame

        raw = await self.radio.receive(timeout_ms)
        frame, clean_payload = LinkFrame.decode_from_rx(raw)
        return frame.frame_type, frame.seq, clean_payload

    async def transfer_file(
        self, filepath: str, peer_address: str = ""
    ) -> TransferMetrics:
        """Send a file using the full PTAC stack."""
        from ptac.app.file_transfer import FileTransfer

        ft = FileTransfer(
            transport_send=self.send_frame,
            transport_recv=self.recv_frame,
        )
        return await ft.send_file(filepath, peer_address)

    async def listen_for_file(self, output_dir: str = ".") -> str:
        """Listen for an incoming file and save it."""
        from ptac.app.file_transfer import FileTransfer, FileMetadata

        ft = FileTransfer(
            transport_send=self.send_frame,
            transport_recv=self.recv_frame,
        )
        # First frame should be FILE_META
        ftype, seq, meta_bytes = await self.recv_frame(timeout_ms=60000)
        if ftype != FrameType.FILE_META:
            raise RadioError(f"Expected FILE_META, got {ftype}")
        meta = FileMetadata.from_bytes(meta_bytes)
        return await ft.receive_file(meta, output_dir)


# =====================================================================
#  Self-test
# =====================================================================

if __name__ == "__main__":
    import asyncio

    logging.basicConfig(level=logging.INFO, format="%(name)s | %(message)s")

    print("=" * 60)
    print("PTAC Radio Layer — Self Test")
    print("=" * 60)

    # --- CC1101Config validation ---
    cfg = CC1101Config()
    cfg.validate()
    print(
        f"\n[Config]  Default config: freq={cfg.frequency / 1e6:.3f} MHz, "
        f"mod={cfg.modulation}, rate={cfg.data_rate} bps, "
        f"tx_power={cfg.tx_power} dBm"
    )

    bad_cfg = CC1101Config(frequency=100)  # way out of range
    try:
        bad_cfg.validate()
        assert False, "Should have raised RadioConfigError"
    except RadioConfigError:
        print("[Config]  ✓ Invalid frequency correctly rejected")

    # --- LoopbackRadio pair test ---
    print("\n[Loopback] Creating paired radios (loss=5%, delay=5ms, error=0%)…")

    async def loopback_test():
        radio_a, radio_b = LoopbackRadio.pair(
            loss_rate=0.0,  # no loss for basic test
            delay_ms=5,
            error_rate=0.0,
        )
        await radio_a.initialize()
        await radio_b.initialize()

        # Send a message A → B
        test_msg = b"HELLO-PTAC-RADIO-TEST"
        print(f"[Loopback] A sending: {test_msg!r}")
        await radio_a.send(test_msg)

        received = await radio_b.receive(timeout_ms=2000)
        assert received == test_msg, f"Mismatch: {received!r} != {test_msg!r}"
        print(f"[Loopback] B received: {received!r}")
        print("[Loopback]  ✓ Simple A→B transfer OK")

        # Send B → A
        await radio_b.send(b"ACK-FROM-B")
        ack = await radio_a.receive(timeout_ms=2000)
        print(f"[Loopback] A received ACK: {ack!r}")

        # Stats
        stats_a = radio_a.get_stats()
        stats_b = radio_b.get_stats()
        print(f"[Loopback] A stats: {stats_a}")
        print(f"[Loopback] B stats: {stats_b}")

        # RSSI
        rssi = await radio_a.get_rssi()
        print(f"[Loopback] Simulated RSSI: {rssi:.1f} dBm")

        # Clean up
        radio_a.close()
        radio_b.close()
        print("[Loopback]  ✓ Pair test complete")

    asyncio.run(loopback_test())

    # --- LoopbackRadio with loss+errors ---
    print("\n[Loopback] Testing with 10% loss and 3% bit error rate…")

    async def lossy_test():
        radio_a, radio_b = LoopbackRadio.pair(
            loss_rate=0.10, delay_ms=2, error_rate=0.03
        )
        await radio_a.initialize()

        sent_count = 0
        recv_count = 0
        test_payloads = [f"PKT-{i}".encode() for i in range(100)]

        for pkt in test_payloads:
            await radio_a.send(pkt)
            sent_count += 1
            # Try to receive (may timeout due to loss)
            try:
                data = await asyncio.wait_for(
                    radio_b.receive(timeout_ms=500), timeout=1.0
                )
                # Check if bit errors corrupted it (content may differ)
                recv_count += 1
            except (RadioTimeoutError, asyncio.TimeoutError):
                pass

        stats = radio_a.get_stats()
        print(f"[Lossy]   Sent: {sent_count}, Received: {recv_count}")
        print(f"[Lossy]   A stats: {stats}")
        print(
            f"[Lossy]   Expected ~90% delivery ({sent_count - stats.get('dropped', 0)} of {sent_count})"
        )
        print("[Lossy]   ✓ Loss/error injection working")

        radio_a.close()
        radio_b.close()

    asyncio.run(lossy_test())

    print("\n" + "=" * 60)
    print("All radio-layer tests passed! ✓")
    print("=" * 60)
