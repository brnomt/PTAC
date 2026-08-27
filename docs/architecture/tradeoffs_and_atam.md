# ⚖️ Architectural Trade-Offs & ATAM Evaluation

This document details the Architecture Tradeoff Analysis Method (ATAM) evaluation conducted on PTAC, highlighting quality attribute scenarios, sensitivity points, and design trade-offs.

---

## 🌳 ATAM Utility Tree

![Utility Tree](diagrams/arbol_utilidad_ptac.svg)

### Prioritized Quality Attributes
1. **Integrity (Priority: Critical):** Guarantee 100% bit-exact correctness of transmitted files.
2. **Robustness / Fault Tolerance (Priority: High):** Tolerate burst noise, fading, and packet loss in degraded sub-GHz channels.
3. **Performance (Priority: Medium):** Maintain acceptable transfer times ($\sim 20-25$ kbps net throughput) within hardware constraints.

---

## 🎯 Sensitivity Points & Trade-Offs

### Sensitivity Point SP1: Reed-Solomon Code Selection `RS(240, 178)`
- **Configuration:** $n = 240$, $k = 178$, $2t = 62$ parity symbols, $t = 31$ correctable bytes.
- **Trade-Off (T1: Integrity vs. Performance):**
  The code introduces a **34.8% airtime overhead**. While a lighter code such as RS(255,223) (overhead 14.3%) would increase raw data throughput, it halves error tolerance from 31 to 16 bytes. Given disaster conditions, PTAC intentionally trades throughput for maximum forward error recovery.

### Sensitivity Point SP2: UART ASCII Hex Bridge
- **Configuration:** Pi Zero 2W $\leftrightarrow$ RP2040 UART link at 115200 bps with hexadecimal string payload encoding.
- **Trade-Off (T2: Robustness vs. Wire Throughput):**
  ASCII hex encoding doubles the byte count transmitted across UART ($\sim 43$ ms per 245-byte frame in each direction), becoming the primary bottleneck of the system ($\sim 20-25$ kbps effective net throughput vs $\sim 140$ kbps theoretical RF ceiling). This trade-off ensures zero frame synchronization corruption over asynchronous serial during rapid prototyping.

### Sensitivity Point SP3: Plaintext Payload with Cryptographic Signatures
- **Configuration:** Plaintext payload + SHA-256 hash + optional HMAC-SHA256/64 tag.
- **Trade-Off (T3: Legal Compliance vs. Confidentiality):**
  Chilean telecommunications law (Ley 18.168) strictly prohibits encrypted communications over open radio bands. PTAC adopts the paradigm of **"Authenticity without Obfuscation"**, foregoing secrecy to achieve 100% legal deployment while preventing tampering.

---

## 📊 Summary of Quality Attribute Scenarios

| Scenario ID | Stimulus | Environment | Expected Response | Measurement |
|---|---|---|---|---|
| **INT-01** | Complete 1 MB transmission | Clean RF channel | SHA-256 recalculated in RX matches TX hash bit-by-bit. | 100% hash match. |
| **INT-02** | 1-byte frame corruption | Noisy RF channel | In-FEC CRC-16 fails if RS fails; frame dropped & NACKed. | Zero corrupt chunks accepted. |
| **INT-03** | Up to 31 byte errors per block | High RF interference | RS decoder corrects all 31 bytes via Berlekamp-Massey. | 100% block recovery ($t \le 31$). |
| **ROB-01** | 5% random packet loss | Degraded RF channel | Selective-Repeat ARQ retransmits only lost frames. | 100% file reassembly; $\le 5$ retries/pkt. |
| **ROB-02** | Intermittent channel latency | Mobile tactical link | EWMA timeout dynamically adjusts RTO ($SRTT + 4\cdot RTTVAR$). | Spurious timeouts $< 1\%$. |
| **PERF-01** | 1 MB compressed file TX | Lab loopback / RF link | File transferred and verified in $\sim 5$ minutes ($\sim 20-25$ kbps net). | Throughput within $20-25$ kbps range. |
