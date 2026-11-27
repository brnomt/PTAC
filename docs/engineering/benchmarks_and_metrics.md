# 📊 Benchmarks, Performance Models & Metrics

This document details the throughput benchmarks, bottleneck analyses, and operational performance models of PTAC.

> 🔬 **Experimental status — read first.** PTAC is an **experimental functional PoC**. Software pipeline is validated (308 unit/integration tests + 9-scenario E2E suite in loopback). **Lab RF (2026-10-26)** sustained **35–38 kbps of payload on air** over two runs of the same 858 KB HTML (90.7–98.6 kbps effective, LZ4 2.6×; FER 1.2–1.4 %, PDR 98.6 %, SHA-256 OK) — see [BITACORA_2026-10-26](../bitacora/BITACORA_2026-10-26_geometria_y_throughput.md). Earlier lab runs measured ≈14–15 kbps (2026-09-23, per-frame ACK) and a 65.5 kbps **bench** number (2026-10-05) that is not a peak. FER/PDR campaigns and field range remain open; ~20–25 kbps hex@115200 estimates are obsolete.

---

## ⏱️ Throughput Breakdown & Bottleneck Analysis

| Communication Link | Raw Bitrate | Actual Time per 243 B Frame | Effective Throughput |
|---|---|---|---|
| **RF Air Link (2-GFSK)** | 250 kbps | $\sim 7.78$ ms | $\sim 167$ kbps (link payload ceiling: 162 B payload per 243 B air frame) |
| **SPI Bus (Pico $\leftrightarrow$ CC1101)** | 8 MHz | $\sim 0.24$ ms | $> 6$ Mbps |
| **UART Bridge (Pi $\leftrightarrow$ Pico)** | **921.6 kbps binary (v0.7.0)** | $\sim$ few ms (binary; no longer bottleneck) | Not limiting vs air |
| **PTAC end-to-end (lab RF, 2026-10-26, run A 17:07)** | — | — | **38.0 kbps payload** / 57.9 kbps airtime / **98.6 kbps effective file** (LZ4 2.6×, FER 1.40 %, PDR 98.55 %) |
| **PTAC end-to-end (lab RF, 2026-10-26, run B 17:28)** | — | — | **35.0 kbps payload** (38.1 in the data phase) / 57.9 kbps airtime / **90.7 kbps effective file** (FER 1.21 %, PDR 98.74 %) |
| **PTAC end-to-end (lab RF, 2026-09-23)** | — | — | **≈14–15 kbps** measured (per-frame ACK; firmware of that date, see bitácora) |
| **PTAC end-to-end (bench, 2026-10-05)** | — | — | **65,5 kbps** (bench, clean channel — **not a peak**; see note) |

> **Root Cause Analysis:**
> Firmware **v0.7.0** runs the **binary UART @ 921600** protocol that replaced the old ASCII hex @ 115200 path, removing the old UART bottleneck (~20–25 kbps hex estimate — obsolete). The current lab reference is **35–38 kbps of payload** (bitácora 2026-10-26, two runs of the same file: 331 053 B of compressed payload in 69.7 s and 75.7 s, 2074 and 2070 frames, FER 1.40 % and 1.21 %). The frame rate is 29.2 frames/s, i.e. **57.9 kbps of raw airtime = 23 % of the 250 kbps channel**; the rest is the half-duplex turnaround and the FEC/envelope overhead, so the bottleneck is still **airtime / TDD**, not UART. Earlier runs measured ≈14–15 kbps (2026-09-23, per-frame ACK: 16.2 frames/s).

> **Repeatability (2 runs, same 858 322 B file).** The data-phase rate is identical in both: **29.8 frames/s, 57.9 kbps of raw airtime (23.2 %) and ≈38 kbps of payload**. The 3 kbps gap in the headline metric is the **handshake**: `throughput_bps` starts at `send_file()`, and SYN + FILE_META took ~8.6 s in run B against ~5 s in run A. On a 76 s session that is ~10 %; it dilutes with bigger files. Mean of the two runs: 36.5 kbps payload (35.0–38.0), 94.6 kbps effective (90.7–98.6), FER 1.31 %, PDR 98.64 % — two samples bound the spread, they are not a campaign ([BITACORA_2026-10-26 §1.3](../bitacora/BITACORA_2026-10-26_geometria_y_throughput.md)).

