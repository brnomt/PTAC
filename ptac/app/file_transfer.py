"""
PTAC Application Layer — LZ4 Compression, SHA-256 Integrity & Metadata
=============================================================================

Handles:
  - LZ4 compression / decompression for payload efficiency
  - SHA-256 hashing for end-to-end file integrity
  - File metadata serialisation (JSON over the wire)
  - Path sanitisation for received files (traversal defence)

The high-level send/receive orchestration lives in ``PTACNode`` (main.py),
which is the single transfer pipeline used by the CLI and tests.
"""

from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import os
import tempfile
import time
from dataclasses import dataclass, field

from ptac.exceptions import CompressionError, IntegrityError, MetadataError

logger = logging.getLogger(__name__)

# ── Try to import lz4 ------------------------------------------------
try:
    import lz4.frame as lz4frame
except ImportError:
    lz4frame = None  # type: ignore[assignment]


# =====================================================================
#  LZ4 Compression / Decompression
# =====================================================================


def compress(data: bytes) -> bytes:
    """Compress *data* using LZ4 frame format.

    Raises :class:`CompressionError` on failure or if ``lz4`` is not
    installed.
    """
    if lz4frame is None:
        raise CompressionError("lz4 package not installed — run: pip install lz4")
    try:
        return lz4frame.compress(
            data,
            block_size=lz4frame.BLOCKSIZE_MAX64KB,
            block_linked=True,
            content_checksum=True,
        )
    except Exception as exc:
        raise CompressionError(f"LZ4 compression failed: {exc}") from exc


def decompress(data: bytes) -> bytes:
    """Decompress LZ4-framed *data*.

    Raises :class:`CompressionError` on failure.
    """
    if lz4frame is None:
        raise CompressionError("lz4 package not installed — run: pip install lz4")
    try:
        return lz4frame.decompress(data)
    except Exception as exc:
        raise CompressionError(f"LZ4 decompression failed: {exc}") from exc


# =====================================================================
#  Path Sanitisation (BUG-09 — path traversal defence)
# =====================================================================


def safe_output_path(output_dir: str, name: str) -> str:
    """Build an output path for a received file, immune to path traversal.

    The filename arrives over the RF link from a potentially hostile
    sender.  ``os.path.join`` with an absolute second argument silently
    discards the directory, and ``../../`` escapes it — so the name is
    reduced to its basename and the fully resolved result is verified to
    stay inside *output_dir*.

    Raises :class:`IntegrityError` on empty/degenerate names or escapes.
    """
    # Normalise Windows-style separators before basename (no-op on POSIX
    # names, but a malicious sender may use either convention).
    safe = os.path.basename(name.replace("\\", "/").strip())
    if safe in ("", ".", ".."):
        raise IntegrityError(f"Rejected unsafe received filename: {name!r}")
    outpath = os.path.join(output_dir, safe)
    real_dir = os.path.realpath(output_dir)
    real_out = os.path.realpath(outpath)
    if os.path.commonpath([real_dir, real_out]) != real_dir:
        raise IntegrityError(
            f"Path traversal attempt rejected: {name!r} escapes {output_dir!r}"
        )
    return outpath


def unique_output_path(output_dir: str, name: str) -> str:
    """Like :func:`safe_output_path`, but never overwrites (BUG-27).

    If the target already exists, a numeric suffix is appended
    (``name_1.ext``, ``name_2.ext``, …) until a free path is found.
    Used by the CLI reception path (``PTACNode.receive_file``).
    """
    outpath = safe_output_path(output_dir, name)
    base, ext = os.path.splitext(outpath)
    counter = 1
    while os.path.exists(outpath):
        outpath = f"{base}_{counter}{ext}"
        counter += 1
    return outpath


# =====================================================================
#  SHA-256 Integrity
# =====================================================================


def compute_hash(data: bytes) -> str:
    """Return the hex SHA-256 digest of *data*."""
    return hashlib.sha256(data).hexdigest()


def verify_hash(data: bytes, expected_hash: str) -> bool:
    """Verify that SHA-256 of *data* matches *expected_hash*.

    Raises :class:`IntegrityError` on mismatch.
    """
    actual = compute_hash(data)
    if actual != expected_hash:
        raise IntegrityError(
            f"SHA-256 mismatch: expected {expected_hash[:16]}… got {actual[:16]}…"
        )
    return True


