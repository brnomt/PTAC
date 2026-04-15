"""
PTAC Custom Exceptions
========================
Centralised exception hierarchy for the protocol stack.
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


# ── Link Layer ───────────────────────────────────────────────────────
class LinkError(PTACError):
    """Error in link-layer framing or encoding."""


class CRCCheckError(LinkError):
    """CRC verification failed — corrupted frame."""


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


# ── Session ──────────────────────────────────────────────────────────
class SessionError(PTACError):
    """Session management error."""


class SessionNotFoundError(SessionError):
    """Referenced session does not exist."""