> **TX and RX now measure the same interval.** Until 2026-11-27 the receiver divided bytes by the *whole session* — from `receive_file()` entry, which includes the idle wait for SYN/FILE_META, through the SHA-256 pass and the post-transfer `FILE_END` linger (`max(2.5 × adaptive RTO, 1 s)`) — while the sender timed its data phase from `_send_started_at`. The same 4 KB bench transfer therefore read **4.6 kbps on RX against 31 kbps on TX**, and a 100 KB run read 37.6 vs 52.4. The receiver now uses `SelectiveRepeatARQ.rx_data_seconds`, closed when the data loop breaks and excluding both the handshake wait and the linger; measured on hardware afterwards: **59.7 vs 57.2 kbps** and **56.9 vs 54.7 kbps** on two 100 KB runs. The session-level `start_time`/`end_time` in `TransferMetrics` are unchanged and still describe the full session — only the rate denominator moved. Cite the RX figure and the TX figure together: a gap between them now indicates a real asymmetry, not a measurement artefact.

> **Payload vs effective file throughput — do not mix them.** `TransferMetrics.throughput_bps` divides the **original** file size by the transfer time, so it includes the LZ4 gain: the 2026-10-26 run reports **98.6 kbps** because the file compressed 2.60× (858 322 → 331 053 B). The link moved **38.0 kbps of payload**; an incompressible file on the same link would report ≈37 kbps. Cite payload (comparable across files and against other radios) or state the compression ratio next to the effective figure. Same rule as the 82.8 kbps instantaneous telemetry peak: a number without its definition is not a benchmark. The 2026-10-26 compressed stream is hard-bounded by the frame count: 2044 chunks × 162 B = 331 128 B, so a ~1:1 compression ratio in that run would have required ~3.6× more frames (and ≈4.3 min instead of 71 s). Recompressing the same 858 322 B file with the project's `compress()` yields 330 930 B (ratio 0.3856) — proof in [BITACORA_2026-10-26 §1.1](../bitacora/BITACORA_2026-10-26_geometria_y_throughput.md).

> **Bench de banco (2026-10-05) — reserva explícita.** The **65,5 kbps** figure is a **bench** number (500 KB, SHA-256 OK, `perf: block ACK`, clean channel, commit `bea60bd`; 5 retx / 3104 frames — [`BITACORA_2026-10-05`](../bitacora/BITACORA_2026-10-05_throughput_telemetry_gui.md)). **It must NOT be cited as peak throughput:** it was measured on a clean bench channel, and instantaneous `Δbytes/Δt` samples inflate under block-ACK. The same bitácora records the real RF runs of that day (18,5 kbps sustained @ 500 KB `continuous RX`; ~32 kbps operator-observed peak; 19,9 kbps average over a 2,72 MB transfer with FER 9,3 %).

---

## 📈 Estimated Transmission Times (@ ≈36.5 kbps Payload — mean of the 2026-10-26 runs)

| Original File Size | LZ4 Compressed Size (30% Ratio) | Estimated Transfer Time |
|---|---|---|
| **500 KB** | 350 KB | $\sim 1.3$ minutes |
| **1.0 MB** | 700 KB | $\sim 2.5$ minutes |
| **2.0 MB** | 1.4 MB | $\sim 5.0$ minutes |
| **5.0 MB** | 3.5 MB | $\sim 12.5$ minutes |
| **7.5 MB (Max)** | 5.25 MB | $\sim 18.8$ minutes |

> Times are payload-bound: with a 30 % LZ4 ratio the *file* rate is $36.5/0.7 \approx 52$ kbps, and today's HTML (ratio 0.386) ran at 90.7–98.6 kbps of file. Estimates assume the FER/PDR of the 2026-10-26 runs (1.2–1.4 % / 98.6–98.7 %).

---

## 🆚 Technology Benchmark Comparison

| Technology | Effective Data Throughput | Binary Files? | Infrastructure-Free? | PTAC Speed Factor |
|---|---|---|---|---|
| **LoRa (SF12 ~300 bps; can send files, very slowly)** | $\sim 300$ bps | ✅ Yes (very slow) | ✅ Yes | **$\sim 122\times$ faster** |
| **LoRa (SF7 ~5.5 kbps; CAN send files)** | $\sim 5.5$ kbps | ✅ Yes | ✅ Yes | **$\sim 6.6\times$ faster** |
| **Meshtastic** | $\sim 1 - 3$ kbps | ❌ Text only | ✅ Yes | **$\sim 12–36\times$ faster** |
| **PTAC (lab RF 35–38 kbps payload, 2026-10-26)** | **35–38 kbps** (90.7–98.6 kbps effective, LZ4 2.6×) | **✅ Yes (up to 7.5 MB)** | **✅ Yes** | **Reference (1.0x)** |
