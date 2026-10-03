# 📊 Benchmarks, Performance Models & Metrics

This document details the throughput benchmarks, bottleneck analyses, and operational performance models of PTAC.

> 🔬 **Experimental status — read first.** PTAC is an **experimental functional PoC**. Software pipeline is validated (~165 unit/integration tests + 9-scenario E2E suite in loopback). **Lab RF (2026-09-23)** measured ≈**14–15 kbps** net with SHA-256 OK on complete air transfers; FER/PDR campaigns and field range remain open. Older ~20–25 kbps figures were hex@115200 estimates and are obsolete.

---

## ⏱️ Throughput Breakdown & Bottleneck Analysis

| Communication Link | Raw Bitrate | Actual Time per 243 B Frame | Effective Throughput |
|---|---|---|---|
| **RF Air Link (2-GFSK)** | 250 kbps | $\sim 7.78$ ms | $\sim 140$ kbps (Link payload ceiling) |
| **SPI Bus (Pico $\leftrightarrow$ CC1101)** | 4.0 Mbps | $\sim 0.49$ ms | $> 3.0$ Mbps |
| **UART Bridge (Pi $\leftrightarrow$ Pico)** | **921.6 kbps binary (v0.4.2)** | $\sim$ few ms (binary; no longer bottleneck) | Not limiting vs air |
| **PTAC end-to-end (lab RF, 2026-09-23)** | — | — | **≈14–15 kbps** measured |

> **Root Cause Analysis:**
> Firmware **v0.4.2** replaced ASCII hex @ 115200 with **binary UART @ 921600**, removing the old UART bottleneck (~20–25 kbps hex estimate). Measured lab air throughput is **≈14–15 kbps** (bitácora 2026-09-23: ≈14,4 kbps @ 20 KB; ≈14,9 kbps @ 200 KB; 0 retransmits in those runs). Bottleneck is **airtime / TDD**, not UART.

---

## 📈 Estimated Transmission Times (@ ≈14.5 kbps Net — lab RF reference)

| Original File Size | LZ4 Compressed Size (30% Ratio) | Estimated Transfer Time |
|---|---|---|
| **500 KB** | 350 KB | $\sim 3.2$ minutes |
| **1.0 MB** | 700 KB | $\sim 6.4$ minutes |
| **2.0 MB** | 1.4 MB | $\sim 12.9$ minutes |
| **5.0 MB** | 3.5 MB | $\sim 32.2$ minutes |
| **7.5 MB (Max)** | 5.25 MB | $\sim 48.3$ minutes |

---

## 🆚 Technology Benchmark Comparison

| Technology | Effective Data Throughput | Binary Files? | Infrastructure-Free? | PTAC Speed Factor |
|---|---|---|---|---|
| **LoRa (SF12 ~300 bps; can send files, very slowly)** | $\sim 300$ bps | ✅ Yes (very slow) | ✅ Yes | **$\sim 48\times$ faster** |
| **LoRa (SF7 ~5.5 kbps; CAN send files)** | $\sim 5.5$ kbps | ✅ Yes | ✅ Yes | **$\sim 2.6\times$ faster** |
| **Meshtastic** | $\sim 1 - 3$ kbps | ❌ Text only | ✅ Yes | **$\sim 5–15\times$ faster** |
| **PTAC (lab RF ≈14–15 kbps, 2026-09-23)** | **≈14–15 kbps** | **✅ Yes (up to 7.5 MB)** | **✅ Yes** | **Reference (1.0x)** |