def compute_file_hash(filepath: str, chunk_size: int = 65536) -> str:
    """Compute SHA-256 of a file in chunks (memory-efficient)."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# =====================================================================
#  File Metadata
# =====================================================================


@dataclass
class FileMetadata:
    """Serialisable metadata attached to each file transfer."""

    name: str
    size: int
    mime_type: str = "application/octet-stream"
    timestamp: float = field(default_factory=time.time)
    sha256: str = ""

    # ── constructors ──────────────────────────────────────────────

    @classmethod
    def from_file(cls, filepath: str) -> "FileMetadata":
        """Build metadata from a real file on disk."""
        if not os.path.isfile(filepath):
            raise MetadataError(f"File not found: {filepath}")
        name = os.path.basename(filepath)
        size = os.path.getsize(filepath)
        mime_type = mimetypes.guess_type(filepath)[0] or "application/octet-stream"
        sha256 = compute_file_hash(filepath)
        return cls(
            name=name,
            size=size,
            mime_type=mime_type,
            timestamp=time.time(),
            sha256=sha256,
        )

    @classmethod
    def from_dict(cls, d: dict) -> "FileMetadata":
        """Deserialise from a plain dict."""
        try:
            return cls(
                name=d["name"],
                size=d["size"],
                mime_type=d.get("mime_type", "application/octet-stream"),
                timestamp=d.get("timestamp", 0.0),
                sha256=d.get("sha256", ""),
            )
        except KeyError as exc:
            raise MetadataError(f"Missing required field: {exc}") from exc

    # ── serialisation ──────────────────────────────────────────────

    def to_dict(self) -> dict:
        """Convert to a plain dict."""
        return {
            "name": self.name,
            "size": self.size,
            "mime_type": self.mime_type,
            "timestamp": self.timestamp,
            "sha256": self.sha256,
        }

    def to_bytes(self) -> bytes:
        """JSON-serialise for transmission over the wire."""
        return json.dumps(self.to_dict()).encode("utf-8")

    @classmethod
    def from_bytes(cls, data: bytes) -> "FileMetadata":
        """Deserialise from JSON bytes."""
        try:
            return cls.from_dict(json.loads(data.decode("utf-8")))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise MetadataError(f"Invalid metadata JSON: {exc}") from exc


# =====================================================================
#  Self-test
# =====================================================================

if __name__ == "__main__":
    import asyncio

    print("=" * 60)
    print("PTAC Application Layer — Self Test")
    print("=" * 60)

    # --- SHA-256 ---
    test_data = b"PTAC integrity check - this is a test payload."
    h = compute_hash(test_data)
    print(f"\n[SHA-256]  Hash: {h[:32]}…")
    assert verify_hash(test_data, h), "Hash verification failed!"
    print("[SHA-256]  ✓ Verification passed")

    # --- LZ4 ---
    if lz4frame is not None:
        original = b"A" * 10_000
        compressed_data = compress(original)
        decompressed = decompress(compressed_data)
        assert decompressed == original, "LZ4 round-trip failed!"
        ratio = len(compressed_data) / len(original)
        print(f"\n[LZ4]  Original: {len(original)} bytes")
        print(f"[LZ4]  Compressed: {len(compressed_data)} bytes ({ratio:.1%})")
        print("[LZ4]  ✓ Round-trip OK")
    else:
        print("\n[LZ4]  ⚠ lz4 not installed — skipped (pip install lz4)")

    # --- FileMetadata ---
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".bin", delete=False) as tmp:
        tmp.write(b"PTAC test file content " * 100)
        tmp_path = tmp.name

    try:
        meta = FileMetadata.from_file(tmp_path)
        print(
            f"\n[Meta]  name={meta.name}, size={meta.size}, sha256={meta.sha256[:16]}…"
        )
        assert meta.name.endswith(".bin")
        assert meta.size > 0

        # Round-trip through bytes
        meta_bytes = meta.to_bytes()
        meta_back = FileMetadata.from_bytes(meta_bytes)
        assert meta_back.name == meta.name
        assert meta_back.sha256 == meta.sha256
        print("[Meta]  ✓ Serialisation round-trip OK")

        # Verify file hash
        assert compute_file_hash(tmp_path) == meta.sha256
        print("[Meta]  ✓ File hash verification OK")
    finally:
        os.unlink(tmp_path)

    print("\n" + "=" * 60)
    print("All application-layer tests passed! ✓")
    print("=" * 60)
