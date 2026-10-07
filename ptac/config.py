# -*- coding: utf-8 -*-
"""
PTAC Configuration Constants
=============================
Central configuration for all protocol layers.
Hardware: CC1101 @ 433.95 MHz, 2-GFSK, 250 kbps.

Supports runtime override via ``ptac_config.yaml``.
Call ``load_config(path)`` to load a YAML config file.
"""

import os
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, Optional


# ═══════════════════════════════════════════════════════════════════════════════
# Physical / RF Layer (CC1101) — defaults
# ═══════════════════════════════════════════════════════════════════════════════

RF_FREQUENCY_HZ = 433_950_000       # 433.95 MHz (Chile ISM band)
RF_MODULATION = "2-GFSK"
RF_DATA_RATE_BPS = 250_000          # 250 kbps
RF_DEVIATION_HZ = 127_000           # ±127 kHz deviation (2-GFSK, DEVIATN=0x62 per SWRS061)
RF_TX_POWER_DBM = 0                 # 0 dBm (lab mode, Aspirant CD3ILE)
RF_CHANNEL_BW_KHZ = 542             # ≈541.7 kHz RX filter (MDMCFG4=0x2D, SWRS061)
RF_SYNC_WORD = 0xD391               # Sync word

# Pico UART connection (hardware-only)
PICO_UART_PORT = "/dev/serial0"     # Pi Zero 2W UART
# 921600 bps — binary framing (no hex) makes the UART fast enough to not
# be the bottleneck; 115200 + hex ASCII was ~2x overhead (card 62).
PICO_UART_BAUDRATE = 921600
PICO_UART_TIMEOUT = 0.5             # seconds
USE_LOOPBACK = False                # Use LoopbackRadio for testing


# ═══════════════════════════════════════════════════════════════════════════════
# Link Layer (Reed-Solomon + CRC-16 + Interleaving)
# ═══════════════════════════════════════════════════════════════════════════════

MAX_PACKET_SIZE = 255               # Max CC1101 packet (bytes)
RS_NSymbols = 240                   # Shortened Reed-Solomon codeword length
RS_NDATA = 178                      # Reed-Solomon data symbols
RS_PARITY = RS_NSymbols - RS_NDATA  # 62 parity symbols
RS_MAX_CORRECT = RS_PARITY // 2     # 31 byte correction capability
CRC_POLY = 0x1021                   # CRC-16-CCITT polynomial
CRC_INIT = 0xFFFF                   # CRC-16 initial value
INTERLEAVE_DEPTH = 16               # Block interleaving depth
CRC_BYTES = 2                       # CRC-16 trailer length
LINK_ENVELOPE_BYTES = 3             # [SOH:1][len:2] wire envelope


# ═══════════════════════════════════════════════════════════════════════════════
# Transport Layer (ARQ Selective Repeat)
# ═══════════════════════════════════════════════════════════════════════════════

ARQ_WINDOW_SIZE = 16                # Sliding window size (frames)
# Block ACK: the receiver answers once per this many DATA frames (plus the last
# frame, repairs, and stream pauses).  1 = ACK every frame (pre-0.6 behaviour).
ARQ_ACK_EVERY = 16
ARQ_MAX_RETRIES = 5                 # Max retransmission attempts per frame
ARQ_ACK_TIMEOUT_MS = 2000           # Initial ACK timeout (ms) — adapted by EWMA
ARQ_SESSION_TIMEOUT_S = 300         # Global ARQ session timeout (BUG-13)
ARQ_FILE_END_MAX_RETRIES = 5        # FILE_END retransmissions awaiting FILE_ACK (BUG-22)
ARQ_KEEPALIVE_INTERVAL_MS = 5000    # Keepalive interval (ms)
# Half-duplex reply guard (ms): minimum time between receiving a frame and
# transmitting the reply.  The sender re-arms RX only after a host↔Pico
# turnaround (13.6 ms measured on Linux; longer on slower hosts), and a reply
# that lands before that is lost — every ACK, on a slow host: the
# Windows→Ubuntu failure.  Timing-faithful loopback (PicoTiming): without a
# guard the link dies once the sender's turnaround passes ~28 ms; the
# default tolerates a sender turnaround up to ~48 ms.
ARQ_REPLY_GUARD_MS = 20
# Same guard when the peer's firmware listens continuously (>= 0.5.2): it is
# already in RX the moment it stops transmitting, so only the radio's own
# switch time needs covering.  Measured: 18.3 kbps vs 14.4 at 20 ms, 0 retx.
ARQ_REPLY_GUARD_CONTINUOUS_MS = 2
ARQ_FLOW_EWMA_ALPHA = 0.125         # EWMA alpha for adaptive timeout (RFC 6298)
SESSION_ID_BYTES = 8                # Random session ID length (binary).  64 bits:
                                    # unique enough for a node's DB and for pairs
                                    # sharing a channel; every byte here is a byte
                                    # of payload lost from EVERY frame, ACKs too.
