"""
PTAC Transport Layer — Selective-Repeat ARQ & Flow Control
===========================================================

Implements:
  - ARQFrame: lightweight frame wrapper with sequence numbers
  - SelectiveRepeatARQ: sliding-window ARQ protocol (sender & receiver)
  - FlowController: fragmentation + adaptive timeout (EWMA)
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import struct
import time
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Callable, List, Optional

from ptac.config import (
    ARQ_ACK_TIMEOUT_MS,
    ARQ_FLOW_EWMA_ALPHA,
    ARQ_MAX_RETRIES,
    ARQ_SESSION_TIMEOUT_S,
    ARQ_WINDOW_SIZE,
    PAYLOAD_MAX_SIZE,
    FrameType,
)
from ptac.exceptions import ARQMaxRetriesError, ARQTimeoutError, TransportError

logger = logging.getLogger(__name__)


# =====================================================================
#  Sequence Number Helpers (modular arithmetic for wraparound)
# =====================================================================


def seq_before(a: int, b: int) -> bool:
    """Return True if sequence *a* comes before sequence *b* (modular 16-bit)."""
    return ((a - b) & 0xFFFF) > 0x8000


def seq_diff(a: int, b: int) -> int:
    """Return (a - b) mod 65536."""
    return (a - b) & 0xFFFF


# =====================================================================
#  Session State Machine
# =====================================================================


class SessionState(IntEnum):
    """Transfer session states per spec §SESIONES.
    
    Note: SYN_SENT, SYNCED, and WAIT_ACK are reserved for future
    session handshake implementation (SYN/SYN-ACK protocol).
    """
    IDLE = 0
    SYN_SENT = 1   # Reserved: future SYN handshake
    SYNCED = 2     # Reserved: future handshake complete
    TX_DATA = 3
    TX_END = 4
    WAIT_ACK = 5   # Reserved: future FILE_ACK wait state
    COMPLETED = 6
    FAILED = 7


# =====================================================================
#  ARQ Frame
# =====================================================================


@dataclass
class ARQFrame:
    """Lightweight ARQ frame with sequence number and optional session ID.

    Wire format (all big-endian)::

        [type:1][seq:2][session_len:1][session_id:N][payload_len:2][payload:M]

    Minimum header size = 6 bytes (no session ID).
    """

    frame_type: FrameType
    seq: int
    payload: bytes
    session_id: str = ""

    def to_bytes(self) -> bytes:
        """Serialise the ARQ frame to bytes."""
        sid_bytes = self.session_id.encode("utf-8")
        header = struct.pack(
            ">B H B H",
            self.frame_type,
            self.seq & 0xFFFF,
            len(sid_bytes),
            len(self.payload),
        )
        return header + sid_bytes + self.payload

    @classmethod
    def from_bytes(cls, data: bytes) -> "ARQFrame":
        """Deserialise an ARQ frame from bytes."""
        if len(data) < 6:
            raise TransportError(f"ARQ frame too short: {len(data)} bytes")
        frame_type, seq, sid_len, payload_len = struct.unpack(">B H B H", data[:6])
        offset = 6
        sid = data[offset : offset + sid_len].decode("utf-8") if sid_len else ""
        offset += sid_len
        if offset + payload_len > len(data):
            raise TransportError(
                f"ARQ frame payload truncated: expected {payload_len}, got {len(data) - offset}"
            )
        payload = data[offset : offset + payload_len]
        try:
            frame_type_enum = FrameType(frame_type)
        except ValueError:
            raise TransportError(f"Invalid frame type byte: 0x{frame_type:02X}")
        return cls(
            frame_type=frame_type_enum,
            seq=seq,
            payload=payload,
            session_id=sid,
        )


# =====================================================================
#  Selective-Repeat ARQ
# =====================================================================


class SelectiveRepeatARQ:
    """Selective-Repeat ARQ protocol with sliding window.

    Parameters
    ----------
    send_callback : callable
        ``async def send_callback(data: bytes) -> None``
        Called to transmit a frame over the radio link.
    recv_callback : callable
        ``async def recv_callback(timeout_ms: int) -> bytes``
        Called to receive raw bytes from the radio link.
        Must raise :class:`ARQTimeoutError` on timeout.
    window_size : int
        Maximum number of unacknowledged frames (default 8).
    max_retries : int
        Max retransmission attempts per frame before giving up.
    ack_timeout : float
        Initial timeout in seconds to wait for an ACK for each frame.
        Adapted at runtime via RFC 6298-style EWMA on measured RTTs.
    session_timeout : float
        Global bound (seconds) for a whole :meth:`send` session — a dead
        link fails in bounded time instead of blocking for hours (BUG-13).
    """

    def __init__(
        self,
        send_callback: Callable[[bytes], None],
        recv_callback: Callable[[int], bytes],
        window_size: int = ARQ_WINDOW_SIZE,
        max_retries: int = ARQ_MAX_RETRIES,
        ack_timeout: float = ARQ_ACK_TIMEOUT_MS / 1000.0,
        session_timeout: float = ARQ_SESSION_TIMEOUT_S,
    ) -> None:
        self._send = send_callback
        self._recv = recv_callback
        self.window_size = window_size
        self.max_retries = max_retries
        self.ack_timeout = ack_timeout
        self.session_timeout = session_timeout

        # Adaptive timeout state (BUG-02) — RFC 6298 EWMA
        self._rtt_estimate = ack_timeout   # SRTT
        self._rtt_dev = 0.0                # RTTVAR
        self._ewma_alpha = ARQ_FLOW_EWMA_ALPHA
        self._ewma_beta = 0.25
        self._timeout_floor = min(0.2, ack_timeout)
        self._timeout_ceiling = max(10.0, ack_timeout)
        self._send_started_at = 0.0

        # Sender state
        self._send_base = 0  # Oldest unacknowledged seq
        self._next_seq = 0  # Next seq to send
        self._outstanding: dict[
            int, tuple[ARQFrame, int, float]
        ] = {}  # seq → (frame, retries, sent_at)
        self._acked: set[int] = set()
        self._send_done = asyncio.Event()
        self._error: Optional[Exception] = None

        # Receiver state
        self._recv_expected = 0  # Next expected in-order seq
        self._recv_buffer: dict[int, ARQFrame] = {}  # out-of-order buffer
        self._recv_done = asyncio.Event()
        self._total_frames = -1  # Set when FILE_END received

        # Metrics
        self.frames_sent: int = 0
        self.frames_acked: int = 0
        self.frames_retransmitted: int = 0

        # Session state machine
        self._session_state = SessionState.IDLE

    # ── Sender ────────────────────────────────────────────────────────

    @property
    def session_state(self) -> SessionState:
        """Current transfer session state."""
        return self._session_state

    async def send(self, payload_list: list[bytes], session_id: str = "") -> None:
        """Send a list of payload chunks using selective-repeat ARQ.

        Sends up to *window_size* frames concurrently, waits for ACKs,
        and retransmits on timeout.  Raises :class:`ARQMaxRetriesError`
        if any frame exceeds *max_retries*, or :class:`ARQTimeoutError`
        if the whole session exceeds *session_timeout* seconds.
        """
        total = len(payload_list)
        # BUG-06: sequence numbers are 16-bit on the wire.  Guard the
        # transfer so absolute reassembly on the receiver can never wrap.
        if total > 0xFFFF:
            raise TransportError(
                f"Transfer of {total} chunks exceeds the 16-bit sequence "
                f"space (max 65535) — increase PAYLOAD_MAX_SIZE or split "
                f"the file"
            )
        self._total_frames = total
        self._send_base = 0
        self._next_seq = 0
        self._outstanding.clear()
        self._acked.clear()
        self.frames_sent = 0
        self.frames_acked = 0
        self.frames_retransmitted = 0
        self._send_done.clear()
        self._error = None
        self._session_state = SessionState.TX_DATA
        self._send_started_at = time.monotonic()

        # Launch sender and ACK listener tasks
        send_task = asyncio.create_task(self._sender_loop(payload_list, session_id))
        ack_task = asyncio.create_task(self._ack_listener(total))

        try:
            await self._send_done.wait()
            if self._error is not None:
                raise self._error
        finally:
            send_task.cancel()
            ack_task.cancel()
            try:
                await send_task
            except asyncio.CancelledError:
                pass
            try:
                await ack_task
            except asyncio.CancelledError:
                pass

        if self.frames_acked < total:
            self._session_state = SessionState.FAILED
            raise ARQMaxRetriesError(
                f"Transfer incomplete: {self.frames_acked}/{total} frames acked"
            )

        self._session_state = SessionState.TX_END

        # Send FILE_END frame so the receiver knows the transfer is complete
        end_frame = ARQFrame(
            frame_type=FrameType.FILE_END,
            seq=total,
            payload=b"",
            session_id=session_id,
        )
        if inspect.iscoroutinefunction(self._send):
            await self._send(end_frame.to_bytes())
        else:
            self._send(end_frame.to_bytes())

        self._session_state = SessionState.COMPLETED

    async def _sender_loop(self, payloads: list[bytes], session_id: str) -> None:
        """Continuously send frames within the sliding window."""
        while self._next_seq < len(payloads):
            # Wait until window has room
            while (self._next_seq - self._send_base) >= self.window_size:
                await asyncio.sleep(0.01)

            seq = self._next_seq
            frame = ARQFrame(
                frame_type=FrameType.DATA,
                seq=seq,
                payload=payloads[seq],
                session_id=session_id,
            )
            await self._transmit_frame(frame)
            self._next_seq += 1

    async def _transmit_frame(self, frame: ARQFrame) -> None:
        """Transmit a frame and track it for potential retransmission."""
        self._outstanding[frame.seq] = (frame, 0, time.monotonic())
        self.frames_sent += 1
        logger.debug("TX seq=%d", frame.seq)
        if inspect.iscoroutinefunction(self._send):
            await self._send(frame.to_bytes())
        else:
            self._send(frame.to_bytes())

    async def _ack_listener(self, total_frames: int) -> None:
        """Listen for ACKs and handle retransmissions.

        A corrupted frame (bad CRC/FEC at the link layer, or an unparseable
        ARQ header) is treated as *loss*: it never crashes the listener —
        the retransmission timers recover it.
        """
        while self.frames_acked < total_frames:
            # BUG-13: global session bound — a dead link must fail loudly
            if time.monotonic() - self._send_started_at > self.session_timeout:
                self._error = ARQTimeoutError(
                    f"ARQ session timeout ({self.session_timeout:.0f}s) — "
                    f"{self.frames_acked}/{total_frames} frames acked; "
                    f"link appears dead"
                )
                self._send_done.set()
                return
            try:
                raw = await asyncio.wait_for(
                    self._recv_async(int(self.ack_timeout * 1000 * 2)),
                    timeout=self.ack_timeout * 2,
                )
            except (ARQTimeoutError, asyncio.TimeoutError):
                # Timeout — retransmit unacknowledged frames whose timer expired
                await self._retransmit_expired()
                if self._error is not None:
                    self._send_done.set()
                    return
            except Exception as exc:
                # Unexpected radio failure — fail the transfer, never hang
                self._error = TransportError(f"ACK listener receive error: {exc}")
                self._send_done.set()
                return
            else:
                try:
                    ack = ARQFrame.from_bytes(raw)
                except TransportError as exc:
                    logger.debug("Dropping unparseable frame: %s", exc)
                    continue
                if ack.frame_type in (FrameType.ACK, FrameType.FILE_ACK):
                    self._handle_ack(ack.seq)
                elif ack.frame_type == FrameType.NACK:
                    self._handle_nack(ack.seq)

            if self.frames_acked >= total_frames:
                self._send_done.set()
                return

    async def _recv_async(self, timeout_ms: int) -> bytes:
        """Wrap the (possibly sync) recv callback as async."""
        if inspect.iscoroutinefunction(self._recv):
            return await self._recv(timeout_ms)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._recv, timeout_ms)

    def _handle_ack(self, ack_seq: int) -> None:
        """Process a received ACK."""
        if ack_seq in self._outstanding:
            _, retries, sent_at = self._outstanding[ack_seq]
            del self._outstanding[ack_seq]
            self._acked.add(ack_seq)
            self.frames_acked += 1
            logger.debug("ACK seq=%d", ack_seq)

            # BUG-02: feed the RTT sample into the adaptive timeout.
            # Karn's algorithm: only sample frames that were never
            # retransmitted (retransmit ACKs are ambiguous).
            if retries == 0:
                self._update_rtt(time.monotonic() - sent_at)

            # Advance send base and remove old entries as we go
            while self._send_base in self._acked:
                self._acked.discard(self._send_base)
                self._send_base += 1

    def _update_rtt(self, sample: float) -> None:
        """RFC 6298-style EWMA update of the ACK timeout from an RTT sample."""
        delta = sample - self._rtt_estimate
        self._rtt_dev += self._ewma_beta * (abs(delta) - self._rtt_dev)
        self._rtt_estimate += self._ewma_alpha * delta
        self.ack_timeout = min(
            max(self._rtt_estimate + 4.0 * self._rtt_dev, self._timeout_floor),
            self._timeout_ceiling,
        )

    def _handle_nack(self, nack_seq: int) -> None:
        """Process a received NACK — immediate retransmission of the frame."""
        if nack_seq in self._outstanding:
            frame, retries, _ = self._outstanding[nack_seq]
            if retries >= self.max_retries:
                self._error = ARQMaxRetriesError(
                    f"Frame seq={nack_seq} exceeded max retries ({self.max_retries})"
                )
                self._send_done.set()
                return
            # Reset timestamp to trigger immediate retransmit on next check
            self._outstanding[nack_seq] = (frame, retries, 0.0)
            logger.debug("NACK seq=%d — scheduled for retransmit", nack_seq)

    async def _retransmit_expired(self) -> None:
        """Retransmit frames whose timers have expired."""
        now = time.monotonic()
        expired = [
            (seq, frame, retries, sent_at)
            for seq, (frame, retries, sent_at) in list(self._outstanding.items())
            if (now - sent_at) > self.ack_timeout
        ]
        for seq, frame, retries, _ in expired:
            if retries >= self.max_retries:
                self._error = ARQMaxRetriesError(
                    f"Frame seq={seq} exceeded max retries ({self.max_retries})"
                )
                self._send_done.set()
                return
            # Increment retry count and update timestamp, then retransmit
            self._outstanding[seq] = (frame, retries + 1, time.monotonic())
            self.frames_sent += 1
            self.frames_retransmitted += 1
            logger.debug("Retransmit seq=%d (attempt %d)", seq, retries + 1)
            if inspect.iscoroutinefunction(self._send):
                await self._send(frame.to_bytes())
            else:
                self._send(frame.to_bytes())

    # ── Receiver ──────────────────────────────────────────────────────

    async def receive(self, timeout_per_frame: float = 5.0, max_consecutive_timeouts: int = 50) -> list[bytes]:
        """Receive frames using selective-repeat ARQ.

        Returns in-order payloads as a list.
        """
        self._recv_expected = 0
        self._recv_buffer.clear()
        self._recv_done.clear()
        result: list[bytes] = []
        consecutive_timeouts = 0

        while True:
            try:
                raw = await asyncio.wait_for(
                    self._recv_async(int(timeout_per_frame * 1000)),
                    timeout=timeout_per_frame,
                )
            except (ARQTimeoutError, asyncio.TimeoutError):
                consecutive_timeouts += 1
                if consecutive_timeouts >= max_consecutive_timeouts:
                    raise TransportError(
                        f"Receiver timed out after {max_consecutive_timeouts} "
                        f"consecutive timeouts — sender may have died"
                    )
                continue
            try:
                frame = ARQFrame.from_bytes(raw)
            except TransportError as exc:
                # Corrupted frame — drop silently; the sender's timers
                # will retransmit.  Never crash the receive loop.
                logger.debug("Dropping unparseable frame: %s", exc)
                continue
            consecutive_timeouts = 0

            if frame.frame_type == FrameType.FILE_END:
                # Signal end of transfer
                ack = ARQFrame(
                    frame_type=FrameType.FILE_ACK,
                    seq=frame.seq,
                    payload=b"END",
                    session_id=frame.session_id,
                )
                if inspect.iscoroutinefunction(self._send):
                    await self._send(ack.to_bytes())
                else:
                    self._send(ack.to_bytes())
                break
            elif frame.frame_type in (FrameType.DATA, FrameType.FILE_DATA):
                # BUG-07: a frame behind the window is a *duplicate* of one
                # already delivered — its ACK was probably lost.  Re-ACK it;
                # NACK is reserved for frames genuinely ahead of the window.
                if seq_before(frame.seq, self._recv_expected):
                    dup_ack = ARQFrame(
                        frame_type=FrameType.ACK,
                        seq=frame.seq,
                        payload=b"DUP",
                        session_id=frame.session_id,
                    )
                    if inspect.iscoroutinefunction(self._send):
                        await self._send(dup_ack.to_bytes())
                    else:
                        self._send(dup_ack.to_bytes())
                    logger.debug(
                        "RX duplicate seq=%d (expected=%d) — re-ACK",
                        frame.seq, self._recv_expected,
                    )
                    continue
                # M3: Validate seq is within the receive window
                window_end = (self._recv_expected + self.window_size) & 0xFFFF
                if seq_diff(frame.seq, self._recv_expected) >= self.window_size:
                    # Outside window — send NACK for expected seq to resync
                    nack = ARQFrame(
                        frame_type=FrameType.NACK,
                        seq=self._recv_expected,
                        payload=b"OOO",
                        session_id=frame.session_id,
                    )
                    if inspect.iscoroutinefunction(self._send):
                        await self._send(nack.to_bytes())
                    else:
                        self._send(nack.to_bytes())
                    logger.warning(
                        "RX seq=%d outside window [%d, %d) — NACK sent",
                        frame.seq, self._recv_expected, window_end,
                    )
                    continue
                await self._process_received_frame(frame, timeout_per_frame)

        # Assemble in-order payloads
        seq = 0
        while seq in self._recv_buffer:
            result.append(self._recv_buffer[seq].payload)
            seq += 1

        return result

    async def _process_received_frame(self, frame: ARQFrame, timeout: float) -> None:
        """Process a received DATA/FILE_DATA frame, send ACK."""
        # Send ACK for this frame (even if out of order)
        ack = ARQFrame(
            frame_type=FrameType.ACK,
            seq=frame.seq,
            payload=b"OK",
            session_id=frame.session_id,
        )
        if inspect.iscoroutinefunction(self._send):
            await self._send(ack.to_bytes())
        else:
            self._send(ack.to_bytes())

        # Buffer
        self._recv_buffer[frame.seq] = frame
        logger.debug("RX seq=%d (expected=%d)", frame.seq, self._recv_expected)

        # Advance expected counter past any contiguous received frames
        while self._recv_expected in self._recv_buffer:
            self._recv_expected += 1

    # ── Utilities ───────────────────────────────────────────────────

    def abort(self) -> None:
        """Cancel the current transfer."""
        self._send_done.set()
        self._recv_done.set()

    def get_metrics(self) -> dict:
        """Return current ARQ metrics."""
        return {
            "frames_sent": self.frames_sent,
            "frames_acked": self.frames_acked,
            "frames_retransmitted": self.frames_retransmitted,
            "window_size": self.window_size,
            "send_base": self._send_base,
            "next_seq": self._next_seq,
            "session_state": self._session_state.name,
            "rtt_estimate_s": round(self._rtt_estimate, 4),
            "adaptive_timeout_s": round(self.ack_timeout, 4),
        }


# =====================================================================
#  Flow Controller
# =====================================================================


class FlowController:
    """Fragments data into payload-sized chunks and manages adaptive timeouts.

    Parameters
    ----------
    window_size : int
        ARQ sliding window size (default from config).
    max_frame_size : int
        Maximum total frame size in bytes (default 255).
    """

    def __init__(
        self,
        window_size: int = ARQ_WINDOW_SIZE,
        max_frame_size: int = 255,
    ) -> None:
        self.window_size = window_size
        self.max_frame_size = max_frame_size

        # EWMA (Exponentially Weighted Moving Average) for RTT estimation
        self._rtt_estimate = ARQ_ACK_TIMEOUT_MS / 1000.0  # initial guess
        self._rtt_alpha = 0.125  # smoothing factor for SRTT
        self._rtt_beta = 0.25   # smoothing factor for RTTVAR (RFC 6298)
        self._rtt_dev = 0.0  # deviation estimate

    def fragment(self, data: bytes, max_payload: int = PAYLOAD_MAX_SIZE) -> list[bytes]:
        """Split *data* into chunks of at most *max_payload* bytes each.

        Returns a list of payload chunks ready for ARQ transmission.
        The last chunk may be shorter than *max_payload* bytes.
        Padding to exact RS block size is handled by the interleaver during
        link-layer encoding (which stores the original length in its header).
        """
        if max_payload < 1:
            raise TransportError("max_payload must be >= 1")
        chunks = []
        offset = 0
        while offset < len(data):
            chunks.append(data[offset : offset + max_payload])
            offset += max_payload
        return chunks

    def calculate_window_timeout(self, rtt_sample: Optional[float] = None) -> float:
        """Return the adaptive timeout for the next window.

        Uses TCP-style EWMA with a safety margin::

            timeout = rtt_estimate + 4 * rtt_dev

        If *rtt_sample* is given, the internal EWMA is updated first.
        """
        if rtt_sample is not None:
            # RFC 6298: update deviation first using current delta
            delta = rtt_sample - self._rtt_estimate
            self._rtt_dev += self._rtt_beta * (abs(delta) - self._rtt_dev)
            # Then update SRTT
            self._rtt_estimate += self._rtt_alpha * delta
        return self._rtt_estimate + 4.0 * self._rtt_dev

    def get_metrics(self) -> dict:
        """Return current flow-control metrics."""
        return {
            "window_size": self.window_size,
            "max_frame_size": self.max_frame_size,
            "rtt_estimate_s": round(self._rtt_estimate, 4),
            "rtt_dev_s": round(self._rtt_dev, 4),
            "adaptive_timeout_s": round(self.calculate_window_timeout(), 4),
        }


# =====================================================================
#  Self-test
# =====================================================================

if __name__ == "__main__":
    import queue
    import random

    logging.basicConfig(level=logging.DEBUG, format="%(name)s | %(message)s")
    print("=" * 60)
    print("PTAC Transport Layer — Self Test")
    print("=" * 60)

    # --- ARQFrame serialisation ---
    frame = ARQFrame(
        frame_type=FrameType.DATA, seq=42, payload=b"HELLO", session_id="sess1"
    )
    raw = frame.to_bytes()
    parsed = ARQFrame.from_bytes(raw)
    assert parsed.frame_type == FrameType.DATA
    assert parsed.seq == 42
    assert parsed.payload == b"HELLO"
    assert parsed.session_id == "sess1"
    print("\n[ARQFrame]  ✓ Serialisation round-trip OK")

    # --- FlowController ---
    fc = FlowController()
    data = b"A" * 500
    chunks = fc.fragment(data)  # default max_payload = PAYLOAD_MAX_SIZE (138)
    assert len(chunks) == 4  # 138 + 138 + 138 + 86
    assert chunks[0] == b"A" * PAYLOAD_MAX_SIZE
    assert chunks[-1] == b"A" * (500 - 3 * PAYLOAD_MAX_SIZE)
    print(f"\n[FlowCtrl]  Fragmented {len(data)} bytes → {len(chunks)} chunks")

    timeout = fc.calculate_window_timeout(rtt_sample=0.15)
    print(f"[FlowCtrl]  Adaptive timeout (after 150ms RTT): {timeout:.3f}s")
    print(f"[FlowCtrl]  Metrics: {fc.get_metrics()}")

    # --- Selective-Repeat ARQ with loopback queues ---
    print("\n[ARQ]  Running loopback transfer test...")

    tx_queue: asyncio.Queue[bytes] = asyncio.Queue()
    rx_queue: asyncio.Queue[bytes] = asyncio.Queue()

    async def send_tx(data: bytes) -> None:
        # Simulate TX → RX path
        await tx_queue.put(data)

    async def recv_tx(timeout_ms: int) -> bytes:
        try:
            return await asyncio.wait_for(rx_queue.get(), timeout=timeout_ms / 1000)
        except asyncio.TimeoutError:
            raise ARQTimeoutError("TX recv timeout")

    async def send_rx(data: bytes) -> None:
        # Simulate RX → TX path  (ACKs go back)
        await rx_queue.put(data)

    async def recv_rx(timeout_ms: int) -> bytes:
        try:
            return await asyncio.wait_for(tx_queue.get(), timeout=timeout_ms / 1000)
        except asyncio.TimeoutError:
            raise ARQTimeoutError("RX recv timeout")

    # Create sender and receiver
    sender = SelectiveRepeatARQ(
        send_callback=send_tx,
        recv_callback=recv_tx,
        window_size=4,
        max_retries=3,
        ack_timeout=1.0,
    )
    receiver = SelectiveRepeatARQ(
        send_callback=send_rx,
        recv_callback=recv_rx,
        window_size=4,
        max_retries=3,
        ack_timeout=1.0,
    )

    payload_count = 6
    payloads = [f"CHUNK-{i}".encode() for i in range(payload_count)]

    async def run_test():
        # Sender sends, receiver ACKs
        send_task = asyncio.create_task(
            sender.send(payloads, session_id="test-session")
        )

        # Receiver collects frames and ACKs them
        received = await receiver.receive(timeout_per_frame=5.0)

        await send_task

        print(f"[ARQ]  ✓ Sent {payload_count} chunks")
        print(f"[ARQ]  ✓ Received {len(received)} chunks")
        for i, chunk in enumerate(received):
            assert chunk == payloads[i], f"Mismatch at chunk {i}"
        print(f"[ARQ]  ✓ All payloads match!")
        print(f"[ARQ]  Metrics: {sender.get_metrics()}")

    asyncio.run(run_test())

    print("\n" + "=" * 60)
    print("All transport-layer tests passed! ✓")
    print("=" * 60)
