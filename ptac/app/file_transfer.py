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


def fit_filename(name: str, budget_bytes: int) -> str:
    """Shorten *name* to *budget_bytes* while **keeping its extension**.

    The metadata JSON travels in one ARQ payload (``PAYLOAD_MAX_SIZE``), so an
    over-long filename has to be cut.  The naive cut — ``raw[:budget]`` — eats
    the *tail*, which is exactly where the extension lives, so the receiver got
    a file with no type (``song`` instead of ``song.mp3``) and the operator had
    to add the suffix by hand.  Here the *stem* is truncated and the suffix kept,
    so the received file keeps its type.

    The budget is in UTF-8 **bytes** (BUG-33): a name with ñ/tildes/emoji costs
    more than one byte per character, so both the cut and the length check are
    done on encoded bytes and decoded back on a code-point boundary
    (``errors="ignore"`` drops a partial trailing multibyte char instead of
    corrupting it).  With no usable extension — or no room even for it — this
    falls back to the plain tail cut.
    """
    if budget_bytes < 1:
        raise ValueError("filename budget must be >= 1 byte")
    raw = name.encode("utf-8")
    if len(raw) <= budget_bytes:
        return name

    stem, ext = os.path.splitext(name)
    ext_bytes = ext.encode("utf-8")
    # Keep the suffix whenever at least one stem byte fits alongside it; that is
    # the whole point — never trade the extension for one more character of stem.
    if ext_bytes and len(ext_bytes) < budget_bytes:
        keep = budget_bytes - len(ext_bytes)
        stem_trunc = stem.encode("utf-8")[:keep].decode("utf-8", errors="ignore")
        return stem_trunc + ext

    return raw[:budget_bytes].decode("utf-8", errors="ignore")


# =====================================================================
#  Crash-safe staging sink (card #73)
# =====================================================================


