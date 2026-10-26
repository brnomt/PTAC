# ⚖️ Architectural Trade-Offs & ATAM Evaluation

This document details the Architecture Tradeoff Analysis Method (ATAM) evaluation conducted on PTAC, highlighting quality attribute scenarios, sensitivity points, and design trade-offs.

---

## 🌳 ATAM Utility Tree

![Utility Tree](diagrams/arbol_utilidad_ptac.svg)

### Prioritized Quality Attributes
1. **Integrity (Priority: Critical):** Guarantee 100% bit-exact correctness of transmitted files.
2. **Robustness / Fault Tolerance (Priority: High):** Tolerate burst noise, fading, and packet loss in degraded sub-GHz channels.
3. **Performance (Priority: Medium):** Lab transfers within hardware constraints. ~20-25 kbps was the **hex@115200** estimate; firmware 0.6.0 is binary @ 921600. Lab RF measured ≈14–15 kbps with per-frame ACK (2026-09-23, ≈14,9 kbps @ 200 KB) and 35–38 kbps of payload with block ACK (2026-10-26).

---

## 🎯 Sensitivity Points & Trade-Offs

### Sensitivity Point SP1: Reed-Solomon Code Selection `RS(240, 178)`
- **Configuration:** $n = 240$, $k = 178$, $2t = 62$ parity symbols, $t = 31$ correctable bytes.
- **Trade-Off (T1: Integrity vs. Performance):**
  The code introduces a **34.8% airtime overhead**. While a lighter code such as RS(255,223) (overhead 14.3%) would increase raw data throughput, it halves error tolerance from 31 to 16 bytes. Given disaster conditions, PTAC intentionally trades throughput for maximum forward error recovery.

### Sensitivity Point SP2: UART Bridge (hex historical → binary current)
- **Configuration:** Pi Zero 2W $\leftrightarrow$ RP2040 **binary** UART at **921600** bps (firmware v0.6.0). The ASCII-hex @ 115200 path is obsolete.
- **Trade-Off (T2: Robustness vs. Wire Throughput):**
  ASCII hex encoding doubles the byte count transmitted across UART ($\sim 43$ ms per 245-byte frame in each direction), was the primary bottleneck ($\sim 20-25$ kbps vs $\sim 140$ kbps RF ceiling). With binary @ 921600 that UART tax is gone; lab RF measured ≈14–15 kbps (2026-09-23) and 35–38 kbps of payload (2026-10-26) — bottleneck is airtime/TDD, not UART.

### Sensitivity Point SP3: Plaintext Payload with Cryptographic Signatures
- **Configuration:** Plaintext payload + SHA-256 hash + optional HMAC-SHA256/64 tag.
- **Trade-Off (T3: Legal Compliance vs. Confidentiality):**
  The amateur encoding ban (must not code to hide meaning between amateur stations) is **DS 523/2006**, not Ley 18.168 Art. 36 (Art. 36 is **sanctions**: amonestación / multa / caducidad). Lab operation is **RE 1985/2017 SRD**; the amateur ban does not automatically apply to SRD lab mode. Field/amateur posture remains **"Authenticity without Obfuscation"**.

---

## 📊 Summary of Quality Attribute Scenarios

| Scenario ID | Stimulus | Environment | Expected Response | Measurement |
|---|---|---|---|---|
| **INT-01** | Complete 1 MB transmission | Clean RF channel | SHA-256 recalculated in RX matches TX hash bit-by-bit. | 100% hash match. |
| **INT-02** | 1-byte frame corruption | Noisy RF channel | If RS fails the frame is dropped as *loss* — the in-FEC CRC-16 is not even evaluated, and no NACK is ever sent for a FEC failure; the RTO or a gap-NACK recovers the missing chunk. | Zero corrupt chunks accepted. |
| **INT-03** | Up to 31 byte errors per block | High RF interference | RS decoder corrects all 31 bytes via Berlekamp-Massey. | 100% block recovery ($t \le 31$). |
| **ROB-01** | 5% random packet loss | Degraded RF channel | Selective-Repeat ARQ retransmits only lost frames. | 100% file reassembly; $\le 5$ retries/pkt. |
| **ROB-02** | Intermittent channel latency | Mobile tactical link | EWMA timeout dynamically adjusts RTO ($SRTT + 4\cdot RTTVAR$). | Spurious timeouts $< 1\%$. |
| **PERF-01** | 1 MB compressed file TX | Lab loopback / RF link | File transferred and verified; lab reference 35–38 kbps of payload (2026-10-26). | Hash match 100%; cite payload, and the compression ratio next to any effective file rate; never hex 20–25. |
