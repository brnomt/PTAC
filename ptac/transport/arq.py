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
    ARQ_ACK_EVERY,
    ARQ_ACK_TIMEOUT_MS,
    ARQ_FILE_END_MAX_RETRIES,
    ARQ_FLOW_EWMA_ALPHA,
    ARQ_MAX_RETRIES,
    ARQ_NACK_MAX_PER_SESSION,
    ARQ_NACK_MIN_INTERVAL_MS,
    ARQ_RX_NACK_IDLE_MS,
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
#  Gap-NACK payload codec (card #72)
# =====================================================================
#
# A gap NACK names the exact seqs the receiver is still missing, so the
# sender can retransmit all of them in one pass instead of paying one RTO
# per hole.  Payload wire format (fits easily in PAYLOAD_MAX_SIZE):
#
#     b"G" [count:1] [seq:2 BE] × count
#
# The legacy window-violation NACK (payload b"OOO", seq=expected) is left
# untouched; _parse_gap_nack simply returns [] for it, so an old peer keeps
# the old behaviour.

_NACK_GAP_TAG = b"G"
_NACK_MAX_SEQS = 60  # 1 + 1 + 60*2 = 122 B ≤ PAYLOAD_MAX_SIZE (162)


def encode_gap_nack(missing: list[int]) -> bytes:
    """Encode a list of missing seqs as a gap-NACK payload (capped, deduped)."""
    seen: list[int] = []
    for s in missing:
        s &= 0xFFFF
        if s not in seen:
            seen.append(s)
        if len(seen) >= _NACK_MAX_SEQS:
            break
    return _NACK_GAP_TAG + struct.pack("B", len(seen)) + b"".join(
        struct.pack(">H", s) for s in seen
    )


def parse_gap_nack(payload: bytes) -> list[int]:
    """Parse a gap-NACK payload into a list of seqs; [] if not a gap NACK.

    Hardened: a malformed/truncated/legacy payload yields an empty list rather
    than raising, so a corrupt NACK can never crash the sender or inject
    arbitrary retransmissions beyond what the bytes literally encode.
    """
    if len(payload) < 2 or payload[:1] != _NACK_GAP_TAG:
        return []
    count = payload[1]
    body = payload[2:]
    if len(body) < count * 2:
        return []  # truncated — ignore rather than guess
    out: list[int] = []
    for i in range(count):
        out.append(struct.unpack(">H", body[i * 2 : i * 2 + 2])[0])
    return out


# META-ACK payload (card #73 resume): b"META-ACK" alone means "start at chunk
# 0"; b"META-ACK" + seq:2 BE means "I already hold chunks [0, seq) of this
# exact compressed stream — resume there".
META_ACK = b"META-ACK"


def meta_ack_payload(resume_from: int = 0) -> bytes:
    return META_ACK + (struct.pack(">H", resume_from) if resume_from else b"")


def parse_meta_ack(payload: bytes) -> Optional[int]:
    """Resume seq carried by a META-ACK, or None if *payload* is not one."""
    if payload == META_ACK:
        return 0
    if len(payload) == len(META_ACK) + 2 and payload.startswith(META_ACK):
        return struct.unpack(">H", payload[-2:])[0]
    return None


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


_SID_BINARY = 0x80  # session_len flag: the ID is raw bytes, not UTF-8 text


