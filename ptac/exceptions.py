# -*- coding: utf-8 -*-
"""
PTAC — Exception Hierarchy

Per-layer exceptions for precise error handling.
"""


class PTACError(Exception):
    """Base exception for all PTAC errors."""


# ── Radio Layer ──────────────────────────────────────────────────────────────

class RadioError(PTACError):
    """Base exception for radio-layer errors."""


class RadioTimeoutError(RadioError):
    """No response received within timeout."""


class RadioHardwareError(RadioError):
    """CC1101 or Pico hardware fault."""


class RadioPicoError(RadioError):
    """Pico firmware returned an error."""


class RadioInitError(RadioError):
    """Radio initialization failed."""


# ── Link Layer ───────────────────────────────────────────────────────────────

class LinkError(PTACError):
    """Base exception for link-layer errors."""


class CRCError(LinkError):
    """CRC-16 check failed on received frame."""


class FECDecodeError(LinkError):
    """Reed-Solomon could not correct all errors."""


class FrameDecodeError(LinkError):
    """Malformed or unparseable frame."""


# ── Transport Layer ──────────────────────────────────────────────────────────

class TransportError(PTACError):
    """Base exception for transport-layer errors."""


class ARQTimeoutError(TransportError):
    """ARQ ACK timeout — max retries exceeded."""


class SessionError(TransportError):
    """Invalid or expired session."""


# ── Application Layer ────────────────────────────────────────────────────────

class AppError(PTACError):
    """Base exception for application-layer errors."""


class CompressionError(AppError):
    """LZ4 compression/decompression failure."""


class IntegrityError(AppError):
    """SHA-256 hash mismatch."""


class TransferError(AppError):
    """File transfer protocol error."""


class AbortError(AppError):
    """Transfer was aborted by peer."""