ARQ_HEADER_BYTES = 6                # [type:1][seq:2][sid_len:1][payload_len:2]

# Reactive gap NACK (card #72) — the RX asks for exactly the chunks it is
# missing instead of waiting for the sender's per-frame RTO.  The idle timer
# measures time since the last *contiguity* advance (a change of
# _recv_expected), never since the last frame received: a burst of buffered
# in-window frames that does not fill the hole must NOT keep resetting it.
ARQ_RX_NACK_IDLE_MS = 1500          # no-contiguity-progress before a gap NACK
ARQ_NACK_MIN_INTERVAL_MS = 1000     # rate-limit between successive gap NACKs
ARQ_NACK_MAX_PER_SESSION = 64       # per-session budget; then fall back to the
                                    # existing no-progress budget (no NACK storm)


# ═══════════════════════════════════════════════════════════════════════════════
# Derived sizes (BUG-05 — single source of truth)
# ═══════════════════════════════════════════════════════════════════════════════
#
# Wire budget for one FEC-protected packet:
#
#   RS information bytes (RS_NDATA)
#     = CRC-16 in-block trailer (2)
#     + ARQ header (6)
#     + session ID as raw bytes (SESSION_ID_BYTES; ARQFrame sends the canonical
#       hex ID in binary, card #69)
#     + payload  ← PAYLOAD_MAX_SIZE
#
# Everything the link layer emits must additionally fit the CC1101
# packet limit: envelope (3) + RS codeword (≤ RS_NSymbols; the interleaver
# adds no header or padding) = 243 ≤ MAX_PACKET_SIZE.


def _derive_payload_max_size() -> int:
    """Max application payload per ARQ frame, derived from RS parameters."""
    return RS_NDATA - CRC_BYTES - ARQ_HEADER_BYTES - SESSION_ID_BYTES


PAYLOAD_MAX_SIZE = _derive_payload_max_size()  # 178 - 2 - 6 - 8 = 162


# ═══════════════════════════════════════════════════════════════════════════════
# Application Layer
# ═══════════════════════════════════════════════════════════════════════════════

COMPRESSION_ALGO = "lz4"            # "lz4" or "none"
LZ4_BLOCK_SIZE = 65536              # 64 KiB compression block
SHA256_DIGEST_BYTES = 32            # SHA-256 hash length
FILE_METADATA_FIELDS = ["f", "s", "c", "h"]  # name, size, comp. size, sha256 (v1.1)
MAX_FILE_SIZE = 7_864_320           # ~7.5 MB — safely below the 16-bit seq
                                    # ceiling: 65535 chunks × PAYLOAD_MAX_SIZE
HMAC_ENABLED = False                # HMAC-SHA256/64 authentication
HMAC_KEY = b""                      # Pre-shared key (bytes)


# ═══════════════════════════════════════════════════════════════════════════════
# Session Management
# ═══════════════════════════════════════════════════════════════════════════════

DEFAULT_DB_PATH = "ptac_sessions.db"

# ═══════════════════════════════════════════════════════════════════════════════
# Output Directories
# ═══════════════════════════════════════════════════════════════════════════════

RECEIVE_DIR = "./received"
METRICS_DIR = "./metrics"

