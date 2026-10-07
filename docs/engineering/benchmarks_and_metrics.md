# 📊 Benchmarks, Performance Models & Metrics

This document details the throughput benchmarks, bottleneck analyses, and operational performance models of PTAC.

> 🔬 **Experimental status — read first.** PTAC is an **experimental functional PoC**. Software pipeline is validated (264 unit/integration tests + 9-scenario E2E suite in loopback). **Lab RF (2026-09-23)** measured ≈**14–15 kbps** net with SHA-256 OK on complete air transfers; FER/PDR campaigns and field range remain open. Older ~20–25 kbps figures were hex@115200 estimates and are obsolete.

---

## ⏱️ Throughput Breakdown & Bottleneck Analysis

| Communication Link | Raw Bitrate | Actual Time per 243 B Frame | Effective Throughput |
|---|---|---|---|
| **RF Air Link (2-GFSK)** | 250 kbps | $\sim 7.78$ ms | $\sim 167$ kbps (link payload ceiling: 162 B payload per 243 B air frame) |
| **SPI Bus (Pico $\leftrightarrow$ CC1101)** | 8 MHz | $\sim 0.24$ ms | $> 6$ Mbps |
| **UART Bridge (Pi $\leftrightarrow$ Pico)** | **921.6 kbps binary (v0.6.0)** | $\sim$ few ms (binary; no longer bottleneck) | Not limiting vs air |
| **PTAC end-to-end (lab RF, 2026-09-23)** | — | — | **≈14–15 kbps** measured |
| **PTAC end-to-end (bench, 2026-10-05)** | — | — | **65,5 kbps** (bench, clean channel — **not a peak**; see note) |

> **Root Cause Analysis:**
> Firmware **v0.6.0** runs the **binary UART @ 921600** protocol that replaced the old ASCII hex @ 115200 path, removing the old UART bottleneck (~20–25 kbps hex estimate — obsolete). Measured lab air throughput is **≈14–15 kbps** (bitácora 2026-09-23: ≈14,4 kbps @ 20 KB; ≈14,9 kbps @ 200 KB; 0 retransmits in those runs). Bottleneck is **airtime / TDD**, not UART.

> **Bench de banco (2026-10-05) — reserva explícita.** The **65,5 kbps** figure is a **bench** number (500 KB, SHA-256 OK, `perf: block ACK`, clean channel, commit `bea60bd`; 5 retx / 3104 frames — [`BITACORA_2026-10-05`](../bitacora/BITACORA_2026-10-05_throughput_telemetry_gui.md)). **It must NOT be cited as peak throughput:** it was measured on a clean bench channel, and instantaneous `Δbytes/Δt` samples inflate under block-ACK. The same bitácora records the real RF runs of that day (18,5 kbps sustained @ 500 KB `continuous RX`; ~32 kbps operator-observed peak; 19,9 kbps average over a 2,72 MB transfer with FER 9,3 %).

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