@dataclass
class ARQFrame:
    """Lightweight ARQ frame with sequence number and optional session ID.

    Wire format (all big-endian)::

        [type:1][seq:2][session_len:1][session_id:N][payload_len:2][payload:M]

    Minimum header size = 6 bytes (no session ID).

    ``session_len`` bit 7 (``_SID_BINARY``, 0x80) says the ID travels as raw
    bytes instead of UTF-8 text.  The canonical ID is 16 lowercase hex
    characters (SESSION_ID_BYTES = 8 random bytes), so sending its 8 binary
    bytes saves 8 B of every frame — ACKs included — payload room the RS
    block gets back (card #69).  Any other string (tests, foreign
    peers) still goes as text, unchanged.
    """

    frame_type: FrameType
    seq: int
    payload: bytes
    session_id: str = ""

    def to_bytes(self) -> bytes:
        """Serialise the ARQ frame to bytes."""
        sid = self.session_id
        try:
            # Only when the round trip is lossless (lowercase, even-length hex);
            # the empty ID stays the plain 0 byte it always was.
            sid_bytes, flag = bytes.fromhex(sid), _SID_BINARY
            if not sid or sid_bytes.hex() != sid:
                raise ValueError
        except ValueError:
            sid_bytes, flag = sid.encode("utf-8"), 0
        if len(sid_bytes) >= _SID_BINARY:
            raise TransportError(f"session id too long for the ARQ header: {len(sid_bytes)} B")
        header = struct.pack(
            ">B H B H",
            self.frame_type,
            self.seq & 0xFFFF,
            flag | len(sid_bytes),
            len(self.payload),
        )
        return header + sid_bytes + self.payload

    @classmethod
    def from_bytes(cls, data: bytes) -> "ARQFrame":
        """Deserialise an ARQ frame from bytes."""
        if len(data) < 6:
            raise TransportError(f"ARQ frame too short: {len(data)} bytes")
        frame_type, seq, sid_len, payload_len = struct.unpack(">B H B H", data[:6])
        binary = bool(sid_len & _SID_BINARY)
        sid_len &= ~_SID_BINARY
        offset = 6
        raw_sid = data[offset : offset + sid_len]
        sid = (raw_sid.hex() if binary else raw_sid.decode("utf-8")) if sid_len else ""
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
        Maximum number of unacknowledged frames (default 16, ARQ_WINDOW_SIZE).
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
        ack_every: int = ARQ_ACK_EVERY,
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
        # Block ACK: the receiver answers once per ack_every frames (and at the
        # last frame, on a repair, or when the sender goes quiet), and the
        # sender transmits a whole block before listening.  Per-frame ACK on a
        # half-duplex link paid a full turnaround for every 162 B — the
        # dominant cost once host<->Pico framing got fast (40 kbps ceiling).
        # 1 = the old per-frame behaviour.
        self.ack_every = max(1, min(ack_every, window_size))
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
        self._recv_started_at = 0.0   # RX data-phase clock (see rx_data_seconds)
        self._recv_finished_at = 0.0
        self.start_seq = 0  # resumed chunks of the current transfer

        # Sender state
        self._send_base = 0  # Oldest unacknowledged seq
        self._next_seq = 0  # Next seq to send
        self._outstanding: dict[
            int, tuple[ARQFrame, int, float]
        ] = {}  # seq → (frame, retries, sent_at)
        self._acked: set[int] = set()
        self._send_done = asyncio.Event()
        self._error: Optional[Exception] = None
        # Seqs the receiver explicitly asked for via a gap NACK (card #72).
        # _retransmit_expired serves these first — fresher, more specific
        # information than the sender's own local RTO timer.
        self._nack_requested: set[int] = set()

        # Receiver state
        self._recv_expected = 0  # Next expected in-order seq
        self._recv_buffer: dict[int, ARQFrame] = {}  # out-of-order buffer
        self._recv_done = asyncio.Event()
        self._total_frames = -1  # Set when FILE_END received
        # Chunk sink (card #73): when a sink is active, accepted DATA payloads
        # are written out by seq offset instead of held in _recv_buffer, so RX
        # RAM is bounded by the window, not the file size.  The bitmap records
        # which seqs were accepted (one bit per seq) for partial preservation.
        self._on_chunk: Optional[Callable[[int, bytes], None]] = None
        self._recv_block_map = bytearray()  # bit seq set ⇒ chunk accepted
        self._recv_count = 0                # set bits in the map (O(1) progress)
        self._recv_max_seq = -1             # highest accepted seq (for .part len)
        # Reactive gap-NACK state (card #72)
        self._rx_nack_idle = ARQ_RX_NACK_IDLE_MS / 1000.0
        self._rx_nack_min_interval = ARQ_NACK_MIN_INTERVAL_MS / 1000.0
        self._rx_nack_budget = ARQ_NACK_MAX_PER_SESSION
        self._last_contiguity_advance = 0.0  # monotonic time of last _recv_expected change
        self._last_nack_sent = 0.0
        self._reset_block_ack()

        # Metrics
        self.frames_sent: int = 0
        self.frames_acked: int = 0
        self.frames_retransmitted: int = 0
        self.nacks_sent: int = 0      # gap NACKs this RX emitted (card #72)
        self.nacks_received: int = 0  # gap NACKs this TX acted on (card #72)
        # Frames dropped because they carried another session's id (card #71).
        # Non-zero means another pair is talking on our frequency.
        self.frames_foreign_dropped: int = 0
        self._foreign_logged = False

        # Session state machine
        self._session_state = SessionState.IDLE
        self._file_end_seq = 0  # seq of FILE_END / FILE_ACK (BUG-38)
        self._rx_session_id = ""  # last accepted RX session_id (BUG-38)
        self._file_end_session_id = ""  # session of the accepted FILE_END

    def _reset_block_ack(self) -> None:
        self._ack_pending: Optional[tuple] = None  # (seq, session_id) owed an ACK
        self._ack_pending_due = 0.0
        self._rx_highest = -1         # highest DATA seq accepted this session
        self._last_data_at: Optional[float] = None
        self._rx_gap_ewma = 0.05      # mean gap between DATA frames (s)

    def reset_session(self) -> None:
        """Session boundary hook (card #71): drop every piece of per-session state.

        Called at the start of :meth:`send` and :meth:`receive`, so an instance
        reused across transfers can never hand one session's buffered chunks,
        outstanding frames, FILE_END id or counters to the next.
        """
        self._send_base = 0
        self._next_seq = 0
        self._outstanding.clear()
        self._acked.clear()
        self._nack_requested.clear()
        self._send_done.clear()
        self._error = None
        self._recv_expected = 0
        self._recv_buffer.clear()
        self._recv_done.clear()
        self._total_frames = -1
        self._on_chunk = None
        self._recv_block_map = bytearray()
        self._recv_count = 0
        self._recv_max_seq = -1
        self._rx_nack_budget = ARQ_NACK_MAX_PER_SESSION
        self._last_contiguity_advance = time.monotonic()
        self._last_nack_sent = 0.0
        self._reset_block_ack()
        self.frames_sent = 0
        self.frames_acked = 0
        self.frames_retransmitted = 0
        self.nacks_sent = 0
        self.nacks_received = 0
        self.frames_foreign_dropped = 0
        self._foreign_logged = False
        self._session_state = SessionState.IDLE
        self._file_end_seq = 0
        self._rx_session_id = ""
        self._file_end_session_id = ""
        # RX data-phase wall clock.  receive_file() spans far more than the
        # transfer: the idle wait for SYN/FILE_META before it, the SHA-256 pass
        # and the post-transfer FILE_END linger after it.  Rates derived from
        # the whole session under-reported the link badly (measured: 4.6 kbps
        # here against 31 kbps on the sender for the same 4 KB).  The TX side
        # already timestamps its data phase this way (_send_started_at).
        self._recv_started_at = 0.0
        self._recv_finished_at = 0.0

    def _drop_foreign(self, frame: "ARQFrame", where: str) -> None:
        """Count a frame from another session; INFO once per session, then DEBUG."""
        self.frames_foreign_dropped += 1
        if not self._foreign_logged:
            self._foreign_logged = True
            logger.info(
                "Foreign session %s… on the channel (%s seq=%d dropped %s) — "
                "another pair shares this frequency",
                frame.session_id[:16], frame.frame_type.name, frame.seq, where,
            )
        else:
            logger.debug("Dropping %s seq=%d from foreign session (%s)",
                         frame.frame_type.name, frame.seq, where)

    # ── Sender ────────────────────────────────────────────────────────

    @property
    def session_state(self) -> SessionState:
        """Current transfer session state."""
        return self._session_state

    async def send(self, payload_list: list[bytes], session_id: str = "",
                   start_seq: int = 0) -> None:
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

        *start_seq* resumes an interrupted transfer: chunks below it are
        already on the receiver (it said so in its META-ACK) and are treated
        as acknowledged; seq numbers stay absolute.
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
        self.reset_session()
        self._total_frames = total
        start_seq = max(0, min(start_seq, total))
        self._send_base = self._next_seq = start_seq
        self.frames_acked = start_seq
        # Chunks the receiver already held (resume).  They count toward
        # progress but were not sent this session — rates must exclude them.
        self.start_seq = start_seq
        self._session_state = SessionState.TX_DATA
        self._send_started_at = time.monotonic()

        if total > start_seq:
            # Launch sender and ACK listener tasks
            send_task = asyncio.create_task(self._sender_loop(payload_list, session_id))
            ack_task = asyncio.create_task(self._ack_listener(total, session_id))

            try:
                # Wait for completion *or* for either task to die.  An exception
                # inside a task (e.g. a CMD_TX error raised from
                # _retransmit_expired) used to kill it silently: _send_done was
                # never set, and since the session timeout lives in the dead
                # listener, send() hung forever with nothing logged — observed
                # on hardware as "the transmission dies after 2-3 min".
                done_wait = asyncio.create_task(self._send_done.wait())
                pending = {done_wait, send_task, ack_task}
                try:
                    while done_wait in pending:
                        finished, pending = await asyncio.wait(
                            pending, return_when=asyncio.FIRST_COMPLETED)
                        for task in finished & {send_task, ack_task}:
                            exc = None if task.cancelled() else task.exception()
                            if exc is not None and self._error is None:
                                logger.error("ARQ %s task failed: %s",
                                             "sender" if task is send_task else "ACK listener", exc)
                                self._error = (exc if isinstance(exc, TransportError)
                                               else TransportError(f"ARQ task failed: {exc}"))
                            if exc is not None or task is ack_task:
                                self._send_done.set()  # listener gone: nothing can finish
                finally:
                    done_wait.cancel()
                if self._error is not None:
                    raise self._error
            finally:
                send_task.cancel()
                ack_task.cancel()
                # Their exceptions were already turned into self._error above;
                # re-raising them here would mask it with a bare RuntimeError.
                await asyncio.gather(send_task, ack_task, return_exceptions=True)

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
            # Wait until window has room (and, in block mode, until the block
            # just sent has been answered).
            while self._sender_blocked():
                await asyncio.sleep(0.002)

            seq = self._next_seq
            frame = ARQFrame(
                frame_type=FrameType.DATA,
                seq=seq,
                payload=payloads[seq],
                session_id=session_id,
            )
            # Advance *before* the TX await: the frame is in flight from here.
            # Advancing after it let the ACK listener, during the first frame
            # of a block, see "boundary + outstanding" and take the radio for a
            # whole RX window (~120 ms per block measured on hardware).
            self._next_seq += 1
            await self._transmit_frame(frame)

    def _sender_blocked(self) -> bool:
        """True while the sender must hold its next frame.

        Window full, or (block mode) a block boundary reached with frames of
        the block still unacknowledged: the receiver answers at the boundary,
        and on a half-duplex link transmitting then would collide with it.
        """
        if self._next_seq - self._send_base >= self.window_size:
            return True
        return (self.ack_every > 1 and bool(self._outstanding)
                and self._next_seq % self.ack_every == 0)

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
                    self._drop_foreign(ack, "awaiting FILE_ACK")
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
                # Half-duplex: while this node listens it cannot transmit, and
                # the radio is one command at a time.  An idle listener used to
                # sit in a full 2×ack_timeout RX window (4 s at start) whenever
                # it won the radio before the sender — with nothing in flight,
                # or with the next frame ready to go — stalling the transfer
                # for that whole window: "fast for ~8 frames, then stops".
                if not self._outstanding:
                    await asyncio.sleep(0.005)  # nothing to hear: leave the radio to the sender
                    continue
                # UART slack: firmware RX runs for ack_timeout*2; host must not
                # cancel the serial worker earlier (see receive() comment).
                fw_s = self.ack_timeout * 2
                if (self.ack_every > 1 and self._next_seq < total_frames
                        and not self._sender_blocked()):
                    # Mid-block: the receiver will not answer until the block
                    # ends, and listening now would only steal the radio from
                    # the next frame.  Leave it to the sender.
                    await asyncio.sleep(0.002)
                    continue
                if self._next_seq < total_frames and self._next_seq - self._send_base < self.window_size:
                    # The sender has a frame ready: listen just long enough for
                    # the ACK of the last one, then give it the radio.  A lost
                    # ACK is recovered by the cumulative mark of a later one.
                    # (capped: before the first RTT sample SRTT is the 2 s seed)
                    fw_s = min(fw_s, max(0.1, 2 * self._rtt_estimate), 0.5)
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
                    self._drop_foreign(ack, "in ACK listener")
                    continue
                if ack.frame_type in (FrameType.ACK, FrameType.FILE_ACK):
                    self._handle_ack(ack.seq, ack.payload)
                    # The channel just went quiet for us: next pending repair.
                    await self._serve_nack_requested()
                    if self._error is not None:
                        return
                elif ack.frame_type == FrameType.NACK:
                    await self._handle_nack(ack.seq, ack.payload)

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

    async def _handle_nack(self, nack_seq: int, payload: bytes = b"") -> None:
        """Process a received NACK — retransmit immediately (BUG-26, card #72).

        Two payload shapes are honoured:

        * **Gap NACK** (card #72): ``payload`` decodes to an explicit list of
          missing seqs.  Every listed seq still outstanding goes into
          ``_nack_requested``; the lowest is retransmitted now and the rest are
          served one per incoming ACK (:meth:`_serve_nack_requested`), ahead of
          any RTO pick.  K losses cost K round trips, not K RTOs — and the
          repair is *not* sent as a back-to-back burst: on this half-duplex
          link a burst collides with the receiver's own ACKs, the exact §2.6
          livelock (measured in loopback half-duplex: bursting lost every
          other repaired frame).
        * **Legacy NACK** (``b"OOO"`` / empty): falls back to retransmitting the
          single ``nack_seq`` from the header, preserving old-peer behaviour.

        Parsing is hardened by :func:`parse_gap_nack`: a malformed, truncated or
        out-of-window payload yields no retransmissions and never raises, so a
        corrupt NACK cannot inject arbitrary traffic or crash the sender.
        """
        gaps = parse_gap_nack(payload)
        if gaps:
            self.nacks_received += 1
            # Only act on seqs we are actually still waiting to have ACKed —
            # ignore anything outside _outstanding (dup, already-acked, bogus).
            self._nack_requested.update(s for s in gaps if s in self._outstanding)
            await self._serve_nack_requested()
            return
        # Legacy single-seq NACK
        await self._retransmit_one(nack_seq)
        if self._error is not None:
            self._send_done.set()

    async def _retransmit_one(self, seq: int) -> None:
        """Retransmit a single outstanding frame now, honouring max_retries."""
        if seq not in self._outstanding:
            self._nack_requested.discard(seq)
            return
        frame, retries, _ = self._outstanding[seq]
        if retries >= self.max_retries:
            self._error = ARQMaxRetriesError(
                f"Frame seq={seq} exceeded max retries ({self.max_retries})"
            )
            return
        self._outstanding[seq] = (frame, retries + 1, time.monotonic())
        self.frames_sent += 1
        self.frames_retransmitted += 1
        self._nack_requested.discard(seq)
        logger.info("NACK/retransmit seq=%d (attempt %d)", seq, retries + 1)
        await self._send_frame_bytes(frame.to_bytes())

    async def _serve_nack_requested(self) -> bool:
        """Retransmit the lowest NACK-requested seq still outstanding, if any.

        One frame per call, so repairs are clocked by the receiver's ACKs
        instead of bursting into them.  Returns True if something was sent.
        """
        self._nack_requested &= set(self._outstanding)
        if not self._nack_requested:
            return False
        await self._retransmit_one(min(self._nack_requested))
        if self._error is not None:
            self._send_done.set()
        return True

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
        # Card #72: a frame the receiver explicitly NACKed is fresher, more
        # specific information than our local RTO timer — serve it first.
        if await self._serve_nack_requested():
            return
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
            logger.info("Retransmit seq=%d (attempt %d/%d, RTO %.2fs)",
                        seq, retries + 1, self.max_retries, self.ack_timeout)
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
        *,
        session_id: str,
        expected_total: int = -1,
        defer_file_ack: bool = False,
        on_chunk: Optional[Callable[[int, bytes], None]] = None,
        start_seq: int = 0,
    ) -> list[bytes]:
        """Receive frames using selective-repeat ARQ.

        Parameters
        ----------
        session_id : str
            Active session to accept frames for (BUG-23).  **Required and
            non-empty** (card #71): frames carrying any other id are dropped
            before they touch the buffer, generate an ACK or count as progress,
            and are tallied in ``frames_foreign_dropped``.  There is no
            "accept any session" mode — it used to be the default (``""``) and
            was a configuration trap.  Every real caller already knows the id:
            duplex RX adopts it from the SYN, simplex RX from FILE_META, both
            before the data phase starts.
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
        on_chunk : callable, optional
            ``on_chunk(seq, payload)`` — when given (card #73), each accepted
            DATA/FILE_DATA payload is handed to this sink the instant it is
            accepted (even out of order) instead of being retained for the
            ``list[bytes]`` return.  RX memory is then bounded by the window,
            not the file size, and the sink (e.g. ``seek(seq*chunk)/write``)
            keeps a crash-preservable partial on disk.  With a sink the return
            value is an empty list — the data lives wherever the sink put it.

        Returns in-order payloads as a list (empty when *on_chunk* is given).
        """
        if not session_id:
            raise ValueError("receive() needs the bound session_id (card #71)")
        if start_seq and on_chunk is None:
            raise ValueError("resuming (start_seq > 0) needs the on_chunk sink")
        self.reset_session()
        self._on_chunk = on_chunk
        self._recv_started_at = time.monotonic()
        self.start_seq = start_seq  # see send(): excluded from rates
        # Resume: chunks below start_seq are already in the sink's .part.
        for seq in range(start_seq):
            self._mark_received(seq)
        self._recv_expected = start_seq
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
        completed_without_end = False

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
                completed_without_end = True
                break
            if time.monotonic() - last_progress > progress_budget:
                raise TransportError(
                    f"Receiver saw no progress for {progress_budget:.0f}s — "
                    f"sender may have died"
                )
            # Reactive gap NACK (card #72): if contiguity has not advanced for
            # rx_nack_idle AND we are holding frames ahead of a hole, ask the
            # sender for exactly the missing seqs — once per min-interval, up to
            # the per-session budget.  The timer keys off _last_contiguity_advance
            # (a change of _recv_expected), never off frame arrival, so a stream
            # of buffered in-window frames that never fills the hole cannot keep
            # resetting it (the invariant the card calls out).
            await self._maybe_send_gap_nack(session_id)
            if self._ack_pending is not None and time.monotonic() >= self._ack_pending_due:
                await self._flush_deferred_ack()
            try:
                # Do NOT wrap with wait_for(timeout=timeout_per_frame): that
                # cancels the UART worker while the Pico is still in CMD_RX,
                # releases the serial lock, and the next RX gets
                # "No response for cmd=0x3" on both TX (ACK listen) and RX.
                # Card #72: while a gap NACK is pending, listen only until it is
                # due — otherwise the idle timer has the resolution of one full
                # timeout_per_frame (10 s in production), not ARQ_RX_NACK_IDLE_MS.
                wait_s = timeout_per_frame
                due = self._gap_nack_due()
                if due is not None:
                    wait_s = min(wait_s, max(0.05, due - time.monotonic()))
                if self._ack_pending is not None:
                    wait_s = min(wait_s, max(0.005, self._ack_pending_due - time.monotonic()))
                raw = await self._recv_async(int(wait_s * 1000))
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
            if frame.session_id != session_id:
                self._drop_foreign(frame, "in RX data loop")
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
                        payload=meta_ack_payload(start_seq),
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
        # The data phase ends here: everything below (this linger, the
        # caller's SHA-256 pass, FILE_ACK) is housekeeping, not air time, and
        # must not be billed to the link rate.
        self._recv_finished_at = time.monotonic()
        if completed_without_end and expected_total > 0:
            # The ACK for the frame that completed the file (often a gap-NACK
            # repair, card #72) is the only one carrying the full cumulative
            # mark.  If it is lost the sender waits a full adaptive RTO — which
            # can outlast our linger — and dies on max retries with every byte
            # already here (measured on SharedMedium).  Repeat it once, after a
            # half-duplex turnaround so it does not collide with the sender.
            await asyncio.sleep(self.FILE_ACK_TURNAROUND_S)
            await self._send_frame_bytes(ARQFrame(
                frame_type=FrameType.ACK, seq=(expected_total - 1) & 0xFFFF,
                payload=self._ack_payload(), session_id=session_id,
            ).to_bytes())
        if not defer_file_ack:
            await self._answer_file_end_retries(session_id)

        # Assemble in-order payloads.  With a sink the data was already
        # streamed out by seq (card #73) — nothing is retained in RAM, so the
        # return is empty and the caller reads from wherever the sink wrote.
        if self._on_chunk is not None:
            return []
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
        sid = session_id or self._file_end_session_id or self._rx_session_id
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
                self._drop_foreign(frame, "in FILE_END linger")
                continue
            if frame.frame_type in (FrameType.DATA, FrameType.FILE_DATA):
                # The sender lost our ACK for a late frame (typically the one a
                # gap NACK just repaired) and is retransmitting it.  Re-ACK it,
                # with the cumulative mark, or it never reaches FILE_END while
                # we are still listening.
                await self._send_frame_bytes(
                    ARQFrame(
                        frame_type=FrameType.ACK,
                        seq=frame.seq,
                        payload=self._ack_payload(),
                        session_id=frame.session_id,
                    ).to_bytes()
                )
                deadline = time.monotonic() + grace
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

    def _mark_received(self, seq: int) -> None:
        """Record *seq* as accepted in the block map (one bit per seq)."""
        byte_i, bit_i = seq >> 3, seq & 7
        if byte_i >= len(self._recv_block_map):
            self._recv_block_map.extend(b"\x00" * (byte_i + 1 - len(self._recv_block_map)))
        if not self._recv_block_map[byte_i] & (1 << bit_i):
            self._recv_block_map[byte_i] |= 1 << bit_i
            self._recv_count += 1
        if seq > self._recv_max_seq:
            self._recv_max_seq = seq

    def _is_received(self, seq: int) -> bool:
        """True if *seq* has been accepted (works for both buffer and sink paths)."""
        if self._on_chunk is not None:
            byte_i, bit_i = seq >> 3, seq & 7
            return byte_i < len(self._recv_block_map) and bool(
                self._recv_block_map[byte_i] & (1 << bit_i)
            )
        return seq in self._recv_buffer

    def received_block_map(self) -> bytearray:
        """Return a copy of the received-chunk bitmap (card #73).

        Bit *seq* is set when that chunk has been accepted.  Lets a caller
        enumerate exactly which chunks a crash-interrupted ``.part`` contains.
        """
        return bytearray(self._recv_block_map)

    async def _process_received_frame(self, frame: ARQFrame, timeout: float) -> None:
        """Process a received DATA/FILE_DATA frame, send ACK.

        With a chunk sink active (card #73) the payload is written out
        immediately by seq — even out of order — and only a bitmap bit is kept,
        so receiver RAM stays bounded by the window regardless of file size.
        Without a sink the frame is buffered for the in-order ``list[bytes]``
        return, exactly as before.
        """
        # Record acceptance *before* acknowledging: the ACK reports how far we
        # have got, so it has to account for this frame.  (It also means we
        # never acknowledge a frame we have not stored/written.)
        if self._on_chunk is not None:
            self._mark_received(frame.seq)
            self._report_progress(self._recv_count, self._total_frames)
            try:
                self._on_chunk(frame.seq, frame.payload)
            except Exception as exc:  # noqa: BLE001
                # A sink write failure is a real data-loss risk, unlike a UI
                # callback — surface it so the transfer fails loudly rather
                # than silently ACKing a chunk that never reached disk.
                raise TransportError(f"chunk sink failed at seq={frame.seq}: {exc}") from exc
        else:
            self._recv_buffer[frame.seq] = frame
            self._report_progress(len(self._recv_buffer), self._total_frames)
        logger.debug("RX seq=%d (expected=%d)", frame.seq, self._recv_expected)

        # Advance expected counter past any contiguous accepted frames
        advanced = False
        while self._is_received(self._recv_expected):
            self._recv_expected += 1
            advanced = True
        if advanced:
            # Contiguity moved — reset the gap-NACK idle timer (card #72).
            self._last_contiguity_advance = time.monotonic()

        # Block ACK: answer now only where the sender is known to be listening.
        now = time.monotonic()
        if self._last_data_at is not None and now - self._last_data_at < 1.0:
            self._rx_gap_ewma += 0.25 * ((now - self._last_data_at) - self._rx_gap_ewma)
        self._last_data_at = now
        repair = frame.seq < self._rx_highest  # fills a hole behind newer frames
        self._rx_highest = max(self._rx_highest, frame.seq)
        block_end = (frame.seq + 1) % self.ack_every == 0
        last = 0 <= self._total_frames - 1 <= frame.seq
        if self.ack_every <= 1 or block_end or last or repair:
            self._ack_pending = None
            await self._send_ack(frame.seq, frame.session_id)
            if self.ack_every > 1 and block_end and not repair and self._missing_seqs():
                # Holes in the block: say which, right away, while the sender
                # is listening — instead of waiting out its RTO.
                await self._send_gap_nack(frame.session_id)
        else:
            # Mid-block: the sender is still transmitting.  Owe the ACK; it goes
            # out at the block end, or when the stream pauses for longer than a
            # few frame gaps (the block-end frame itself was lost).
            self._ack_pending = (frame.seq, frame.session_id)
            self._ack_pending_due = now + max(0.05, 3 * self._rx_gap_ewma)

    async def _send_ack(self, seq: int, session_id: str) -> None:
        ack = ARQFrame(
            frame_type=FrameType.ACK,
            seq=seq,
            payload=self._ack_payload(),
            session_id=session_id,
        )
        if inspect.iscoroutinefunction(self._send):
            await self._send(ack.to_bytes())
        else:
            self._send(ack.to_bytes())

    async def _flush_deferred_ack(self) -> None:
        """Send the ACK owed since mid-block (the stream paused)."""
        seq, sid = self._ack_pending
        self._ack_pending = None
        await self._send_ack(seq, sid)
        if self._missing_seqs():
            await self._send_gap_nack(sid)

    def _missing_seqs(self) -> list[int]:
        """Seqs the receiver is missing below its highest accepted seq.

        A hole is any seq in ``[_recv_expected, highest_accepted)`` that has
        not been accepted.  Only reported when something *ahead* of the hole
        has arrived — otherwise the sender simply has not sent that far yet and
        a NACK would be noise.  Works for both the buffer and the sink path.
        """
        if self._on_chunk is not None:
            highest = self._recv_max_seq
        else:
            highest = max(self._recv_buffer) if self._recv_buffer else -1
        if highest < self._recv_expected:
            return []
        return [s for s in range(self._recv_expected, highest) if not self._is_received(s)]

    def _gap_nack_due(self) -> Optional[float]:
        """Monotonic time the next gap NACK may fire, or None if none is pending."""
        if self._rx_nack_budget <= 0 or not self._missing_seqs():
            return None
        return max(self._last_contiguity_advance + self._rx_nack_idle,
                   self._last_nack_sent + self._rx_nack_min_interval)

    async def _maybe_send_gap_nack(self, session_id: str) -> None:
        """Emit a gap NACK if contiguity has stalled past the idle timeout.

        Rate-limited (``_rx_nack_min_interval``) and bounded per session
        (``_rx_nack_budget``) so the reactive NACK can never become the very
        half-duplex NACK storm it exists to prevent — once the budget is spent
        the receiver falls back on the existing no-progress budget.
        """
        now = time.monotonic()
        due = self._gap_nack_due()
        if due is None or now < due:
            return
        await self._send_gap_nack(session_id)

    async def _send_gap_nack(self, session_id: str) -> None:
        """Emit one gap NACK listing the missing seqs (budget-bounded)."""
        missing = self._missing_seqs()
        if not missing or self._rx_nack_budget <= 0:
            return
        now = time.monotonic()
        nack = ARQFrame(
            frame_type=FrameType.NACK,
            seq=self._recv_expected,
            payload=encode_gap_nack(missing),
            session_id=session_id or self._rx_session_id,
        )
        await self._send_frame_bytes(nack.to_bytes())
        # Jitter the next slot (interval × 1..1.5): two pairs sharing the
        # frequency otherwise NACK in lockstep, their senders repair in lockstep
        # and collide on every attempt until max retries (measured on
        # SharedMedium) — the NACK twin of the BUG-23 RTO backoff.
        self._last_nack_sent = now + random.uniform(0, 0.5) * self._rx_nack_min_interval
        self._rx_nack_budget -= 1
        self.nacks_sent += 1
        logger.info(
            "RX gap NACK: missing %s (budget left %d)",
            missing[:8], self._rx_nack_budget,
        )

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
            "nacks_sent": self.nacks_sent,
            "nacks_received": self.nacks_received,
            "frames_foreign_dropped": self.frames_foreign_dropped,
            "window_size": self.window_size,
            "send_base": self._send_base,
            "next_seq": self._next_seq,
            "session_state": self._session_state.name,
            "rtt_estimate_s": round(self._rtt_estimate, 4),
            "adaptive_timeout_s": round(self.ack_timeout, 4),
            "rx_data_seconds": self.rx_data_seconds,
        }

    @property
    def rx_data_seconds(self) -> float:
        """Wall time the RX data phase took, or 0.0 if it never ran.

        Excludes the idle wait for SYN/FILE_META and the post-transfer FILE_END
        linger, so a rate divided by it is comparable to the sender's, which
        times its side with ``_send_started_at``.
        """
        if not self._recv_started_at:
            return 0.0
        end = self._recv_finished_at or time.monotonic()
        return max(end - self._recv_started_at, 0.0)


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
        No padding to an exact RS block size is needed: the shortened RS
        codeword simply ends at the actual data length, and the interleaver
        adds no header and no padding (BUG-01 removed the old orig_len
        header; BUG-39 documents the intra-codeword permutation).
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
    chunks = fc.fragment(data)  # default max_payload = PAYLOAD_MAX_SIZE (162)
    assert len(chunks) == 4  # 162 + 162 + 162 + 14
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
        received = await receiver.receive(timeout_per_frame=5.0, session_id="test-session")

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
