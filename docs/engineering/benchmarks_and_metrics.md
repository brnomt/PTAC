# 📊 Benchmarks, Performance Models & Metrics

This document details the throughput benchmarks, bottleneck analyses, and operational performance models of PTAC.

> 🔬 **Experimental status — read first.** PTAC is an **experimental research prototype**. Every figure in this document is a **theoretical model or an experimental hypothesis**, derived from datasheets and loopback simulation — **not** a measured hardware result. The software pipeline is validated (125 unit/integration tests + 9-scenario E2E suite in loopback); the *physical* throughput, range and FER/PDR remain **to be measured on the lab bench** and are expected to differ from these estimates. They are presented to bound the design space and to define what the laboratory validation will measure, not as product guarantees.

---

## ⏱️ Throughput Breakdown & Bottleneck Analysis

| Communication Link | Raw Bitrate | Actual Time per 245 B Frame | Effective Throughput |
|---|---|---|---|
| **RF Air Link (2-GFSK)** | 250 kbps | $\sim 7.84$ ms | $\sim 140$ kbps (Link payload) |
| **SPI Bus (Pico $\leftrightarrow$ CC1101)** | 4.0 Mbps | $\sim 0.49$ ms | $> 3.0$ Mbps |
| **UART Bridge (Pi $\leftrightarrow$ Pico)** | **921.6 kbps binary (v0.3.0)** | **$\sim 42.5$ ms (stale hex@115200; re-measure)** | **$\sim 20 - 25$ kbps (was bottleneck; may now be air/TDD)** |

> **Root Cause Analysis:**
> The primary bottleneck is the UART serial command protocol between the Raspberry Pi Zero 2W and the RP2040. Firmware **v0.3.0** replaced ASCII hex @ 115200 with **binary UART @ 921600**. The ~20-25 kbps figures priced the old hex overhead and are **stale until measured**. (Historical: hex transmitted $pprox 490$ bytes over serial, dominating frame transaction time.

---

## 📈 Estimated Transmission Times (@ ~20 kbps Net — hex@115200, stale until measured)

| Original File Size | LZ4 Compressed Size (30% Ratio) | Estimated Transfer Time |
|---|---|---|
| **500 KB** | 350 KB | $\sim 2.3$ minutes |
| **1.0 MB** | 700 KB | $\sim 4.6$ minutes |
| **2.0 MB** | 1.4 MB | $\sim 9.3$ minutes |
| **5.0 MB** | 3.5 MB | $\sim 23.3$ minutes |
| **7.5 MB (Max)** | 5.25 MB | $\sim 35.0$ minutes |

---

## 🆚 Technology Benchmark Comparison

| Technology | Effective Data Throughput | Binary Files? | Infrastructure-Free? | PTAC Speed Factor |
|---|---|---|---|---|
| **LoRa (SF12 ~300 bps; can send files, very slowly)** | $\sim 300$ bps | ✅ Yes (very slow) | ✅ Yes | **$\sim 70	imes$ faster** |
| **LoRa (SF7 ~5.5 kbps; CAN send files)** | $\sim 5.5$ kbps | ✅ Yes | ✅ Yes | **$\sim 4	imes$ faster** |
| **Meshtastic** | $\sim 1 - 3$ kbps | ❌ Text only | ✅ Yes | **$\sim 10-20	imes$ faster** |
| **PTAC (lab; hex ~20-25 kbps stale; binary unmeasured)** | **$\sim 20 - 25$ kbps** | **✅ Yes (up to 7.5 MB)** | **✅ Yes** | **Reference (1.0x)** |
