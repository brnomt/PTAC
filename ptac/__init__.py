"""
PTAC — Protocolo de Transmisión de Archivos Críticos
=====================================================

A radio-frequency emergency file transfer system built on:
  - Raspberry Pi Zero 2W (Python 3.x)
  - Raspberry Pi Pico (MicroPython)
  - CC1101 sub-GHz transceiver @ 433.95 MHz

Layers:
  radio       CC1101 driver + LoopbackRadio simulator
  link        Reed-Solomon FEC, interleaving, CRC-16, framing
  transport   Selective-Repeat ARQ, sliding window, flow control
  sessions    SQLite session & metrics persistence
  app         LZ4 compression, SHA-256 integrity, file transfer pipeline
"""

__version__ = "0.1.0"

# ── Public API ────────────────────────────────────────────────────

from ptac.config import (
    FrameType,
    SessionInfo,
    TransferMetrics,
    # Physical Layer
    RF_FREQUENCY_HZ,
    RF_MODULATION,
    RF_DATA_RATE_BPS,
    RF_TX_POWER_DBM,
    # Link Layer
    MAX_PACKET_SIZE,
    RS_NSymbols,
    RS_NDATA,
    RS_PARITY,
    RS_MAX_CORRECT,
    INTERLEAVE_DEPTH,
    # Transport Layer
    ARQ_WINDOW_SIZE,
    ARQ_MAX_RETRIES,
    ARQ_ACK_TIMEOUT_MS,
    # Application Layer
    LZ4_BLOCK_SIZE,
    SHA256_DIGEST_BYTES,
)

from ptac.exceptions import (
    PTACError,
    # Radio
    RadioError,
    RadioTimeoutError,
    RadioConfigError,
    # Link
    LinkError,
    CRCCheckError,
    FECDecodeError,
    InterleaveError,
    # Transport
    TransportError,
    ARQTimeoutError,
    ARQMaxRetriesError,
    WindowOverflowError,
    # App
    AppError,
    CompressionError,
    IntegrityError,
    MetadataError,
    # Session
    SessionError,
    SessionNotFoundError,
)