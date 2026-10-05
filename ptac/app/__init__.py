"""Application layer — LZ4 compression, SHA-256 integrity, metadata, telemetry."""

from ptac.app.file_transfer import (
    FileMetadata,
    compress,
    compute_file_hash,
    compute_hash,
    decompress,
    verify_hash,
)
from ptac.app.telemetry import (
    CallableSource,
    NodeTelemetrySource,
    RadioTelemetry,
    RawCounters,
    TelemetryRecorder,
    TelemetrySample,
    attach_telemetry,
    read_host_memory,
)

__all__ = [
    "compress", "decompress",
    "compute_hash", "verify_hash", "compute_file_hash",
    "FileMetadata",
    "TelemetryRecorder", "TelemetrySample", "TelemetrySource",
    "NodeTelemetrySource", "CallableSource",
    "RadioTelemetry", "RawCounters",
    "read_host_memory", "attach_telemetry",
]
