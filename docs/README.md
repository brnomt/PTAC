# 📚 PTAC Technical Documentation Hub

Welcome to the technical documentation of the **Protocolo de Transmisión de Archivos Críticos (PTAC)**.

PTAC is an **experimental functional PoC** of an **embedded hardware-software system**: a 4-layer protocol on a base hardware platform, with laboratory RF validation (≤100 m at 0 dBm). The primary object of development and evaluation is the protocol; the selected hardware is the experimental platform. Field antenna/propagation characterization and industrial certification are future work. Evidence: 308 tests + 9-scenario E2E; lab RF **35–38 kbps of payload** on air (90.7–90.7–98.6 kbps effective with LZ4 2.6×, FER 1.4 %; 2026-10-26), 14–15 kbps with per-frame ACK (2026-09-23). Disaster coordination is motivation / future work.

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
│   ├── ptac_flujo.html             # Mapa visual del flujo completo (bytes, TX/RX, HMAC)
│   └── future_multicodeword_interleaving.md  # v2.0 feasibility: D=4 interleaver trade-offs (deferred)
│
├── bitacora/                       # Lab logs (moved out of the docs root)
│   ├── BITACORA_2026-09-23_bringup_RF.md
│   ├── BITACORA_2026-10-05_throughput_telemetry_gui.md
│   └── BITACORA_2026-10-07_fer_hmac_pipeline.md
│
├── hardware/                       # Physical implementation and microcontroller firmware
│   ├── bom_and_wiring.md           # Bill of Materials (<$30/nodo), Pinout Pico ↔ CC1101, Power
│   └── firmware_guide.md           # RP2040 MicroPython firmware (v0.7.0 binary UART @ 921600)
│
├── BUG-40-cmd_rx-cdc-wedge.md          # The Ctrl-C/CMD_RX opcode collision (diagnosis corrected)
│
├── engineering/                    # Standards, verification and performance evaluation
│   ├── compliance_and_legal.md     # Chilean RF regulatory framework & "Authenticity without Obfuscation"
│   ├── testing_and_qa.md           # 4-level test strategy, LoopbackRadio simulator, Pytest suite
│   ├── benchmarks_and_metrics.md   # Throughput models, UART bottleneck analysis, FER/PDR targets
│   ├── telemetry.md                # Live telemetry: JSONL schema, ANSI panel, non-invasive integration
│   ├── live_dashboard.md           # Live transfer dashboard: single node + compact A↔B loopback pair
│   └── ui_launcher.md              # Operator launcher: TUI vs GUI routing, basic/advanced modes (card #78)
```

---

## ⚡ Quick Links & Core Specifications

| Topic | Specification | Reference Document |
|---|---|---|
| **RF Band & Modulation** | 433.95 MHz ISM · 2-GFSK · 250 kbps raw bitrate · TDD | [`protocol/physical_layer.md`](protocol/physical_layer.md) |
| **Error Correction (FEC)** | Reed-Solomon RS(240,178) · Corrects $\le 31$ bytes · 34.8% overhead | [`protocol/link_layer_fec.md`](protocol/link_layer_fec.md) |
| **Flow Control** | Selective-Repeat ARQ · Window size 16 · Adaptive EWMA timeout | [`protocol/transport_layer_arq.md`](protocol/transport_layer_arq.md) |
| **Integrity & Security** | SHA-256 end-to-end · Optional HMAC-SHA256/64 · Zero encryption | [`protocol/application_layer.md`](protocol/application_layer.md) |
| **Hardware BOM** | Radio stack &lt; USD 30; nodo completo &lt; USD 60 (Pi Zero 2W + Pico + CC1101 + SD/alimentación) | [`hardware/bom_and_wiring.md`](hardware/bom_and_wiring.md) |
| **Effective Net Throughput** | **Measured over the air 2026-10-26: 35–38 kbps of payload** (2044 chunks × 162 B in 71.08 s, FER 1.40 %, PDR 98.6 %, 24 NACK repairs, SHA-256 verified); **90.7–90.7–98.6 kbps effective** on an 858 KB HTML because LZ4 compressed it 2.60×. Frame rate 29.2 fps ⇒ 57.9 kbps of raw airtime = 23 % of the 250 kbps channel | [`BITACORA_2026-10-26_geometria_y_throughput.md`](bitacora/BITACORA_2026-10-26_geometria_y_throughput.md) · [`engineering/benchmarks_and_metrics.md`](engineering/benchmarks_and_metrics.md) |
| **Per-board RF calibration** | **Required.** The modules' crystals disagree by tens of kHz, which at 250 kbps flips bits wholesale while RSSI still reads -55 dBm. `tools/freq_calibrate.py`, persisted on the board | [`BITACORA_2026-09-23_bringup_RF.md`](bitacora/BITACORA_2026-09-23_bringup_RF.md) |
| **Legal Compliance** | Lab: RE 1985/2017 SRD. Amateur encoding ban: DS 523/2006. Ley 18.168 Art. 36 = **sanctions** | [`engineering/compliance_and_legal.md`](engineering/compliance_and_legal.md) |
| **Academic Bibliography** | Complete APA 7th Edition citations (Legal, FEC, ARQ, Crypto, Systems) | [`references.md`](references.md) |

---

*Authored by Bruno Moraga Torres · 2026.*
