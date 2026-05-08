# -*- coding: utf-8 -*-
"""
PTAC — Protocol Configuration Constants

Central configuration for all protocol layers.
Hardware: CC1101 @ 433.95 MHz, 4-GFSK, 250 kbps.
"""

from dataclasses import dataclass
from enum import IntEnum


# ═══════════════════════════════════════════════════════════════════════════════
# Physical Layer (CC1101)
# ═══════════════════════════════════════════════════════════════════════════════

RF_FREQUENCY_HZ = 433_950_000       # 433.95 MHz (Chile ISM band)
RF_MODULATION = "4-GFSK"
RF_BAUDRATE = 250_000               # 250 kbps
RF_DEVIATION_HZ = 158_000           # ±158 kHz deviation
RF_TX_POWER_DBM = 0                 # 0 dBm (lab mode)
RF_CHANNEL_SPACING_HZ = 200_000     # 200 kHz

# Pico UART connection
PICO_UART_PORT = "/dev/serial0"     # Pi Zero 2W UART
PICO_UART_BAUDRATE = 115200
PICO_UART_TIMEOUT = 0.5             # seconds


# ═══════════════════════════════════════════════════════════════════════════════
# Link Layer (Reed-Solomon + CRC)
# ═══════════════════════════════════════════════════════════════════════════════

RS_NSYM = 62                        # Reed-Solomon parity bytes (255,193)
RS_NDATA = 193                      # Reed-Solomon data bytes
RS_MAX_CORRECTABLE = RS_NSYM // 2   # Max correctable bytes (31)
INTERLEAVE_DEPTH = 16               # Block interleaving depth
CRC_POLY = 0x1021                   # CRC-16-CCITT
MAX_PAYLOAD_BYTES = 193             # Max payload per link frame
MAX_FRAME_BYTES = 255               # Max total frame (payload + RS parity)


# ═══════════════════════════════════════════════════════════════════════════════
# Transport Layer (ARQ Selective Repeat)
# ═══════════════════════════════════════════════════════════════════════════════

ARQ_WINDOW_SIZE = 8                 # Sliding window size
ARQ_MAX_RETRIES = 5                 # Max retransmissions per frame
ARQ_ACK_TIMEOUT_MS = 2000           # ACK timeout (ms)
ARQ_KEEPALIVE_INTERVAL_MS = 5000    # Keepalive interval (ms)
ARQ_FLOW_EWMA_ALPHA = 0.125         # EWMA alpha for adaptive timeout


# ═══════════════════════════════════════════════════════════════════════════════
# Application Layer
# ═══════════════════════════════════════════════════════════════════════════════

LZ4_BLOCK_SIZE = 64 * 1024          # 64 KiB compression block
HASH_ALGORITHM = "SHA-256"


# ═══════════════════════════════════════════════════════════════════════════════
# Session Management
# ═══════════════════════════════════════════════════════════════════════════════

DEFAULT_DB_PATH = "ptac_sessions.db"


# ═══════════════════════════════════════════════════════════════════════════════
# Frame Types
# ═══════════════════════════════════════════════════════════════════════════════

class FrameType(IntEnum):
    DATA = 0x01
    ACK = 0x02
    NACK = 0x03
    METADATA = 0x04
    KEEPALIVE = 0x05
    ABORT = 0x06


# ═══════════════════════════════════════════════════════════════════════════════
# Data Classes
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class SessionInfo:
    session_id: str
    peer_id: str
    status: str = "active"
    file_name: str = ""
    file_size: int = 0
    created_at: float = 0.0
    updated_at: float = 0.0


@dataclass
class TransferMetrics:
    session_id: str
    frames_sent: int = 0
    frames_acked: int = 0
    frames_retransmitted: int = 0
    bytes_sent: int = 0
    bytes_payload: int = 0
    start_time: float = 0.0
    end_time: float = 0.0
    rssi_avg: float = 0.0
    lqi_avg: float = 0.0