# Staging for crash-safe reception (card #73): accepted chunks are written
# to "{session_id}{STAGING_SUFFIX}" by seq offset, fsync'd, and only promoted
# to the final name with os.replace() after SHA-256 verifies.  A power cut
# mid-transfer leaves an inspectable .part, never a truncated final file.
STAGING_SUFFIX = ".part"


# ═══════════════════════════════════════════════════════════════════════════════
# Error Codes (from PTAC.md §CÓDIGOS DE ERROR)
# ═══════════════════════════════════════════════════════════════════════════════

class ErrorCode(IntEnum):
    """PTAC error codes."""
    SUCCESS = 0x00
    TIMEOUT_SYN_ACK = 0x01
    TIMEOUT_END_ACK = 0x02
    MAX_RETRANSMISSIONS = 0x03
    RS_IRREPARABLE = 0x04
    SHA256_MISMATCH = 0x05
    HMAC_INVALID = 0x06
    SESSION_ABORTED = 0x07
    BUFFER_FULL = 0x08
    UNKNOWN = 0xFF


# ═══════════════════════════════════════════════════════════════════════════════
# Frame Types
# ═══════════════════════════════════════════════════════════════════════════════

class FrameType(IntEnum):
    """PTAC frame types — full protocol."""
    DATA = 0x01
    ACK = 0x02
    NACK = 0x03
    SESSION_OPEN = 0x10
    SESSION_CLOSE = 0x11
    FILE_META = 0x20
    FILE_DATA = 0x21
    FILE_END = 0x22
    FILE_ACK = 0x23
    HEARTBEAT = 0x30
    ABORT = 0xFF


# ═══════════════════════════════════════════════════════════════════════════════
# Data Classes
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class SessionInfo:
    """Tracks an active transfer session."""
    session_id: str
    peer_address: str
    started_at: float = 0.0
    file_name: str = ""
    file_size: int = 0
    file_hash: str = ""
    status: str = "open"  # open | transferring | completed | failed


@dataclass
class TransferMetrics:
    """Metrics collected during a file transfer."""
    session_id: str = ""
    frames_sent: int = 0
    frames_acked: int = 0
    frames_retransmitted: int = 0
    nacks_sent: int = 0        # reactive gap NACKs emitted by RX (card #72)
    nacks_received: int = 0    # reactive gap NACKs acted on by TX (card #72)
    frames_foreign_dropped: int = 0  # frames from another session discarded (card #71)
    bytes_sent: int = 0
    bytes_payload: int = 0
    start_time: float = 0.0
    end_time: float = 0.0
    fer: float = 0.0       # Frame Error Rate
    pdr: float = 0.0       # Packet Delivery Ratio
    throughput_bps: float = 0.0
    latency_ms: float = 0.0
    # Quality of the frames this node *heard* (card #69): from CC1101 LQI/RSSI/
    # FREQEST of each received frame.  rx_quality_frames == 0 means "no telemetry"
    # (loopback, old firmware) — the averages are then meaningless zeros.
    rx_quality_frames: int = 0
    lqi_avg: float = 0.0       # 0..127, lower is better
    lqi_max: int = 0           # worst frame of the transfer
    rssi_avg_dbm: float = 0.0
    foff_avg_hz: float = 0.0   # signed carrier offset, FREQEST * 1587 Hz

    def to_dict(self) -> dict:
        return self.__dict__


@dataclass
class RxQualityStats:
    """Running aggregate of per-frame radio quality (card #69 phase 1)."""
    frames: int = 0
    lqi_sum: int = 0
    lqi_max: int = 0
    rssi_sum: float = 0.0
    foff_sum: int = 0

    def add(self, q: dict) -> None:
        """Fold in one frame's ``{"lqi", "rssi_dbm", "foff_hz"}`` reading."""
        self.frames += 1
        self.lqi_sum += q["lqi"]
        self.lqi_max = max(self.lqi_max, q["lqi"])
        self.rssi_sum += q["rssi_dbm"]
        self.foff_sum += q["foff_hz"]

    def fill(self, metrics: "TransferMetrics") -> "TransferMetrics":
        n = self.frames
        metrics.rx_quality_frames = n
        if n:
            metrics.lqi_avg = self.lqi_sum / n
            metrics.lqi_max = self.lqi_max
            metrics.rssi_avg_dbm = self.rssi_sum / n
            metrics.foff_avg_hz = self.foff_sum / n
        return metrics


