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

from ptac.config import RF_DATA_RATE_BPS
from ptac.radio.cc1101 import CC1101RadioBase
from ptac.exceptions import RadioTimeoutError, RadioError

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
#  Shared Medium (half-duplex, collision detection) — BUG-25
# ═══════════════════════════════════════════════════════════════════════════════

class SharedMedium:
    """Half-duplex shared RF medium for multi-node loopback tests.

    The plain queue/TCP loopbacks are full-duplex: DATA and ACKs never
    collide, so multi-node cross-talk and TX/ACK collisions are invisible
    in those tests.  This medium instead models a single shared frequency:

    - a transmission occupies the medium for its airtime
      (``len(data) * 8 / data_rate_bps`` seconds, in real time);
    - any two transmissions whose airtimes overlap **collide** and both
      frames are destroyed (no capture effect — on air, both CRCs fail);
    - a completed transmission is delivered to every *other* attached
      radio, never to the transmitter (the CC1101 is half-duplex and
      cannot hear itself).

    Counters ``tx_delivered`` and ``collisions`` are exposed for tests.
    """

    def __init__(
        self,
        data_rate_bps: float = RF_DATA_RATE_BPS,
        latency_ms: float = 0.0,
    ) -> None:
        self._data_rate_bps = data_rate_bps
        self._latency_s = latency_ms / 1000.0
        self._queues: list[asyncio.Queue] = []
        self._inflight: list[dict] = []
        self._lock = asyncio.Lock()
        self.tx_delivered = 0
        self.collisions = 0

    def attach(self) -> asyncio.Queue:
        """Register a radio on the medium and return its receive queue."""
        q: asyncio.Queue = asyncio.Queue()
        self._queues.append(q)
        return q

    async def transmit(self, data: bytes, sender_queue: asyncio.Queue) -> None:
        """Transmit *data* from the radio that owns *sender_queue*."""
        airtime = (len(data) * 8) / self._data_rate_bps
        loop = asyncio.get_running_loop()
        slot: dict = {"collided": False}
        # Radios with a Pico-timing model are deaf unless armed in RX for the
        # whole frame (from the start, still at the end); others always hear.
        hearers = [q for q in self._queues
                   if q is not sender_queue and getattr(q, "listening", True)]
        async with self._lock:
            now = loop.time()
            for other in self._inflight:
                if now < other["end"]:
                    # Overlapping airtimes — both frames are destroyed
                    other["collided"] = True
                    slot["collided"] = True
            slot["end"] = now + airtime
            self._inflight.append(slot)
        await asyncio.sleep(airtime + self._latency_s)
        async with self._lock:
            if slot in self._inflight:
                self._inflight.remove(slot)
        if slot["collided"]:
            self.collisions += 1
            logger.debug("[SharedMedium] Collision — %d-byte frame destroyed", len(data))
            return
        for q in hearers:
            if getattr(q, "listening", True):
                q.put_nowait(data)
        self.tx_delivered += 1


def inject_bit_errors(data: bytes, ber: float) -> bytes:
    """Flip each bit of *data* independently with probability *ber*.

    This is the honest BER model (BUG-25): packet survival follows
    ``(1 - ber) ** (8 * len(data))``, so a BER of 1 % destroys virtually
    every 243-byte packet instead of corrupting one byte in 1 % of them.
    """
    if len(data) == 0 or ber <= 0.0:
        return data
    byte_hit = 1.0 - (1.0 - ber) ** 8  # P(≥1 bit error in a byte)
    corrupted = bytearray(data)
    for i in range(len(corrupted)):
        if random.random() >= byte_hit:
            continue
        mask = 0
        for bit in range(8):
            if random.random() < ber:
                mask |= 1 << bit
        corrupted[i] ^= mask
    return bytes(corrupted)


