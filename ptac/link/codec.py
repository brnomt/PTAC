"""
PTAC Link Layer — Reed-Solomon FEC, Interleaving, CRC-16, Frame Codec
=======================================================================

Handles:
  - CRC-16-CCITT error detection
  - Reed-Solomon (240,178) forward error correction — shortened RS(255,193)
  - Block interleaving to protect against burst errors
  - Link-layer frame serialisation / deserialisation

Wire format v1.1 (post BUG-01)::

    [SOH:1][len:2 BE][interleaved RS codeword]

    where interleaved = interleave(RS_encode(crc16_append(arq_frame_bytes)))

Pipeline order matters: the CRC-16 protects the *information* bytes and is
encoded *inside* the FEC block.  On RX the order is strictly:

    deinterleave → RS decode (corrects channel errors) → CRC-16 check

so Reed-Solomon actually gets to repair errors before the CRC validates the
result.  Frames that fail CRC *after* RS correction are genuinely
unrecoverable (more errors than t=31) and are dropped so ARQ retransmits.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import ClassVar, Tuple

from ptac.config import (
    CRC_INIT,
    CRC_POLY,
    INTERLEAVE_DEPTH,
    MAX_PACKET_SIZE,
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
    """Reed-Solomon (240, 178) encoder/decoder — shortened RS(255,193).

    Wire ``nsize`` is 240 (not 255).

    Parameters
    ----------
    nsym : int
        Number of parity symbols (default 62 for RS(240,178)).
    """

    def __init__(self, nsym: int = RS_PARITY) -> None:
        if reedsolo is None:
            raise ImportError(
                "reedsolo is required for Reed-Solomon FEC. "
                "Install with:  pip install reedsolo"
            )
        self.nsym = nsym
        self._rs = reedsolo.RSCodec(nsym, nsize=RS_NSymbols)

    @property
    def max_message_len(self) -> int:
        """Maximum information bytes per codeword (``nsize - nsym``)."""
        return self._rs.nsize - self.nsym

    def encode(self, data: bytes) -> bytes:
        """Encode *data* with RS parity, returning the full codeword.

        Raises :class:`ValueError` if *data* exceeds one RS block — the
        underlying library would otherwise silently split it into several
        concatenated codewords, breaking the wire format contract.
        """
        if len(data) > self.max_message_len:
            raise ValueError(
                f"RS message too long: {len(data)} bytes > "
                f"{self.max_message_len} (single RS({self._rs.nsize},"
                f"{self.max_message_len}) block)"
            )
        result = self._rs.encode(data)
        # reedsolo returns bytearray — normalise to bytes
        return bytes(result) if isinstance(result, (bytes, bytearray)) else bytes(bytearray(result))

    def decode(self, codeword: bytes) -> bytes:
        """Decode an RS codeword, correcting up to ``max_correctable()`` byte
        errors.  Raises :class:`FECDecodeError` if uncorrectable."""
        if len(codeword) > self._rs.nsize or len(codeword) <= self.nsym:
            raise FECDecodeError(
                f"Invalid RS codeword length: {len(codeword)} bytes "
                f"(expected {self.nsym + 1}..{self._rs.nsize})"
            )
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
        except (ValueError, IndexError, TypeError) as exc:
            # Corrupted codeword lengths must surface as FEC errors, never
            # as incidental library exceptions that crash the ARQ loop.
            raise FECDecodeError(f"Reed-Solomon decoding failed ({exc})") from exc

    @property
    def max_correctable(self) -> int:
        """Maximum number of correctable byte errors."""
        return self.nsym // 2


# =====================================================================
#  Block Interleaver
# =====================================================================

class Interleaver:
    """Block interleaver / de-interleaver (intra-codeword only, BUG-39).

    Data is written row-by-row into a matrix of *depth* rows and read
    column-by-column.  PTAC applies this to a **single** RS codeword, so
    it does **not** spread bursts across multiple codewords.

    Parameters
    ----------
    depth : int
        Number of rows (interleaving depth).  Default 16.
    """

    def __init__(self, depth: int = INTERLEAVE_DEPTH) -> None:
        if depth < 2:
            raise InterleaveError(f"Interleave depth must be >= 2, got {depth}")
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

        The input is padded with zeros up to a multiple of *depth*; the
        original length is stored in a 2-byte big-endian header so that
        :meth:`deinterleave` can strip the padding exactly.

        Raises :class:`InterleaveError` on empty input or input longer
        than 65535 bytes (the length header is 16 bits).
        """
        if not data:
            raise InterleaveError("Cannot interleave empty data")
        original_len = len(data)
        if original_len > 0xFFFF:
            raise InterleaveError(
                f"Data too long for interleaver: {original_len} > 65535 bytes "
                f"(2-byte length header would overflow silently)"
            )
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
        Padding is stripped using the stored original length.

        Raises :class:`InterleaveError` if the matrix is not a multiple of
        *depth* (truncated/corrupted frame) or the stored length is
        inconsistent with the matrix size (corrupted header).
        """
        if len(data) < 3:
            raise InterleaveError("Data too short for deinterleave header")
        original_len = struct.unpack(">H", data[:2])[0]
        matrix = data[2:]
        if len(matrix) == 0 or len(matrix) % self.depth != 0:
            raise InterleaveError(
                f"Interleaved matrix length {len(matrix)} is not a multiple "
                f"of depth {self.depth} — frame truncated or corrupted"
            )
        if original_len > len(matrix):
            raise InterleaveError(
                f"Stored original length {original_len} exceeds matrix size "
                f"{len(matrix)} — corrupted interleave header"
            )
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

    # ── serialisation (raw framing, no FEC) ──────────────────────────
    def to_bytes(self) -> bytes:
        """Serialise the frame to bytes **without** FEC/interleaving.

        Wire format::

            [SOH=0x01][type:1][seq:2 BE][len:2 BE][payload:N][CRC-16:2 BE]

        The CRC covers everything from *type* through *payload*.  Used for
        local/unprotected framing; the radio path uses :meth:`encode_for_tx`.
        """
        header = struct.pack(">BBHH", _SOH, self.frame_type, self.seq, len(self.payload))
        body = header + self.payload
        return crc16_append(body)

    @classmethod
    def from_bytes(cls, data: bytes) -> "LinkFrame":
        """Parse a raw frame (CRC-16 verified, no FEC/interleaving).

        Raises :class:`CRCCheckError` if the CRC is invalid or the frame
        is structurally inconsistent.
        """
        if len(data) < 8:  # SOH + type + seq(2) + len(2) + CRC(2)
            raise CRCCheckError(f"Frame too short: {len(data)} bytes")
        if data[0] != _SOH:
            raise CRCCheckError(f"Invalid SOH byte: 0x{data[0]:02X}")
        if not crc16_check(data):
            raise CRCCheckError("CRC-16 verification failed")
        # Discard CRC at end
        inner = data[:-2]
        try:
            frame_type = FrameType(inner[1])
        except ValueError:
            raise CRCCheckError(f"Invalid frame type byte: 0x{inner[1]:02X}") from None
        seq = struct.unpack(">H", inner[2:4])[0]
        payload_len = struct.unpack(">H", inner[4:6])[0]
        if 6 + payload_len > len(inner):
            raise CRCCheckError(
                f"Frame payload truncated: header declares {payload_len} bytes, "
                f"only {len(inner) - 6} available"
            )
        payload = inner[6 : 6 + payload_len]
        return cls(frame_type=frame_type, seq=seq, payload=payload)

    # ── full TX/RX pipeline (FEC-protected radio path) ───────────────
    def encode_for_tx(self, payload: bytes) -> bytes:
        """Full TX pipeline: CRC-16 → RS encode → interleave → envelope.

        The CRC-16 is computed over the *information* bytes and encoded
        **inside** the FEC block (BUG-01 fix), so on reception Reed-Solomon
        corrects channel errors *before* the CRC validates the result.

        Wire format::

            [SOH:1][len:2 BE][interleave(RS(crc16_append(payload)))]

        Returns the wire-ready byte buffer. Does not mutate this frame.
        Raises :class:`ValueError` if the payload leaves no room for the
        in-block CRC, or :class:`InterleaveError` on oversized input.
        """
        rs = self._get_rs()
        il = self._get_il()
        if len(payload) > RS_NDATA - 2:
            raise ValueError(
                f"Payload length {len(payload)} exceeds RS_NDATA - 2 "
                f"({RS_NDATA - 2}) — no room for in-block CRC-16"
            )
        # 1) CRC-16 over the information bytes (inside the FEC block)
        protected = crc16_append(payload)
        # 2) RS-encode (information + CRC) — corrects up to 31 byte errors
        rs_encoded = rs.encode(protected)
        # 3) Interleave for burst-error dispersal
        interleaved = il.interleave(rs_encoded)
        # 4) Minimal framing envelope: SOH + length.
        #    No outer CRC here — detection lives inside the FEC block.
        envelope = bytes([_SOH]) + struct.pack(">H", len(interleaved)) + interleaved
        if len(envelope) > MAX_PACKET_SIZE:
            raise ValueError(
                f"Encoded frame {len(envelope)} bytes exceeds radio packet "
                f"limit ({MAX_PACKET_SIZE})"
            )
        return envelope

    @classmethod
    def decode_from_rx(cls, raw: bytes) -> Tuple["LinkFrame", bytes]:
        """Full RX pipeline: envelope parse → deinterleave → RS decode → CRC.

        Reed-Solomon runs **first** and repairs channel errors; the CRC-16
        then validates the *corrected* information bytes (BUG-01 fix).
        A CRC failure at this point means the error load exceeded the FEC
        capacity — the frame is genuinely lost and ARQ must retransmit.

        Returns (LinkFrame, clean_payload_bytes).
        Raises :class:`CRCCheckError`, :class:`FECDecodeError` or
        :class:`InterleaveError` on failure.
        """
        rs = cls._get_rs()
        il = cls._get_il()
        # 1) Structural envelope parse (no integrity decision yet)
        if len(raw) < 3:
            raise CRCCheckError(f"Frame too short: {len(raw)} bytes")
        if raw[0] != _SOH:
            raise CRCCheckError(f"Invalid SOH byte: 0x{raw[0]:02X}")
        il_len = struct.unpack(">H", raw[1:3])[0]
        interleaved = raw[3 : 3 + il_len]
        if len(interleaved) != il_len:
            raise CRCCheckError(
                f"Frame truncated: envelope declares {il_len} interleaved "
                f"bytes, received {len(interleaved)}"
            )
        # 2) De-interleave (restores RS codeword ordering)
        codeword = il.deinterleave(interleaved)
        # 3) RS decode — corrects up to 31 byte errors
        protected = rs.decode(codeword)
        # 4) CRC-16 over the *corrected* information bytes
        if not crc16_check(protected):
            raise CRCCheckError(
                "CRC-16 verification failed after RS correction — "
                "channel errors exceeded FEC capacity"
            )
        clean_payload = protected[:-2]
        # Reflect the inner ARQ frame's type/seq on the returned DTO.
        # These bytes came out of the FEC+CRC protected block, so they
        # are trustworthy (unlike any cleartext envelope header would be).
        frame_type, seq = FrameType.DATA, 0
        if len(clean_payload) >= 3:
            try:
                frame_type = FrameType(clean_payload[0])
                seq = struct.unpack(">H", clean_payload[1:3])[0]
            except ValueError:
                pass
        return cls(frame_type=frame_type, seq=seq, payload=clean_payload), clean_payload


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

    # --- LinkFrame (raw framing) ---
    frame = LinkFrame(frame_type=FrameType.DATA, seq=42, payload=b"PAYLOAD")
    frame_bytes = frame.to_bytes()
    parsed = LinkFrame.from_bytes(frame_bytes)
    assert parsed.frame_type == FrameType.DATA
    assert parsed.seq == 42
    assert parsed.payload == b"PAYLOAD"
    print(f"\n[FRAME]  ✓ Frame serialisation round-trip OK")

    # --- Full TX/RX pipeline with error correction (BUG-01 regression test) ---
    if reedsolo is not None:
        tx_payload = b"ARQ-FRAME-BYTES" * 8  # 120 bytes of "ARQ data"
        tx_frame = LinkFrame(frame_type=FrameType.DATA, seq=7, payload=b"")
        wire = tx_frame.encode_for_tx(tx_payload)
        print(f"\n[PIPE]  TX: {len(tx_payload)} B payload → {len(wire)} B on the wire")

        # Clean round-trip
        rx_frame, clean = LinkFrame.decode_from_rx(wire)
        assert clean == tx_payload, "Clean pipeline round-trip failed"
        assert rx_frame.frame_type == FrameType.DATA
        print(f"[PIPE]  ✓ Clean round-trip OK (type={rx_frame.frame_type.name}, seq={rx_frame.seq})")

        # Corrupt 25 bytes (< t=31) — RS must repair, CRC must pass
        corrupted = bytearray(wire)
        for i in range(20, 45):
            corrupted[i] ^= 0xA5
        _, clean2 = LinkFrame.decode_from_rx(bytes(corrupted))
        assert clean2 == tx_payload, "FEC pipeline failed to correct 25 errors"
        print(f"[PIPE]  ✓ Corrected 25 byte errors end-to-end (CRC validated post-RS)")

        # Corrupt 60 bytes (> t=31) — must raise, never deliver garbage
        corrupted2 = bytearray(wire)
        for i in range(20, 80):
            corrupted2[i] ^= 0x5A
        try:
            LinkFrame.decode_from_rx(bytes(corrupted2))
            print("[PIPE]  ✗ FAIL: 60 errors were silently accepted!")
        except (FECDecodeError, CRCCheckError) as exc:
            print(f"[PIPE]  ✓ 60 errors correctly rejected ({type(exc).__name__})")

    print("\n" + "=" * 60)
    print("All link-layer tests passed! ✓")
    print("=" * 60)