# ═══════════════════════════════════════════════════════════════════════════════
# Config Validation (BUG-14)
# ═══════════════════════════════════════════════════════════════════════════════

def validate_config() -> None:
    """Fail fast on out-of-range configuration values.

    Raises :class:`ValueError` with a descriptive message naming the
    offending setting, so misconfigured ``ptac_config.yaml`` files produce
    actionable errors at startup instead of cryptic runtime failures.
    """
    checks = [
        ("MAX_PACKET_SIZE", MAX_PACKET_SIZE, 32, 255),
        ("RS_NSymbols", RS_NSymbols, 3, 255),
        ("RS_NDATA", RS_NDATA, 1, RS_NSymbols - 2),
        ("RS_PARITY", RS_PARITY, 2, RS_NSymbols - 1),
        ("CRC_POLY", CRC_POLY, 0x0001, 0xFFFF),
        ("CRC_INIT", CRC_INIT, 0x0000, 0xFFFF),
        ("INTERLEAVE_DEPTH", INTERLEAVE_DEPTH, 2, 64),
        ("ARQ_WINDOW_SIZE", ARQ_WINDOW_SIZE, 1, 64),
        ("ARQ_MAX_RETRIES", ARQ_MAX_RETRIES, 1, 100),
        ("ARQ_ACK_TIMEOUT_MS", ARQ_ACK_TIMEOUT_MS, 50, 60_000),
        ("ARQ_REPLY_GUARD_MS", ARQ_REPLY_GUARD_MS, 0, 500),
        ("ARQ_SESSION_TIMEOUT_S", ARQ_SESSION_TIMEOUT_S, 10, 86_400),
        ("ARQ_FILE_END_MAX_RETRIES", ARQ_FILE_END_MAX_RETRIES, 1, 100),
        ("SESSION_ID_BYTES", SESSION_ID_BYTES, 8, 32),
        ("PAYLOAD_MAX_SIZE", PAYLOAD_MAX_SIZE, 16, RS_NDATA - CRC_BYTES - ARQ_HEADER_BYTES),
        ("PICO_UART_BAUDRATE", PICO_UART_BAUDRATE, 1200, 1_000_000),
        ("MAX_FILE_SIZE", MAX_FILE_SIZE, 1, 0xFFFF * PAYLOAD_MAX_SIZE),
        ("LZ4_BLOCK_SIZE", LZ4_BLOCK_SIZE, 1024, 4 * 1024 * 1024),
    ]
    for name, value, lo, hi in checks:
        if not (lo <= value <= hi):
            raise ValueError(
                f"PTAC config: {name} = {value} fuera de rango [{lo}, {hi}]"
            )
    if not (0.0 < ARQ_FLOW_EWMA_ALPHA < 1.0):
        raise ValueError(
            f"PTAC config: ARQ_FLOW_EWMA_ALPHA = {ARQ_FLOW_EWMA_ALPHA} "
            f"fuera de rango (0.0, 1.0)"
        )
    if COMPRESSION_ALGO not in ("lz4", "none"):
        raise ValueError(
            f"PTAC config: COMPRESSION_ALGO = {COMPRESSION_ALGO!r} "
            f"debe ser 'lz4' o 'none'"
        )


validate_config()  # Fail fast at import time (BUG-14)


# ═══════════════════════════════════════════════════════════════════════════════
# YAML Config Loader
# ═══════════════════════════════════════════════════════════════════════════════

def _deep_get(d: dict, *keys, default=None):
    """Safely navigate nested dicts."""
    for key in keys:
        if isinstance(d, dict):
            d = d.get(key, default)
        else:
            return default
    return d


