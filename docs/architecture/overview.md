# 🧱 System Architecture & Protocol Overview

The **Protocolo de Transmisión de Archivos Críticos (PTAC)** is an **experimental functional PoC** of an **embedded hardware-software system**: a 4-layer P2P file-transfer protocol on a base hardware platform. The primary object of development and evaluation is the protocol (architecture, integrity, traceability, behaviour); the selected hardware is the experimental platform. Field RF propagation studies and industrial certification are future work. Lab evidence includes automated tests and RF transfers with SHA-256 verification.

---

## 🎯 Design Philosophy

```
INTEGRITY  >  ROBUSTNESS  >  SPEED
 (Critical)      (High)       (Medium)
```

PTAC prioritizes bit-level integrity and channel robustness over transmission speed. In disaster scenarios (earthquakes, tsunamis, wildfires), a single corrupted byte in a structural plan, evacuation map, or medical registry can endanger lives.

### Core Architectural Principles
1. **Full Decentralization (P2P):** No base stations, mesh routers, cellular towers, or internet gateways required. Any two nodes can establish a direct simplex or half-duplex TDD RF link.
2. **Multi-tier Defense-in-Depth:** Hardware CRC-16 $\rightarrow$ Reed-Solomon RS(240,178) $\rightarrow$ In-FEC Software CRC-16-CCITT $\rightarrow$ End-to-End SHA-256. Reed-Solomon is treated here as an **algorithm over the finite field GF(2^8)** (generator polynomial, syndrome, Berlekamp-Massey, Chien search — discrete math and data structures), a software component of the stack, not as an RF "coding gain".
3. **Authenticity without Obfuscation:** A **software design decision** justified by Chilean telecommunications legislation (Ley 18.168, prohibiting encryption in open bands): payloads are kept in plaintext while cryptographic authenticity is guaranteed via SHA-256 and optional HMAC-SHA256/64. This frames *why the software is designed this way*; operational regulatory management of any deployment is the operator final's responsibility, out of scope.
4. **Low-Cost Open Hardware (proposed base):** Radio stack under USD 30; full node (with storage and power) under USD 60 using Raspberry Pi Zero 2W, Raspberry Pi Pico (RP2040), and TI CC1101 — a **minimal functional test bench proposed** for lab validation; antennas and RF deployment are the operator final's responsibility (future work).

---

## 🏗️ The 4-Layer Protocol Stack

```
┌────────────────────────────────────────────────────────────┐
│  LAYER 4 — APPLICATION                                     │
│  LZ4 (64 KB blocks) · SHA-256 · HMAC-SHA256/64 · JSON Meta │
│  Responsibility: Compression, end-to-end file integrity.   │
├────────────────────────────────────────────────────────────┤
│  LAYER 3 — TRANSPORT                                       │
│  Selective-Repeat ARQ · Sliding Window (16) · SessionState │
│  Adaptive EWMA Timeout · Fragmentation (≤ 162 B Chunks)    │
│  Responsibility: Flow control, selective retransmission.   │
├────────────────────────────────────────────────────────────┤
│  LAYER 2 — DATA LINK                                       │
│  Reed-Solomon RS(240,178) · CRC-16-CCITT · Interleaving(16)│
│  CRC-inside-FEC design (RS repairs first, CRC validates)   │
│  Responsibility: Forward error correction & frame validity.│
├────────────────────────────────────────────────────────────┤
│  LAYER 1 — PHYSICAL (RF)                                   │
│  CC1101 · 433.95 MHz · 2-GFSK · 250 kbps · SPI · UART     │
│  Sync Word: 0xD391 · Hardware CRC-16 · Variable Length Pkts│
│  Responsibility: RF modulation, packet sync, FIFO streaming│
└────────────────────────────────────────────────────────────┘
```

---

## 🔌 Inter-Layer Interfaces

PTAC decouples its layers **by import convention, not by interface classes**: no layer module imports another layer — `ptac.app`, `ptac.transport`, `ptac.link`, `ptac.radio` and `ptac.sessions` import only the shared `ptac.config` and `ptac.exceptions`. The only abstract base class (ABC) in the repository is **`CC1101RadioBase`** (`ptac/radio/cc1101.py`), the Layer 1 contract (`initialize`/`send`/`receive`/`close`/`get_rssi`/`get_stats`/`send_morse`), implemented by `PicoCC1101Radio` (real hardware, over `PicoSerialTransport`) and by the simulators `LoopbackRadio`/`TCPLoopbackRadio`. Layers are wired together only in the orchestrator **`PTACNode`** (`main.py`), which passes plain callables across the boundary — e.g. `SelectiveRepeatARQ` takes `async send_callback`/`recv_callback` functions instead of a layer object. RF behavior (2-GFSK, modulation, propagation) is **characterized empirically**, not designed as part of this project, so the software stack can be developed, tested and reasoned about (e.g. via the `LoopbackRadio` simulator) independently of any physical radio.

| Layer | Module | Real Symbols (core API) | Wired by `PTACNode` (`main.py`) |
|---|---|---|---|
| Layer 1 — Physical | `ptac.radio` | `CC1101RadioBase` (ABC), `PicoCC1101Radio`, `PicoSerialTransport`, `LoopbackRadio`, `RadioManager` (`initialize`, `send_raw`, `recv_raw`, `close`) | `_radio_send` / `_radio_recv` |
| Layer 2 — Data Link | `ptac.link` | `LinkFrame.encode_for_tx(payload)` / `decode_from_rx(raw)`, `LinkFrame.to_bytes()` / `from_bytes()`, `ReedSolomonCodec`, `Interleaver`, `crc16()` / `crc16_append()` / `crc16_check()` | `_send_link_frame` / `_receive_link_frame` |
| Layer 3 — Transport | `ptac.transport` | `SelectiveRepeatARQ.send(payloads)` / `.receive()`, `ARQFrame.to_bytes()` / `from_bytes()`, `FlowController.fragment()`, `SessionState` (IntEnum) | `SelectiveRepeatARQ` + `FlowController` |
| Layer 4 — Application | `ptac.app` | `compress()` / `decompress()`, `compute_hash()` / `verify_hash()` / `compute_file_hash()`, `FileMetadata`, `ChunkFileSink` | `send_file(path)` / `receive_file()` |

---

## ⚙️ Architectural Design Patterns

- **Layered Architecture:** Clear separation of concerns; each layer is testable in total isolation.
- **Pipe-and-Filter (Pipeline):** TX and RX flows are linear data transformations where filters can be swapped or injected with fault simulators (e.g., `LoopbackRadio`).
- **Pull Loop (no observer callbacks) for ACK/NACK handling:** `SelectiveRepeatARQ._ack_listener` is an asyncio task that *polls* the radio (`_recv_async`), parses `ARQFrame`s and dispatches them to `_handle_ack`/`_handle_nack`. A corrupted or unparseable frame is treated as *loss* (never a protocol error): the retransmission timers (RTO) or a gap-NACK recover it. The only callback in the transport layer is `on_progress(done, total)`, a UI progress hook — no protocol-level observer registration exists.
- **Repository Pattern:** `SessionManager` encapsulates all persistence logic (SQLite WAL mode), abstracting database schemas from protocol logic. SQLite connections are thread-local; `close()` also releases worker-thread connections and invalidates the per-thread cache, so later use reopens a fresh connection, and it is idempotent.
