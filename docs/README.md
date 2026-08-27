# 📚 PTAC Technical Documentation Hub

Welcome to the technical documentation of the **Protocolo de Transmisión de Archivos Críticos (PTAC)**.

PTAC is an open-source, decentralized, and resilient radio-frequency communication system designed for emergency first responders operating in digital silence zones following natural disasters.

---

## 🧭 Documentation Map



---

## ⚡ Quick Links & Core Specifications

| Topic | Specification | Reference Document |
|---|---|---|
| **RF Band & Modulation** | 433.95 MHz ISM · 2-GFSK · 250 kbps raw bitrate · TDD | [](protocol/physical_layer.md) |
| **Error Correction (FEC)** | Reed-Solomon RS(240,178) · Corrects $\le 31$ bytes · 34.8% overhead | [](protocol/link_layer_fec.md) |
| **Flow Control** | Selective-Repeat ARQ · Window size 8 · Adaptive EWMA timeout | [](protocol/transport_layer_arq.md) |
| **Integrity & Security** | SHA-256 end-to-end · Optional HMAC-SHA256/64 · Zero encryption | [](protocol/application_layer.md) |
| **Hardware BOM** | Raspberry Pi Zero 2W + Raspberry Pi Pico (RP2040) + CC1101 (< 0 USD) | [](hardware/bom_and_wiring.md) |
| **Effective Net Throughput** | ~20–25 kbps net (UART ASCII-hex command bridge bottleneck) | [](engineering/benchmarks_and_metrics.md) |
| **Legal Compliance** | Chilean Ley 18.168 (Art. 36) · Subtel D.S. 523/2006 & Res. Ex. 1985/2017 | [](engineering/compliance_and_legal.md) |

---

*Developed by Bruno Moraga Torres · 2026.*