def load_config(path: str) -> Dict[str, Any]:
    """Load a YAML config file and apply overrides to module globals.

    Parameters
    ----------
    path : str
        Path to the ``ptac_config.yaml`` file.

    Returns
    -------
    dict
        The parsed YAML configuration.
    """
    try:
        import yaml
    except ImportError:
        raise ImportError(
            "PyYAML is required to load config files. "
            "Install with: pip install pyyaml"
        )

    if not os.path.isfile(path):
        raise FileNotFoundError(f"Config file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    # Apply overrides to module globals
    g = globals()

    # Radio
    radio = cfg.get("radio", {})
    if radio.get("frequency_hz") is not None:
        g["RF_FREQUENCY_HZ"] = int(radio["frequency_hz"])
    if radio.get("modulation") is not None:
        g["RF_MODULATION"] = str(radio["modulation"])
    if radio.get("data_rate_bps") is not None:
        g["RF_DATA_RATE_BPS"] = int(radio["data_rate_bps"])
    if radio.get("deviation_hz") is not None:
        g["RF_DEVIATION_HZ"] = int(radio["deviation_hz"])
    if radio.get("tx_power_dbm") is not None:
        g["RF_TX_POWER_DBM"] = int(radio["tx_power_dbm"])
    if radio.get("channel_bw_khz") is not None:
        g["RF_CHANNEL_BW_KHZ"] = int(radio["channel_bw_khz"])
    if radio.get("sync_word") is not None:
        g["RF_SYNC_WORD"] = int(radio["sync_word"])

    # Hardware
    hw = cfg.get("hardware", {})
    if hw.get("uart_port") is not None:
        g["PICO_UART_PORT"] = str(hw["uart_port"])
    if hw.get("uart_baudrate") is not None:
        g["PICO_UART_BAUDRATE"] = int(hw["uart_baudrate"])
    if hw.get("uart_timeout") is not None:
        g["PICO_UART_TIMEOUT"] = float(hw["uart_timeout"])
    if hw.get("use_loopback") is not None:
        g["USE_LOOPBACK"] = bool(hw["use_loopback"])

    # Link
    link = cfg.get("link", {})
    if link.get("max_packet_size") is not None:
        g["MAX_PACKET_SIZE"] = int(link["max_packet_size"])
    if link.get("rs_k") is not None:
        g["RS_NDATA"] = int(link["rs_k"])
    if link.get("rs_n") is not None:
        g["RS_NSymbols"] = int(link["rs_n"])
    if link.get("rs_parity") is not None:
        g["RS_PARITY"] = int(link["rs_parity"])
        g["RS_MAX_CORRECT"] = int(link["rs_parity"]) // 2
    if link.get("crc_polynomial") is not None:
        g["CRC_POLY"] = int(link["crc_polynomial"])
    if link.get("crc_init") is not None:
        g["CRC_INIT"] = int(link["crc_init"])
    if link.get("interleave_depth") is not None:
        g["INTERLEAVE_DEPTH"] = int(link["interleave_depth"])

    # Transport
    transport = cfg.get("transport", {})
    if transport.get("window_size") is not None:
        g["ARQ_WINDOW_SIZE"] = int(transport["window_size"])
    if transport.get("max_retries") is not None:
        g["ARQ_MAX_RETRIES"] = int(transport["max_retries"])
    if transport.get("ack_timeout_ms") is not None:
        g["ARQ_ACK_TIMEOUT_MS"] = int(transport["ack_timeout_ms"])
    if transport.get("keepalive_interval_ms") is not None:
        g["ARQ_KEEPALIVE_INTERVAL_MS"] = int(transport["keepalive_interval_ms"])
    if transport.get("ewma_alpha") is not None:
        g["ARQ_FLOW_EWMA_ALPHA"] = float(transport["ewma_alpha"])
    if transport.get("session_id_bytes") is not None:
        g["SESSION_ID_BYTES"] = int(transport["session_id_bytes"])
    if transport.get("file_end_max_retries") is not None:
        g["ARQ_FILE_END_MAX_RETRIES"] = int(transport["file_end_max_retries"])

    # Application
    app = cfg.get("application", {})
    if app.get("compression") is not None:
        g["COMPRESSION_ALGO"] = str(app["compression"])
    if app.get("lz4_block_size") is not None:
        g["LZ4_BLOCK_SIZE"] = int(app["lz4_block_size"])
    if app.get("max_file_size") is not None:
        g["MAX_FILE_SIZE"] = int(app["max_file_size"])
    if app.get("hmac_enabled") is not None:
        g["HMAC_ENABLED"] = bool(app["hmac_enabled"])
    if app.get("hmac_key") is not None:
        key_str = str(app["hmac_key"])
        g["HMAC_KEY"] = bytes.fromhex(key_str) if key_str else b""

    # Session
    session = cfg.get("session", {})
    if session.get("db_path") is not None:
        g["DEFAULT_DB_PATH"] = str(session["db_path"])

    # Output
    output = cfg.get("output", {})
    if output.get("receive_dir") is not None:
        g["RECEIVE_DIR"] = str(output["receive_dir"])
    if output.get("metrics_dir") is not None:
        g["METRICS_DIR"] = str(output["metrics_dir"])

    # Derived sizes must follow the overridden primitives (BUG-05)
    g["PAYLOAD_MAX_SIZE"] = _derive_payload_max_size()
    validate_config()

    return cfg


def resolve_hmac_key(cli_key: str = "") -> bytes:
    """Effective HMAC-SHA256/64 key (card #77).

    The ``--hmac-key`` CLI flag wins; without it the YAML ``hmac_key`` applies.
    HMAC is active iff the result is non-empty — ``hmac_enabled`` alone never
    signs anything.
    """
    return bytes.fromhex(cli_key) if cli_key else HMAC_KEY


def generate_default_config(path: str) -> None:
    """Write a default ``ptac_config.yaml`` to *path*.

    Reads the bundled default template and writes it.
    """
    import shutil
    default_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ptac_config.yaml")
    if os.path.isfile(default_path):
        shutil.copy2(default_path, path)
    else:
        # Generate inline
        content = f"""# PTAC Configuration File (auto-generated)
radio:
  frequency_hz: {RF_FREQUENCY_HZ}
  modulation: "{RF_MODULATION}"
  data_rate_bps: {RF_DATA_RATE_BPS}
  deviation_hz: {RF_DEVIATION_HZ}
  tx_power_dbm: {RF_TX_POWER_DBM}
  channel_bw_khz: {RF_CHANNEL_BW_KHZ}
  sync_word: 0x{RF_SYNC_WORD:04X}

hardware:
  uart_port: "{PICO_UART_PORT}"
  uart_baudrate: {PICO_UART_BAUDRATE}
  uart_timeout: {PICO_UART_TIMEOUT}
  use_loopback: {str(USE_LOOPBACK).lower()}

link:
  max_packet_size: {MAX_PACKET_SIZE}
  rs_n: {RS_NSymbols}
  rs_k: {RS_NDATA}
  rs_parity: {RS_PARITY}
  rs_max_correct: {RS_MAX_CORRECT}
  crc_polynomial: 0x{CRC_POLY:04X}
  crc_init: 0x{CRC_INIT:04X}
  interleave_depth: {INTERLEAVE_DEPTH}

transport:
  window_size: {ARQ_WINDOW_SIZE}
  max_retries: {ARQ_MAX_RETRIES}
  ack_timeout_ms: {ARQ_ACK_TIMEOUT_MS}
  keepalive_interval_ms: {ARQ_KEEPALIVE_INTERVAL_MS}
  ewma_alpha: {ARQ_FLOW_EWMA_ALPHA}
  session_id_bytes: {SESSION_ID_BYTES}
  file_end_max_retries: {ARQ_FILE_END_MAX_RETRIES}

application:
  compression: "{COMPRESSION_ALGO}"
  lz4_block_size: {LZ4_BLOCK_SIZE}
  sha256_digest_bytes: {SHA256_DIGEST_BYTES}
  max_file_size: {MAX_FILE_SIZE}
  hmac_enabled: {str(HMAC_ENABLED).lower()}
  hmac_key: ""

session:
  db_path: "{DEFAULT_DB_PATH}"
  db_wal_mode: true

logging:
  level: "INFO"
  file: ""
  format: "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

output:
  receive_dir: "{RECEIVE_DIR}"
  metrics_dir: "{METRICS_DIR}"
"""
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