class PicoTiming:
    """Host↔Pico command timing of a real PTAC node, for half-duplex loopback.

    Defaults are the values measured on Linux with ``tools/host_latency.py``
    (fw 0.4.2): a 245-byte CMD_TX costs 43.6 ms end to end (≈ 0.084 ms/byte
    of host→Pico framing plus fixed overhead, then ~8 ms of air), and arming
    RX after a command costs a 13.6 ms turnaround.  Raise *turnaround_ms* to
    model a slower host (e.g. the Windows node).
    """

    def __init__(self, turnaround_ms: float = 13.6, tx_fixed_ms: float = 15.4,
                 uart_ms_per_byte: float = 0.084, rx_post_ms: float = 2.0) -> None:
        self.turnaround_s = turnaround_ms / 1000.0
        self._tx_fixed_s = tx_fixed_ms / 1000.0
        self._per_byte_s = uart_ms_per_byte / 1000.0
        self._rx_post_s = rx_post_ms / 1000.0

    def tx_pre_s(self, n: int) -> float:
        return self._tx_fixed_s + n * self._per_byte_s

    def rx_post_s(self, n: int) -> float:
        return self._rx_post_s


class LoopbackRadio(CC1101RadioBase):
    """Software-only radio that simulates CC1101 via asyncio queues.

    Parameters
    ----------
    tx_queue : asyncio.Queue
        Queue where transmitted packets are placed (ignored when *medium*
        is given).
    rx_queue : asyncio.Queue
        Queue from which received packets are read (ignored when *medium*
        is given — the radio is attached to the medium instead).
    error_rate : float
        **Packet corruption rate** [0.0 – 1.0]: probability of corrupting
        one received packet with a random byte error (or a burst when
        *burst_error_len* > 0).  This is NOT a bit error rate — see *ber*.
    ber : float
        True bit error rate [0.0 – 1.0] (BUG-25): every received bit is
        flipped independently with this probability.  For reference, a
        BER of 1 % destroys ~100 % of 243-byte packets beyond FEC repair;
        the legacy ``error_rate=0.01`` case only corrupts a single byte in
        1 % of packets (equivalent to BER ≈ 5×10⁻⁶).
    burst_error_len : int
        If > 0, simulates burst errors of this length when errors
        are injected via *error_rate*.
    latency_ms : float
        Simulated one-way propagation delay in milliseconds.
    name : str
        Human-readable name for logging.
    medium : SharedMedium, optional
        When given, transmissions go through the shared half-duplex
        medium (collision detection, multi-node delivery) instead of a
        private full-duplex queue.
    """

    def __init__(
        self,
        tx_queue: Optional[asyncio.Queue] = None,
        rx_queue: Optional[asyncio.Queue] = None,
        error_rate: float = 0.0,
        burst_error_len: int = 0,
        latency_ms: float = 0.0,
        name: str = "LoopbackRadio",
        ber: float = 0.0,
        medium: Optional[SharedMedium] = None,
        pico_timing: Optional["PicoTiming"] = None,
    ) -> None:
        self._medium = medium
        self._pico = pico_timing
        self._cmd_lock = asyncio.Lock()  # one host→Pico command at a time
        if medium is not None:
            self._tx_queue = None
            self._rx_queue = medium.attach()
        else:
            self._tx_queue = tx_queue or asyncio.Queue()
            self._rx_queue = rx_queue or asyncio.Queue()
        self._error_rate = error_rate
        self._ber = ber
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

        if self._pico is not None:
            async with self._cmd_lock:  # deaf for the whole command
                await asyncio.sleep(self._pico.tx_pre_s(len(data)))
                await self._medium.transmit(data, self._rx_queue)
        elif self._medium is not None:
            # Half-duplex shared medium: airtime + collision handling live
            # in SharedMedium.transmit(); the medium applies the latency.
            await self._medium.transmit(data, self._rx_queue)
        else:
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
            if self._pico is not None:
                data = await self._pico_receive(timeout_ms / 1000.0)
            else:
                data = await asyncio.wait_for(
                    self._rx_queue.get(), timeout=timeout_ms / 1000.0
                )
        except asyncio.TimeoutError:
            self._rx_errors += 1
            raise RadioTimeoutError(
                f"[{self._name}] RX timeout after {timeout_ms}ms"
            )

        # Simulate channel errors (BUG-25: two distinct, documented models)
        if self._ber > 0:
            data = inject_bit_errors(data, self._ber)
        if self._error_rate > 0 and random.random() < self._error_rate:
            data = self._inject_errors(data)

        self._rx_count += 1
        logger.debug("[%s] RX %d bytes", self._name, len(data))
        return data

    async def _pico_receive(self, timeout_s: float) -> bytes:
        """CMD_RX as the real node runs it: armed only after the host→Pico
        turnaround, deaf again as soon as it returns, packet handed back over
        USB afterwards.  Frames that arrive while not armed are simply lost."""
        q = self._rx_queue
        async with self._cmd_lock:
            await asyncio.sleep(self._pico.turnaround_s)
            while not q.empty():  # SFRX: nothing from before arming survives
                q.get_nowait()
            q.listening = True
            try:
                data = await asyncio.wait_for(q.get(), timeout=timeout_s)
            finally:
                q.listening = False
            await asyncio.sleep(self._pico.rx_post_s(len(data)))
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
        **Packet corruption rate** [0.0–1.0]: probability of corrupting a
        received packet with a random byte error.  Not a BER — see *ber*.
    ber : float
        True bit error rate [0.0–1.0] (BUG-25): each received bit is
        flipped independently with this probability.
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
        ber: float = 0.0,
    ) -> None:
        self._port = port
        self._server = server
        self._error_rate = error_rate
        self._ber = ber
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

        # Simulate channel errors (BUG-25: two distinct, documented models)
        if self._ber > 0:
            data = inject_bit_errors(data, self._ber)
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
    ber: float = 0.0,
    half_duplex: bool = False,
    data_rate_bps: float = RF_DATA_RATE_BPS,
    pico_timing: Optional[tuple] = None,
) -> tuple:
    """Create a pair of linked LoopbackRadio instances.

    Parameters
    ----------
    error_rate : float
        Packet corruption rate (probability of one corrupted byte/burst
        per packet) — NOT a bit error rate.  See *ber*.
    ber : float
        True bit error rate; each received bit is flipped with this
        probability (BUG-25).
    half_duplex : bool
        When True, both radios share a :class:`SharedMedium` on a single
        simulated frequency: transmissions occupy real airtime and
        overlapping transmissions collide (both frames lost).  When
        False (default), the pair uses private full-duplex queues where
        DATA and ACKs can never collide.
    data_rate_bps : float
        Medium bit rate used for airtime calculation in half-duplex mode.
    pico_timing : (PicoTiming, PicoTiming), optional
        Half-duplex only: model each node's host↔Pico command timing — one
        command at a time, deaf unless armed in RX (see :class:`PicoTiming`).

    Returns
    -------
    (radio_a, radio_b) : tuple[LoopbackRadio, LoopbackRadio]
        Two radios wired together so that A's TX feeds B's RX and vice versa.
    """
    if half_duplex:
        medium = SharedMedium(data_rate_bps=data_rate_bps, latency_ms=latency_ms)
        pa, pb = pico_timing or (None, None)
        radio_a = LoopbackRadio(
            medium=medium,
            error_rate=error_rate,
            burst_error_len=burst_error_len,
            ber=ber,
            name="Node-A",
            pico_timing=pa,
        )
        radio_b = LoopbackRadio(
            medium=medium,
            error_rate=error_rate,
            burst_error_len=burst_error_len,
            ber=ber,
            name="Node-B",
            pico_timing=pb,
        )
        for r in (radio_a, radio_b):
            if r._pico is not None:
                r._rx_queue.listening = False
        return radio_a, radio_b

    ch_a_to_b: asyncio.Queue = asyncio.Queue()
    ch_b_to_a: asyncio.Queue = asyncio.Queue()

    radio_a = LoopbackRadio(
        tx_queue=ch_a_to_b,
        rx_queue=ch_b_to_a,
        error_rate=error_rate,
        burst_error_len=burst_error_len,
        latency_ms=latency_ms,
        name="Node-A",
        ber=ber,
    )
    radio_b = LoopbackRadio(
        tx_queue=ch_b_to_a,
        rx_queue=ch_a_to_b,
        error_rate=error_rate,
        burst_error_len=burst_error_len,
        latency_ms=latency_ms,
        name="Node-B",
        ber=ber,
    )
    return radio_a, radio_b