class ChunkFileSink:
    """Write ARQ chunks to a staging ``.part`` file by seq offset, then promote.

    Card #73: a transfer used to be reassembled entirely in RAM and written to
    the *final* name in one non-atomic ``open("wb").write()``.  A power cut at
    95 % lost 100 % of the file and could leave a truncated file under the real
    name.  This sink instead:

    * writes each accepted chunk at ``seq * chunk_size`` (so out-of-order and
      resumed-after-gap writes land in the right place) into a staging file;
    * on :meth:`promote` ``flush()`` + ``os.fsync()`` the data and directory,
      then ``os.replace`` the staging file onto the final path — atomic within
      one POSIX filesystem;
    * on :meth:`abort`/crash leaves the ``.part`` intact for inspection, never a
      truncated final file.

    The stream written here is the *compressed* payload (the wire format is
    unchanged); the caller decompresses the promoted file.  ``chunk_size`` must
    be the fixed fragment size the sender used for every chunk but the last
    (``PAYLOAD_MAX_SIZE``), so seq→offset addressing is exact.
    """

    # Map checkpoint cadence: data is fsync'd *before* the map that claims it,
    # so after a crash the map can only lag the .part, never run ahead of it.
    CHECKPOINT_CHUNKS = 32
    CHECKPOINT_S = 1.0

    def __init__(self, staging_path: str, final_path: str, chunk_size: int,
                 map_path: str = "", total_chunks: int = 0) -> None:
        if chunk_size < 1:
            raise ValueError("chunk_size must be >= 1")
        # BUG-43 belt-and-suspenders: the bitmap below is derived from a peer-
        # supplied chunk count (already capped at the parse boundary) — never
        # let a bogus total_chunks drive a huge or negative allocation.
        if not isinstance(total_chunks, int) or total_chunks < 0:
            raise ValueError("total_chunks must be >= 0")
        self.staging_path = staging_path
        self.final_path = final_path
        self.chunk_size = chunk_size
        # Resume across restarts: with *map_path*, a sidecar bitmap records
        # which chunks the .part already holds.  A matching .part + map from an
        # interrupted transfer is reopened instead of truncated.
        self._map_path = map_path
        self._map = bytearray((total_chunks + 7) // 8)
        self._max_end = 0  # highest byte offset written (logical length)
        mode = "wb"
        if map_path and os.path.exists(staging_path) and os.path.exists(map_path):
            with open(map_path, "rb") as f:
                saved = f.read()
            if len(saved) == len(self._map):  # same file geometry, else start over
                self._map[:] = saved
                self._max_end = os.path.getsize(staging_path)
                mode = "r+b"
        self._f = open(staging_path, mode)
        self._dirty = 0
        self._last_checkpoint = time.monotonic()

    def resume_from(self) -> int:
        """Number of chunks held contiguously from seq 0 (where a resume starts)."""
        n = 0
        for byte in self._map:
            if byte != 0xFF:
                while byte & 1:
                    n += 1
                    byte >>= 1
                return n
            n += 8
        return n

    def write_chunk(self, seq: int, payload: bytes) -> None:
        """Write *payload* at ``seq * chunk_size`` (idempotent per seq)."""
        offset = seq * self.chunk_size
        self._f.seek(offset)
        self._f.write(payload)
        self._max_end = max(self._max_end, offset + len(payload))
        if self._map_path and seq >> 3 < len(self._map):
            self._map[seq >> 3] |= 1 << (seq & 7)
            self._dirty += 1
            if (self._dirty >= self.CHECKPOINT_CHUNKS
                    or time.monotonic() - self._last_checkpoint >= self.CHECKPOINT_S):
                self.checkpoint()

    def checkpoint(self) -> None:
        """fsync the staged data, then atomically persist the chunk map."""
        if not self._map_path:
            return
        self._f.flush()
        os.fsync(self._f.fileno())
        tmp = self._map_path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(self._map)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._map_path)
        self._dirty = 0
        self._last_checkpoint = time.monotonic()

    def forget_progress(self) -> None:
        """Drop the map so the next attempt starts from chunk 0 (bad .part)."""
        if self._map_path:
            try:
                os.remove(self._map_path)
            except OSError:
                pass

    def promote(self) -> str:
        """fsync the staged bytes and atomically rename onto the final path.

        Truncates to the exact logical length first (a short final chunk after
        a longer seek must not leave trailing garbage), then returns the final
        path.  Call only after the caller has verified integrity (SHA-256).
        """
        self._f.flush()
        self._f.truncate(self._max_end)
        os.fsync(self._f.fileno())
        self._f.close()
        os.replace(self.staging_path, self.final_path)
        # Durability of the rename itself: fsync the containing directory.
        dir_fd = os.open(os.path.dirname(self.final_path) or ".", os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        return self.final_path

    def abort(self) -> None:
        """Close the staging file, leaving the ``.part`` (and map) on disk."""
        try:
            self._f.flush()
            os.fsync(self._f.fileno())
            self.checkpoint()
        except (OSError, ValueError):
            pass
        try:
            self._f.close()
        except (OSError, ValueError):
            pass

    def __enter__(self) -> "ChunkFileSink":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        # On any exception leave the .part intact; on clean exit without an
        # explicit promote(), also just close (caller decides promotion).
        if not self._f.closed:
            self.abort()


def decompress_file(src_path: str, dst_path: str, algo: str, max_size: int,
                    updaters: tuple = (), chunk: int = 65536) -> int:
    """Stream-decompress *src_path* into *dst_path* with O(chunk) RAM (card #73).

    Every output block is also fed to each object in *updaters* (``hashlib`` /
    ``hmac``), so SHA-256 and HMAC are computed in the same single pass and the
    file never has to be materialised in memory.  *max_size* is the size the
    sender declared in FILE_META: a stream that inflates past it is rejected
    before it can fill the disk (decompression bomb from an untrusted sender).
    The output is fsync'd.  Returns the number of bytes written.
    """
    if algo not in ("lz4", "none"):
        raise CompressionError(f"Unknown compression algorithm: {algo!r}")
    if algo == "lz4" and lz4frame is None:
        raise CompressionError("lz4 package not installed — run: pip install lz4")
    written = 0
    with open(src_path, "rb") as src, open(dst_path, "wb") as out:

        def emit(block: bytes) -> None:
            nonlocal written
            written += len(block)
            if written > max_size:
                raise IntegrityError(
                    f"Decompressed stream exceeds the declared size ({max_size} B)"
                )
            out.write(block)
            for u in updaters:
                u.update(block)

        if algo == "none":
            while block := src.read(chunk):
                emit(block)
        else:
            d = lz4frame.LZ4FrameDecompressor()
            try:
                while not d.eof:
                    data = b""
                    if d.needs_input:
                        data = src.read(chunk)
                        if not data:
                            raise CompressionError("LZ4 stream is truncated")
                    emit(d.decompress(data, max_length=chunk))
            except (CompressionError, IntegrityError):
                raise
            except Exception as exc:
                raise CompressionError(f"LZ4 decompression failed: {exc}") from exc
        out.flush()
        os.fsync(out.fileno())
    return written


def promote_unique(staging_path: str, output_dir: str, name: str) -> str:
    """Move a verified staging file to a free final name, atomically (card #73).

    ``os.link`` creates the final name in one step and fails if it already
    exists, so a file that appeared between :func:`unique_output_path` and the
    rename (another RX on the same directory) is never overwritten (BUG-27) —
    we just take the next free name.  The final name is therefore never
    observable half-written, and never clobbers an existing file.
    """
    while True:
        final = unique_output_path(output_dir, name)
        try:
            os.link(staging_path, final)
        except FileExistsError:
            continue
        except OSError:
            # ponytail: FS without hard links (FAT/exFAT) — os.replace is still
            # atomic but could clobber a file created in the check→rename race.
            os.replace(staging_path, final)
            break
        os.unlink(staging_path)
        break
    if os.name != "nt":  # Windows cannot open a directory for fsync
        dir_fd = os.open(os.path.dirname(final) or ".", os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    return final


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
