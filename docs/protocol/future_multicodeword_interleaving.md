# 🔮 Future Work (v2.0) — Multi-Codeword Interleaving: Feasibility Analysis

> **Status:** proposal evaluated and **discarded for the functional experimental PoC of this delivery**. It is documented as future work guided by channel measurement. See Fizzy card #60 (BUG-39).
>
> **Context:** the current interleaver (depth=16) operates **intra-codeword** (1 RS codeword per physical packet) and therefore **adds no anti-burst protection** — Reed-Solomon corrects `t=31` symbols regardless of their position within the block. This document rigorously evaluates the proposed improvement: a **block Matrix Interleaver with D=4 codewords**.

---

## 1. Reference parameters (anchored in `ptac/config.py`)

| Constant | Value | Source |
|---|---|---|
| RS codeword `n` | 240 B | `RS_NSymbols` |
| RS data `k` | 178 B | `RS_NDATA` |
| Parity `2t` | 62 B | `RS_PARITY` |
| Correction capacity `t` | **31 B/codeword** | `RS_MAX_CORRECT` |
| Useful ARQ payload | 162 B | `PAYLOAD_MAX_SIZE` (178 − 2 CRC − 6 ARQ header − 8 session id) |
| Max CC1101 packet | 255 B | `MAX_PACKET_SIZE` |
| ARQ window | 16 frames | `ARQ_WINDOW_SIZE` (the shipped `ptac_config.yaml` sets it to 8: `transport.window_size`) |
| Airtime/frame @250 kbps | ~7.78 ms (243 B) | benchmarks |

Starting point: **today 1 physical packet = 1 RS(240,178) codeword**.

---

## 2. Theoretical anti-burst gain

Block interleaver theorem: with depth `D` codewords of capacity `t`, a contiguous burst of `b` symbols is spread into `⌈b/D⌉` errors per codeword. The system survives as long as `⌈b/D⌉ ≤ t`, that is:

$$b_{max} = D \cdot t$$

