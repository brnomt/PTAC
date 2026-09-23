"""
PTAC Transport Layer — Selective-Repeat ARQ & Flow Control
===========================================================

Implements:
  - ARQFrame: lightweight frame wrapper with sequence numbers
  - SelectiveRepeatARQ: sliding-window ARQ protocol (sender & receiver)
  - FlowController: fragmentation into payload-sized chunks
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import random
import struct
import time
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Callable, List, Optional

from ptac.config import (
    ARQ_ACK_TIMEOUT_MS,
    ARQ_FILE_END_MAX_RETRIES,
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


def _ack_mark(payload: bytes) -> Optional[int]:
    """Extract the receiver's high-water mark from an ACK payload, if present.

    Matched on prefix *and* exact length, never on "the last two bytes": the
    protocol also sends b"SYN-ACK", b"META-ACK" and b"END" as ACK payloads, and
    reading the tail of b"SYN-ACK" as a mark would retire 19267 frames that
    never arrived.
    """
    if payload[:2] == b"OK" and len(payload) == 4:
        return struct.unpack("<H", payload[2:4])[0]
    if payload[:3] == b"DUP" and len(payload) == 5:
        return struct.unpack("<H", payload[3:5])[0]
    return None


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
    file_end_max_retries : int
        Max FILE_END transmissions while waiting for FILE_ACK before the
        transfer is declared failed at the end-of-transfer stage (BUG-22).
    """

    def __init__(
        self,
        send_callback: Callable[[bytes], None],
        recv_callback: Callable[[int], bytes],
        window_size: int = ARQ_WINDOW_SIZE,
        max_retries: int = ARQ_MAX_RETRIES,
        ack_timeout: float = ARQ_ACK_TIMEOUT_MS / 1000.0,
        session_timeout: float = ARQ_SESSION_TIMEOUT_S,
        file_end_max_retries: int = ARQ_FILE_END_MAX_RETRIES,
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        self._send = send_callback
        self._recv = recv_callback
        # on_progress(frames_done, total_frames) — fired as frames are ACKed on
        # the sender and as chunks are accepted on the receiver.  Without it the
        # live dashboard had nothing live in it: both sides only learned the
        # outcome after the whole transfer returned, so the panel sat at 0% for
        # minutes and then jumped to 100%.  Kept deliberately narrow so the
        # transport knows nothing about the UI.
        self._on_progress = on_progress
        self.window_size = window_size
        self.max_retries = max_retries
        self.ack_timeout = ack_timeout
        self.session_timeout = session_timeout
        self.file_end_max_retries = file_end_max_retries

        # Adaptive timeout state (BUG-02) — RFC 6298 EWMA
        self._initial_ack_timeout = ack_timeout  # protocol constant (see below)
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
        self._file_end_seq = 0  # seq of FILE_END / FILE_ACK (BUG-38)
        self._rx_session_id = ""  # last accepted RX session_id (BUG-38)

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

        Once every chunk is ACKed, FILE_END is transmitted and confirmed
        with FILE_ACK (bounded retries, BUG-22).  On the application path
        the receiver delays FILE_ACK until SHA-256 matches (BUG-38).
        :class:`TransportError` is raised if the receiver never confirms.
        Frames carrying a foreign ``session_id`` are ignored throughout
        (BUG-23).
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

        if total > 0:
            # Launch sender and ACK listener tasks
            send_task = asyncio.create_task(self._sender_loop(payload_list, session_id))
            ack_task = asyncio.create_task(self._ack_listener(total, session_id))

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

        # BUG-22: FILE_END must be acknowledged.  A single unacknowledged
        # FILE_END was enough to strand the receiver (it only exits
        # receive() on FILE_END) even when 100% of the data was ACKed —
        # TX reported success while RX failed after ~500 s of timeouts.
        # Retransmit FILE_END until FILE_ACK arrives, with bounded retries.
        await self._send_file_end(session_id, seq=total)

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
        await self._send_frame_bytes(frame.to_bytes())

    async def _send_frame_bytes(self, data: bytes) -> None:
        """Send serialised frame bytes via the (maybe async) callback."""
        if inspect.iscoroutinefunction(self._send):
            await self._send(data)
        else:
            self._send(data)

    async def _send_file_end(self, session_id: str, seq: int) -> None:
        """Transmit FILE_END and wait for FILE_ACK, with bounded retries (BUG-22).

        The receiver answers every FILE_END with a FILE_ACK (and lingers
        after completion to answer retransmitted FILE_ENDs), so a lost
        FILE_END *or* FILE_ACK is recovered by retransmission here.  If no
        FILE_ACK arrives after ``file_end_max_retries`` attempts the link
        is effectively dead in the RX→TX direction and the transfer fails
        loudly instead of desynchronising node states (TX "success" vs
        RX "failure").
        """
        end_frame = ARQFrame(
            frame_type=FrameType.FILE_END,
            seq=seq,
            payload=b"",
            session_id=session_id,
        )
        # The retry cadence must be predictable by the receiver's grace
        # loop, which keys off its own (never adapted) ack_timeout — so
        # use the *configured* timeout, not the EWMA-adapted one.  Both
        # sides share the same config value, giving the invariant
        # cadence (2×τ) < grace extension (2.5×τ): the receiver keeps
        # listening for the whole retry sequence, however long it runs.
        wait_s = self._initial_ack_timeout * 2
        for attempt in range(1, self.file_end_max_retries + 1):
            await self._send_frame_bytes(end_frame.to_bytes())
            self.frames_sent += 1
            if attempt > 1:
                self.frames_retransmitted += 1
            deadline = time.monotonic() + wait_s
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    raw = await self._recv_async(int(remaining * 1000))
                except (ARQTimeoutError, asyncio.TimeoutError):
                    break
                try:
                    ack = ARQFrame.from_bytes(raw)
                except TransportError as exc:
                    logger.debug("Dropping unparseable frame awaiting FILE_ACK: %s", exc)
                    continue
                # BUG-23: never accept control frames from another session
                if ack.session_id != session_id:
                    logger.debug(
                        "Ignoring %s from foreign session while awaiting FILE_ACK",
                        ack.frame_type.name,
                    )
                    continue
                if ack.frame_type == FrameType.FILE_ACK:
                    logger.debug("FILE_ACK received (FILE_END attempt %d)", attempt)
                    return
                # Late DATA ACK/NACK — harmless, keep waiting until deadline
            logger.warning(
                "FILE_END attempt %d/%d: no FILE_ACK within %.1fs",
                attempt, self.file_end_max_retries, wait_s,
            )
        self._session_state = SessionState.FAILED
        raise TransportError(
            f"FILE_END was not acknowledged after {self.file_end_max_retries} "
            f"attempts — receiver state unknown (Error 0x02 TIMEOUT_END_ACK)"
        )

    async def _ack_listener(self, total_frames: int, session_id: str) -> None:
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
                # UART slack: firmware RX runs for ack_timeout*2; host must not
                # cancel the serial worker earlier (see receive() comment).
                fw_s = self.ack_timeout * 2
                raw = await self._recv_async(int(fw_s * 1000))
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
                # BUG-23: two TX/RX pairs can share the frequency — never
                # accept ACKs/NACKs belonging to a foreign session.  A
                # foreign ACK with a coincident seq would falsely retire an
                # outstanding frame and leave a hole in the file.
                if ack.session_id != session_id:
                    logger.debug(
                        "Ignoring %s seq=%d from foreign session",
                        ack.frame_type.name, ack.seq,
                    )
                    continue
                if ack.frame_type in (FrameType.ACK, FrameType.FILE_ACK):
                    self._handle_ack(ack.seq, ack.payload)
                elif ack.frame_type == FrameType.NACK:
                    await self._handle_nack(ack.seq)

            if self.frames_acked >= total_frames:
                self._send_done.set()
                return

    async def _recv_async(self, timeout_ms: int) -> bytes:
        """Wrap the (possibly sync) recv callback as async."""
        if inspect.iscoroutinefunction(self._recv):
            return await self._recv(timeout_ms)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._recv, timeout_ms)

    def _handle_ack(self, ack_seq: int, payload: bytes = b"") -> None:
        """Process a received ACK, plus any cumulative mark it carries.

        The mark says "everything below this is here", so one ACK surviving a
        burst can retire the whole window — see _ack_payload for why that is the
        difference between a transfer completing and dying on max retries.
        """
        # Sample the RTT from the frame this ACK names, *before* the sweep below
        # retires it.  With in-order delivery the cumulative mark covers that
        # frame too, so _retire_one would find nothing and the adaptive timeout
        # (BUG-02) would silently stop being fed — measured: 1350 of 1350 ACKs
        # taking the cumulative path.  Karn's algorithm still applies: only
        # frames that were never retransmitted give an unambiguous sample.
        entry = self._outstanding.get(ack_seq)
        if entry is not None and entry[1] == 0:
            self._update_rtt(time.monotonic() - entry[2])

        mark = _ack_mark(payload)
        if mark is not None:
            for seq in [s for s in self._outstanding if seq_before(s, mark)]:
                self._retire(seq)
        self._retire_one(ack_seq)

    def _retire(self, seq: int) -> None:
        """Retire a frame the receiver has confirmed, without RTT sampling."""
        if seq not in self._outstanding:
            return
        del self._outstanding[seq]
        self._acked.add(seq)
        self.frames_acked += 1
        logger.debug("ACK seq=%d (cumulative)", seq)
        self._report_progress(self.frames_acked, self._total_frames)
        self._advance_send_base()

    def _retire_one(self, ack_seq: int) -> None:
        """Process a frame-specific ACK (RTT is sampled by the caller)."""
        if ack_seq in self._outstanding:
            del self._outstanding[ack_seq]
            self._acked.add(ack_seq)
            self.frames_acked += 1
            logger.debug("ACK seq=%d", ack_seq)
            self._report_progress(self.frames_acked, self._total_frames)
            self._advance_send_base()

    def _advance_send_base(self) -> None:
        """Slide the window past every contiguous acknowledged frame."""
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

    async def _handle_nack(self, nack_seq: int) -> None:
        """Process a received NACK — retransmit the frame immediately (BUG-26).

        Previously this only zeroed the timestamp and waited for
        :meth:`_retransmit_expired`, which runs solely on the ACK-listener
        timeout branch — so under a steady stream of ACKs a NACKed frame
        could wait up to 2×ack_timeout before going back on air.
        """
        if nack_seq not in self._outstanding:
            return
        frame, retries, _ = self._outstanding[nack_seq]
        if retries >= self.max_retries:
            self._error = ARQMaxRetriesError(
                f"Frame seq={nack_seq} exceeded max retries ({self.max_retries})"
            )
            self._send_done.set()
            return
        self._outstanding[nack_seq] = (frame, retries + 1, time.monotonic())
        self.frames_sent += 1
        self.frames_retransmitted += 1
        logger.debug("NACK seq=%d — retransmitting now (attempt %d)",
                     nack_seq, retries + 1)
        await self._send_frame_bytes(frame.to_bytes())

    async def _retransmit_expired(self) -> None:
        """Retransmit the oldest frame whose timer expired — one per pass.

        Deliberately one, not all of them: the radio is half-duplex, so every
        frame the sender transmits is a frame it cannot hear an ACK during.
        Retransmitting the whole expired set back to back meant the receiver's
        ACKs for the earlier ones landed while we were still talking, and the
        window could never drain (measured: 44 retransmissions in 107 frames,
        38% of ACKs lost, transfer dead on max retries while the receiver held
        every byte).  One retransmission then back to listening keeps the
        self-clocking rhythm that the healthy phase of a transfer runs at.
        """
        now = time.monotonic()
        expired = sorted(
            (
                (seq, frame, retries, sent_at)
                for seq, (frame, retries, sent_at) in list(self._outstanding.items())
                if (now - sent_at) > self.ack_timeout
            ),
            key=lambda item: item[0],
        )[:1]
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
            # BUG-23 (multi-node): nodes whose frames collided on a shared
            # half-duplex frequency have near-identical retransmission
            # timers — without backoff they re-collide every round and the
            # transfer livelocks.  A random pre-transmission delay
            # desynchronises them (frame airtime is ≪ this backoff).
            await asyncio.sleep(random.uniform(0, 0.5 * self.ack_timeout))
            await self._send_frame_bytes(frame.to_bytes())

    # ── Receiver ──────────────────────────────────────────────────────

    async def receive(
        self,
        timeout_per_frame: float = 5.0,
        max_consecutive_timeouts: int = 50,
        session_id: str = "",
        expected_total: int = -1,
        defer_file_ack: bool = False,
    ) -> list[bytes]:
        """Receive frames using selective-repeat ARQ.

        Parameters
        ----------
        session_id : str
            Active session to accept frames for (BUG-23).  Frames carrying
            a different session id are dropped with a debug log, so two
            TX/RX pairs sharing the frequency cannot contaminate each
            other's reassembly buffer.  Empty string accepts any session.
        expected_total : int
            Expected number of DATA chunks, derived by the caller from the
            FILE_META compressed size (``ceil(c / PAYLOAD_MAX_SIZE)``).
            When >= 0, a contiguous buffer of ``expected_total`` chunks
            completes the transfer even if FILE_END was lost (BUG-22);
            FILE_END then acts as a hint rather than a single point of
            failure.  -1 disables the check (legacy behaviour).
        defer_file_ack : bool
            If True, do not send FILE_ACK (or linger) here.  The caller
            must invoke :meth:`acknowledge_file` after SHA-256 succeeds
            (BUG-38).  Default False keeps ARQ unit tests unchanged.

        Returns in-order payloads as a list.
        """
        self._recv_expected = 0
        self._recv_buffer.clear()
        self._recv_done.clear()
        result: list[bytes] = []
        # Give progress reporting a real denominator from the start: the caller
        # derived it from FILE_META, so the receiver does not have to wait for
        # FILE_END to know how many chunks it is expecting.
        if expected_total >= 0:
            self._total_frames = expected_total

        # Wall-clock "no progress" budget.  A pure empty-read timeout
        # counter is not enough on a shared frequency (BUG-23): foreign
        # traffic keeps recv() returning, so the counter would never fire
        # and a dead sender would be masked indefinitely by a busy channel.
        progress_budget = timeout_per_frame * max_consecutive_timeouts
        last_progress = time.monotonic()

        while True:
            # BUG-22 (RX defence): if every expected chunk is already
            # contiguous in the buffer, the transfer is complete even if
            # the single FILE_END frame was lost on air.
            if 0 <= expected_total <= self._recv_expected:
                logger.info(
                    "All %d expected chunks received contiguously — "
                    "completing without waiting for FILE_END", expected_total,
                )
                self._file_end_seq = expected_total
                break
            if time.monotonic() - last_progress > progress_budget:
                raise TransportError(
                    f"Receiver saw no progress for {progress_budget:.0f}s — "
                    f"sender may have died"
                )
            try:
                # Do NOT wrap with wait_for(timeout=timeout_per_frame): that
                # cancels the UART worker while the Pico is still in CMD_RX,
                # releases the serial lock, and the next RX gets
                # "No response for cmd=0x3" on both TX (ACK listen) and RX.
                raw = await self._recv_async(int(timeout_per_frame * 1000))
            except (ARQTimeoutError, asyncio.TimeoutError):
                continue
            try:
                frame = ARQFrame.from_bytes(raw)
            except TransportError as exc:
                # Corrupted frame — drop silently; the sender's timers
                # will retransmit.  Never crash the receive loop.
                logger.debug("Dropping unparseable frame: %s", exc)
                continue
            # BUG-23: drop frames from other sessions sharing the channel.
            # Foreign traffic is NOT progress for this transfer — the
            # wall-clock budget above still bounds a dead sender.
            if session_id and frame.session_id != session_id:
                logger.debug(
                    "Dropping %s seq=%d from foreign session",
                    frame.frame_type.name, frame.seq,
                )
                continue
            last_progress = time.monotonic()
            self._rx_session_id = frame.session_id

            if frame.frame_type == FrameType.FILE_META:
                # BUG-31: the sender retransmits FILE_META until it sees a
                # META-ACK.  We already consumed the META (its ACK was lost),
                # so this duplicate arrives mid-transfer — answer it again
                # and let the sender proceed to the DATA phase.
                await self._send_frame_bytes(
                    ARQFrame(
                        frame_type=FrameType.ACK,
                        seq=frame.seq,
                        payload=b"META-ACK",
                        session_id=frame.session_id,
                    ).to_bytes()
                )
                logger.debug("Duplicate FILE_META mid-transfer — re-ACK")
                continue
            if frame.frame_type == FrameType.FILE_END:
                if 0 <= expected_total and self._recv_expected < expected_total:
                    # FILE_END arrived with gaps in the buffer: only possible
                    # via cross-session false ACKs (BUG-23) or sender bugs.
                    # Treat it as a hint, not gospel — keep receiving.
                    logger.warning(
                        "FILE_END received but buffer has gaps "
                        "(%d/%d chunks contiguous) — ignoring",
                        self._recv_expected, expected_total,
                    )
                    continue
                self._file_end_seq = frame.seq
                self._file_end_session_id = frame.session_id
                # BUG-38: application path defers FILE_ACK until SHA-256.
                if not defer_file_ack:
                    await self._send_frame_bytes(
                        ARQFrame(
                            frame_type=FrameType.FILE_ACK,
                            seq=frame.seq,
                            payload=b"END",
                            session_id=frame.session_id,
                        ).to_bytes()
                    )
                break
            elif frame.frame_type in (FrameType.DATA, FrameType.FILE_DATA):
                # BUG-07: a frame behind the window is a *duplicate* of one
                # already delivered — its ACK was probably lost.  Re-ACK it;
                # NACK is reserved for frames genuinely ahead of the window.
                if seq_before(frame.seq, self._recv_expected):
                    dup_ack = ARQFrame(
                        frame_type=FrameType.ACK,
                        seq=frame.seq,
                        payload=b"DUP" + struct.pack("<H", self._recv_expected & 0xFFFF),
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

        # BUG-22: the sender now retransmits FILE_END until it sees a
        # FILE_ACK, so linger briefly to answer those retransmissions.
        # Without this, a single lost FILE_ACK would make the sender
        # exhaust its retries and fail a transfer the receiver has
        # already completed — the exact node-state desync BUG-22 reports.
        if not defer_file_ack:
            await self._answer_file_end_retries(session_id)

        # Assemble in-order payloads
        seq = 0
        while seq in self._recv_buffer:
            result.append(self._recv_buffer[seq].payload)
            seq += 1

        return result

    # Half-duplex turnaround before the unsolicited FILE_ACK.  Measured: the
    # receiver completed early and sent FILE_ACK 1 ms after the sender began
    # transmitting its FILE_END, so the two collided, the ACK was lost and the
    # sender paid its full 4 s FILE_END timeout — 27% of a 20 KB transfer, on
    # every single run.  The sender needs one frame time plus its host round trip
    # to finish transmitting and get back into RX.
    FILE_ACK_TURNAROUND_S = 0.25

    async def acknowledge_file(self, session_id: str = "") -> None:
        """Send FILE_ACK after application SHA-256 succeeds (BUG-38).

        Emits one FILE_ACK so the sender does not have to wait for a FILE_END
        retry, but only after the turnaround grace above — sending it the instant
        the hash matches raced the sender's own FILE_END on a half-duplex link.
        Then lingers to answer retransmitted FILE_ENDs, which is still the
        defence if this one is lost anyway.
        """
        sid = session_id or getattr(self, "_file_end_session_id", "") or getattr(self, "_rx_session_id", "")
        await asyncio.sleep(self.FILE_ACK_TURNAROUND_S)
        await self._send_frame_bytes(
            ARQFrame(
                frame_type=FrameType.FILE_ACK,
                seq=self._file_end_seq,
                payload=b"END",
                session_id=sid,
            ).to_bytes()
        )
        logger.info("FILE_ACK sent after SHA-256 verification (BUG-38)")
        await self._answer_file_end_retries(sid)

    async def _answer_file_end_retries(self, session_id: str) -> None:
        """Linger after completion to (re)answer FILE_END with FILE_ACK.

        Bounded window derived from the ACK timeout; every answered
        FILE_END extends it once, so a sender on a flaky RX→TX path always
        gets its FILE_ACK while a finished receiver still exits promptly.
        """
        grace = max(2.5 * self.ack_timeout, 1.0)
        deadline = time.monotonic() + grace
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            try:
                raw = await self._recv_async(int(remaining * 1000))
            except (ARQTimeoutError, asyncio.TimeoutError):
                return
            except Exception as exc:
                # The transfer is already complete — a radio error during
                # the linger must not retroactively fail it.
                logger.debug("Ending FILE_END grace early: %s", exc)
                return
            try:
                frame = ARQFrame.from_bytes(raw)
            except TransportError:
                continue
            if session_id and frame.session_id != session_id:
                continue
            if frame.frame_type != FrameType.FILE_END:
                continue
            await self._send_frame_bytes(
                ARQFrame(
                    frame_type=FrameType.FILE_ACK,
                    seq=frame.seq,
                    payload=b"END",
                    session_id=frame.session_id,
                ).to_bytes()
            )
            logger.debug("Answered retransmitted FILE_END with FILE_ACK")
            deadline = time.monotonic() + grace

    def _ack_payload(self) -> bytes:
        """ACK payload: b"OK" plus how far the receiver has got, contiguously.

        The link is half-duplex and single-threaded at the firmware, so the
        sender can only hear ACKs in the gaps between its own transmissions.
        Measured on hardware: one lost ACK put two frames in flight, from then
        on the sender transmitted in bursts and heard exactly one ACK per burst,
        the 8-frame window could never drain, and the transfer died on max
        retries with the receiver already holding every byte (it was re-ACKing
        duplicates while the sender gave up).

        Carrying the high-water mark makes a single surviving ACK able to retire
        the whole backlog.  The per-frame seq stays, so selective repeat is
        unchanged; this is additional information, and an old peer that does not
        send it simply gets the old behaviour.
        """
        return b"OK" + struct.pack("<H", self._recv_expected & 0xFFFF)

    async def _process_received_frame(self, frame: ARQFrame, timeout: float) -> None:
        """Process a received DATA/FILE_DATA frame, send ACK."""
        # Buffer *before* acknowledging: the ACK reports how far we have got, so
        # it has to account for this frame.  (It also means we never acknowledge
        # a frame we have not stored.)
        self._recv_buffer[frame.seq] = frame
        logger.debug("RX seq=%d (expected=%d)", frame.seq, self._recv_expected)
        self._report_progress(len(self._recv_buffer), self._total_frames)

        # Advance expected counter past any contiguous received frames
        while self._recv_expected in self._recv_buffer:
            self._recv_expected += 1

        # Send ACK for this frame (even if out of order)
        ack = ARQFrame(
            frame_type=FrameType.ACK,
            seq=frame.seq,
            payload=self._ack_payload(),
            session_id=frame.session_id,
        )
        if inspect.iscoroutinefunction(self._send):
            await self._send(ack.to_bytes())
        else:
            self._send(ack.to_bytes())

    def _report_progress(self, done: int, total: int) -> None:
        """Fire the progress callback, never letting the UI break the transfer.

        A dashboard bug must not be able to sink a file transfer, so anything the
        callback raises is logged and swallowed.
        """
        if self._on_progress is None:
            return
        try:
            self._on_progress(done, total)
        except Exception as exc:  # noqa: BLE001 — UI must never be fatal
            logger.debug("progress callback failed: %s", exc)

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
    """Fragments data into payload-sized chunks.

    The adaptive ACK timeout (EWMA) lives in :class:`SelectiveRepeatARQ`
    (``_update_rtt``), which is the only EWMA used at runtime.  This class
    is intentionally just the fragmenter (BUG-40).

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
