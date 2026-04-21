# PTAC - Protocolo de Transmisión de Archivos Críticos

> A radio-frequency emergency file transfer system using low-cost hardware

---

## What is PTAC?

PTAC is a multi-layer communication protocol designed for reliable file transfer over radio-frequency links during emergencies. It runs on affordable hardware (Raspberry Pi Zero 2W + Pi Pico + CC1101 transceiver) and uses forward error correction, ARQ retransmission, and compression to ensure critical data gets through even on degraded links.

## Hardware

| Component | Role |
|---|---|
| **Raspberry Pi Zero 2W** | Main controller — runs the PTAC Python stack |
| **Raspberry Pi Pico (RP2040)** | Firmware for SPI control of the CC1101 |
| **CC1101** | Sub-GHz RF transceiver @ 433.95 MHz, 4-GFSK, 250 kbps |

## Protocol Stack

```
+---------------------------+
|       Application         |  LZ4 compression, SHA-256 integrity, file metadata
+---------------------------+
|       Transport           |  Selective-Repeat ARQ, sliding window, flow control
+---------------------------+
|       Link                |  Reed-Solomon (255,193) FEC, block interleaving, CRC-16
+---------------------------+
|       Radio               |  CC1101 driver, async TX/RX, loopback simulator
+---------------------------+
```

### Key Specifications

- **Physical Layer**: 433.95 MHz (Chile ISM), 4-GFSK modulation, 250 kbps
- **Link Layer**: RS(255,193) correcting up to 31 byte errors, CRC-16-CCITT, block interleaving (depth 16)
- **Transport Layer**: Selective-Repeat ARQ with window size 8, adaptive timeout (EWMA), max 5 retries
- **Application Layer**: LZ4 compression, SHA-256 file integrity, JSON metadata

## Project Structure

```
PTAC/
  ptac/
    __init__.py            # Public API, version, config constants
    config.py              # All protocol constants, FrameType enum, dataclasses
    exceptions.py          # Custom exception hierarchy
    radio/
      __init__.py
      cc1101.py            # CC1101Config, CC1101RadioBase, LoopbackRadio, RadioManager
    link/
      __init__.py
      codec.py             # CRC-16, ReedSolomonCodec, Interleaver, LinkFrame
    transport/
      __init__.py
      arq.py               # ARQFrame, SelectiveRepeatARQ, FlowController
    sessions/
      __init__.py
      manager.py           # SessionManager (SQLite), generate_session_id
    app/
      __init__.py
      file_transfer.py     # compress/decompress, compute/verify hash, FileMetadata, FileTransfer
  tests/
    __init__.py
    test_e2e.py            # End-to-end integration test
  smoke_test.py            # Quick 10-point health check
  README.md
```

## Quick Start

### 1. Install dependencies

```bash
pip install reedsolo lz4
```

### 2. Run the smoke test

```bash
cd PTAC
python smoke_test.py
```

This validates all 10 core components: config, CRC-16, Reed-Solomon, interleaving, link framing, ARQ frames, flow control, session management, LZ4/SHA-256, and loopback radio.

### 3. Run the end-to-end integration test

```bash
python -m tests.test_e2e
```

This performs a full-stack file transfer through the LoopbackRadio simulator with simulated loss and errors.

## Testing Without Hardware

The `LoopbackRadio` class simulates a radio link — no CC1101 needed:

```python
import asyncio
from ptac.radio.cc1101 import LoopbackRadio

async def demo():
    # Create a paired TX/RX simulator (0% loss for demo)
    tx, rx = LoopbackRadio.pair(loss_rate=0.0, delay_ms=5, error_rate=0.0)
    await tx.initialize()
    await rx.initialize()

    # Send a message
    await tx.send(b"HELLO-PTAC")
    data = await rx.receive(timeout_ms=2000)
    print(f"Received: {data!r}")

    tx.close()
    rx.close()

asyncio.run(demo())
```

### Simulating adverse conditions

