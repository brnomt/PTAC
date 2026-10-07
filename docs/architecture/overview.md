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
│  Selective-Repeat ARQ · Sliding Window (8) · Session FSM   │
│  Adaptive EWMA Timeout · Fragmentation (≤ 138 B Chunks)    │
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

PTAC enforces strict decoupling through abstract base classes (ABCs) in Python. In particular, **`IPhysicalLayer` is an abstraction/interface**: Layer 1 exposes a contract (`send`/`receive`/`get_rssi`/`configure`) whose RF behavior (2-GFSK, modulation, propagation) is **characterized empirically**, not designed as part of this project. This lets the software stack be developed, tested and reasoned about (e.g. via the `LoopbackRadio` simulator) independently of any physical radio.

| Interface | Provider | Consumers | Core Methods |
|---|---|---|---|
| `IPhysicalLayer` | Layer 1 (`ptac.radio`) | Layer 2, Layer 3 | `send(data)`, `receive(timeout)`, `get_rssi()`, `configure()` |
| `ILinkLayer` | Layer 2 (`ptac.link`) | Layer 3 | `encode_frame(payload)`, `decode_frame(frame)`, `apply_fec()` |
| `ITransportLayer`| Layer 3 (`ptac.transport`)| Layer 4, Orchestrator | `send_file_chunks()`, `receive_file_chunks()`, `handle_ack()` |
| `IApplicationLayer`| Layer 4 (`ptac.app`) | CLI / TUI | `compress()`, `decompress()`, `verify_hash()`, `build_metadata()` |

---

## ⚙️ Architectural Design Patterns

- **Layered Architecture:** Clear separation of concerns; each layer is testable in total isolation.
- **Pipe-and-Filter (Pipeline):** TX and RX flows are linear data transformations where filters can be swapped or injected with fault simulators (e.g., `LoopbackRadio`).
- **Observer Pattern:** The ARQ engine registers callbacks for incoming ACKs/NACKs, decoupling frame transmission from acknowledgment processing.
- **Repository Pattern:** `SessionManager` encapsulates all persistence logic (SQLite WAL mode), abstracting database schemas from protocol logic. SQLite connections are thread-local; `close()` also releases worker-thread connections and invalidates the per-thread cache, so later use reopens a fresh connection, and it is idempotent.
