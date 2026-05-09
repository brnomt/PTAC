# -*- coding: utf-8 -*-
"""
PTAC Configuration Constants
=============================
Central configuration for all protocol layers.
Hardware: CC1101 @ 433.95 MHz, 4-GFSK, 250 kbps.
Unified: simulation constants + hardware-specific additions.
"""

from dataclasses import dataclass, field
from enum import IntEnum


# ═══════════════════════════════════════════════════════════════════════════════
# Physical / RF Layer (CC1101)
# ═══════════════════════════════════════════════════════════════════════════════

RF_FREQUENCY_HZ = 433_950_000       # 433.95 MHz (Chile ISM band)
RF_MODULATION = "4-GFSK"
RF_DATA_RATE_BPS = 250_000          # 250 kbps
RF_DEVIATION_HZ = 158_000           # ±158 kHz deviation (4-GFSK)
RF_TX_POWER_DBM = 0                 # 0 dBm (lab mode, Aspirant CD3ILE)
RF_CHANNEL_BW_KHZ = 200             # 200 kHz channel bandwidth

# Pico UART connection (hardware-only)
PICO_UART_PORT = "/dev/serial0"     # Pi Zero 2W UART
PICO_UART_BAUDRATE = 115200
PICO_UART_TIMEOUT = 0.5             # seconds


# ═══════════════════════════════════════════════════════════════════════════════
# Link Layer (Reed-Solomon + CRC-16 + Interleaving)
# ═══════════════════════════════════════════════════════════════════════════════

MAX_PACKET_SIZE = 255               # Max CC1101 packet (bytes)
PAYLOAD_MAX_SIZE = 193              # Reed-Solomon (255,193) data capacity
RS_NSymbols = 255                   # Reed-Solomon codeword length
RS_NDATA = 193                      # Reed-Solomon data symbols
RS_PARITY = RS_NSymbols - RS_NDATA  # 62 parity symbols
RS_MAX_CORRECT = RS_PARITY // 2     # 31 byte correction capability
CRC_POLY = 0x1021                   # CRC-16-CCITT polynomial
CRC_INIT = 0xFFFF                   # CRC-16 initial value
INTERLEAVE_DEPTH = 16               # Block interleaving depth


# ═══════════════════════════════════════════════════════════════════════════════
# Transport Layer (ARQ Selective Repeat)
# ═══════════════════════════════════════════════════════════════════════════════

ARQ_WINDOW_SIZE = 8                 # Sliding window size (frames)
ARQ_MAX_RETRIES = 5                 # Max retransmission attempts
ARQ_ACK_TIMEOUT_MS = 2000           # ACK timeout (ms)
ARQ_KEEPALIVE_INTERVAL_MS = 5000    # Keepalive interval (ms)
ARQ_FLOW_EWMA_ALPHA = 0.125         # EWMA alpha for adaptive timeout
SESSION_ID_BYTES = 16               # Random session ID length


# ═══════════════════════════════════════════════════════════════════════════════
# Application Layer
# ═══════════════════════════════════════════════════════════════════════════════

LZ4_BLOCK_SIZE = 65536              # 64 KiB compression block
SHA256_DIGEST_BYTES = 32            # SHA-256 hash length
FILE_METADATA_FIELDS = ["name", "size", "mime_type", "timestamp"]


# ═══════════════════════════════════════════════════════════════════════════════
# Session Management
# ═══════════════════════════════════════════════════════════════════════════════

DEFAULT_DB_PATH = "ptac_sessions.db"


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
    status: str = "open"  # open | transferring | complete | aborted


@dataclass
class TransferMetrics:
    """Metrics collected during a file transfer."""
    session_id: str = ""
    frames_sent: int = 0
    frames_acked: int = 0
    frames_retransmitted: int = 0
    bytes_sent: int = 0
    bytes_payload: int = 0
    start_time: float = 0.0
    end_time: float = 0.0
    fer: float = 0.0       # Frame Error Rate
    pdr: float = 0.0       # Packet Delivery Ratio
    throughput_bps: float = 0.0
    latency_ms: float = 0.0

    def to_dict(self) -> dict:
        return self.__dict__
