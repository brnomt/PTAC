#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PTAC — Protocolo de Transmisión de Archivos Críticos
=====================================================
Main CLI entry point for the PTAC protocol stack.

Usage:
    python main.py send <file> [options]
    python main.py receive [options]
    python main.py status [options]
    python main.py config --generate [path]
    python main.py test [options]
    python main.py info

Hardware: Pi Zero 2W + Pi Pico RP2040 + CC1101 @ 433.95 MHz
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac as hmac_module
import json
import logging
import os
import socket
import sys
import time
from typing import Callable, Optional

# ── Ensure project root is on sys.path ──────────────────────────────────────
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ptac import __version__
from ptac import config as cfg
from ptac.config import (
    ErrorCode,
    FrameType,
    RxQualityStats,
    SessionInfo,
    TransferMetrics,
    generate_default_config,
    load_config,
    resolve_hmac_key,
)
from ptac.exceptions import (
    ARQMaxRetriesError,
    ARQTimeoutError,
    CompressionError,
    FECDecodeError,
    IntegrityError,
    LinkError,
    MetadataError,
    PTACError,
    RadioTimeoutError,
    TransportError,
)

logger = logging.getLogger("ptac")


# ═══════════════════════════════════════════════════════════════════════════════
#  Logging Setup
# ═══════════════════════════════════════════════════════════════════════════════

def setup_logging(level: str = "INFO", log_file: str = "", fmt: str = "") -> None:
    """Configure logging for the PTAC stack."""
    if not fmt:
        fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        os.makedirs(os.path.dirname(log_file) or ".", exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format=fmt,
        handlers=handlers,
    )


# Staging keys (card #73) currently being written by a receive in this process:
# two concurrent transfers of the same stream must not share one .part.
_ACTIVE_STAGING: set = set()


# ═══════════════════════════════════════════════════════════════════════════════
#  HMAC-SHA256/64 (optional authentication without encryption)
# ═══════════════════════════════════════════════════════════════════════════════

def compute_hmac(data: bytes, key: bytes) -> bytes:
    """Compute HMAC-SHA256 truncated to 64 bits (8 bytes).

    Authenticates the sender without encrypting content.
    Compliant with Ley 18.168 (no cifrado).
    """
    full_hmac = hmac_module.new(key, data, hashlib.sha256).digest()
    return full_hmac[:8]  # Truncate to 64 bits


def verify_hmac(data, tag: bytes, key: bytes) -> bool:
    """Verify an HMAC-SHA256/64 tag. Returns True on match.

    ``data`` is the authenticated bytes, or an ``hmac.HMAC`` already fed with
    them (the RX streams the file through it; ``key`` is then unused).
    """
    if isinstance(data, hmac_module.HMAC):
        expected = data.digest()[:8]
    else:
        expected = compute_hmac(data, key)
    return hmac_module.compare_digest(expected, tag)


# ═══════════════════════════════════════════════════════════════════════════════
#  Compression Wrapper (supports "lz4" and "none")
# ═══════════════════════════════════════════════════════════════════════════════

def compress_data(data: bytes, algo: str = "lz4") -> bytes:
    """Compress data using the configured algorithm."""
    if algo == "none":
        return data
    from ptac.app.file_transfer import compress
    return compress(data)


def decompress_data(data: bytes, algo: str = "lz4") -> bytes:
    """Decompress data using the configured algorithm."""
    if algo == "none":
        return data
    from ptac.app.file_transfer import decompress
    return decompress(data)


# ═══════════════════════════════════════════════════════════════════════════════
#  Radio Factory
# ═══════════════════════════════════════════════════════════════════════════════

def create_radio(
    use_loopback: bool = False,
    port: str = "auto",
    baudrate: Optional[int] = None,
    loopback_role: str = "pair",
    loopback_port: int = 17012,
):
    """Create the appropriate radio instance.

    Parameters
    ----------
    use_loopback : bool
        If True, use software loopback instead of real hardware.
    port : str
        Serial port for hardware radio (auto-detect if 'auto').
    baudrate : int
        UART baudrate for hardware radio.
    loopback_role : str
        - ``"pair"`` — in-process LoopbackRadio pair (for ``test`` subcommand).
        - ``"server"`` — TCP server, binds and waits for client (RX).
        - ``"client"`` — TCP client, connects to server (TX).
    loopback_port : int
        TCP port for inter-process loopback (default 17012).

    Returns
    -------
    (radio, radio_b_or_None) : tuple
        For in-process pair mode both radios are returned.
        For TCP/hardware mode only the first radio is returned; second is None.
    """
    if use_loopback:
        if loopback_role in ("server", "client"):
            from ptac.radio.loopback import TCPLoopbackRadio
            radio = TCPLoopbackRadio(
                port=loopback_port,
                server=(loopback_role == "server"),
                error_rate=0.0,
                name=f"Node-{'RX' if loopback_role == 'server' else 'TX'}",
            )
            return radio, None
        else:
            from ptac.radio.loopback import create_loopback_pair
            radio_a, radio_b = create_loopback_pair(error_rate=0.0)
            return radio_a, radio_b
    else:
        from ptac.radio.cc1101 import PicoCC1101Radio, detect_pico_port
        if port == "auto":
            port = detect_pico_port()
            logger.info("Auto-detected Pico port: %s", port)
        radio = PicoCC1101Radio(
            port=port,
            baudrate=baudrate if baudrate is not None else cfg.PICO_UART_BAUDRATE,
        )
        return radio, None


# ═══════════════════════════════════════════════════════════════════════════════
#  PTAC Node — Full Protocol Orchestrator
# ═══════════════════════════════════════════════════════════════════════════════