```python
# 10% packet loss, 5ms delay, 3% bit errors
tx, rx = LoopbackRadio.pair(loss_rate=0.10, delay_ms=5, error_rate=0.03)
```

## Layer-by-Layer Usage

### Link Layer — CRC, FEC, Interleaving

```python
from ptac.link.codec import crc16, crc16_append, crc16_check, ReedSolomonCodec, Interleaver

# CRC-16
crc = crc16(b"hello")
wrapped = crc16_append(b"hello")  # data + 2-byte CRC
assert crc16_check(wrapped)

# Reed-Solomon (255,193) — corrects up to 31 byte errors
rs = ReedSolomonCodec()
encoded = rs.encode(b"payload data")
decoded = rs.decode(encoded)  # auto-corrects errors

# Block interleaving (depth=16) — protects against burst errors
il = Interleaver(depth=16)
protected = il.interleave(raw_data)
recovered = il.deinterleave(protected)
```

### Transport Layer — ARQ & Flow Control

```python
from ptac.transport.arq import ARQFrame, FlowController

# Fragment data into payload-sized chunks
fc = FlowController()
chunks = fc.fragment(large_data, max_payload=193)

# Adaptive timeout (EWMA-based)
timeout = fc.calculate_window_timeout(rtt_sample=0.15)
```

### Application Layer — Compression & Integrity

```python
from ptac.app.file_transfer import compress, decompress, compute_file_hash, verify_hash, FileMetadata

# LZ4 compression
compressed = compress(raw_data)
original = decompress(compressed)

# SHA-256 integrity
file_hash = compute_file_hash("document.pdf")
verify_hash(file_content, expected_hash)  # raises IntegrityError on mismatch

# File metadata
meta = FileMetadata.from_file("document.pdf")
wire_bytes = meta.to_bytes()          # JSON for transmission
meta_back = FileMetadata.from_bytes(wire_bytes)
```

### Session Persistence

```python
from ptac.sessions.manager import SessionManager, generate_session_id

sm = SessionManager(db_path="ptac_sessions.db")
sid = generate_session_id()
sm.create_session(sid, peer_address="RADIO-PEER-01")
sm.update_session(sid, file_name="report.pdf", file_size=2048, status="transferring")
sm.close_session(sid, status="completed")
sm.close()
```

## Running Specific Layer Tests

Each module has a `__main__` self-test block:

```bash
python -m ptac.link.codec       # Link layer: CRC, RS, interleaving
python -m ptac.transport.arq    # Transport: ARQ, flow control
python -m ptac.sessions.manager # Session manager: SQLite CRUD
python -m ptac.app.file_transfer # App: LZ4, SHA-256, metadata
python -m ptac.radio.cc1101     # Radio: loopback pair, loss/error injection
```

## Thesis Timeline

| Phase | Weeks | Focus |
|---|---|---|
| Documentation & Design | 1-2 (Apr) | Theory, State of the Art, RS+interleaving specs |
| Python Simulation | 3-5 (Apr) | Reed-Solomon, CRC-32, fragmentation, loopback |
| Pi Pico Firmware | 6-8 (May) | CC1101 SPI driver, physical frames, RTL-SDR debugging |
| End-to-End Integration | 9-11 (May-Jun) | Pi Zero + Pi Pico, file transfers, link budget |
| Validation & Testing | 12-14 (Jun) | FER, PDR, throughput, latency metrics |
| Final Writing | 15-18 (Jun-Jul) | Proofreading, submission |

## License

MIT © Bruno (@brnomt)


## Test

This section documents the testing approach for PTAC.

### Unit Tests

Each module includes a `__main__` entrypoint:

```bash
python -m ptac.link.codec       # Link layer
python -m ptac.transport.arq    # Transport layer
python -m ptac.sessions.manager # Session manager
python -m ptac.app.file_transfer # Application layer
python -m ptac.radio.cc1101     # Radio layer
```

### Integration Tests

```bash
python -m tests.test_e2e       # End-to-end test with LoopbackRadio
```
