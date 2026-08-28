"""
PTAC Application Layer — LZ4 Compression, SHA-256 Integrity & File Transfer
=============================================================================

Handles:
  - LZ4 compression / decompression for payload efficiency
  - SHA-256 hashing for end-to-end file integrity
  - File metadata serialisation (JSON over the wire)
  - High-level FileTransfer pipeline (send / receive / abort)
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import mimetypes
import os
import tempfile
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from ptac.config import (
    FrameType,
    TransferMetrics,
)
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
    Both reception paths (CLI ``cmd_receive`` and the
    :class:`FileTransfer` API) share this helper so their behaviour is
    identical.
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
#  File Transfer Pipeline
# =====================================================================


class FileTransfer:
    """High-level file transfer orchestrator.

    Coordinates the entire send / receive pipeline:
      Send:    read → compress → fragment → transport
      Receive: transport → reassemble → decompress → verify hash

    Parameters
    ----------
    session_manager : SessionManager, optional
        For persisting session and metrics data.
    transport_send : callable, optional
        ``async def transport_send(frame_type, seq, payload) -> None``
        Stub if not provided.
    transport_recv : callable, optional
        ``async def transport_recv(timeout_ms) -> (FrameType, seq, payload)``
        Stub if not provided.
    """

    def __init__(
        self,
        session_manager=None,
        transport_send: Optional[Callable] = None,
        transport_recv: Optional[Callable] = None,
        arq: Optional[object] = None,
    ) -> None:
        self.session_manager = session_manager
        self._send = transport_send or self._default_send
        self._recv = transport_recv or self._default_recv
        self._arq = arq

    def _build_arq(self, session_id: str = ""):
        """Build a SelectiveRepeatARQ wired to the transport callbacks."""
        from ptac.transport.arq import ARQFrame, SelectiveRepeatARQ

        async def arq_send(data: bytes) -> None:
            frame = ARQFrame.from_bytes(data)
            await self._send(frame.frame_type, frame.seq, frame.payload)

        async def arq_recv(timeout_ms: int) -> bytes:
            frame_type, seq, payload = await self._recv(timeout_ms)
            return ARQFrame(
                frame_type=frame_type, seq=seq, payload=payload, session_id=session_id
            ).to_bytes()

        return SelectiveRepeatARQ(send_callback=arq_send, recv_callback=arq_recv)

    # ── default stubs ──────────────────────────────────────────────

    @staticmethod
    async def _default_send(frame_type, seq, payload):
        """Placeholder — replace with real transport."""
        pass

    @staticmethod
    async def _default_recv(timeout_ms=5000):
        """Placeholder — replace with real transport."""
        await asyncio.sleep(0)
        return None, 0, b""

    # ── Send Pipeline ─────────────────────────────────────────────

    async def send_file(self, filepath: str, peer: str = "") -> TransferMetrics:
        """Send a file through the PTAC pipeline.

        Steps:
          1. Build :class:`FileMetadata` (name, size, hash)
          2. Send FILE_META frame
          3. Read → compress → fragment → send via ARQ transport
          4. Send FILE_END frame
          5. Collect and return metrics
        """
        start = time.time()
        meta = FileMetadata.from_file(filepath)

        # 1) Send metadata
        meta_bytes = meta.to_bytes()
        await self._send(FrameType.FILE_META, 0, meta_bytes)

        # 2) Read and compress
        with open(filepath, "rb") as f:
            raw = f.read()
        compressed = compress(raw)
        total_bytes = len(raw)
        payload_bytes = len(compressed)

        # 3) Fragment using FlowController
        from ptac.transport.arq import ARQFrame, FlowController, SelectiveRepeatARQ

        fc = FlowController()
        chunks = fc.fragment(compressed)

        # 4) Send chunks via ARQ (handles retransmission + ACKs)
        arq = self._arq or self._build_arq()
        try:
            await arq.send(chunks, session_id="")
        except Exception as exc:
            logger.error("ARQ send failed: %s", exc)
            raise

        # 5) ARQ handles the FILE_END marker internally

        # 6) Metrics from ARQ
        arq_metrics = arq.get_metrics()
        end_time = time.time()
        duration = end_time - start or 1e-6
        frames_sent_total = arq_metrics["frames_sent"]
        frames_acked_total = arq_metrics["frames_acked"]
        frames_retransmitted = arq_metrics["frames_retransmitted"]
        metrics = TransferMetrics(
            session_id="",
            frames_sent=frames_sent_total + 1,  # +meta (FILE_END counted by ARQ, BUG-22)
            frames_acked=frames_acked_total + 1,
            frames_retransmitted=frames_retransmitted,
            bytes_sent=payload_bytes + len(meta_bytes),
            bytes_payload=total_bytes,
            start_time=start,
            end_time=end_time,
            fer=frames_retransmitted / max(frames_sent_total, 1),
            pdr=frames_acked_total / max(frames_sent_total, 1),
            throughput_bps=(total_bytes * 8) / duration,
            latency_ms=duration * 1000 / max(len(chunks), 1),
        )

        if self.session_manager:
            self.session_manager.save_metrics(metrics)

        return metrics

    # ── Receive Pipeline ──────────────────────────────────────────

    async def receive_file(self, metadata: FileMetadata, output_dir: str = ".") -> str:
        """Receive a file through the PTAC pipeline.

        Steps:
          1. Receive fragments via ARQ
          2. Reassemble and decompress
          3. Verify SHA-256 hash
          4. Write to disk
          5. Return output filepath
        """
        # Use ARQ for reliable reception
        arq = self._arq or self._build_arq()
        try:
            recv_kwargs = {"timeout_per_frame": 10.0}
            if hasattr(arq, "acknowledge_file"):
                recv_kwargs["defer_file_ack"] = True
            chunks = await arq.receive(**recv_kwargs)
        except Exception as exc:
            logger.error("ARQ receive failed: %s", exc)
            raise

        # Reassemble
        compressed = b"".join(chunks)
        data = decompress(compressed)

        # Verify integrity — 100% SHA-256 match or discard (no ≥90%).
        if metadata.sha256:
            try:
                verify_hash(data, metadata.sha256)
            except IntegrityError:
                logger.warning(
                    "SHA-256 mismatch — FILE_ACK withheld; file discarded (BUG-38)"
                )
                raise

        # Write to disk (BUG-09: the filename comes from the RF link and is
        # untrusted — reduce to basename and verify it cannot escape
        # output_dir.  BUG-27: never silently overwrite an existing file.)
        outpath = unique_output_path(output_dir, metadata.name)
        with open(outpath, "wb") as f:
            f.write(data)

        # BUG-38: confirm to TX only after hash match + write
        if hasattr(arq, "acknowledge_file"):
            await arq.acknowledge_file("")

        return outpath

    # ── Abort ────────────────────────────────────────────────────

    async def abort_transfer(self, session_id: str) -> None:
        """Cancel an in-progress transfer."""
        await self._send(FrameType.ABORT, 0, session_id.encode())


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

    # --- File Transfer (local loopback) ---
    async def loopback_test():
        # Create a temp file
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".txt", delete=False) as tmp:
            content = b"PTAC loopback transfer test! " * 500
            tmp.write(content)
            src_path = tmp.name

        received_chunks: list[bytes] = []
        sent_frames: list[tuple] = []

        async def mock_send(ftype, seq, payload):
            sent_frames.append((ftype, seq, payload))
            if ftype == FrameType.FILE_DATA:
                received_chunks.append(payload)

        async def mock_recv(timeout_ms=5000):
            return None, 0, b""

        class _LoopbackARQ:
            """Stub: emits chunks straight to the mock transport.

            The real ARQ is exercised by its own self-test
            (``python3 -m ptac.transport.arq``) over a proper loopback.
            """

            def __init__(self, send):
                self._send = send
                self._n = 0

            async def send(self, chunks, session_id=""):
                self._n = len(chunks)
                for i, chunk in enumerate(chunks):
                    await self._send(FrameType.FILE_DATA, i, chunk)

            def get_metrics(self):
                return {
                    "frames_sent": self._n,
                    "frames_acked": self._n,
                    "frames_retransmitted": 0,
                }

        try:
            ft = FileTransfer(
                transport_send=mock_send,
                transport_recv=mock_recv,
                arq=_LoopbackARQ(mock_send),
            )
            metrics = await ft.send_file(src_path)
            print(
                f"\n[Transfer]  Sent {metrics.bytes_payload} bytes in {len(sent_frames)} frames"
            )
            print(f"[Transfer]  Throughput: {metrics.throughput_bps:.0f} bps")
            print(f"[Transfer]  Metrics: {metrics.to_dict()}")
            print("[Transfer]  ✓ Local loopback send OK")
        finally:
            os.unlink(src_path)

    asyncio.run(loopback_test())

    print("\n" + "=" * 60)
    print("All application-layer tests passed! ✓")
    print("=" * 60)