class PTACNode:
    """Full PTAC protocol node orchestrating all 4 layers.

    Coordinates:
      - Physical: CC1101 radio (or LoopbackRadio)
      - Link: shortened RS(240,178) + CRC-16 in-block + Interleaving
      - Transport: Selective-Repeat ARQ + Flow Control (adaptive EWMA timeout)
      - Application: LZ4 + SHA-256 (full 64-hex) + FileMetadata v1.1
      - Persistence: SQLite sessions/metrics

    Parameters
    ----------
    radio : CC1101RadioBase
        Radio driver instance (PicoCC1101Radio or LoopbackRadio).
    db_path : str
        Path to SQLite database for session persistence.
    compression : str
        Compression algorithm: "lz4" or "none".
    hmac_key : bytes
        Pre-shared key for HMAC-SHA256/64. Empty = disabled.
    receive_dir : str
        Directory for saving received files.
    """

    def __init__(
        self,
        radio,
        db_path: Optional[str] = None,
        compression: str = "lz4",
        hmac_key: bytes = b"",
        receive_dir: Optional[str] = None,
        skip_syn: bool = False,
        enforce_size_limit: bool = True,
        meta_max_retries: Optional[int] = None,
        meta_ack_timeout: Optional[float] = None,
        reply_guard_ms: Optional[float] = None,
    ) -> None:
        self.radio = radio
        # Half-duplex reply guard (RX role only): never put a reply on air
        # sooner than this after having just received a frame, so the peer — which needs a host↔Pico
        # turnaround to re-arm RX after transmitting — is listening when our
        # reply (ACK, SYN-ACK, META-ACK, NACK) lands.  See cfg.ARQ_REPLY_GUARD_MS.
        # A peer on continuous-RX firmware (>= 0.5.2) is already listening, so
        # the guard only needs to cover the radio's own TX/RX switch: measured
        # on hardware 2 ms vs 20 ms = 18.3 vs 14.4 kbps, 0 retransmissions both.
        # ponytail: keyed off *our* firmware — both nodes must run the same
        # release anyway (frame size changed in 0.5.0).
        if reply_guard_ms is None:
            reply_guard_ms = (cfg.ARQ_REPLY_GUARD_CONTINUOUS_MS
                              if getattr(radio, "continuous_rx", False)
                              else cfg.ARQ_REPLY_GUARD_MS)
        self._reply_guard_s = reply_guard_ms / 1000.0
        self._last_rx_at = float("-inf")
        self._last_probe_at = float("-inf")  # link-quality probe, 1/s (see _rx)
        self._replying = False
        self._rxq = RxQualityStats()  # LQI/RSSI/FREQEST of frames heard (card #69)
        self.active_arq = None  # TX data-phase ARQ, set by send_file (live UI counters)
        self.compression = compression
        self.hmac_key = hmac_key
        self.receive_dir = receive_dir if receive_dir is not None else cfg.RECEIVE_DIR
        # Simplex mode (card #19): TX omits SESSION_OPEN, RX listens
        # directly for FILE_META.  Multi-sender collision risk is on
        # the operator — there is no channel arbitration.
        self.skip_syn = skip_syn
        self.enforce_size_limit = enforce_size_limit
        # BUG-31: FILE_META handshake budget.  Same failure class as the
        # FILE_END handshake (one lost frame must not kill a transfer),
        # so it reuses that retry count by default.
        self._meta_max_retries = meta_max_retries or cfg.ARQ_FILE_END_MAX_RETRIES
        self._meta_ack_timeout = meta_ack_timeout or (cfg.ARQ_ACK_TIMEOUT_MS / 1000.0)

        # Lazy imports to avoid circular deps
        from ptac.link.codec import LinkFrame, ReedSolomonCodec, Interleaver
        from ptac.transport.arq import ARQFrame, FlowController, SelectiveRepeatARQ
        from ptac.sessions.manager import SessionManager, generate_session_id

        self._LinkFrame = LinkFrame
        self._ARQFrame = ARQFrame
        self._FlowController = FlowController
        self._SelectiveRepeatARQ = SelectiveRepeatARQ
        self._generate_session_id = generate_session_id

        self.session_mgr = SessionManager(
            db_path=db_path if db_path is not None else cfg.DEFAULT_DB_PATH
        )
        self.flow_ctrl = FlowController()

    def close(self) -> None:
        """Release resources held by the node (database connections)."""
        try:
            self.session_mgr.close()
        except Exception:
            pass

    def _check_size_limit(self, file_size: int) -> None:
        """Enforce MAX_FILE_SIZE unless the lab toggle disabled it (card #20)."""
        if file_size <= cfg.MAX_FILE_SIZE:
            return
        if self.enforce_size_limit:
            raise ValueError(
                f"File too large: {file_size} bytes > {cfg.MAX_FILE_SIZE} "
                f"(~{cfg.MAX_FILE_SIZE / 1024 / 1024:.1f} MB limit)"
            )
        chunks_est = (file_size + cfg.PAYLOAD_MAX_SIZE - 1) // cfg.PAYLOAD_MAX_SIZE
        logger.warning(
            "⚠ SIZE LIMIT DISABLED (--no-size-limit): %d bytes (~%d chunks). "
            "May exhaust RAM on Pi Zero (512 MB) and exceed the 16-bit seq "
            "space (%d chunks max) — transfer can take many minutes over RF.",
            file_size, chunks_est, 0xFFFF,
        )
        if chunks_est > 0xFFFF:
            raise ValueError(
                f"File needs {chunks_est} chunks > 65535 — exceeds the 16-bit "
                f"ARQ sequence space (BUG-06). Split the file instead."
            )

    # ── Send File ────────────────────────────────────────────────────────

    async def send_file(
        self,
        filepath: str,
        peer_address: str = "RF",
        data: Optional[bytes] = None,
        on_progress: Optional[Callable[[int, int], None]] = None,
        station: str = "",
    ) -> TransferMetrics:
        """Send a file through the full PTAC pipeline.

        Pipeline:
          1. Validate file (exists, size ≤ 7.5 MB)
          2. Compute SHA-256 of original
          3. Compress with LZ4 (or configured algo)
          4. Create session, build canonical metadata {f,s,c,h[,m]}
          5. Open session (SYN → SYN-ACK)
          6. Send FILE_META frame
          7. Fragment compressed data into ≤PAYLOAD_MAX_SIZE chunks
          8. For each chunk: CRC → RS encode → interleave → TX via radio
          9. Wait for ACK/NACK (selective-repeat ARQ)
          10. Send FILE_END
          11. Record session + metrics in SQLite

        Parameters
        ----------
        data : bytes, optional
            Pre-loaded file content (BUG-21).  When given, the file is NOT
            re-read from disk — eliminating the double read and the TOCTOU
            window between size estimation and transfer.
        """
        start_time = time.time()
        self._replying = False  # TX role: our frames are not replies
        self._rxq = RxQualityStats()
        self.active_arq = None

        # ── 1. Validate & read (once) ──
        if data is None:
            if not os.path.isfile(filepath):
                raise FileNotFoundError(f"File not found: {filepath}")
            file_size = os.path.getsize(filepath)
            self._check_size_limit(file_size)
            with open(filepath, "rb") as f:
                original_data = f.read()
        else:
            original_data = data
            file_size = len(original_data)
            self._check_size_limit(file_size)

        # ── 2. Hash original ──
        file_hash = hashlib.sha256(original_data).hexdigest()
        file_name = os.path.basename(filepath)

        logger.info(
            "TX START: %s (%d bytes, SHA-256=%s…)",
            file_name, file_size, file_hash[:16],
        )

        # ── 3. Compress ──
        compressed = compress_data(original_data, self.compression)
        compress_ratio = len(compressed) / len(original_data) if original_data else 0
        logger.info(
            "Compressed: %d → %d bytes (%.1f%%)",
            len(original_data), len(compressed), compress_ratio * 100,
        )

        # ── 4. Create session + canonical metadata (schema v1.1) ──
        session_id = self._generate_session_id()
        session = self.session_mgr.create_session(session_id, peer_address)
        ok = False
        try:
            self.session_mgr.update_session(
                session_id,
                file_name=file_name,
                file_size=file_size,
                file_hash=file_hash,
                status="transferring",
            )

            # Canonical keys: f=name, s=original size, c=compressed size,
            # h=FULL 64-hex SHA-256 (BUG-03 — exact end-to-end verification).
            # The session id travels in the ARQ frame header, not the JSON.
            metadata: dict = {"f": "", "s": file_size, "c": len(compressed), "h": file_hash}
            if self.hmac_key:
                hmac_tag = compute_hmac(original_data, self.hmac_key)
                metadata["m"] = hmac_tag.hex()
                logger.info("HMAC-SHA256/64 tag: %s", hmac_tag.hex())

            # Fit the metadata JSON into a single ARQ payload budget by
            # truncating the *filename* (never the hash).  BUG-33: the budget is
            # in bytes but the filename is UTF-8 — a non-ASCII name (ñ, tildes,
            # emoji) costs >1 byte/char, so truncate by encoded bytes, not chars,
            # and serialise with ensure_ascii=False so the name travels as compact
            # UTF-8 instead of 6-byte \uXXXX escapes.  json.loads on the RX decodes
            # both forms identically.
            def _dump(meta: dict) -> bytes:
                return json.dumps(meta, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

            # Optional "o" (origin): this station's name, so the receiver can record
            # who sent the file — the only identity it has; the wire carries none.
            # Best effort: dropped if it would leave the filename < 16 bytes.
            if station:
                o = station.encode("utf-8")[:16].decode("utf-8", errors="ignore")
                if cfg.PAYLOAD_MAX_SIZE - len(_dump({**metadata, "o": o})) >= 16:
                    metadata["o"] = o
                else:
                    logger.info("Station name not sent: no room left in FILE_META")
            base_len = len(_dump(metadata))
            max_name_bytes = cfg.PAYLOAD_MAX_SIZE - base_len
            if max_name_bytes < 8:
                raise ValueError(
                    f"Metadata does not fit one ARQ payload ({cfg.PAYLOAD_MAX_SIZE} B): "
                    f"only {max_name_bytes} B left for filename"
                )
            # Fit the name into that budget while KEEPING the extension: a plain
            # tail cut eats ".mp3"/".pdf" and the receiver saves an untyped file,
            # forcing the operator to rename it by hand.
            from ptac.app.file_transfer import fit_filename
            # BUG-42: budget on the *serialised* length, never on raw bytes —
            # json.dumps escapes (" → \", \ → \\, control → \n / \u00XX), so one
            # name byte can cost up to 6 wire bytes and the raw-byte budget used to
            # overflow the payload.  max_name_bytes is only the 1:1 upper bound, so
            # shrink the name until the real dump fits (fit_filename still cuts on
            # UTF-8 boundaries and keeps the extension).
            name_fit = fit_filename(file_name, max_name_bytes)
            while max_name_bytes > 1 and len(_dump({**metadata, "f": name_fit})) > cfg.PAYLOAD_MAX_SIZE:
                max_name_bytes -= 1
                name_fit = fit_filename(file_name, max_name_bytes)
            metadata["f"] = name_fit
            meta_bytes = _dump(metadata)
            # Belt-and-suspenders: the serialised budget above should already
            # guarantee this, but never emit a frame that would blow up encode_for_tx.
            if len(meta_bytes) > cfg.PAYLOAD_MAX_SIZE:
                raise ValueError(
                    f"Metadata JSON is {len(meta_bytes)} B > payload budget "
                    f"{cfg.PAYLOAD_MAX_SIZE} B after truncation"
                )

            # ── 6. Send SESSION_OPEN (SYN) — omitted in simplex mode ──
            if self.skip_syn:
                logger.warning(
                    "SIMPLEX mode (--skip-syn): no SYN/SYN-ACK handshake — "
                    "multi-sender collisions are NOT detected"
                )
            else:
                syn_frame = self._ARQFrame(
                    frame_type=FrameType.SESSION_OPEN,
                    seq=0,
                    payload=session_id.encode("utf-8")[:32],
                    session_id=session_id,
                )
                # Retransmit the SYN like every other handshake frame.  It used to be
                # sent exactly once while FILE_META got 5 attempts, so a single lost
                # SYN sank the whole transfer — and the receiver only accepts
                # SESSION_OPEN in its first phase, so it then sat waiting while the
                # sender pushed FILE_META at it. Observed on real hardware.
                syn_ack_ok = False
                heard_bad = heard_other = 0  # tells "link silent" from "heard garbage"
                for attempt in range(1, cfg.ARQ_MAX_RETRIES + 1):
                    await self._send_link_frame(syn_frame)
                    logger.info(
                        "SYN sent (session=%s…, attempt %d/%d)",
                        session_id[:16], attempt, cfg.ARQ_MAX_RETRIES,
                    )

                    # Wait for SYN-ACK (corrupted frames are treated as loss, never
                    # fatal).  BUG-23: only an ACK carrying *our* session id and the
                    # SYN-ACK payload qualifies — a foreign pair sharing the
                    # frequency must not be able to complete (or confuse) our
                    # handshake.
                    syn_deadline = time.monotonic() + 2.0
                    while not syn_ack_ok:
                        remaining_ms = int((syn_deadline - time.monotonic()) * 1000)
                        if remaining_ms <= 0:
                            break
                        try:
                            syn_ack = await self._receive_link_frame(timeout_ms=remaining_ms)
                        except RadioTimeoutError:
                            break
                        except (LinkError, TransportError) as exc:
                            heard_bad += 1
                            logger.info("Undecodable frame while awaiting SYN-ACK: %s", exc)
                            continue
                        if (
                            syn_ack.frame_type == FrameType.ACK
                            and syn_ack.session_id == session_id
                            and syn_ack.payload == b"SYN-ACK"
                        ):
                            syn_ack_ok = True
                        else:
                            heard_other += 1
                            logger.info(
                                "Ignoring %s while awaiting SYN-ACK (session=%s…)",
                                syn_ack.frame_type.name, syn_ack.session_id[:16],
                            )
                    if syn_ack_ok:
                        break
                    logger.warning(
                        "SYN attempt %d/%d not acknowledged — retransmitting",
                        attempt, cfg.ARQ_MAX_RETRIES,
                    )
                if syn_ack_ok:
                    logger.info("SYN-ACK received")
                else:
                    logger.warning(
                        "SYN-ACK timeout — proceeding anyway (simplex mode). Heard %d "
                        "undecodable + %d unrelated frame(s)%s", heard_bad, heard_other,
                        " — link silent: is RX running, same frequency/FREQOFF "
                        "calibration, same PTAC version?" if not heard_bad + heard_other else "",
                    )

            # ── 7. Send FILE_META (handshake — BUG-31) ──
            meta_frame = self._ARQFrame(
                frame_type=FrameType.FILE_META,
                seq=0,
                payload=meta_bytes,
                session_id=session_id,
            )
            resume_from = await self._send_file_meta(meta_frame, session_id)
            logger.info("FILE_META sent (%d bytes)", len(meta_bytes))

            # ── 8. Fragment and send ──
            chunks = self.flow_ctrl.fragment(compressed, max_payload=cfg.PAYLOAD_MAX_SIZE)
            total_chunks = len(chunks)
            logger.info("Fragmented into %d chunks (≤%d bytes each)", total_chunks, cfg.PAYLOAD_MAX_SIZE)

            frames_sent = 0
            frames_acked = 0
            frames_retransmitted = 0
            nacks_received = 0
            bytes_sent = len(meta_bytes)

            # Send chunks with ARQ
            arq = self._SelectiveRepeatARQ(
                send_callback=self._radio_send,
                recv_callback=self._radio_recv,
                on_progress=on_progress,
            )
            self.active_arq = arq  # read by the TX dashboard for live counters

            try:
                if resume_from:
                    logger.info("Receiver already holds chunks 0..%d — resuming at %d/%d",
                                resume_from - 1, resume_from, total_chunks)
                await arq.send(chunks, session_id=session_id, start_seq=resume_from)
                logger.info(
                    "FILE_ACK received — RX confirmed SHA-256 (ACK delayed "
                    "until hash match; BUG-38)"
                )
                arq_metrics = arq.get_metrics()
                frames_sent += arq_metrics["frames_sent"]
                # Resumed chunks were already on the receiver — not acked by this
                # session (they made pdr read 15.5 and inflated throughput).
                frames_acked += arq_metrics["frames_acked"] - resume_from
                frames_retransmitted += arq_metrics["frames_retransmitted"]
                nacks_received = arq_metrics.get("nacks_received", 0)
                foreign_dropped = arq_metrics.get("frames_foreign_dropped", 0)
            except ARQMaxRetriesError as e:
                logger.error("ARQ failure: %s", e)
                raise

            bytes_sent += sum(len(c) for c in chunks[resume_from:])

            # ── 9. FILE_END already sent by arq.send() ──
            frames_sent += 1  # META frame only
            frames_acked += 1

            # ── 10. Metrics ──
            end_time = time.time()
            duration = end_time - start_time or 1e-6
            metrics = self._rxq.fill(TransferMetrics(
                session_id=session_id,
                frames_sent=frames_sent,
                frames_acked=frames_acked,
                frames_retransmitted=frames_retransmitted,
                nacks_received=nacks_received,
                frames_foreign_dropped=foreign_dropped,
                bytes_sent=bytes_sent,
                bytes_payload=len(original_data),
                start_time=start_time,
                end_time=end_time,
                fer=frames_retransmitted / max(frames_sent, 1),
                pdr=frames_acked / max(frames_sent, 1),
                # Only what moved this session: a resume reporting the whole file
                # over a 37 s tail read 64.8 kbps while the link was crawling.
                throughput_bps=(len(original_data) * 8 * (total_chunks - resume_from)
                                / max(total_chunks, 1)) / duration,
                latency_ms=duration * 1000 / max(total_chunks - resume_from, 1),
            ))
            self.session_mgr.save_metrics(metrics)

            # Log transfer summary
            self.session_mgr.log_frame(
                session_id, 0, "FILE_META", "TX", f"name={file_name}"
            )
            for i in range(total_chunks):
                self.session_mgr.log_frame(
                    session_id, i, "FILE_DATA", "TX", f"chunk {i}/{total_chunks}"
                )
            self.session_mgr.log_frame(
                session_id, total_chunks, "FILE_END", "TX", "transfer complete"
            )

            logger.info(
                "TX COMPLETE: %s | %d frames | %.1f kbps | %.1fs",
                file_name,
                frames_sent,
                metrics.throughput_bps / 1000,
                duration,
            )

            ok = True
            return metrics
        finally:
            self.session_mgr.close_session(session_id, status="completed" if ok else "failed")

    # ── Receive File ─────────────────────────────────────────────────────

    async def receive_file(
        self,
        output_dir: Optional[str] = None,
        timeout_s: float = 300.0,
        on_meta: Optional[Callable[[str, int, int, int], None]] = None,
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> str:
        """Receive a file through the full PTAC pipeline.

        Pipeline:
          1. Wait for SESSION_OPEN (SYN) → send SYN-ACK
          2. Wait for FILE_META → parse metadata
          3. Receive DATA frames → ACK each → buffer in order
          4. Wait for FILE_END
          5. Reassemble + decompress + verify SHA-256
          6. Write to disk
          7. Record session + metrics
        """
        output_dir = output_dir or self.receive_dir
        os.makedirs(output_dir, exist_ok=True)
        start_time = time.time()

        self._replying = True  # RX role: every frame we send answers one we heard
        self._rxq = RxQualityStats()
        self.active_arq = None
        from ptac.app.file_transfer import ChunkFileSink, decompress_file, promote_unique
        from ptac.transport.arq import meta_ack_payload
        logger.info("RX WAITING for incoming transfer...")

        # ── 1. Wait for SYN (skipped in simplex mode) ──
        deadline = time.time() + timeout_s
        session_id = ""
        if self.skip_syn:
            logger.warning(
                "SIMPLEX mode (--skip-syn): listening directly for FILE_META, "
                "no SYN handshake"
            )
        else:
            while time.time() < deadline:
                try:
                    syn = await self._receive_link_frame(timeout_ms=5000)
                except RadioTimeoutError:
                    continue
                except (LinkError, TransportError) as exc:
                    logger.info("Undecodable frame while waiting for SYN: %s", exc)
                    continue
                if syn.frame_type == FrameType.SESSION_OPEN:
                    session_id = syn.session_id or syn.payload.decode("utf-8", errors="replace")[:32]
                    logger.info("SYN received (session=%s…)", session_id[:16])
                    # Send SYN-ACK
                    ack = self._ARQFrame(
                        frame_type=FrameType.ACK,
                        seq=0,
                        payload=b"SYN-ACK",
                        session_id=session_id,
                    )
                    await self._send_link_frame(ack)
                    break
                logger.info("Ignoring %s while waiting for SYN", syn.frame_type.name)
            else:
                raise PTACError(f"Timeout waiting for SYN ({timeout_s}s)")

            self.session_mgr.create_session(session_id, "RF")

        ok = False
        try:
            # ── 2. Wait for FILE_META (canonical schema v1.1) ──
            metadata = None
            name = size = sha256 = None
            foreign_pre = 0  # foreign frames dropped before the ARQ phase (card #71)
            while time.time() < deadline:
                try:
                    meta_frame = await self._receive_link_frame(timeout_ms=5000)
                except RadioTimeoutError:
                    continue
                except (LinkError, TransportError) as exc:
                    logger.info("Undecodable frame while waiting for META: %s", exc)
                    continue
                # Card #71: a SYN in this phase means the SYN-ACK was lost (same id)
                # or the TX restarted before sending META (new id).  Answer it either
                # way; on a new id re-adopt — no data has been accepted yet, so there
                # is no state to inherit.  Without this the RX stayed bound to a dead
                # sender's id and dropped the live sender's SYN+META as foreign.
                # Posture: "last SYN before FILE_META wins"; after META the id is
                # locked.  A non-forgeable binding needs an RX nonce (card #71 opt. a).
                if meta_frame.frame_type == FrameType.SESSION_OPEN and not self.skip_syn:
                    new_sid = meta_frame.session_id or meta_frame.payload.decode("utf-8", errors="replace")[:32]
                    if new_sid != session_id:
                        logger.warning(
                            "New SYN (session=%s…) before FILE_META — sender restarted; "
                            "dropping session %s…", new_sid[:16], session_id[:16],
                        )
                        self.session_mgr.close_session(session_id, status="failed")
                        session_id = new_sid
                        self.session_mgr.create_session(session_id, "RF")
                    await self._send_link_frame(self._ARQFrame(
                        frame_type=FrameType.ACK, seq=0, payload=b"SYN-ACK", session_id=session_id,
                    ))
                    continue
                # BUG-23: once a session is bound (via SYN), ignore any frame
                # that does not carry its id — two pairs may share the channel.
                if session_id and meta_frame.session_id != session_id:
                    foreign_pre += 1
                    logger.debug(
                        "Ignoring %s from foreign session while waiting for FILE_META",
                        meta_frame.frame_type.name,
                    )
                    continue
                if meta_frame.frame_type != FrameType.FILE_META:
                    # A DATA frame that raced ahead of META — ARQ will retry it
                    logger.debug("Ignoring %s frame while waiting for FILE_META",
                                 meta_frame.frame_type.name)
                    continue
                try:
                    metadata = json.loads(meta_frame.payload.decode("utf-8"))
                    if not isinstance(metadata, dict):
                        raise ValueError("metadata is not a JSON object")
                    # BUG-43: "c" is declared by an unauthenticated peer but sizes
                    # the chunk bitmap and every allocation downstream.  Cap it with
                    # the same MAX_FILE_SIZE the TX enforces (_check_size_limit)
                    # before anything is allocated; type() is not isinstance() so a
                    # bool cannot pass as an int.
                    c_val = metadata.get("c")
                    if type(c_val) is not int or not 0 < c_val <= cfg.MAX_FILE_SIZE:
                        raise MetadataError(
                            f"Invalid metadata JSON: 'c' must be an integer in "
                            f"1..{cfg.MAX_FILE_SIZE}, got {c_val!r}"
                        )
                    # Canonical schema v1.1: f=name, s=size, c=compressed, h=full SHA-256
                    required_keys = {"f": str, "s": int, "c": int, "h": str}
                    for key, expected_type in required_keys.items():
                        if key not in metadata:
                            raise ValueError(f"Invalid metadata JSON: missing required key '{key}'")
                        if not isinstance(metadata[key], expected_type):
                            raise ValueError(
                                f"Invalid metadata JSON: key '{key}' has wrong type, "
                                f"expected {expected_type.__name__}"
                            )
                    if len(metadata["h"]) != 64:
                        raise ValueError(
                            f"Invalid metadata JSON: 'h' must be a full 64-hex SHA-256, "
                            f"got {len(metadata['h'])} chars"
                        )
                    int(metadata["h"], 16)  # validate hex
                    # Card #77: a malformed tag is an authentication failure (0x06),
                    # not a TypeError/ValueError from deep inside verification.
                    m_val = metadata.get("m")
                    if m_val is not None:
                        try:
                            if type(m_val) is not str or len(m_val) != 16:
                                raise ValueError
                            bytes.fromhex(m_val)
                        except ValueError:
                            raise IntegrityError(
                                f"Invalid HMAC tag 'm' in FILE_META: expected 16 hex "
                                f"chars, got {m_val!r} (Error 0x06)"
                            ) from None
                except (ValueError, UnicodeDecodeError) as exc:
                    logger.warning("Rejected malformed FILE_META (%s) — waiting for retry", exc)
                    continue
                name = metadata["f"]
                size = metadata["s"]
                sha256 = metadata["h"]
                # Sender's station name (optional "o"), untrusted: printable only, capped.
                origin = metadata.get("o")
                peer = "RF"
                if isinstance(origin, str):
                    peer = "".join(ch for ch in origin if ch.isprintable()).strip()[:32] or "RF"
                # Session ID from the ARQ frame header (authoritative), SYN as fallback
                session_id = meta_frame.session_id or session_id
                logger.info(
                    "FILE_META: name=%s size=%d compressed=%d sha256=%s…",
                    name, size, metadata["c"], sha256[:16],
                )
                # The receiver only learns the file's identity here, so tell the
                # caller: its dashboard started with placeholders (1 byte, 1 frame)
                # and used to keep showing them for the whole transfer.
                if on_meta is not None:
                    try:
                        on_meta(
                            name, size,
                            (metadata["c"] + cfg.PAYLOAD_MAX_SIZE - 1) // cfg.PAYLOAD_MAX_SIZE,
                            metadata["c"],
                        )
                    except Exception as exc:  # noqa: BLE001 — UI must never be fatal
                        logger.debug("on_meta callback failed: %s", exc)
                if self.skip_syn:
                    # Simplex mode: no SYN arrived, register the session now
                    self.session_mgr.create_session(session_id, "RF")
                self.session_mgr.update_session(
                    session_id,
                    peer_address=peer,
                    file_name=name,
                    file_size=size,
                    file_hash=sha256,
                    status="transferring",
                )
                # ── Card #73 resume: stage by *content*, not by session — the file's
                # SHA-256 plus its compressed size.  A .part + chunk map left by an
                # interrupted transfer of the same file is reopened, and the
                # META-ACK tells the sender to resume after the chunks we hold.
                # LZ4 is deterministic, so the same file compresses to the same
                # stream; if it ever did not, the final SHA-256 fails, the map is
                # dropped and the next attempt starts from 0 — a bad file is never
                # delivered.
                expected_chunks = (metadata["c"] + cfg.PAYLOAD_MAX_SIZE - 1) // cfg.PAYLOAD_MAX_SIZE
                resumable = True
                key = f"{sha256.lower()[:32]}-{metadata['c']}"
                if key in _ACTIVE_STAGING:  # same stream already arriving here
                    key, resumable = session_id, False
                os.makedirs(output_dir, exist_ok=True)
                staging_path = os.path.join(output_dir, f"{key}{cfg.STAGING_SUFFIX}")
                sink = ChunkFileSink(
                    staging_path, final_path="", chunk_size=cfg.PAYLOAD_MAX_SIZE,
                    map_path=staging_path + ".map" if resumable else "",
                    total_chunks=expected_chunks,
                )
                _ACTIVE_STAGING.add(key)
                resume_from = min(sink.resume_from(), expected_chunks)
                if resume_from:
                    logger.info("Resuming %s at chunk %d/%d (staged in %s)",
                                name, resume_from, expected_chunks, staging_path)
                # BUG-31: acknowledge META — the sender retransmits FILE_META
                # until it sees this, so a lost META (or a lost META-ACK) no
                # longer kills the transfer.  Duplicates arriving mid-transfer
                # are re-answered by the ARQ receive loop.
                meta_ack = self._ARQFrame(
                    frame_type=FrameType.ACK,
                    seq=0,
                    payload=meta_ack_payload(resume_from),
                    session_id=session_id,
                )
                await self._send_link_frame(meta_ack)
                break
            else:
                raise PTACError("Timeout waiting for FILE_META")

            # ── 3. Receive DATA frames via ARQ ──
            arq = self._SelectiveRepeatARQ(
                send_callback=self._radio_send,
                recv_callback=self._radio_recv,
                on_progress=on_progress,
            )
            self.active_arq = arq  # live RX dashboard: data phase has started
            # BUG-22 (RX defence): expected_chunks comes from the compressed size
            # in FILE_META — a lost FILE_END can no longer sink a complete
            # transfer.  BUG-23: only accept our session's frames.
            # BUG-36: --timeout must bound the whole receive session, not just
            # the handshake.  The DATA phase used to run on its own fixed
            # 10 s x 50 = 500 s no-progress budget, so a sender dying mid-DATA
            # was only detected at 500 s even with --timeout 300.  Derive the
            # budget from the deadline still remaining when DATA starts.
            remaining = deadline - time.time()
            if remaining <= 0:
                sink.abort()
                _ACTIVE_STAGING.discard(key)
                raise PTACError(
                    f"Session budget of {timeout_s}s exhausted before DATA phase"
                )
            timeout_per_frame = min(10.0, remaining)
            # ceil() keeps the budget >= remaining (at most one frame-time over).
            max_consecutive_timeouts = max(
                1, int(-(-remaining // timeout_per_frame))
            )
            # ── 3b. Stage DATA to disk as it arrives (card #73) ──
            # The sink writes each accepted compressed chunk by seq offset into the
            # .part (RX RAM bounded by the window) and checkpoints its chunk map,
            # so a crash or RF cut leaves a resumable .part, never a final file.
            out_staging = staging_path + ".out"
            try:
                await arq.receive(
                    timeout_per_frame=timeout_per_frame,
                    max_consecutive_timeouts=max_consecutive_timeouts,
                    session_id=session_id,
                    expected_total=expected_chunks,
                    defer_file_ack=True,
                    on_chunk=sink.write_chunk,
                    start_seq=resume_from,
                )
            except BaseException:
                # RF cut / dead sender: the .part keeps every chunk accepted so far
                # (at its seq offset) and the final name is never created.
                logger.warning("Transfer interrupted — partial data kept in %s "
                               "(resumable: %s)", staging_path, resumable)
                raise
            finally:
                sink.abort()  # flush+fsync the .part and its map, keep both on disk
                _ACTIVE_STAGING.discard(key)
            logger.info("Staged data chunks to %s", staging_path)

            # ── 4-7. Stream-decompress the .part into a second staging file while
            # hashing (SHA-256 + optional HMAC) in the same pass: RX RAM stays
            # O(64 KiB) whatever the file size (card #73).  FILE_ACK is deferred
            # until this succeeds (BUG-38).  On any failure the compressed .part
            # is kept for inspection, the decompressed staging file is removed and
            # the final name never appears.
            sha_ctx = hashlib.sha256()
            # Whether the *sender* signed, independent of whether we can check it:
            # an unauthenticated receiver must not silently drop the tag (card #77).
            peer_signed = bool(metadata.get("m"))
            hmac_tag_hex = metadata.get("m", "") if self.hmac_key else ""
            mac_ctx = hmac_module.new(self.hmac_key, digestmod=hashlib.sha256) if hmac_tag_hex else None
            try:
                n_out = decompress_file(
                    staging_path, out_staging, self.compression, max_size=size,
                    updaters=(sha_ctx, mac_ctx) if mac_ctx else (sha_ctx,),
                )
                logger.info("Decompressed: %d → %d bytes", os.path.getsize(staging_path), n_out)

                # ── 6. Verify SHA-256 (BUG-03: full 64-hex, exact equality) ──
                # Lab KPI: 100% SHA-256 match or the file is discarded (no ≥90%).
                actual_hash = sha_ctx.hexdigest()
                if not hmac_module.compare_digest(actual_hash, sha256):
                    logger.warning(
                        "SHA-256 mismatch — FILE_ACK withheld; TX will not "
                        "record success (BUG-38). File discarded; %s kept.",
                        staging_path,
                    )
                    raise IntegrityError(
                        f"SHA-256 mismatch: expected {sha256[:16]}… "
                        f"got {actual_hash[:16]}… (Error 0x05)"
                    )
                logger.info("SHA-256 verified ✓ (full 256-bit equality)")

                # ── 7. HMAC verification (optional) ──
                if self.hmac_key and not hmac_tag_hex:
                    logger.warning("HMAC key configured but no HMAC tag in metadata — sender may not have authenticated")
                elif peer_signed and not self.hmac_key:
                    # Mirror of the case above: the sender authenticated but we cannot
                    # prove it. The file is still accepted (SHA-256 governs acceptance),
                    # but the operator must know the sender is NOT authenticated.
                    logger.warning(
                        "Sender signed this transfer (HMAC tag present) but this node "
                        "has no HMAC key — tag ignored, sender NOT authenticated"
                    )
                elif mac_ctx is not None:
                    if verify_hmac(mac_ctx, bytes.fromhex(hmac_tag_hex), self.hmac_key):
                        logger.info("HMAC-SHA256/64 verified ✓ — sender authenticated")
                    else:
                        logger.warning(
                            "HMAC mismatch — FILE_ACK withheld; file discarded; %s kept.",
                            staging_path,
                        )
                        raise IntegrityError(
                            "HMAC-SHA256/64 verification FAILED — "
                            "sender authenticity cannot be confirmed (Error 0x06)"
                        )
            except BaseException:
                sink.forget_progress()  # a bad .part must not be resumed from
                try:
                    os.remove(out_staging)
                except OSError:
                    pass
                raise

            # ── 8. Promote atomically (BUG-09 traversal defence; BUG-27 never
            # overwrite).  Only now — after integrity passed — does the final name
            # appear, in one step, so it is never observed half-written. ──
            outpath = promote_unique(out_staging, output_dir, name)
            os.remove(staging_path)  # success consumed the compressed .part
            sink.forget_progress()
            logger.info("File saved: %s", outpath)

            # ── 8b. FILE_ACK only after SHA-256 (+ HMAC) and disk write (BUG-38)
            await arq.acknowledge_file(session_id)

            # ── 9. Metrics ──
            end_time = time.time()
            # Bill the link for the data phase only.  start_time/end_time below
            # still describe the whole session (SYN wait, SHA-256, linger) and
            # stay in the record, but a rate divided by them under-reported the
            # receiver badly — the TX times its side with _send_started_at, so
            # the same 31 kbps transfer showed as 4.6 kbps here.
            arq_metrics = arq.get_metrics()
            data_s = arq_metrics.get("rx_data_seconds") or 0.0
            duration = data_s or (end_time - start_time) or 1e-6
            metrics = self._rxq.fill(TransferMetrics(
                session_id=session_id,
                frames_sent=arq_metrics.get("frames_sent", 0),
                frames_acked=arq_metrics.get("frames_acked", 0),
                frames_retransmitted=arq_metrics.get("frames_retransmitted", 0),
                nacks_sent=arq_metrics.get("nacks_sent", 0),
                nacks_received=arq_metrics.get("nacks_received", 0),
                frames_foreign_dropped=foreign_pre + arq_metrics.get("frames_foreign_dropped", 0),
                bytes_sent=0,
                bytes_payload=n_out,
                start_time=start_time,
                end_time=end_time,
                fer=0.0,
                pdr=1.0,
                throughput_bps=(n_out * 8) / duration,
                latency_ms=duration * 1000 / max(expected_chunks, 1),
            ))
            self.session_mgr.save_metrics(metrics)

            logger.info(
                "RX COMPLETE: %s | %d bytes | %.1f kbps | %.1fs",
                name, n_out,
                metrics.throughput_bps / 1000, duration,
            )

            ok = True
            return outpath
        finally:
            if session_id:
                self.session_mgr.close_session(session_id, status="completed" if ok else "failed")

    # ── Link Layer Wrappers ──────────────────────────────────────────────

    async def _send_file_meta(self, meta_frame, session_id: str) -> int:
        """Send FILE_META and wait for META-ACK, with bounded retries (BUG-31).

        FILE_META carries the name/size/hash the receiver needs to
        reassemble and verify the file.  Sending it exactly once made it
        a single point of failure: one lost frame killed the whole
        transfer (TX burned all ARQ retries on DATA the receiver was
        silently dropping; RX timed out waiting for META).  The receiver
        answers every valid FILE_META — including duplicates that arrive
        mid-transfer — with an ACK carrying payload ``b"META-ACK"``.

        Returns the chunk the receiver asks us to resume from (card #73;
        0 = start from the beginning).
        """
        from ptac.transport.arq import parse_meta_ack
        last_exc: Optional[Exception] = None
        for attempt in range(self._meta_max_retries):
            await self._send_link_frame(meta_frame)
            logger.info("FILE_META sent (attempt %d/%d), awaiting META-ACK",
                        attempt + 1, self._meta_max_retries)
            deadline = time.monotonic() + self._meta_ack_timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    reply = await self._receive_link_frame(
                        timeout_ms=max(1, int(remaining * 1000))
                    )
                except RadioTimeoutError as exc:
                    last_exc = exc
                    break
                except (LinkError, TransportError) as exc:
                    # Heard *something*: keep listening for the rest of this
                    # attempt instead of burning it on one corrupted frame.
                    last_exc = exc
                    logger.info("Undecodable frame while awaiting META-ACK: %s", exc)
                    continue
                resume_from = (parse_meta_ack(reply.payload)
                               if reply.frame_type == FrameType.ACK else None)
                if resume_from is not None and reply.session_id == session_id:
                    if attempt:
                        logger.info(
                            "FILE_META acknowledged after %d retransmission(s)",
                            attempt,
                        )
                    return resume_from
                # Foreign/garbage frame on a shared channel — keep waiting
                # for our META-ACK until this attempt's deadline expires.
                logger.info(
                    "Ignoring %s while awaiting META-ACK (session=%s…)",
                    reply.frame_type.name, reply.session_id[:16],
                )
            logger.warning(
                "FILE_META attempt %d/%d not acknowledged — retransmitting",
                attempt + 1, self._meta_max_retries,
            )
        raise TransportError(
            f"FILE_META was not acknowledged after "
            f"{self._meta_max_retries} attempts"
        ) from last_exc

    async def _send_link_frame(self, arq_frame) -> None:
        """Encode an ARQ frame through the link layer and transmit."""
        from ptac.link.codec import LinkFrame
        # Build link frame with FEC protection
        link_frame = LinkFrame(
            frame_type=arq_frame.frame_type,
            seq=arq_frame.seq,
            payload=b"",  # Replaced by encode_for_tx
        )
        wire_bytes = link_frame.encode_for_tx(arq_frame.to_bytes())
        await self._tx(wire_bytes)

    async def _tx(self, wire_bytes: bytes) -> None:
        """Send one wire frame, honouring the half-duplex reply guard."""
        if self._replying:
            wait = self._reply_guard_s - (time.monotonic() - self._last_rx_at)
            if wait > 0:
                await asyncio.sleep(wait)
        await self.radio.send(wire_bytes)

    async def _rx(self, timeout_ms: int) -> bytes:
        """Receive one wire frame and remember when (for the reply guard)."""
        raw = await self.radio.receive(timeout_ms=timeout_ms)
        self._last_rx_at = time.monotonic()
        # Link quality of this frame.  Firmware >= 0.5.2 appends it to the RX
        # reply itself (radio.last_rx_quality).  Older firmware needs a
        # separate CMD_RXINFO round trip, and doing that after every frame cost
        # 70-80% of the throughput on hardware (14.5 kbps / 0 retransmissions
        # without it vs 3.5-4.7 kbps / ~35% with it): the extra exchange shifts
        # the half-duplex turn-taking until replies collide with the next frame.
        # So for old firmware it is time-sampled, 1/s.  Radios without
        # telemetry (loopback) have neither.
        quality = getattr(self.radio, "last_rx_quality", None)
        probe = getattr(self.radio, "get_rx_quality", None)
        if quality is None and probe is not None \
                and self._last_rx_at - self._last_probe_at >= 1.0:
            self._last_probe_at = self._last_rx_at
            quality = await probe()
        if quality:
            self._rxq.add(quality)
        return raw

    async def _receive_link_frame(self, timeout_ms: int = 2000):
        """Receive and decode a link frame from the radio."""
        from ptac.link.codec import LinkFrame
        try:
            raw = await self._rx(timeout_ms)
        except asyncio.TimeoutError as exc:
            raise RadioTimeoutError(f"pico UART timeout on RX: {exc}") from exc
        frame, clean_payload = LinkFrame.decode_from_rx(raw)
        arq_frame = self._ARQFrame.from_bytes(clean_payload)
        return arq_frame

    async def _radio_send(self, data: bytes) -> None:
        """Direct radio send callback for ARQ."""
        from ptac.link.codec import LinkFrame
        link_frame = LinkFrame(
            frame_type=FrameType.DATA,
            seq=0,
            payload=b"",
        )
        await self._tx(link_frame.encode_for_tx(data))

    async def _radio_recv(self, timeout_ms: int) -> bytes:
        """Direct radio receive callback for ARQ.

        Boundary translation (critical): the ARQ layer only understands
        :class:`ARQTimeoutError`.  Radio timeouts, Pico UART silence
        (``No response for cmd=0x3``), and *all* link-layer decode failures
        are frame *loss* — translated here so ARQ can retransmit.
        """
        from ptac.link.codec import LinkFrame
        try:
            raw = await self._rx(timeout_ms)
        except RadioTimeoutError as exc:
            raise ARQTimeoutError(f"radio timeout: {exc}") from exc
        except asyncio.TimeoutError as exc:
            # Host UART deadline with no framed reply — Pico still busy or wedged
            raise ARQTimeoutError(f"pico UART timeout: {exc}") from exc
        try:
            frame, clean_payload = LinkFrame.decode_from_rx(raw)
        except LinkError as exc:
            logger.debug("Frame dropped at link layer (treated as loss): %s", exc)
            raise ARQTimeoutError(f"frame lost at link layer: {exc}") from exc
        return clean_payload


# ═══════════════════════════════════════════════════════════════════════════════
#  CLI Commands
# ═══════════════════════════════════════════════════════════════════════════════

async def cmd_identify(args) -> int:
    """Handle the 'identify' subcommand — send Morse CW ID and exit."""
    from ptac.ui import print_banner
    print_banner()

    radio, _ = create_radio(use_loopback=args.loopback, port=args.port, baudrate=args.baudrate)
    await radio.initialize()

    print(f"Transmitting Morse ID: {args.callsign} ...")
    try:
        await radio.send_morse(args.callsign)
        print("Transmission complete ✓")
        return 0
    except Exception as e:
        logger.error("Identify failed: %s", e)
        return 1
    finally:
        await radio.close()


def _live_link_stats(node, radio) -> dict:
    """Radio-side counters for the live dashboard, read without radio I/O.

    radio.get_stats() is a serial round trip and would steal the radio from the
    transfer, so this reads the driver's counters directly (0 on loopback).
    """
    q = node._rxq
    return {
        "rssi_dbm": q.rssi_sum / q.frames if q.frames else None,
        "rs_corrections": getattr(radio, "_rx_crc_repairs", 0),
        "crc_errors": getattr(radio, "_rx_errors", 0),
    }


def _dual_display_enabled(args) -> bool:
    """Whether the compact A↔B dashboard should drive the terminal.

    On by default only for an interactive terminal: a redirected run (CI, a
    log file, the test suite with capture) must not get a 4 Hz repaint.  The
    operator can force it either way with ``--live`` / ``--no-live``.
    """
    if getattr(args, "no_live", False):
        return False
    if getattr(args, "live", False):
        return True
    try:
        return sys.stdout.isatty()
    except Exception:  # noqa: BLE001 — a broken stdout must not stop the test
        return False


def _make_dual_display(args, label: str = ""):
    """Build the loopback pair's dashboard, or None when the view is off."""
    if not _dual_display_enabled(args):
        return None
    from ptac.ui import (
        DualTransferDisplay,
        DualTransferDisplayFallback,
        RICH_AVAILABLE,
    )
    return DualTransferDisplay(label=label) if RICH_AVAILABLE else DualTransferDisplayFallback(label=label)


def _rx_identity(node_rx) -> tuple:
    """File name/size the RX side has learned so far, from its session row."""
    try:
        for session in node_rx.session_mgr.list_sessions():
            if session.file_name:
                return session.file_name, session.file_size
    except Exception:  # noqa: BLE001 — a UI read must never break the test
        pass
    return None, None


async def _drive_dual_display(
    display, node_tx, node_rx, file_name: str, file_size: int,
    est_frames: int, compressed_size: int,
) -> None:
    """Sample both nodes' in-memory counters into the compact dashboard.

    Sampling (not callbacks) keeps ``send_file``/``receive_file`` signatures
    untouched, and it still repaints while a node is stalled — the very case a
    progress-only dashboard looked frozen in.
    """
    tx = display.node("A")
    rx = display.node("B")
    tx.update_target(file_name=file_name, file_size=file_size, total_frames=est_frames)
    # RX knows neither name nor size until FILE_META, but the frame count is
    # already derivable, so its bars have a real denominator from the start.
    rx.update_target(total_frames=est_frames)
    tx.set_status("CONNECTING")
    rx.set_status("WAITING")

    rx_named = False
    rx_started: Optional[float] = None
    while True:
        await asyncio.sleep(0.25)

        arq = node_tx.active_arq
        if arq is not None:
            total = max(getattr(arq, "_total_frames", est_frames) or est_frames, 1)
            new = max(0, arq.frames_acked - arq.start_seq)
            elapsed = max(time.monotonic() - arq._send_started_at, 1e-6)
            sent = max(arq.frames_sent, 1)
            tx.set_status("TRANSFERRING")
            tx.update_progress(file_size * new // total, new)
            tx.update_stats(
                frames_sent=arq.frames_sent,
                frames_acked=new,
                retransmissions=arq.frames_retransmitted,
                nacks=arq.nacks_received,
                fer=arq.frames_retransmitted / sent,
                pdr=min(1.0, new / sent),
                throughput_bps=file_size * new / total * 8 / elapsed,
                payload_bps=compressed_size * new / total * 8 / elapsed,
                rtt_ms=arq._rtt_estimate * 1000,
                rto_ms=arq.ack_timeout * 1000,
                window=arq.window_size,
            )

        arq_rx = node_rx.active_arq
        if arq_rx is not None:
            if rx_started is None:
                rx_started = time.monotonic()
            if not rx_named:
                name, size = _rx_identity(node_rx)
                if name:
                    rx.update_target(file_name=name, file_size=size)
                    rx_named = True
            total = max(getattr(arq_rx, "_total_frames", -1), est_frames)
            new = max(0, arq_rx._recv_count - arq_rx.start_seq)
            elapsed = max(time.monotonic() - rx_started, 1e-6)
            rx_size = rx.file_size if rx_named else file_size
            rx.set_status("TRANSFERRING")
            rx.update_progress(rx_size * new // total, new)
            rx.update_stats(
                frames_sent=arq_rx.frames_sent,
                frames_acked=new,
                nacks=arq_rx.nacks_sent,
                retransmissions=arq_rx.frames_retransmitted,
                fer=None,  # RX cannot measure frame loss; only the TX can
                pdr=min(1.0, new / total),
                throughput_bps=rx_size * new / total * 8 / elapsed,
                payload_bps=compressed_size * new / total * 8 / elapsed,
                rtt_ms=arq_rx._rtt_estimate * 1000,
                rto_ms=arq_rx.ack_timeout * 1000,
                window=arq_rx.window_size,
            )


def _start_telemetry(node, args, path: Optional[str] = None, console: bool = False):
    """Start the local telemetry sampler for *node*.  Returns it, or None.

    Purely local and read-only: it samples counters the node already keeps in
    memory and writes a JSON Lines log (default ``ptac_telemetry.jsonl``).  It
    never transmits, never touches the wire protocol, and never does radio I/O
    inside the sampling loop, so it cannot alter the communication.

    In the CLI the panel is off (``console=False``): the rich dashboard already
    owns the terminal, and two writers would fight over the screen.  The log
    file is what matters here; the standalone ``tools/telemetry_demo.py`` shows
    the console panel.
    """
    if getattr(args, "no_telemetry", False):
        return None
    from ptac.app.telemetry import NodeTelemetrySource, TelemetryRecorder

    path = path or getattr(args, "telemetry_file", "ptac_telemetry.jsonl")
    interval = int(getattr(args, "telemetry_interval_ms", 250))
    try:
        recorder = TelemetryRecorder(
            source=NodeTelemetrySource(node),
            path=path,
            interval_ms=interval,
            console=console,
        )
        recorder.start()
        logger.info("Telemetry → %s (every %d ms)", path, interval)
        return recorder
    except Exception as exc:  # noqa: BLE001 — telemetry must never sink a transfer
        logger.warning("Telemetry disabled: %s", exc)
        return None


def _telemetry_rx_path(path: str) -> str:
    """Sidecar path for the RX node so TX and RX do not interleave one file."""
    base, ext = os.path.splitext(path)
    return f"{base}.rx{ext or '.jsonl'}"


def _add_telemetry_args(p) -> None:
    """Shared CLI flags for the live telemetry log (send/receive/test)."""
    p.add_argument("--telemetry-file", type=str, default="ptac_telemetry.jsonl",
                   help="Live telemetry log (JSON Lines) written locally.")
    p.add_argument("--telemetry-interval-ms", type=int, default=250,
                   help="Telemetry sampling interval in ms (default: 250).")
    p.add_argument("--no-telemetry", action="store_true",
                   help="Disable the live telemetry log for this run.")


async def cmd_send(args) -> int:
    """Handle the 'send' subcommand."""
    from ptac.ui import TransferDisplay, TransferDisplayFallback, RICH_AVAILABLE
    from ptac.ui import print_banner, format_transfer_summary
    from ptac.ui import attach_log_panel, detach_log_panel

    print_banner()

    radio, _ = create_radio(
        use_loopback=args.loopback, port=args.port, baudrate=args.baudrate,
        loopback_role="client", loopback_port=args.loopback_port,
    )

    # BUG-10: EVERYTHING after radio creation lives inside try/finally so
    # the serial port is released even if initialize() or setup throws.
    node: Optional[PTACNode] = None
    display = None
    log_panel = None
    telemetry = None
    try:
        await radio.initialize()

        node = PTACNode(
            radio=radio,
            db_path=args.db,
            compression=args.compression,
            hmac_key=resolve_hmac_key(args.hmac_key),
            skip_syn=args.skip_syn,
            enforce_size_limit=not args.no_size_limit,
        )

        # Telemetría local (sólo lectura): escribe ptac_telemetry.jsonl sin tocar
        # el radio ni el protocolo.  Se detiene y hace fsync en el finally.
        telemetry = _start_telemetry(node, args)

        # BUG-21: read the file exactly ONCE.  The same bytes drive the UI
        # estimate AND the transfer (no TOCTOU window, half the memory churn).
        file_path = args.file
        file_name = os.path.basename(file_path)
        try:
            with open(file_path, "rb") as f:
                raw_data = f.read()
        except OSError as e:
            logger.error("Cannot read file: %s", e)
            return 1
        file_size = len(raw_data)

        # Estimate total frames from the actual compressed size
        if args.compression == "lz4":
            compressed_size = len(compress_data(raw_data, "lz4"))
        else:
            compressed_size = file_size
        est_frames = max(1, (compressed_size + cfg.PAYLOAD_MAX_SIZE - 1) // cfg.PAYLOAD_MAX_SIZE)
        compression_ratio = compressed_size / file_size if file_size > 0 else 0

        DisplayClass = TransferDisplay if RICH_AVAILABLE else TransferDisplayFallback
        display = DisplayClass(
            mode="TX",
            file_name=file_name,
            file_size=file_size,
            total_frames=est_frames,
        )

        display.start()
        # Library warnings used to be written to stdout and immediately painted
        # over by the live display; route them into its log panel instead.
        log_panel = attach_log_panel(display)
        display.set_status("CONNECTING")
        display.add_log(f"Radio initialized on {args.port}", level="INFO")
        display.update_stats(compression_ratio=compression_ratio)

        # Live progress: the ARQ fires this as each frame is ACKed.  Before, the
        # bars were only updated after send_file() returned, so they sat at 0%
        # for the whole transfer and then jumped straight to 100%.
        def _tx_progress(frames_done: int, total_frames: int) -> None:
            done = max(0, min(frames_done, est_frames))
            # Proportional, like the RX bar: chunks are *compressed* bytes, so
            # done*PAYLOAD_MAX_SIZE mislabelled the original-size byte bar.
            display.update_progress(file_size * done // est_frames, done)

        async def _live_stats() -> None:
            """Push ARQ counters to the panel twice a second, ACK or no ACK.

            on_progress only fires on an ACK, so a stalled link (retransmitting,
            nothing coming back) looked frozen — exactly when it matters most.
            """
            while True:
                await asyncio.sleep(0.5)
                arq = node.active_arq
                if arq is None:
                    continue  # still in SYN / FILE_META handshake
                if display.status == "CONNECTING":
                    display.set_status("TRANSFERRING")
                m = arq.get_metrics()
                sent = max(m["frames_sent"], 1)
                elapsed = max(time.monotonic() - arq._send_started_at, 1e-6)
                # Resumed chunks were already on the receiver: counting them as
                # sent "this session" made the rate open at hundreds of kbps and
                # decay like 1/t toward the real one.
                new = max(0, m["frames_acked"] - arq.start_seq)
                # "Throughput" is the file rate (original bytes, so it includes
                # the LZ4 gain); the payload rate is what actually crossed the
                # air (compressed bytes).  Both, side by side: quoting only the
                # first inflated the panel to ~100 kbps on a 38 kbps link.
                display.update_stats(
                    frames_sent=m["frames_sent"],
                    frames_acked=new,
                    retransmissions=m["frames_retransmitted"],
                    fer=m["frames_retransmitted"] / sent,
                    pdr=min(1.0, new / sent),
                    throughput_bps=file_size * new / est_frames * 8 / elapsed,
                    payload_bps=compressed_size * new / est_frames * 8 / elapsed,
                    **_live_link_stats(node, radio),
                )

        stats_task = asyncio.create_task(_live_stats())
        try:
            if args.identify:
                display.add_log(f"Transmitting Morse ID: {args.identify}", level="INFO")
                await radio.send_morse(args.identify)

            display.add_log(f"Sending {file_name} ({file_size:,} bytes, {est_frames} frames)")
            try:
                metrics = await node.send_file(
                    file_path, peer_address=args.peer, data=raw_data,
                    station=getattr(args, "station", "") or args.identify or socket.gethostname(),
                    on_progress=_tx_progress,
                )
            finally:
                stats_task.cancel()  # final numbers below must not be overwritten

            display.update_progress(file_size, est_frames)
            display.update_stats(
                frames_sent=metrics.frames_sent,
                frames_acked=metrics.frames_acked,
                retransmissions=metrics.frames_retransmitted,
                fer=metrics.fer,
                pdr=metrics.pdr,
                throughput_bps=metrics.throughput_bps,
            )

            # Try to get RSSI
            try:
                rssi = await radio.get_rssi()
                display.update_stats(rssi_dbm=rssi)
            except Exception:
                pass

            display.set_status("COMPLETE")
            display.add_log("Transfer complete ✓", level="INFO")
            await asyncio.sleep(1)  # let the operator read the final panel

            # Print formatted summary
            format_transfer_summary(metrics, mode="TX")

            # Export metrics to JSON
            os.makedirs(args.metrics_dir, exist_ok=True)
            metrics_path = os.path.join(
                args.metrics_dir,
                f"tx_{metrics.session_id[:16]}_{int(time.time())}.json",
            )
            with open(metrics_path, "w") as f:
                json.dump(metrics.to_dict(), f, indent=2)
            return 0

        except Exception as e:
            display.set_status("FAILED")
            display.add_log(f"Send failed: {e}", level="ERROR")
            await asyncio.sleep(1)  # let the operator read the final panel
            logger.error("Send failed: %s", e)
            logger.error(
                "To retry, run the same send command again. An RX still waiting "
                "for SYN/FILE_META accepts the new session; one already in the "
                "DATA phase must be restarted (it resumes from its .part)."
            )
            return 1
    except Exception as e:
        # Radio init / setup failure — display may not exist yet
        logger.error("Send setup failed: %s", e)
        return 1
    finally:
        # KeyboardInterrupt and CancelledError are BaseException: they never
        # matched the handlers above, so the live display was left running and
        # the terminal kept a hidden cursor with the dashboard painted over the
        # traceback.  stop() is idempotent.
        if display is not None:
            display.stop()
        # Put the console handler back, then reprint the warnings and errors the
        # transient dashboard took down with it — otherwise the one thing the
        # operator needed to read is the one thing that is gone.
        detach_log_panel(log_panel)
        if log_panel is not None:
            log_panel.replay_warnings()
        if telemetry is not None:
            await telemetry.stop()
        if node is not None:
            node.close()
        await radio.close()


async def cmd_receive(args) -> int:
    """Handle the 'receive' subcommand."""
    from ptac.ui import TransferDisplay, TransferDisplayFallback, RICH_AVAILABLE
    from ptac.ui import print_banner, format_transfer_summary
    from ptac.ui import attach_log_panel, detach_log_panel

    print_banner()

    radio, _ = create_radio(
        use_loopback=args.loopback, port=args.port, baudrate=args.baudrate,
        loopback_role="server", loopback_port=args.loopback_port,
    )

    # BUG-10: try/finally covers radio.initialize() and all setup — the
    # serial port is released no matter where an exception occurs.
    node: Optional[PTACNode] = None
    display = None
    log_panel = None
    telemetry = None
    try:
        await radio.initialize()

        node = PTACNode(
            radio=radio,
            db_path=args.db,
            compression=args.compression,
            hmac_key=resolve_hmac_key(args.hmac_key),
            receive_dir=args.output_dir,
            skip_syn=args.skip_syn,
            reply_guard_ms=getattr(args, "reply_guard_ms", None),  # absent on older CLIs
        )

        # Telemetría local (sólo lectura) del extremo receptor.
        telemetry = _start_telemetry(node, args)

        # RX display — we don't know file details yet, so start with placeholders
        DisplayClass = TransferDisplay if RICH_AVAILABLE else TransferDisplayFallback
        display = DisplayClass(
            mode="RX",
            file_name="(waiting…)",
            file_size=1,  # placeholder
            total_frames=1,  # placeholder
        )

        display.start()
        # Same as the sender: without this, every warning the transfer produces
        # flashes for one refresh and is gone.
        log_panel = attach_log_panel(display)
        display.set_status("WAITING")
        display.add_log(f"Listening on {args.port} (timeout: {args.timeout}s)", level="INFO")
        if args.skip_syn:
            display.add_log("Simplex mode: waiting directly for FILE_META", level="WARNING")
        else:
            display.add_log("Waiting for incoming SYN…", level="INFO")

        # The receiver learns what it is receiving only when FILE_META lands, and
        # the ARQ reports each accepted chunk.  Without both, this dashboard kept
        # showing "WAITING / 0 B / 1 B" while a transfer ran to completion —
        # which actively misled a live debugging session.
        rx_total_bytes = 0
        rx_payload_bytes = 0  # compressed stream: what actually crossed the air
        rx_frames = 0
        rx_started = time.time()

        def _rx_meta(name: str, size: int, total_frames: int,
                     payload_bytes: int = 0) -> None:
            nonlocal rx_total_bytes, rx_payload_bytes, rx_started
            rx_total_bytes = size
            rx_payload_bytes = payload_bytes
            rx_started = time.time()
            display.update_target(
                file_name=name, file_size=size, total_frames=total_frames
            )
            display.set_status("TRANSFERRING")
            display.add_log(
                f"Receiving {name} ({size:,} bytes, {total_frames} frames)",
                level="INFO",
            )

        def _rx_progress(frames_done: int, total_frames: int) -> None:
            nonlocal rx_frames
            rx_frames = frames_done
            done_bytes = (
                int(rx_total_bytes * frames_done / total_frames)
                if total_frames > 0 and rx_total_bytes
                else 0
            )
            display.update_progress(done_bytes, frames_done)
            display.update_stats(frames_sent=frames_done, frames_acked=frames_done)

        async def _rx_live_stats() -> None:
            """Throughput and radio counters twice a second, like the TX panel.

            _rx_progress only fires when a chunk is accepted, so a receiver
            hearing nothing (or only garbage) looked frozen.
            """
            while True:
                await asyncio.sleep(0.5)
                stats = _live_link_stats(node, radio)
                arq = node.active_arq
                if arq is not None and rx_total_bytes:
                    elapsed = max(time.time() - rx_started, 1e-6)
                    total = max(arq._total_frames, 1)
                    new = max(0, rx_frames - arq.start_seq)  # resumed ≠ received now
                    stats["throughput_bps"] = rx_total_bytes * new / total * 8 / elapsed
                    stats["payload_bps"] = rx_payload_bytes * new / total * 8 / elapsed
                display.update_stats(**stats)

        stats_task = asyncio.create_task(_rx_live_stats())
        try:
            try:
                outpath = await node.receive_file(
                    output_dir=args.output_dir,
                    timeout_s=args.timeout,
                    on_meta=_rx_meta,
                    on_progress=_rx_progress,
                )
            finally:
                stats_task.cancel()

            display.set_status("COMPLETE")
            display.add_log(f"File saved: {outpath}", level="INFO")
            display.add_log("Transfer complete ✓", level="INFO")
            await asyncio.sleep(1)  # let the operator read the final panel
            display.stop()

            # What the receiver actually measured.  It used to print only the
            # output path: everything it knew about the transfer — frames,
            # throughput, how many frames the FEC had to repair — was computed,
            # stored in the database and then never shown to the operator.
            # Time the data phase, not the session: `elapsed` used to run from
            # FILE_META until this line, so the FILE_END linger after
            # acknowledge_file() (2.5x the adaptive RTO, 5 s measured) and the
            # SHA-256 pass were billed to the link and reported ~1/3 of the
            # rate the sender logged for the same transfer.
            arq_done = node.active_arq
            elapsed = (getattr(arq_done, "rx_data_seconds", 0.0)
                       or max(time.time() - rx_started, 1e-6))
            size_on_disk = os.path.getsize(outpath)
            # Scale by the fraction of the stream this attempt actually moved:
            # a resumed transfer keeps the full file size but only ran for the
            # tail, and reporting the whole file over that time inflated both
            # rates (the live panel already scales this way).
            total_chunks = getattr(arq_done, "_total_frames", 0) or 0
            moved = ((rx_frames - getattr(arq_done, "start_seq", 0)) / total_chunks
                     if total_chunks > 0 else 1.0)
            moved = max(0.0, min(1.0, moved))
            throughput_kbps = size_on_disk * moved * 8 / elapsed / 1000
            payload_kbps = rx_payload_bytes * moved * 8 / elapsed / 1000
            try:
                radio_stats = await radio.get_stats()
            except Exception:
                radio_stats = {}
            repairs = radio_stats.get("rx_crc_repairs", 0)
            rx_errors = radio_stats.get("rx_errors", 0)

            if RICH_AVAILABLE:
                from rich.console import Console
                from rich.panel import Panel
                console = Console()
                console.print(Panel(
                    f"[bold green]File received successfully![/]\n\n"
                    f"  [bold]Saved to:[/]    {outpath}\n"
                    f"  [bold]Size:[/]        {size_on_disk:,} bytes"
                    f"  ([bold green]SHA-256 verified[/])\n"
                    f"  [bold]Frames:[/]      {rx_frames}\n"
                    f"  [bold]Elapsed:[/]     {elapsed:.1f} s\n"
                    f"  [bold]Payload:[/]     [bold cyan]{payload_kbps:.1f} kbps[/]"
                    f"  ([dim]what crossed the air, compressed[/])\n"
                    f"  [bold]Effective:[/]   [bold]{throughput_kbps:.1f} kbps[/]"
                    f"  ([dim]file rate, LZ4 included[/])\n"
                    f"  [bold]Frames lost:[/] {rx_errors}"
                    f"   [bold]repaired by FEC:[/] {repairs}",
                    title="[bold magenta]━━━ PTAC Transfer Complete ━━━[/]",
                    border_style="magenta",
                    padding=(1, 2),
                ))
            else:
                print(f"\n{'═' * 60}")
                print(f"  PTAC File Received")
                print(f"{'═' * 60}")
                print(f"  Saved to: {outpath}")
                print(f"{'═' * 60}")
            return 0

        except Exception as e:
            display.set_status("FAILED")
            display.add_log(f"Receive failed: {e}", level="ERROR")
            await asyncio.sleep(1)  # let the operator read the final panel
            logger.error("Receive failed: %s", e)
            return 1
    except Exception as e:
        # Radio init / setup failure — display may not exist yet
        logger.error("Receive setup failed: %s", e)
        return 1
    finally:
        # KeyboardInterrupt and CancelledError are BaseException: they never
        # matched the handlers above, so the live display was left running and
        # the terminal kept a hidden cursor with the dashboard painted over the
        # traceback.  stop() is idempotent.
        if display is not None:
            display.stop()
        # Put the console handler back, then reprint the warnings and errors the
        # transient dashboard took down with it — otherwise the one thing the
        # operator needed to read is the one thing that is gone.
        detach_log_panel(log_panel)
        if log_panel is not None:
            log_panel.replay_warnings()
        if telemetry is not None:
            await telemetry.stop()
        if node is not None:
            node.close()
        await radio.close()


async def cmd_status(args) -> int:
    """Handle the 'status' subcommand."""
    from ptac.sessions.manager import SessionManager

    sm = SessionManager(db_path=args.db)

    if args.session_id:
        try:
            session = sm.get_session(args.session_id)
            metrics = sm.get_metrics(args.session_id)
            print(f"\n{'═' * 60}")
            print(f"  Session: {session.session_id}")
            print(f"{'═' * 60}")
            print(f"  Peer:      {session.peer_address}")
            print(f"  File:      {session.file_name}")
            print(f"  Size:      {session.file_size:,} bytes")
            print(f"  Hash:      {session.file_hash[:32]}…")
            print(f"  Status:    {session.status}")
            print(f"  Started:   {time.ctime(session.started_at)}")
            print(f"  ── Metrics ──")
            print(f"  Frames:    {metrics.frames_sent} sent, {metrics.frames_acked} acked")
            print(f"  Retransmit:{metrics.frames_retransmitted}")
            print(f"  Throughput:{metrics.throughput_bps / 1000:.1f} kbps")
            print(f"  FER:       {metrics.fer:.4f}")
            print(f"  PDR:       {metrics.pdr:.4f}")
            print(f"{'═' * 60}")
        except Exception as e:
            print(f"Error: {e}")
            return 1
    else:
        sessions = sm.list_sessions()
        if not sessions:
            print("No sessions found.")
            return 0
        print(f"\n{'═' * 60}")
        print(f"  PTAC Sessions ({len(sessions)} total)")
        print(f"{'═' * 60}")
        print(f"  {'ID':<18} {'Status':<12} {'File':<20} {'Size':>10}")
        print(f"  {'─' * 18} {'─' * 12} {'─' * 20} {'─' * 10}")
        for s in sessions:
            sid_short = s.session_id[:16] + "…"
            print(f"  {sid_short:<18} {s.status:<12} {s.file_name[:20]:<20} {s.file_size:>10,}")
        print(f"{'═' * 60}")

    sm.close()
    return 0


def cmd_config(args) -> int:
    """Handle the 'config' subcommand."""
    if args.generate:
        path = args.path or "ptac_config.yaml"
        generate_default_config(path)
        print(f"Generated default config: {path}")
        return 0
    else:
        # Show current config
        from ptac import config as cfg
        print(f"\n{'═' * 60}")
        print(f"  PTAC Current Configuration")
        print(f"{'═' * 60}")
        print(f"  ── Radio ──")
        print(f"  Frequency:    {cfg.RF_FREQUENCY_HZ / 1e6:.3f} MHz")
        print(f"  Modulation:   {cfg.RF_MODULATION}")
        print(f"  Data Rate:    {cfg.RF_DATA_RATE_BPS / 1000:.0f} kbps")
        print(f"  TX Power:     {cfg.RF_TX_POWER_DBM} dBm")
        print(f"  ── Link ──")
        print(f"  RS Code:      RS({cfg.RS_NSymbols},{cfg.RS_NDATA})")
        print(f"  Max Correct:  {cfg.RS_MAX_CORRECT} bytes")
        print(f"  Interleave:   depth={cfg.INTERLEAVE_DEPTH}")
        print(f"  CRC:          CRC-16-CCITT (poly=0x{cfg.CRC_POLY:04X})")
        print(f"  ── Transport ──")
        print(f"  ARQ Window:   {cfg.ARQ_WINDOW_SIZE}")
        print(f"  Max Retries:  {cfg.ARQ_MAX_RETRIES}")
        print(f"  ACK Timeout:  {cfg.ARQ_ACK_TIMEOUT_MS}ms")
        print(f"  EWMA α:       {cfg.ARQ_FLOW_EWMA_ALPHA}")
        print(f"  ── Application ──")
        print(f"  Compression:  {cfg.COMPRESSION_ALGO}")
        print(f"  Max File:     {cfg.MAX_FILE_SIZE / 1024 / 1024:.1f} MB")
        # Card #77: report what will actually be applied — HMAC is only active
        # when a key exists; hmac_enabled alone never signs anything.
        hmac_key = resolve_hmac_key()
        if hmac_key:
            print("  HMAC:         enabled (key from config)")
        elif cfg.HMAC_ENABLED:
            print("  HMAC:         disabled (hmac_enabled set but no hmac_key — nothing is signed)")
        else:
            print("  HMAC:         disabled")
        print(f"  ── Session ──")
        print(f"  DB Path:      {cfg.DEFAULT_DB_PATH}")
        print(f"{'═' * 60}")
        return 0


async def cmd_test(args) -> int:
    """Handle the 'test' subcommand — run a loopback transfer test.

    On an interactive terminal the run drives a compact A↔B dashboard
    (``DualTransferDisplay``): both ends of the simulated link side by side,
    with a shared log, so the pair is observable from one terminal the way two
    real nodes are from two screens.  ``--live`` / ``--no-live`` override the
    TTY autodetection.
    """
    import tempfile

    print(f"\n{'═' * 60}")
    print(f"  PTAC Loopback Transfer Test")
    print(f"{'═' * 60}")

    from ptac.radio.loopback import create_loopback_pair

    radio_a, radio_b = create_loopback_pair(
        error_rate=args.error_rate,
        burst_error_len=args.burst_errors,
        latency_ms=args.latency,
        ber=args.ber,
        half_duplex=args.half_duplex,
    )
    await radio_a.initialize()
    await radio_b.initialize()

    # Create a test file
    test_size = args.size
    with tempfile.NamedTemporaryFile(
        mode="wb", suffix=".bin", delete=False, dir="."
    ) as tmp:
        content = os.urandom(test_size)
        tmp.write(content)
        src_path = tmp.name

    original_hash = hashlib.sha256(content).hexdigest()
    print(f"  Test file:    {src_path}")
    print(f"  Size:         {test_size:,} bytes")
    print(f"  SHA-256:      {original_hash[:32]}…")
    print(f"  Packet corruption rate: {args.error_rate}")
    print(f"  Bit error rate (BER):   {args.ber}")
    print(f"  Burst errors: {args.burst_errors}")
    print(f"  Latency:      {args.latency}ms")
    print(f"  Medium:       {'half-duplex shared (collisions on)' if args.half_duplex else 'full-duplex (no collisions)'}")
    print()

    # Card #77: --hmac-key (else the YAML key) signs on TX and verifies on RX;
    # --rx-hmac-key overrides the RX side ("" = keyless receiver).
    hmac_key = resolve_hmac_key(getattr(args, "hmac_key", ""))
    rx_flag = getattr(args, "rx_hmac_key", None)
    rx_key = hmac_key if rx_flag is None else bytes.fromhex(rx_flag)
    node_tx = PTACNode(radio=radio_a, compression=args.compression, hmac_key=hmac_key, db_path=":memory:")
    node_rx = PTACNode(radio=radio_b, compression=args.compression, hmac_key=rx_key, db_path=":memory:")
    # Telemetría de ambos extremos en archivos separados (sólo lectura).
    tel_file = getattr(args, "telemetry_file", "ptac_telemetry.jsonl")
    tel_tx = _start_telemetry(node_tx, args, path=tel_file)
    tel_rx = _start_telemetry(node_rx, args, path=_telemetry_rx_path(tel_file))

    # Compact A↔B dashboard: the same two panels a real pair shows on two
    # screens, side by side on one terminal.  Off by default on a non-TTY.
    from ptac.ui import attach_log_panel, detach_log_panel
    display = None
    log_panel = None
    driver = None
    compressed_size = 0
    est_frames = 1
    try:
        # Same estimate send_file will use, so the panel's denominator is the
        # real compressed frame count and not the raw file size.
        compressed_size = len(compress_data(content, args.compression))
        est_frames = max(1, (compressed_size + cfg.PAYLOAD_MAX_SIZE - 1)
                         // cfg.PAYLOAD_MAX_SIZE)
        display = _make_dual_display(
            args, label=f"{test_size:,} B · {args.compression.upper()}"
        )
        if display is not None:
            display.start()
            log_panel = attach_log_panel(display)
            display.add_log(f"A (TX) → B (RX) · {src_path}")
            driver = asyncio.create_task(_drive_dual_display(
                display, node_tx, node_rx, os.path.basename(src_path),
                test_size, est_frames, compressed_size,
            ))

        # Run sender and receiver concurrently
        send_task = asyncio.create_task(node_tx.send_file(src_path))
        recv_task = asyncio.create_task(node_rx.receive_file(output_dir="./test_received"))

        # Cancel the sister task as soon as one fails so a dead TX does not
        # wait out the 300 s RX timeout; awaiting it lets its cleanup run
        # (receive_file aborts the sink and leaves the .part resumable).
        await asyncio.wait([send_task, recv_task], return_when=asyncio.FIRST_EXCEPTION)
        for _task in (send_task, recv_task):
            if not _task.done():
                _task.cancel()
                await asyncio.gather(_task, return_exceptions=True)

        results = await asyncio.gather(send_task, recv_task, return_exceptions=True)

        tx_metrics = results[0] if not isinstance(results[0], Exception) else None
        rx_path = results[1] if not isinstance(results[1], Exception) else None

        exit_code = 0
        if isinstance(results[0], Exception):
            print(f"  TX ERROR: {results[0]}")
            exit_code = 1
        if isinstance(results[1], Exception):
            print(f"  RX ERROR: {results[1]}")
            exit_code = 1

        if display is not None:
            if driver is not None and not driver.done():
                driver.cancel()
                await asyncio.gather(driver, return_exceptions=True)
            if exit_code == 0:
                display.node("A").update_progress(test_size, est_frames)
                display.node("A").set_status("COMPLETE")
                display.node("B").update_progress(test_size, est_frames)
                display.node("B").set_status("COMPLETE")
                display.add_log("Transfer complete · SHA-256 verified", level="INFO")
            else:
                display.set_status("FAILED")
            await asyncio.sleep(0.6)  # let the operator read the final panel
            display.stop()
            display = None  # the finally must not stop it twice

        if tx_metrics and rx_path:
            # Verify received file
            with open(rx_path, "rb") as f:
                received_data = f.read()
            received_hash = hashlib.sha256(received_data).hexdigest()

            print(f"\n  ── Results ──")
            print(f"  TX Frames:    {tx_metrics.frames_sent}")
            print(f"  TX Acked:     {tx_metrics.frames_acked}")
            print(f"  Retransmits:  {tx_metrics.frames_retransmitted}")
            print(f"  Throughput:   {tx_metrics.throughput_bps / 1000:.1f} kbps")
            print(f"  Duration:     {tx_metrics.end_time - tx_metrics.start_time:.1f}s")
            print(f"  SHA-256 match: {'✓ YES' if original_hash == received_hash else '✗ NO'}")

            if original_hash == received_hash:
                print(f"\n  ✅ LOOPBACK TEST PASSED — File integrity verified!")
                # Cleanup
                os.unlink(rx_path)
            else:
                print(f"\n  ❌ LOOPBACK TEST FAILED — Hash mismatch!")
                exit_code = 1

        return exit_code

    finally:
        if driver is not None and not driver.done():
            driver.cancel()
            await asyncio.gather(driver, return_exceptions=True)
        if display is not None:
            display.stop()
        # Console handler back, then the warnings the transient dashboard took
        # with it: same contract as the single-node send/receive dashboards.
        detach_log_panel(log_panel)
        if log_panel is not None:
            log_panel.replay_warnings()
        for _tel in (tel_tx, tel_rx):
            if _tel is not None:
                await _tel.stop()
        node_tx.close()
        node_rx.close()
        os.unlink(src_path)
        await radio_a.close()
        await radio_b.close()


def cmd_info(_args) -> int:
    """Handle the 'info' subcommand — show system information."""
    from ptac import config as cfg  # BUG-04: single source of truth
    print(f"\n{'═' * 60}")
    print(f"  PTAC — Protocolo de Transmisión de Archivos Críticos")
    print(f"{'═' * 60}")
    print(f"  Version:      {__version__}")
    print(f"  Author:       Bruno Moraga Torres")
    print(f"  University:   UNAB — Ingeniería en Computación e Informática")
    print(f"  Frequency:    {cfg.RF_FREQUENCY_HZ / 1e6:.2f} MHz (ISM Chile)")
    print(f"  Modulation:   {cfg.RF_MODULATION} @ {cfg.RF_DATA_RATE_BPS / 1000:.0f} kbps")
    print(f"  FEC:          Reed-Solomon RS({cfg.RS_NSymbols},{cfg.RS_NDATA})"
          f" — {cfg.RS_MAX_CORRECT} byte correction (shortened RS(255,193))")
    print(f"  Integrity:    CRC-16-CCITT (in-FEC block) + SHA-256 end-to-end")
    print(f"  Compression:  {cfg.COMPRESSION_ALGO.upper()} (30-50% reduction)")
    print(f"  Transport:    Selective-Repeat ARQ (window={cfg.ARQ_WINDOW_SIZE},"
          f" retries={cfg.ARQ_MAX_RETRIES}, EWMA timeout)")
    print(f"  Payload:      {cfg.PAYLOAD_MAX_SIZE} B/chunk (derived from RS params)")
    print(f"  Auth:         HMAC-SHA256/64 (optional, no encryption)")
    print(f"  Max File:     ~{cfg.MAX_FILE_SIZE / 1024 / 1024:.1f} MB")
    print(f"  Hardware:     Pi Zero 2W + Pi Pico RP2040 + CC1101")
    print(f"  Philosophy:   \"Autenticidad sin Ocultamiento\"")
    print(f"{'═' * 60}")

    # Check dependencies
    print(f"\n  ── Dependencies ──")
    deps = [
        ("reedsolo", "Reed-Solomon FEC"),
        ("lz4", "LZ4 compression"),
        ("yaml", "YAML config (PyYAML)"),
        ("serial_asyncio", "Async serial (pyserial-asyncio)"),
    ]
    for mod, desc in deps:
        try:
            __import__(mod)
            print(f"  ✓ {mod:<20} {desc}")
        except ImportError:
            print(f"  ✗ {mod:<20} {desc}  (not installed)")
    print(f"{'═' * 60}")
    return 0


# ═══════════════════════════════════════════════════════════════════════════════
#  Argument Parser
# ═══════════════════════════════════════════════════════════════════════════════

def _hex_key(value: str) -> str:
    """argparse type: an HMAC key must be hex (card #77) — fail at parse time."""
    try:
        bytes.fromhex(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"HMAC key must be an even-length hex string, got {value!r}") from None
    return value


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="ptac",
        description=(
            "PTAC — Protocolo de Transmisión de Archivos Críticos\n"
            "Critical file transfer over 433.95 MHz RF (CC1101)"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python main.py send map.pdf                   # Send a file via hardware radio\n"
            "  python main.py send map.pdf --loopback        # Send via loopback (test mode)\n"
            "  python main.py receive                        # Listen for incoming files\n"
            "  python main.py receive --output-dir ./rx      # Save to custom directory\n"
            "  python main.py test --size 10000              # Run loopback test (10 KB)\n"
            "  python main.py test --error-rate 0.1          # Test with 10%% error rate\n"
            "  python main.py config --generate              # Generate default config file\n"
            "  python main.py status                         # List all sessions\n"
            "  python main.py info                           # Show system info\n"
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"PTAC v{__version__}",
    )
    parser.add_argument(
        "--config", "-c", type=str, default="",
        help="Path to ptac_config.yaml (overrides defaults)",
    )
    parser.add_argument(
        "--log-level", type=str, default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging level (default: INFO)",
    )
    parser.add_argument(
        "--log-file", type=str, default="",
        help="Log to file in addition to stdout",
    )
    parser.add_argument(
        "--tui", action="store_true",
        help="Use the terminal UI launcher (default with no subcommand: the GUI)",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # ── send ──
    send_p = subparsers.add_parser("send", help="Send a file via PTAC")
    send_p.add_argument("file", type=str, help="Path to file to send")
    send_p.add_argument("--identify", type=str, default="", help="Identify station via Morse code before sending")
    send_p.add_argument("--peer", type=str, default="RF", help="Peer address/name (recorded locally)")
    send_p.add_argument("--station", type=str, default="",
                        help="This station's name, sent in FILE_META so the receiver records "
                             "it as its peer (default: --identify callsign, else hostname)")
    send_p.add_argument("--loopback", action="store_true", help="Use LoopbackRadio (testing)")
    send_p.add_argument("--loopback-port", type=int, default=17012, help="TCP port for inter-process loopback")
    send_p.add_argument("--port", type=str, default="auto", help="UART port (default: auto-detect)")
    send_p.add_argument("--baudrate", type=int, default=cfg.PICO_UART_BAUDRATE, help="UART baudrate")
    send_p.add_argument("--compression", type=str, default=cfg.COMPRESSION_ALGO,
                         choices=["lz4", "none"], help="Compression algorithm")
    send_p.add_argument("--hmac-key", type=_hex_key, default="", help="HMAC-SHA256/64 key (hex)")
    send_p.add_argument("--db", type=str, default=cfg.DEFAULT_DB_PATH, help="SQLite DB path")
    send_p.add_argument("--metrics-dir", type=str, default=cfg.METRICS_DIR, help="Metrics output dir")
    send_p.add_argument("--skip-syn", action="store_true",
                        help="Simplex mode: transmit without SYN/SYN-ACK handshake "
                             "(receiver must also use --skip-syn)")
    send_p.add_argument("--no-size-limit", action="store_true",
                        help="Lab/debug: disable the 7.5 MB file size limit "
                             "(RAM and 16-bit seq warnings apply)")
    _add_telemetry_args(send_p)

    # ── identify ──
    id_p = subparsers.add_parser("identify", help="Send Morse code ID only")
    id_p.add_argument("callsign", type=str, help="Callsign to transmit in Morse")
    id_p.add_argument("--loopback", action="store_true", help="Use LoopbackRadio (testing)")
    id_p.add_argument("--port", type=str, default="auto", help="UART port (default: auto-detect)")
    id_p.add_argument("--baudrate", type=int, default=cfg.PICO_UART_BAUDRATE, help="UART baudrate")

    # ── receive ──
    recv_p = subparsers.add_parser("receive", help="Receive files via PTAC")
    recv_p.add_argument("--output-dir", type=str, default=cfg.RECEIVE_DIR, help="Output directory")
    recv_p.add_argument("--timeout", type=float, default=300.0, help="Receive timeout (seconds)")
    recv_p.add_argument("--loopback", action="store_true", help="Use LoopbackRadio (testing)")
    recv_p.add_argument("--loopback-port", type=int, default=17012, help="TCP port for inter-process loopback")
    recv_p.add_argument("--port", type=str, default="auto", help="UART port (default: auto-detect)")
    recv_p.add_argument("--baudrate", type=int, default=cfg.PICO_UART_BAUDRATE, help="UART baudrate")
    recv_p.add_argument("--compression", type=str, default=cfg.COMPRESSION_ALGO,
                         choices=["lz4", "none"], help="Compression algorithm")
    recv_p.add_argument("--hmac-key", type=_hex_key, default="", help="HMAC-SHA256/64 key (hex)")
    recv_p.add_argument("--db", type=str, default=cfg.DEFAULT_DB_PATH, help="SQLite DB path")
    recv_p.add_argument("--skip-syn", action="store_true",
                        help="Simplex mode: listen directly for FILE_META, no SYN handshake")
    recv_p.add_argument("--reply-guard-ms", type=float, default=None,
                        help="Wait this long after hearing a frame before replying, so a "
                             "slow sender host has re-armed RX (half-duplex turnaround). "
                             f"Default: {cfg.ARQ_REPLY_GUARD_CONTINUOUS_MS:g} ms with "
                             f"continuous-RX firmware (>= 0.5.2), else {cfg.ARQ_REPLY_GUARD_MS:g} ms")
    _add_telemetry_args(recv_p)

    # ── status ──
    stat_p = subparsers.add_parser("status", help="Show transfer sessions")
    stat_p.add_argument("--session-id", type=str, default="", help="Session ID to query")
    stat_p.add_argument("--db", type=str, default=cfg.DEFAULT_DB_PATH, help="SQLite DB path")

    # ── config ──
    cfg_p = subparsers.add_parser("config", help="Configuration management")
    cfg_p.add_argument("--generate", action="store_true", help="Generate default config file")
    cfg_p.add_argument("--path", type=str, default="", help="Output path for generated config")

    # ── test ──
    test_p = subparsers.add_parser("test", help="Run loopback transfer test")
    test_p.add_argument("--size", type=int, default=5000, help="Test file size (bytes)")
    test_p.add_argument("--error-rate", type=float, default=0.0,
                        help="Packet corruption rate [0.0-1.0] — one corrupted byte/burst "
                             "per packet with this probability (NOT a bit error rate)")
    test_p.add_argument("--ber", type=float, default=0.0,
                        help="True bit error rate [0.0-1.0] — flips each received bit "
                             "independently (BUG-25). 1%% BER destroys ~100%% of 243 B packets")
    test_p.add_argument("--burst-errors", type=int, default=0, help="Burst error length (bytes)")
    test_p.add_argument("--latency", type=float, default=0.0, help="Simulated latency (ms)")
    test_p.add_argument("--half-duplex", action="store_true",
                        help="Share one simulated frequency: real airtime + collision loss "
                             "(BUG-25). Default is full-duplex (no collisions)")
    test_p.add_argument("--compression", type=str, default=cfg.COMPRESSION_ALGO,
                         choices=["lz4", "none"], help="Compression algorithm")
    test_p.add_argument("--hmac-key", type=_hex_key, default="",
                        help="HMAC-SHA256/64 key (hex) for both nodes (default: YAML hmac_key)")
    test_p.add_argument("--rx-hmac-key", type=_hex_key, default=None,
                        help="Receiver key override (hex); \"\" = keyless receiver")
    live_group = test_p.add_mutually_exclusive_group()
    live_group.add_argument("--live", action="store_true",
                            help="Force the compact A↔B live dashboard "
                                 "(default: only on an interactive terminal)")
    live_group.add_argument("--no-live", action="store_true",
                            help="Never draw the live dashboard (plain output)")
    _add_telemetry_args(test_p)

    # ── info ──
    subparsers.add_parser("info", help="Show PTAC system information")

    return parser


# ═══════════════════════════════════════════════════════════════════════════════
#  Entry Point
# ═══════════════════════════════════════════════════════════════════════════════

def _choose_launcher(args) -> Optional[dict]:
    """Pick the configuration UI and return its launch dict (card #78).

    ``--tui`` forces the terminal launcher (``ptac.tui.run_tui``); otherwise the
    Tkinter GUI (``ptac.gui.run_gui``) is used and falls back to the TUI when Tk
    is missing or cannot open a display.  Either way the returned dict is fed to
    the *same* ``cmd_*`` dispatch below — one execution path, two front-ends.
    """
    if getattr(args, "tui", False):
        from ptac.tui import run_tui
        return run_tui()
    try:
        from ptac.gui import gui_available, run_gui
        if gui_available():
            try:
                return run_gui()
            except Exception as exc:  # noqa: BLE001 — no display / Tcl error
                logger.warning("GUI no disponible (%s) — usando la TUI (--tui)", exc)
    except Exception as exc:  # noqa: BLE001 — Tk missing or broken
        logger.warning("GUI no disponible (%s) — usando la TUI (--tui)", exc)
    from ptac.tui import run_tui
    return run_tui()


def main() -> int:
    """CLI entry point."""
    # BUG-32: load the YAML config BEFORE building the parser, so argparse
    # defaults that read cfg.X (baudrate, db path, dirs…) reflect the file.
    # A tiny pre-parser reads only --config without touching the real parser.
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config", "-c", type=str, default="")
    pre_args, _ = pre.parse_known_args()
    if pre_args.config:
        try:
            load_config(pre_args.config)
        except Exception as e:
            print(f"Error loading config: {e}", file=sys.stderr)
            return 1

    parser = build_parser()
    args = parser.parse_args()

    if args.config:
        print(f"Loaded config: {args.config}")

    # Setup logging
    setup_logging(level=args.log_level, log_file=args.log_file)

    if not args.command:
        try:
            launch = _choose_launcher(args)
        except ImportError:
            # Neither the GUI nor the TUI could be imported — just show help.
            parser.print_help()
            return 0
        if not launch:
            return 0

        # Same Namespace the TUI fills in: one execution path for both UIs.
        for k, v in launch.items():
            setattr(args, k, v)

        # --config / --log-level / --log-file are consumed before the launcher
        # runs, so re-apply them if the chosen UI changed them (GUI advanced tab).
        if launch.get("config"):
            try:
                load_config(launch["config"])
            except Exception as e:
                print(f"Error loading config: {e}", file=sys.stderr)
                return 1
        if launch.get("log_level") or launch.get("log_file"):
            setup_logging(level=launch.get("log_level") or args.log_level,
                          log_file=launch.get("log_file") or args.log_file)

    # Dispatch
    if args.command == "send":
        return asyncio.run(cmd_send(args))
    elif args.command == "identify":
        return asyncio.run(cmd_identify(args))
    elif args.command == "receive":
        return asyncio.run(cmd_receive(args))
    elif args.command == "status":
        return asyncio.run(cmd_status(args))
    elif args.command == "config":
        return cmd_config(args)
    elif args.command == "test":
        return asyncio.run(cmd_test(args))
    elif args.command == "info":
        return cmd_info(args)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
