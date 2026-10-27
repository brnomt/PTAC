# 🔗 Data Link Layer & FEC Specification (Layer 2)

Layer 2 provides Forward Error Correction (FEC), software CRC detection, and intra-codeword block interleaving over noisy RF channels without triggering immediate retransmissions. A frame whose damage exceeds the FEC capacity is dropped as a *loss* and recovered by ARQ retransmission — no error code goes on air for it.

---

## 🧮 Reed-Solomon Code `RS(240, 178)`

PTAC implements a shortened Reed-Solomon code over $GF(2^8)$ on top of the `reedsolo` Python library with its default parameters (`RSCodec(nsym=62, nsize=240)`): the mother code `RS(255, 193)` shortened to 240 symbols.

| Parameter | Symbol | Value | Description |
|---|---|---|---|
| **Codeword Length** | $n$ | 240 bytes | Total RS codeword (data + parity). On the wire the frame is 243 B: 240 B codeword + 3 B envelope. |
| **Data Payload** | $k$ | 178 bytes | 176 bytes payload + 2 bytes in-FEC CRC-16. |
| **Parity Symbols** | $2t$ | 62 bytes | Redundancy appended to data block. |
| **Correction Capacity**| $t$ | 31 bytes | Maximum corrupt bytes completely repairable per block. |
| **Code Overhead** | — | **34.8%** | $(240 - 178) / 178 = 62/178$ relative to the data block (equivalently 25.8% of the 240 B codeword). |
| **Coding Gain** | — | **~6 dB** | Theoretical estimate of what the redundancy buys ($4\times$ less transmission power for the same block error rate). **Not measured** on PTAC hardware. |

### Shortened Code & Virtual Padding
The natural Galois field length is $N=255$. To fit within CC1101 packet boundaries ($\le 255$ B), the codec uses $15$ virtual zero bytes during encoding and decoding:
$$\text{Virtual Codeword: } [\underbrace{0, 0, \dots, 0}_{15\text{ zeroes (not sent)}}, D_0, \dots, D_{177}, P_0, \dots, P_{61}]$$

---

## 🛡️ "CRC-Inside-FEC" Architecture

Unlike traditional networking stacks that place the CRC outside the FEC block, PTAC embeds the CRC-16-CCITT **inside** the data payload before computing Reed-Solomon parity:

```
[Transmission Pipeline]
ARQ frame (<= 176 B) -> [Append CRC-16] -> RS(240,178) Encode (+62 B Parity) -> Interleave -> Envelope -> Radio

[Reception Pipeline]
Radio -> De-envelope -> De-interleave -> RS Decode (repairs <= 31 B) -> Validate CRC-16 -> ARQ frame
```

The 176 B information block is the serialised ARQ frame: 6 B ARQ header + 8 B session ID + ≤ 162 B application payload.

> **Why CRC-Inside-FEC?**
> If the CRC were placed outside, a single corrupted bit would cause the CRC check to fail and discard the packet *before* Reed-Solomon has the opportunity to repair it. Placing CRC inside ensures FEC always attempts recovery first.

---

## 📡 CC1101 Hardware CRC Policy

The radio is configured with `PKTCTRL0 = 0x05` (variable length, `CRC_EN = 1`) and
`PKTCTRL1 = 0x04` (`APPEND_STATUS = 1`, `CRC_AUTOFLUSH = 0`). The CC1101 computes
its own CRC-16 over the OTA payload and appends `[RSSI][LQI | CRC_OK<<7]`, but it
**does not flush the RX FIFO** when that CRC fails.

A frame with `CRC_OK = 0` is reported by the firmware as `ST_CRCFAIL | ST_QUALITY`
with its bytes intact; the host accepts it and runs `deinterleave → RS decode →
CRC-16-CCITT`. The hardware CRC is therefore **advisory telemetry**, not a gate.

> ⚠️ **Do not enable `CRC_AUTOFLUSH` (`PKTCTRL1 = 0x0C`, bit 3).** It would make
> the radio drop, in hardware, exactly the frames Reed-Solomon exists to repair.

### Losses RS cannot recover

Reed-Solomon only corrects bytes that actually arrived. These remain pre-FEC
packet losses and are recovered by ARQ retransmission, not by FEC:

- **RX FIFO overflow** (`firmware/cc1101_spi.py:795`).
- **Truncated packet** — fewer bytes than the length byte declared
  (`firmware/cc1101_spi.py:837`).
- **Corrupted CC1101 length byte**, which changes the packet boundary. The host
  rejects codeword lengths outside `[RS_PARITY + 1, RS_NSymbols]`
  (`ptac/link/codec.py:370-380`), because the RS codeword limits are unknown.

---

## 🔀 Block Interleaving (Depth = 16)

PTAC applies a matrix block interleaver inside each RS codeword:
- **TX:** row-write, column-read over 16 rows × ⌈L/16⌉ columns (the full 240 B codeword is an exact 16 × 15 matrix).
- **RX:** column-write, row-read.
- **No header and no padding.** The permutation is defined by the codeword length L alone, so the output is exactly L bytes. The old 2-byte `orig_len` header travelled outside RS, and a single bad byte there discarded frames RS could repair. The receiver also takes the codeword from the real packet length and treats `SOH`/`len` as hints. See `packet_specification.md` and PTAC.md §Interleaving for the FER comparison.

> **Engineering Note (BUG-39):**
> Current implementation operates *intra-codeword* (1 codeword per frame). Because RS corrects symbol errors regardless of their index within the block, intra-codeword interleaving does not enhance burst tolerance for single-codeword packets. A multi-codeword interleaver was proposed for protocol v2.0, evaluated in detail and **rejected for this delivery**, pending channel-error measurement.
>
> A rigorous feasibility analysis of the proposed **D=4 multi-codeword interleaver** (theoretical burst gain, embedded footprint, latency, failure modes under severe fading, wire-format v2.0) is documented in [`future_multicodeword_interleaving.md`](future_multicodeword_interleaving.md). **Summary:** the change is *cheap in CPU/RAM* but has an *adverse failure mode* (a single lost packet corrupts all 4 codewords of the block), so it is deferred pending channel-error measurement; ARQ already recovers packet loss at optimal granularity.

---

## 🔍 RS Decoding Pipeline

```mermaid
graph TD
    A[Received 240 B Codeword] --> B[1. Calculate 62 Syndromes]
    B -->|All S_i = 0| C[Clean Block - No Errors]
    B -->|Any S_i != 0| D[2. Berlekamp-Massey Algorithm]
    D --> E[Error Locator Polynomial Lambda_x]
    E --> F[3. Chien Search: Find Error Positions]
    F --> G[4. Forney Algorithm: Calculate Error Magnitudes]
    G --> H[Apply XOR Corrections <= 31 Bytes]
    H --> I[Validate Internal CRC-16-CCITT]
```
