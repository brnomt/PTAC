# 📚 PTAC Technical Documentation Hub

Welcome to the technical documentation of the **Protocolo de Transmisión de Archivos Críticos (PTAC)**.

PTAC is an **experimental research prototype** — a **software protocol stack + laboratory RF validation (≤100 m at 0 dBm)** for UNAB Ingeniería en Computación e Informática. It is a project of **Ingeniería en Computación e Informática (computer science / software engineering)**, not Telecommunications: the contribution is the **algorithmic and architectural design of the 4-layer protocol stack as software** (data structures, finite-field GF(2^8) algorithms such as Reed-Solomon, state machines, design patterns). The physical layer (2-GFSK, RF, antennas, propagation) is an **abstraction/interface (`IPhysicalLayer`) characterized empirically, not designed**. The hardware is a **proposed base / minimal functional test bench** for lab validation; the **operator final** handles antennas and RF deployment (future work). The software artefact is functional and tested (125 unit/integration tests + 9-scenario E2E suite); the physical performance figures (throughput, range, FER/PDR) are **experimental hypotheses to be validated on the lab bench**, not product guarantees. Disaster coordination is motivation / future work, not this term's delivered product.

---

## 🧭 Documentation Map

```
docs/
├── README.md                       # Documentation Index / Navigation Hub
├── references.md                   # APA 7th Edition Academic Bibliography & Legal Sources
│
├── architecture/                   # System design and high-level structure
│   ├── overview.md                 # 4-layer stack, design philosophy, interfaces & patterns
│   ├── views_4plus1.md             # Kruchten 4+1 Architectural Views & UML diagrams
│   ├── tradeoffs_and_atam.md       # ATAM evaluation, sensitivity points, trade-off analysis
│   └── diagrams/                   # Vector architecture diagrams (SVG)
│
├── protocol/                       # Detailed protocol layer specifications
│   ├── physical_layer.md           # CC1101 RF, 2-GFSK, 433.95 MHz, timings & RF realities
│   ├── link_layer_fec.md           # Reed-Solomon RS(240,178), CRC-inside-FEC, Interleaving
│   ├── transport_layer_arq.md      # Selective-Repeat ARQ, EWMA timeout, Session FSM
│   ├── application_layer.md        # LZ4 compression, SHA-256 integrity, HMAC-SHA256/64
│   ├── packet_specification.md     # Byte-by-byte wire formats, envelopes & UART protocol
│   └── future_multicodeword_interleaving.md  # v2.0 feasibility: D=4 interleaver trade-offs (deferred)
│
├── hardware/                       # Physical implementation and microcontroller firmware
│   ├── bom_and_wiring.md           # Bill of Materials (<$60), Pinout Pico ↔ CC1101, Power
│   └── firmware_guide.md           # RP2040 MicroPython firmware (v0.3.0 binary UART @ 921600)
│
├── BITACORA_2026-09-23_bringup_RF.md   # RF bring-up: 10 root causes with their measurements
├── BUG-40-cmd_rx-cdc-wedge.md          # The Ctrl-C/CMD_RX opcode collision (diagnosis corrected)
│
├── engineering/                    # Standards, verification and performance evaluation
│   ├── compliance_and_legal.md     # Chilean RF regulatory framework & "Authenticity without Obfuscation"
│   ├── testing_and_qa.md           # 4-level test strategy, LoopbackRadio simulator, Pytest suite
│   └── benchmarks_and_metrics.md   # Throughput models, UART bottleneck analysis, FER/PDR targets
│
└── assets/
    └── slides/                     # Technical presentation decks (PPTX/PDF) and generation scripts
```

---

## ⚡ Quick Links & Core Specifications

| Topic | Specification | Reference Document |
|---|---|---|
| **RF Band & Modulation** | 433.95 MHz ISM · 2-GFSK · 250 kbps raw bitrate · TDD | [`protocol/physical_layer.md`](protocol/physical_layer.md) |
| **Error Correction (FEC)** | Reed-Solomon RS(240,178) · Corrects $\le 31$ bytes · 34.8% overhead | [`protocol/link_layer_fec.md`](protocol/link_layer_fec.md) |
| **Flow Control** | Selective-Repeat ARQ · Window size 8 · Adaptive EWMA timeout | [`protocol/transport_layer_arq.md`](protocol/transport_layer_arq.md) |
| **Integrity & Security** | SHA-256 end-to-end · Optional HMAC-SHA256/64 · Zero encryption | [`protocol/application_layer.md`](protocol/application_layer.md) |
| **Hardware BOM** | Raspberry Pi Zero 2W + Raspberry Pi Pico (RP2040) + CC1101 (< $60 USD, base propuesta / mínimo funcional) | [`hardware/bom_and_wiring.md`](hardware/bom_and_wiring.md) |
| **Effective Net Throughput** | **Measured over the air 2026-09-23: 14.9 kbps** end-to-end (200 KB incompressible, 1452 frames, 0 retransmissions, SHA-256 verified). ~4% of the 250 kbps channel: per-byte USB-CDC framing + half-duplex ACK round trip | [`BITACORA_2026-09-23_bringup_RF.md`](BITACORA_2026-09-23_bringup_RF.md) · [`engineering/benchmarks_and_metrics.md`](engineering/benchmarks_and_metrics.md) |
| **Per-board RF calibration** | **Required.** The modules' crystals disagree by tens of kHz, which at 250 kbps flips bits wholesale while RSSI still reads -55 dBm. `tools/freq_calibrate.py`, persisted on the board | [`BITACORA_2026-09-23_bringup_RF.md`](BITACORA_2026-09-23_bringup_RF.md) |
| **Legal Compliance** | Lab: RE 1985/2017 SRD. Amateur encoding ban: DS 523/2006. Ley 18.168 Art. 36 = **sanctions** | [`engineering/compliance_and_legal.md`](engineering/compliance_and_legal.md) |
| **Academic Bibliography** | Complete APA 7th Edition citations (Legal, FEC, ARQ, Crypto, Systems) | [`references.md`](references.md) |

---

*Authored by Bruno Moraga Torres · 2026.*