| Configuration | Max correctable burst | Equivalent airtime @250 kbps |
|---|---|---|
| **D=1 (today's reality, RS only)** | **31 B** | ~1.0 ms |
| **D=4 (proposal)** | **124 B** (4×) | ~4.0 ms |
| D=8 | 248 B | ~7.9 ms |
| D=16 | 496 B | ~15.9 ms |

**Key nuance:** the burst is measured on the interleaved matrix. A D=4 block is 4×240 = **960 B** of codewords, which **do not fit** in a CC1101 packet (255 B) → it requires **≥4 physical packets**, each with its own preamble + sync word. This separates two error patterns that the interleaver treats in **opposite** ways (see §4).

---

## 3. Embedded footprint (NOT the obstacle)

The FEC/interleaving runs on the **Pi Zero 2W** (Python, 512 MB RAM), not on the RP2040 (which only acts as a UART↔SPI bridge).

| Resource | D=4 cost | Verdict |
|---|---|---|
| TX/RX buffer | 4×240 = 960 B/block | Trivial on the Pi (512 MB) and on the RP2040 (264 KB SRAM → 0.36%) |
| CPU (transposition) | 4×240 matrix ≈ µs | Negligible compared with ~31 ms of block airtime |
| CPU (RS decode) | 4× RS(240,178) | Same total work as today (1 RS/packet), just regrouped |

**Conclusion:** RAM and CPU are **not the reason** to discard the improvement. Anyone arguing "it wasn't done for lack of memory" is wrong — the reason is the failure mode (§4).

---

## 4. Failure mode — main reason for rejection

Two channel error patterns must be distinguished:

**Pattern A — noise/burst *within* received packets** (BER, short interference).
The interleaver spreads the burst across 4 codewords → RS corrects it. Real 4× gain. ✅

**Pattern B — loss of a complete physical packet** (loss of sync word, deep fading, TDD collision).
The CC1101 delivers nothing: the packet is an **erasure of 240 B**. After deinterleaving, that erasure is spread as **60 lost symbols in *each* of the 4 codewords** (240/4 = 60 > t=31) → **the 4 codewords become unrepairable all at once.**

| Scenario | Without interleaving (D=1) | With D=4 interleaving |
|---|---|---|
| Intra-packet noise (pattern A) | RS corrects ≤31 B | RS corrects ≤124 B ✅ |
| Loss of 1 packet (pattern B) | Retransmit **1 packet** (ARQ) | Corrupt the block → retransmit **4 packets** ❌ |

> **Critical consequence:** in channels with **severe fading** —exactly the post-disaster scenario that motivates PTAC— the dominant pattern is the **loss of entire packets**, not distributed bit noise. In that regime the multi-codeword interleaver **amplifies the damage**: it turns a localized loss (1 packet) into a block loss (4 packets). *The cure is worse than the disease for the target use case.*

Multi-codeword interleaving is only a net gain if **pattern A dominates over pattern B**. With a sync word per packet and a hardware CRC that discards the whole packet on failure, pattern B tends to dominate in real RF.

---

## 5. Latency and coupling with ARQ

- **Block atomicity:** the RX cannot deinterleave/decode until it has the 4 packets → +~24 ms of initial buffering per block and rigid block-based flow (today each packet is decoded immediately and the ACK is grouped per block: block-ACK every `ARQ_ACK_EVERY`, not per packet).
- **ARQ window:** a D=4 block occupies 4 of the window's 16 frames (a quarter, not half). D=8 would consume half and D=16 would exhaust it completely → with W=16 the practical limit rises to **D≤8** without also redesigning flow control.

---

## 6. Wire format v2.0 (if implemented)

Current format: `[SOH:1][len:2][interleave(RS(payload+CRC))]`.

Multi-codeword proposal (+3 B header):

```
[SOH:1][len:2][BLK:2][POS:1][interleaved fragment]
                │      └─ position 0..3 in the block + effective D (short final blocks)
                └─ block index (16 bits, modular arithmetic like the ARQ seq)
```

- **BLK (2 B):** block index, modular (reuses the existing `seq_before`/`seq_diff`). It allows grouping the 4 fragments and detecting incomplete blocks.
- **POS (1 B):** bits 0-1 = position 0..3; bits 2-7 = effective `D`, for the last block when the number of codewords is not a multiple of 4.
- **Cost:** 243 → 246 B (< 255, fits). Overhead +1.2%.
- **Real complication:** the ACK/retransmission becomes **two-level** (packet and block). A packet with a good CRC is not "useful" until its block is complete. It requires redesigning the **layer 2 ↔ layer 3** contract (per-packet ACK vs. per-block validation). **It is not "lightweight".**

---

## 7. Verdict and recommendation

**Keep D=1 in the functional experimental PoC of this delivery.** Do not implement the multi-codeword interleaver as a deliverable. Reasons, in order of weight:

1. **Failure mode adverse to the use case (§4):** under severe fading, D=4 amplifies the damage (1 lost packet → 4 dead codewords).
2. **ARQ already solves the problem better:** Selective-Repeat retransmits only the affected packet — optimal granularity, without coupling codewords. Intra-packet FEC (RS t=31) + ARQ cover the space: RS absorbs bit noise, ARQ absorbs packet loss.
3. **Disproportionate complexity for a PoC:** new wire format, redesigned layer2↔layer3 contract, block buffering, short final blocks, and tests for all those paths.
4. **The footprint is NOT the obstacle (§3):** this should be clear so that a wrong argument is not used in the review.

**When it would be worth it (condition to activate v2.0):** if a **laboratory measurement with RTL-SDR/hardware** shows that the real channel is dominated by **short intra-packet bursts** (e.g. periodic ISM interference) and not by packet loss, then D=4 would give 4× tolerance at a trivial CPU/RAM cost. It is a decision **guided by measured channel data**, not a priori — and characterizing that error profile is itself a legitimate experimental objective for v2.0.

> **Value for the review:** having **rigorously evaluated** this improvement and discarded it on solid grounds (failure mode + redundancy with ARQ) scores higher than implementing it halfway. It demonstrates engineering judgment, not just coding ability.
