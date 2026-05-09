# -*- coding: utf-8 -*-
"""
PTAC Custom Exceptions
========================
Centralised exception hierarchy for the protocol stack.
Unified: simulation names + hardware-specific additions.
"""


class PTACError(Exception):
    """Base exception for all PTAC errors."""


# ── Radio Layer ──────────────────────────────────────────────────────

class RadioError(PTACError):
    """Hardware / SPI communication error with CC1101."""


class RadioTimeoutError(RadioError):
    """Timeout waiting for radio response."""


class RadioConfigError(RadioError):
    """Invalid CC1101 configuration."""


class RadioHardwareError(RadioError):
    """CC1101 or Pico hardware fault."""


class RadioPicoError(RadioError):
    """Pico firmware returned an error."""


class RadioInitError(RadioError):
    """Radio initialization failed."""


# ── Link Layer ───────────────────────────────────────────────────────

class LinkError(PTACError):
    """Error in link-layer framing or encoding."""


class CRCCheckError(LinkError):
    """CRC-16 verification failed — corrupted frame."""


class FECDecodeError(LinkError):
    """Reed-Solomon decoding failed — too many symbol errors."""


class InterleaveError(LinkError):
    """Interleaving / de-interleaving error."""


# ── Transport Layer ──────────────────────────────────────────────────

class TransportError(PTACError):
    """Error in transport-layer ARQ or flow control."""


class ARQTimeoutError(TransportError):
    """Timeout waiting for ACK in ARQ protocol."""


class ARQMaxRetriesError(TransportError):
    """Maximum retransmission attempts exceeded."""


class WindowOverflowError(TransportError):
    """Sliding window overflow."""


# ── Application Layer ────────────────────────────────────────────────

class AppError(PTACError):
    """Error in application-layer processing."""


class CompressionError(AppError):
    """LZ4 compression / decompression failure."""


class IntegrityError(AppError):
    """SHA-256 hash mismatch — file integrity compromised."""


class MetadataError(AppError):
    """Invalid or missing file metadata."""


class TransferError(AppError):
    """File transfer protocol error."""


class AbortError(AppError):
    """Transfer was aborted by peer."""


# ── Session ──────────────────────────────────────────────────────────

class SessionError(PTACError):
    """Session management error."""


class SessionNotFoundError(SessionError):
    """Referenced session does not exist."""