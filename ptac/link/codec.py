"""
PTAC Link Layer — Reed-Solomon FEC, Interleaving, CRC-16, Frame Codec
=======================================================================

Handles:
  - CRC-16-CCITT error detection
  - Reed-Solomon (255,193) forward error correction
  - Block interleaving to protect against burst errors
  - Link-layer frame serialisation / deserialisation
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import ClassVar, Tuple

from ptac.config import (
    CRC_INIT,
    CRC_POLY,
    INTERLEAVE_DEPTH,
    RS_MAX_CORRECT,
    RS_NDATA,
    RS_NSymbols,
    RS_PARITY,
    FrameType,
)
from ptac.exceptions import CRCCheckError, FECDecodeError, InterleaveError

# ── Try to import reedsolo; provide a helpful error if missing ──────
try:
    import reedsolo
except ImportError:
    reedsolo = None  # type: ignore[assignment]


# =====================================================================
#  CRC-16-CCITT
# =====================================================================

def crc16(data: bytes, init: int = CRC_INIT, poly: int = CRC_POLY) -> int:
    """Compute CRC-16-CCITT over *data*."""
    crc = init
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = (crc << 1) ^ poly
            else:
                crc <<= 1
            crc &= 0xFFFF
    return crc


def crc16_append(data: bytes) -> bytes:
    """Return *data* with a 2-byte CRC-16 appended (big-endian)."""
    return data + struct.pack(">H", crc16(data))


def crc16_check(data_with_crc: bytes) -> bool:
    """Verify that the last 2 bytes of *data_with_crc* match the CRC-16
    of the preceding bytes.  Returns True on match."""
    if len(data_with_crc) < 2:
        return False
    payload, expected = data_with_crc[:-2], struct.unpack(">H", data_with_crc[-2:])[0]
    return crc16(payload) == expected


# =====================================================================
#  Reed-Solomon Codec
# =====================================================================

class ReedSolomonCodec:
    """Reed-Solomon (255, 193) encoder/decoder.

    Parameters
    ----------
    nsym : int
        Number of parity symbols (default 62 for RS(255,193)).
    """

    def __init__(self, nsym: int = RS_PARITY) -> None:
        if reedsolo is None:
            raise ImportError(
                "reedsolo is required for Reed-Solomon FEC. "
                "Install with:  pip install reedsolo"
            )
        self.nsym = nsym
        self._rs = reedsolo.RSCodec(nsym, nsize=RS_NSymbols)

    def encode(self, data: bytes) -> bytes:
        """Encode *data* with RS parity, returning the full codeword."""
        result = self._rs.encode(data)
        # reedsolo returns bytearray — normalise to bytes
        return bytes(result) if isinstance(result, (bytes, bytearray)) else bytes(bytearray(result))

    def decode(self, codeword: bytes) -> bytes:
        """Decode an RS codeword, correcting up to ``max_correctable()`` byte
        errors.  Raises :class:`FECDecodeError` if uncorrectable."""
        try:
            result = self._rs.decode(codeword)
            # reedsolo.decode() returns a tuple: (decoded_message, decoded_full, errata_pos)
            # We want the first element — the cleaned-up message data
            if isinstance(result, tuple):
                decoded_msg = result[0]
            else:
                decoded_msg = result
            # Normalise to bytes
            if isinstance(decoded_msg, (bytes, bytearray)):
                return bytes(decoded_msg)
            return bytes(bytearray(decoded_msg))
        except reedsolo.ReedSolomonError as exc:
            raise FECDecodeError(
                f"Reed-Solomon decoding failed ({exc}). "
                f"Too many errors for nsym={self.nsym}."
            ) from exc

    @property
    def max_correctable(self) -> int:
        """Maximum number of correctable byte errors."""
        return self.nsym // 2


# =====================================================================
#  Block Interleaver
# =====================================================================

class Interleaver:
    """Block interleaver / de-interleaver for burst-error protection.

    Data is written row-by-row into a matrix of *depth* rows and read
    column-by-column.  This spreads burst errors across multiple RS
    codewords.

    Parameters
    ----------
    depth : int
        Number of rows (interleaving depth).  Default 16.
    """

    def __init__(self, depth: int = INTERLEAVE_DEPTH) -> None:
        self.depth = depth

    # ── helpers ───────────────────────────────────────────────────────
    @staticmethod
    def _pad(data: bytes, block_size: int) -> bytes:
        """Pad *data* to a multiple of *block_size* with null bytes."""
        remainder = len(data) % block_size
        if remainder:
            data += b"\x00" * (block_size - remainder)
        return data

    def interleave(self, data: bytes) -> bytes:
        """Interleave *data* (row-write, column-read).

        Pads input so that its length is a multiple of *depth*.
        """
        if self.depth < 2:
            raise InterleaveError("Interleave depth must be >= 2")
        original_len = len(data)
        data = self._pad(data, self.depth)
        n_cols = len(data) // self.depth
        out = bytearray(len(data))
        for row in range(self.depth):
            for col in range(n_cols):
                out[col * self.depth + row] = data[row * n_cols + col]
        # Append 2-byte length header with original (pre-padding) length
        return struct.pack(">H", original_len) + bytes(out)

    def deinterleave(self, data: bytes) -> bytes:
        """De-interleave *data* (column-write, row-read).

        Expects the 2-byte length header prepended by :meth:`interleave`.
        """
        if len(data) < 2:
            raise InterleaveError("Data too short for deinterleave header")
        original_len = struct.unpack(">H", data[:2])[0]
        matrix = data[2:]
        n_cols = len(matrix) // self.depth
        out = bytearray(len(matrix))
        for col in range(n_cols):
            for row in range(self.depth):
                out[row * n_cols + col] = matrix[col * self.depth + row]
        return bytes(out[:original_len])


# =====================================================================
#  Link Frame
# =====================================================================

_SOH = 0x01  # Start-of-header byte


@dataclass
class LinkFrame:
    """Serialisable link-layer frame.

    Wire format::

        [SOH=0x01][type:1][seq:2 BE][len:2 BE][payload:N][CRC-16:2 BE]

    The CRC covers everything from *type* through *payload*.
    """

    frame_type: FrameType
    seq: int
    payload: bytes

    # Class-level codec caches (lazy-init)
    _rs_codec: ClassVar[ReedSolomonCodec | None] = None
    _interleaver: ClassVar[Interleaver | None] = None

    @classmethod
    def _get_rs(cls) -> ReedSolomonCodec:
        if cls._rs_codec is None:
            cls._rs_codec = ReedSolomonCodec()
        return cls._rs_codec

    @classmethod
    def _get_il(cls) -> Interleaver:
        if cls._interleaver is None:
            cls._interleaver = Interleaver()
        return cls._interleaver

    # ── serialisation ────────────────────────────────────────────────
    def to_bytes(self) -> bytes:
        """Serialise the frame to bytes **without** FEC/interleaving.

        This produces the *inner* frame that will then be protected by
        :meth:`encode_for_tx`.
        """
        header = struct.pack(">BBH H", _SOH, self.frame_type, self.seq, len(self.payload))
        body = header + self.payload
        return crc16_append(body)

    @classmethod
    def from_bytes(cls, data: bytes) -> "LinkFrame":
        """Parse a raw frame (CRC-16 verified, no FEC/interleaving).

        Raises :class:`CRCCheckError` if the CRC is invalid.
        """
        if len(data) < 8:  # SOH + type + seq(2) + len(2) + CRC(2)
            raise CRCCheckError(f"Frame too short: {len(data)} bytes")
        if data[0] != _SOH:
            raise CRCCheckError(f"Invalid SOH byte: 0x{data[0]:02X}")
        if not crc16_check(data):
            raise CRCCheckError("CRC-16 verification failed")
        # Discard CRC at end
        inner = data[:-2]
        frame_type = FrameType(inner[1])
        seq = struct.unpack(">H", inner[2:4])[0]
        payload_len = struct.unpack(">H", inner[4:6])[0]
        payload = inner[6 : 6 + payload_len]
        return cls(frame_type=frame_type, seq=seq, payload=payload)

    # ── full TX/RX pipeline ────────────────────────────────────────
    def encode_for_tx(self, payload: bytes) -> bytes:
        """Full TX pipeline: RS encode → interleave → CRC → frame wrap.

        Returns the wire-ready byte buffer. Does not mutate this frame.
        """
        rs = self._get_rs()
        il = self._get_il()
        if len(payload) > RS_NDATA:
            raise ValueError(
                f"Payload length {len(payload)} exceeds RS_NDATA ({RS_NDATA})"
            )
        # 1) RS-encode the payload
        rs_encoded = rs.encode(payload)
        # 2) Interleave
        interleaved = il.interleave(rs_encoded)
        # 3) Build a new frame with the protected payload (avoid mutating self)
        tx_frame = LinkFrame(
            frame_type=self.frame_type,
            seq=self.seq,
            payload=interleaved,
        )
        return tx_frame.to_bytes()

    @classmethod
    def decode_from_rx(cls, raw: bytes) -> Tuple["LinkFrame", bytes]:
        """Full RX pipeline: frame parse → CRC check → deinterleave → RS decode.

        Returns (LinkFrame, clean_payload_bytes).
        Raises CRC/FEC errors on failure.
        """
        rs = cls._get_rs()
        il = cls._get_il()
        # 1) Parse frame & verify CRC
        frame = cls.from_bytes(raw)
        # 2) De-interleave
        deinterleaved = il.deinterleave(frame.payload)
        # 3) RS decode (correct errors)
        # reedsolo.decode() returns the original unpadded message — no rstrip needed
        clean_payload = rs.decode(deinterleaved)
        return frame, clean_payload


# =====================================================================
#  Self-test
# =====================================================================

if __name__ == "__main__":
    import importlib
    import sys

    print("=" * 60)
    print("PTAC Link Layer — Self Test")
    print("=" * 60)

    # --- CRC-16 ---
    test_data = b"PTAC-TEST-DATA"
    crc_val = crc16(test_data)
    print(f"\n[CRC-16]  Input: {test_data!r}")
    print(f"[CRC-16]  CRC:   0x{crc_val:04X}")
    wrapped = crc16_append(test_data)
    assert crc16_check(wrapped), "CRC verification failed!"
    print("[CRC-16]  ✓ CRC check passed")

    # --- Reed-Solomon ---
    if reedsolo is not None:
        rs = ReedSolomonCodec()
        rs_clean = b"HELLO-PTAC-WORLD" + b"\x00" * (RS_NDATA - 16)
        rs_encoded = rs.encode(rs_clean)
        print(f"\n[RS]  Clean payload: {rs_clean[:16]!r} ... ({len(rs_clean)} bytes)")
        print(f"[RS]  Encoded codeword: {len(rs_encoded)} bytes")
        # Introduce errors
        corrupted = bytearray(rs_encoded)
        for i in range(10, 20):
            corrupted[i] ^= 0xFF
        decoded = rs.decode(bytes(corrupted))
        assert decoded.rstrip(b"\x00").startswith(b"HELLO-PTAC-WORLD"), "RS decode mismatch"
        print(f"[RS]  ✓ Corrected 10 byte errors")
        print(f"[RS]  Max correctable: {rs.max_correctable} bytes")
    else:
        print("\n[RS]  ⚠ reedsolo not installed — skipped")
        print("       Install with:  pip install reedsolo")

    # --- Interleaver ---
    il = Interleaver(depth=INTERLEAVE_DEPTH)
    il_input = b"ABCDEFGH" * 24  # 192 bytes
    il_output = il.interleave(il_input)
    il_back = il.deinterleave(il_output)
    assert il_back == il_input, "Interleave round-trip failed!"
    print(f"\n[IL]  Input:  {len(il_input)} bytes")
    print(f"[IL]  Interleaved: {len(il_output)} bytes (incl. 2-byte header)")
    print(f"[IL]  ✓ Round-trip OK")

    # --- LinkFrame ---
    frame = LinkFrame(frame_type=FrameType.DATA, seq=42, payload=b"PAYLOAD")
    frame_bytes = frame.to_bytes()
    parsed = LinkFrame.from_bytes(frame_bytes)
    assert parsed.frame_type == FrameType.DATA
    assert parsed.seq == 42
    assert parsed.payload == b"PAYLOAD"
    print(f"\n[FRAME]  ✓ Frame serialisation round-trip OK")

    print("\n" + "=" * 60)
    print("All link-layer tests passed! ✓")
    print("=" * 60)