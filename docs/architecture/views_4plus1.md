# 📐 Kruchten 4+1 Architectural Views

The architectural model of PTAC is structured according to Philippe Kruchten's 4+1 View Model, addressing the perspectives of operators, system developers, and hardware integrators.

---

## 1. Scenario View (Use Cases & User Stories)

The system behavior is driven by three primary operational user stories:

| ID | Persona | User Need | Acceptance Criteria |
|---|---|---|---|
| **HU001** | Transmitting Operator | Send tactical binary files (maps, structural plans $\le 7.5$ MB) during a blackout. | File is compressed with LZ4, fragmented into $\le 162$ B chunks, and transmitted over RF. |
| **HU002** | Receiving Operator | Verify bit-exact integrity of received data without network access. | Automatic SHA-256 hash validation, RS error correction, and SQLite audit logging. |
| **HU003** | System Administrator | Monitor channel health, packet loss, and automatic flow control. | Selective-Repeat ARQ with EWMA timeout adaptation; session metrics persisted. |

### Use Case Diagram
![Use Case HU001](diagrams/CU-01_UseCase_HU001.svg)

---

## 2. Logical View (Class & Module Structure)

The object model reflects the strict 4-layer hierarchy:

```
ptac/
├── app/                  # Layer 4 (compress/decompress, compute_hash/verify_hash, FileMetadata, ChunkFileSink, telemetry)
├── transport/            # Layer 3 (SelectiveRepeatARQ, FlowController, ARQFrame, SessionState)
├── link/                 # Layer 2 (LinkFrame, ReedSolomonCodec, Interleaver, crc16/crc16_append/crc16_check)
├── radio/                # Layer 1 (CC1101RadioBase ABC, PicoCC1101Radio, PicoSerialTransport, LoopbackRadio, RadioManager)
├── sessions/             # Persistence (SessionManager, SQLite database)
└── config.py             # Global constants, FrameType, ErrorCode, SessionInfo
```

### Class Diagram
![Class Diagram](diagrams/Class_Diagram.svg)

---

## 3. Process View (Activity & State Workflows)

### Transmission Workflow (TX Pipeline - 14 Steps)
```mermaid
sequenceDiagram
    autonumber
    participant Op as Operator / CLI
    participant L4 as Layer 4 (App)
    participant L3 as Layer 3 (Transport)
    participant L2 as Layer 2 (Link)
    participant L1 as Layer 1 (Radio)
    participant Peer as Receiving Node

    Op->>L4: send_file(path)
    L4->>L4: Validate size (<= 7.5 MB)
    L4->>L4: Compress LZ4 & Compute SHA-256
    L4->>L3: start_session(FileMetadata JSON)
    L3->>L1: Transmit SESSION_OPEN (SYN)
    L1-->>Peer: RF SYN Packet
    Peer-->>L1: RF SYN-ACK
    L1->>L3: SYN-ACK received (or Simplex Fallback)
    L3->>L1: Transmit FILE_META (JSON)
    Peer-->>L1: META-ACK
    loop For each chunk (<= 162 bytes)
        L3->>L2: encode(chunk, seq_num)
        L2->>L2: Append CRC-16 inside FEC
        L2->>L2: RS(240,178) encode (62 B parity)
        L2->>L2: Block Interleave (depth=16)
        L2->>L1: Transmit Link Frame (243 B wire)
        L1-->>Peer: RF DATA Packet
        Peer-->>L1: RF ACK Packet
        L1->>L3: Update Sliding Window & EWMA RTT
    end
    L3->>L1: Transmit FILE_END
    Peer-->>L1: RF FILE_ACK
    L3->>L4: Transfer Completed
    L4->>Op: Verification Success (Logged to SQLite)
```

### Activity Diagrams
- [HU001 Transmission Activity](diagrams/CU-01_Activity_HU001.svg)
- [HU002 Reception Activity](diagrams/CU-02_Activity_HU002.svg)
- [HU003 ARQ Control Activity](diagrams/CU-03_Activity_HU003.svg)

---

## 4. Component View (System Modularization)

![Component Diagram](diagrams/Component_Diagram.svg)

The application entry point is **`main.py`** (CLI/GUI/TUI, class `PTACNode`), which orchestrates the Python package **`ptac/`** — one module per layer, decoupled by import convention (a layer never imports another layer; `main.py` wires them):
- `ptac/app`: LZ4 compression (`lz4.frame`, with a no-compression fallback) and SHA-256 hashing (`compute_hash` / `verify_hash`).
- `ptac/transport`: Sequence numbering, sliding-window buffer management (16 frames), and the RFC 6298 EWMA estimator (`SelectiveRepeatARQ._update_rtt`).
- `ptac/link`: Pure-Python Reed-Solomon codec (`ReedSolomonCodec`) and block interleaver (`Interleaver`, depth 16).
- `ptac/radio`: UART protocol driver for the Pico microcontroller (`PicoSerialTransport`, `PicoCC1101Radio`) plus the loopback simulators.

---

## 5. Physical View (Deployment & Hardware Interconnects)

![Deployment Diagram](diagrams/Deployment_Diagram.svg)

Each deployed PTAC station comprises:
- **Host SBC:** Raspberry Pi Zero 2W running Linux OS, Python 3.x, and SQLite (WAL mode).
- **MCU Controller:** Raspberry Pi Pico (RP2040) running MicroPython firmware **v0.6.0** (binary UART @ 921600).
- **RF Front-End:** Texas Instruments CC1101 transceiver connected via hardware SPI (8 MHz).
- **Antenna:** Tuned 433 MHz omnidirectional whip ($50\ \Omega$ impedance).
