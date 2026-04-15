"""Link layer — Reed-Solomon FEC, interleaving, framing, CRC-16."""

from ptac.link.codec import (
    Interleaver,
    LinkFrame,
    ReedSolomonCodec,
    crc16,
    crc16_append,
    crc16_check,
)

__all__ = [
    "crc16", "crc16_append", "crc16_check",
    "ReedSolomonCodec", "Interleaver", "LinkFrame",
]