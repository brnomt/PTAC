# 🎯 PTAC — Critical File Transmission Protocol

> **AI Reference Document — Complete Project View**
>
> Author: Bruno Moraga Torres  
> Date: May 2026

---

## 📌 EXECUTIVE SUMMARY

**PTAC** (Critical File Transmission Protocol) is a **functional experimental PoC** of an **embedded hardware-software system**: 4-layer protocol + base hardware platform (Pi Zero 2W, Pico, CC1101), with laboratory RF validation (≤100 m at 0 dBm).

> **Project nature.** PTAC is a **functional experimental PoC**, not a field product nor a deployed operational radio. The **primary object** of development and evaluation is the protocol (architecture, integrity, traceability, behavior); the hardware is the **experimental platform** on which it is implemented and validated. Evidence: 308 tests (pytest `tests/`) + E2E 9 scenarios in loopback; RF log 2026-09-23 (throughput ≈**14–15 kbps**, SHA-256 OK). Field scope and systematic FER/PDR campaigns remain open — they are not product guarantees. Experimental legal track: see §Regulatory Framework.

Disaster coordination is the **motivation and the future work**, not the product of this stage. No rescue results or institutional effectiveness are attributed to PTAC.

The laboratory PoC operates in the **433 MHz** band (nominal **433.95 MHz**; actual frequency synthesized 434.007 MHz and measured with RTL-SDR 433.9906 MHz — see §Layer 1 "Observed frequency offset") with **2-GFSK at 250 kbps**, a **4-layer** stack, proposed base hardware < **USD 60**/node. A file is **accepted only if the SHA-256 matches the original 100%**; otherwise it is **discarded**.

**Phrase that summarizes the project:** *"Authenticity without Concealment"* — field / amateur radio stance (DS 523/2006): the payload travels in the clear and is verified bit by bit with SHA-256. In the laboratory the regime is SRD (RE 1985/2017), not the amateur license.

---

## 🌋 PROBLEM IT SOLVES

### Tactical Communications Gap

In Chile —one of the most seismic countries in the world— earthquakes, tsunamis, forest fires and mudslides destroy or saturate telecommunications networks, creating **digital silence zones** where rescue teams are left out of contact.

| Technology | Works in a disaster? | Transmits binary files? | Cost |
|---|---|---|---|
| 4G/5G | ❌ Collapses | ✅ | High |
| WiFi | ❌ Collapses | ✅ | Medium |
| Starlink | ✅ | ✅ | Very high |
| Voice radio | ✅ | ❌ (audio only) | Low |
| LoRa (SF12 ~300 bps / SF7 ~5.5 kbps; it can send files) | ✅ | ❌ (very slow) | Low |
| Meshtastic | ✅ | ❌ (short text only) | Low |
| **PTAC (lab ≤100 m)** | ✅ | ✅ (SHA-256 match or discard; lab throughput 35–38 kbps of payload (98.6 effective with LZ4 2.6×), see §Metrics) | **< USD 60/node** |

### Consequences without PTAC
- Operational isolation between Firefighters, Police, SAR and SENAPRED
- Inability to share tactical maps, structural blueprints and medical reports
- Duplicated effort and lack of coordination in the critical post-disaster hours
- Increase in casualties and material damage

### Root causes identified (Ishikawa diagram)

1. **Structural dependency** on centralized infrastructure (towers, fiber, power grid)
2. **Insufficient bandwidth** in low-cost alternative technologies
3. **Loss of integrity** due to lack of error correction on noisy RF channels
4. **Restrictive regulation** that bans encryption but does not address authenticity

---

## 🛠️ PTAC SOLUTION

### Design philosophy

```
INTEGRITY  >  ROBUSTNESS  >  SPEED
  (critical)    (high)       (medium)
```

PTAC sacrifices speed in exchange for every accepted file arriving **bit-for-bit identical** to the original (SHA-256: match or discard). The demonstrable value is integrity and traceability in the laboratory; no direct operational impact is claimed.

### What does PTAC do?

1. **Computes** the SHA-256 hash of the original file (before compressing)
2. **Compresses** the file with LZ4 (~30-50% reduction)
3. **Fragments** the compressed data into chunks of ≤162 bytes (ARQ payload)
4. **Encodes** each chunk with Reed-Solomon RS(240,178) — corrects up to 31 erroneous bytes
5. **Permutes** the bytes of each codeword (interleaving depth 16 — today it adds no extra burst protection; see §Interleaving, BUG-39)
6. **Transmits** over the air at 433.95 MHz with 2-GFSK at 250 kbps
7. **Verifies** CRC-16 per frame + SHA-256 end-to-end
8. **Retransmits** selectively (ARQ) only the packets that failed
9. **Logs** the whole session in SQLite for traceability

### Key principles

| Principle | Implementation |
|---|---|
| **Decentralization** | P2P topology, no towers, no internet, no gateways |
| **Integrity** | CRC-16 (hardware) → RS(240,178) corrects → CRC-16 (in-FEC) validates → SHA-256 |
| **Authenticity without concealment** | Plaintext payload + optional HMAC-SHA256/64 |
| **Robustness** | FEC + Interleaving + selective ARQ + adaptive EWMA timeout |
| **Transparency** | Lab: RE 1985/2017 SRD. Field/amateur: DS 523/2006 (authenticity without concealment). Law 18.168 Art. 36 = penalties |
| **Low cost** | < USD 60/node, open-source hardware, Python and MicroPython |
| **Modularity** | 4 layers as independent modules, decoupled by import convention (no ABC interfaces; the only abstraction is `CC1101RadioBase`) |

---

## 🔩 HARDWARE

### Components per PTAC node

| Component | Model | Role | Key specifications |
|---|---|---|---|
| **Embedded computer** | Raspberry Pi Zero 2W | Main orchestrator | Quad-core ARM A53, 512 MB RAM, runs Python 3.x |
| **Microcontroller** | Raspberry Pi Pico (RP2040) | Transceiver control | Cortex-M0+ @ 133 MHz, 264 KB SRAM, 2 MB Flash |
| **RF transceiver** | CC1101 (Texas Instruments) | Modulation/demodulation | Sub-1 GHz, 2-GFSK, 250 kbps, SPI |
| **Antenna** | Omnidirectional 433 MHz | Radiation/reception | Tuned to the 430-440 MHz band |

### Interconnections

```
┌─────────────────────────────────────────────┐
│              PTAC NODE                       │
│                                              │
│  ┌──────────────────┐     UART 921600 binary    │
│  │ Raspberry Pi      │◄─────────────────────►│
│  │ Zero 2W           │                       │
│  │ (Python 3.x)      │     ┌──────────────┐  │
│  └──────────────────┘     │ Raspberry Pi  │  │
│                           │ Pico (RP2040) │  │
│                           └──────┬───────┘  │
│                                  │ SPI 8 MHz  │
│                           ┌──────▼───────┐  │
│                           │ CC1101       │  │
│                           │ Transceiver  │  │
│                           └──────┬───────┘  │
│                                  │           │
│                           ┌──────▼───────┐  │
│                           │ Antenna 433  │  │
│                           │ MHz          │  │
│                           └──────────────┘  │
└─────────────────────────────────────────────┘
```

### Inter-component communication specifications

| Connection | Protocol | Speed | Direction |
|---|---|---|---|
| Pi Zero 2W ↔ RP2040 | Binary UART | **921600** bps (firmware 0.7.0) | Bidirectional |
| RP2040 ↔ CC1101 | SPI | 8 MHz | Bidirectional |
| CC1101 ↔ Air | RF 2-GFSK | 250 kbps | Half-duplex TDD |
| Diagnostic PC ↔ Node | UART via USB | 921600 bps (binary) | Bidirectional |

### Deployment topology

```
┌──────────────────────┐         ┌──────────────────────┐
│   TX NODE             │         │   RX NODE             │
│                        │  RF Link │                        │
│  Pi Zero 2W            │◄───────►│  Pi Zero 2W            │
│  + RP2040              │433.95 MHz│  + RP2040              │
│  + CC1101              │ 2-GFSK   │  + CC1101              │
│  + Antenna             │250 kbps  │  + Antenna             │
│                        │ TDD      │                        │
│  PTAC-Node-App         │         │  PTAC-Node-App         │
│  4 libraries           │         │  4 libraries           │
│  SQLite                │         │  SQLite                │
└──────────────────────┘         └──────────────────────┘
          ▲                               ▲
          │ UART                          │ UART
          ▼                               ▼
┌──────────────────────┐         ┌──────────────────────┐
│  Development          │         │  Development          │
│  Station (PC)         │         │  Station (PC)         │
│  Diagnostics          │         │  Diagnostics          │
└──────────────────────┘         └──────────────────────┘
```

---

## 🧱 PROTOCOL ARCHITECTURE (4 LAYERS)

PTAC implements a 4-layer stack inspired by the OSI model but simplified and optimized for P2P communication over radio frequency.

```
┌────────────────────────────────────────────────────────────┐
│  LAYER 4 — APPLICATION                                      │
│  LZ4 · SHA-256 · HMAC-SHA256/64 · FileMetadata (JSON)      │
│  Responsibility: compress, verify end-to-end integrity      │
├────────────────────────────────────────────────────────────┤
│  LAYER 3 — TRANSPORT                                        │
│  Selective-Repeat ARQ · Window (16) · Block ACK (16)       │
│  Adaptive EWMA timeout · Fragmentation/Reassembly           │
│  Responsibility: flow control, selective retransmission     │
├────────────────────────────────────────────────────────────┤
│  LAYER 2 — LINK                                             │
│  Reed-Solomon RS(240,178) · CRC-16-CCITT · Interleaving (16)│
│  CRC-16 inside the FEC block (RS corrects, CRC validates)   │
│  Responsibility: error correction, corruption detection     │
├────────────────────────────────────────────────────────────┤
│  LAYER 1 — PHYSICAL (RADIO)                                 │
│  CC1101 · 433.95 MHz · 2-GFSK · 250 kbps · SPI · UART      │
│  Sync Word: 0xD391 · CRC-16 by hardware                     │
│  Responsibility: transmission/reception of raw packets      │
└────────────────────────────────────────────────────────────┘
```

### Coupling between layers (code reality)

There are no formal per-layer interfaces in the code (no ABCs or `encodeFrame`/`decodeFrame`/`applyFEC`-style contracts per layer; the "inter-layer interfaces" tables in earlier versions of this document described a design that was never implemented). The real decoupling is by **import convention** between the modules of the stack; the only abstraction with an interface is `CC1101RadioBase` (ABC in `ptac/radio/cc1101.py`), which allows replacing the physical radio with `LoopbackRadio` / `TCPLoopbackRadio` without touching the rest of the stack.

| Module | Contents | Consumed by |
|---|---|---|
| `ptac/radio/` (`cc1101.py`, `loopback.py`) | Radio (ABC `CC1101RadioBase`, `PicoCC1101Radio`, loopback) | Transport, orchestrator (`main.py`) |
| `ptac/link/codec.py` | RS(240,178), CRC-16, interleaving, framing (`LinkFrame`) | Transport |
| `ptac/transport/arq.py` | Selective-Repeat ARQ, `FlowController`, `SessionState` | Orchestrator (`main.py`) |
| `ptac/app/` (`file_transfer.py`, `telemetry.py`) | LZ4, SHA-256, `.part` staging, JSONL telemetry | Orchestrator (`main.py`) |
| `ptac/sessions/manager.py` | `SessionManager` + SQLite | Orchestrator (`main.py`) |

### Architectural patterns

| Pattern | Where it is used | Rationale |
|---|---|---|
| **Layered** | 4-layer stack | Separation of concerns, isolated testing |
| **Peer-to-Peer** | Network topology | No single point of failure, no infrastructure |
| **Pipeline (Pipes and Filters)** | TX/RX flow | Each stage transforms data → easy unit testing |
| **Observer** | ARQ (ACK listener → sliding window) | Decoupling of sending/acknowledgment |
| **Repository** | SessionManager + SQLite | Isolates persistence from the rest of the system |

---

## 📡 LAYER 1 — PHYSICAL

### CC1101 transceiver

| Parameter | Value | Rationale |
|---|---|---|
| **Frequency** | 433.95 MHz | ISM band in Chile, primary allocation 430-440 MHz |
| **Modulation** | 2-GFSK | 1 bit per symbol; the Gaussian pulse reduces spectral occupancy |
| **Deviation** | ±127 kHz | DEVIATN=0x62 → (8+2)·2⁶·f_xtal/2¹⁷ ≈ 126.95 kHz; h = 2·f_dev/250 kbps ≈ 1.02 |
| **Raw bitrate** | 250 kbps | Practical maximum for CC1101 in 2-GFSK |
| **Channel width (RX filter)** | ≈542 kHz | `MDMCFG4=0x2D` → ≈541.7 kHz (SWRS061); consistent with ±127 kHz @ 250 kbps |
| **TX power** | 0 dBm (lab) | Laboratory mode, Aspirant CD3ILE license |
| **Sync Word** | 0xD391 | 16 bits, robust against false positives |
| **Hardware CRC** | CRC-16 | Automatic verification in the CC1101 |
| **Packet mode** | Variable packet length (max 255 B) | PKTLEN=0xFF, PKTCTRL0=0x05; the firmware prepends the length byte |
| **Estimated range** | Laboratory ≤100 m at 0 dBm (several km LOS is future — LOS) | Depends on terrain and antenna |

### Justification of CC1101 vs alternatives

| Transceiver | Advantage | Why not? |
|---|---|---|
| CC1101 | Economical, well documented, native 2-GFSK | — (selected) |
| SX1276 (LoRa) | Long range | SF12 ~300 bps; **SF7 ~5.5 kbps and it can send files**, just slower |
| Si4463 | High power (+20 dBm) | More expensive, scarcer documentation |

### Channelization

RX channel filter ≈542 kHz (`MDMCFG4=0x2D`) inside the 430-440 MHz band. PTAC uses a single fixed channel operated in half-duplex TDD.

### Physical packet structure (hardware)

```
┌──────────┬──────────┬──────────┬──────────┬──────────┐
│ Preamble │ Sync Word│ Length   │ Payload  │ CRC-16   │
│ (4 B)    │ (2 B)    │ (1 B)    │ (≤255 B) │ (2 B)    │
└──────────┴──────────┴──────────┴──────────┴──────────┘
```

No address byte: PKTCTRL1=0x04 disables address filtering (logical addressing is done by the transport layer's `session_id`). **FIFO streaming (BUG-37):** the CC1101 TX/RX FIFOs are only **64 bytes**, while the PTAC over-the-wire packet reaches 243 B. The firmware (0.7.0) feeds the TX FIFO as the radio drains it and drains the RX FIFO while the packet arrives; without this streaming, every packet >64 B is truncated or overflows.

### RP2040 MCU

The RP2040 acts as **SPI Master** for the CC1101. It runs firmware in **MicroPython** (`firmware/`, **0.7.0**). It handles real-time radio timing, including streaming the 64 B FIFOs for long packets. It communicates with the Pi Zero 2W via **binary UART at 921600 8N1** (binary commands 0x01–0x0E plus CMD_RX = 0x13; the text/hex protocol ≤0.2.0 is obsolete).

### Physical Layer realities

The theoretical specification assumes ideal conditions. In practice, RF hardware has inherent imperfections that every operator and developer should know about.

#### Oscillator crystal tolerance

The CC1101 uses a **26 MHz** crystal as its frequency reference. Economical crystals (such as those used in COTS CC1101 modules) have a typical tolerance of **±10 to ±30 ppm** (parts per million) at 25 °C.

| Crystal quality | Tolerance | Maximum offset at 433.95 MHz |
|---|---|---|
| Standard (economical) | ±30 ppm | ±13 kHz |
| Intermediate | ±15 ppm | ±6.5 kHz |
| TCXO (compensated) | ±2.5 ppm | ±1.1 kHz |

**Impact on PTAC:** With a ±30 ppm crystal, the actual frequency can be up to **±13 kHz** away from the theoretical 433.95 MHz. This is acceptable for operation in the 430-440 MHz ISM band (10 MHz wide), but both nodes must be within the receiver's channel width (≈542 kHz) to communicate.

#### Observed frequency offset

During the RTL-SDR tests, the measured carrier sat at **433.9906 MHz**: **+40.6 kHz** above the 433.95 MHz nominal. The offset is **not** attributable to the crystal: it breaks down into two verifiable terms.

**Calculation of the CC1101 FREQ registers:**

```
f_c = f_xosc / 2^16 × FREQ          (the divisor exponent is 16)

For the current firmware (programmed registers from `firmware/cc1101_spi.py`):
FREQ = FREQ2:FREQ1:FREQ0 = 0x10 : 0xB1 : 0x4D = 0x10B14D = 1,093,965

f_synthesized = 1,093,965 × 26e6 / 2^16 = 434.007 MHz
(433.95 MHz would require FREQ = 1,093,821 = 0x10B0BD — 144 counts fewer)
```

**Breakdown of the offset vs the 433.95 MHz nominal:**

```
+57.1 kHz   error of the programmed FREQ WORD (434.007 − 433.95)
−16.5 kHz   CRYSTAL error of the module (−38 ppm): 433.9906 − 434.007
──────────
+40.6 kHz   measured total (433.9906 − 433.95)
```

A single count in FREQ0 equals **~396.7 Hz** (LSB of FREQ0 = f_xosc/2¹⁶ ≈ 396.7 Hz; the LSB of FREQ1 ≈ 101.6 kHz and that of FREQ2 ≈ 26 MHz). Verification with an RTL-SDR or frequency counter is **mandatory** after any change to these registers. The entire resulting range (nominal, synthesized and measured) falls inside the ISM band **433.05–434.79 MHz**, so there is no compliance problem.

#### Harmonic and spurious emissions

Every real RF transmitter generates energy at frequencies other than the fundamental. The CC1101 is no exception:

| Type | Frequency | Typical attenuation | Cause |
|---|---|---|---|
| **2nd harmonic** | 867.9 MHz | -40 to -50 dBc | PA nonlinearity |
| **3rd harmonic** | 1,301.85 MHz | -50 to -60 dBc | PA nonlinearity |
| **PLL spurs** | Fundamental ± n×f_ref | -60 to -70 dBc | Synthesizer spurs |
| **Sidebands** | Fundamental ± f_data | Depends on modulation | Modulation artifacts |

> **Note:** dBc = decibels relative to the carrier. A spur at -40 dBc has 10,000 times less power than the main signal.

These emissions are **normal and expected**. The CC1101 meets the ISM band requirements per the TI datasheet. On a spectrum analyzer (or an RTL-SDR with a logarithmic scale), the spurs appear as small peaks around the fundamental and are **40-50 dB weaker**. They do not cause interference at normal power levels (0 dBm in the laboratory).

**Mitigation:** For field applications at higher power, a 450 MHz low-pass filter (LPF) at the CC1101 output is recommended to suppress harmonics.

#### PLL lock time

When the CC1101 transitions from IDLE to TX (or RX), the frequency synthesizer (PLL) needs time to settle on the target frequency. This is the **PLL lock time**.

| Transition | Typical time | Maximum time |
|---|---|---|
| IDLE → TX | ~40 µs | ~150 µs |
| IDLE → RX | ~40 µs | ~150 µs |
| SLEEP → TX | ~750 µs | ~1000 µs |

**Impact on Morse code (CW):** Every time the transmitter is keyed (STX), there is a delay of ~50-150 µs before the RF signal is stable. At 20 WPM, a dot lasts 60 ms — the PLL lock time is negligible (<0.3% of the dot). However, at very high speeds (>50 WPM), this delay could distort the shortest symbols.

**Impact on TDD:** The IDLE→TX→IDLE transition between packets introduces ~150 µs of overhead per transition. At 250 kbps, this amounts to ~5 bytes of overhead per packet — negligible compared to the 243 B maximum PTAC packet on air.

#### Temperature drift

The crystal frequency varies with temperature. AT-cut crystals (the most common in CC1101 modules) have a parabolic drift curve:

```
Δf/f = a₀ + a₁(T - T₀) + a₂(T - T₀)² + a₃(T - T₀)³
```

| Temperature range | Typical drift | Offset at 433.95 MHz |
|---|---|---|
| 0 °C to +50 °C | ±5 ppm | ±2.2 kHz |
| -20 °C to +70 °C | ±15 ppm | ±6.5 kHz |
| -40 °C to +85 °C | ±30 ppm | ±13 kHz |

The inflection point (turnover temperature) is usually between **+25 °C and +35 °C**, where drift is minimal.

**Impact on PTAC:** In post-disaster field operation, temperatures can vary significantly (day/night, indoor/outdoor). However, thermal drift is **slow** (minutes to hours) and the ≈542 kHz channel width easily absorbs offsets of ±13 kHz. The **CC1101 autocal** (enabled by default in MCSM0=0x18) recalibrates the VCO on every IDLE→TX/RX transition, partially compensating for the drift.

**Critical scenario:** If two nodes are at very different temperatures (e.g. one indoors at 20 °C and another outdoors at -10 °C), the differential offset can be up to **±20 kHz**. This is still far below the ≈542 kHz channel width and should not cause loss of communication.

#### Summary of safety margins

| Parameter | Theoretical value | Actual margin | Within spec |
|---|---|---|---|
| Center frequency | 433.95 MHz (nominal) | 434.007 MHz synthesized; 433.9906 MHz measured (+40.6 kHz) | ✅ within 433.05–434.79 MHz |
| Channel width (RX) | ≈542 kHz | Max offset ~40 kHz | ✅ ~7% of the channel |
| Harmonics | 0 (ideal) | -40 to -50 dBc | ✅ ISM compliant |
| PLL lock | 0 (ideal) | ~150 µs | ✅ <0.3% of the CW dot |
| Thermal drift | 0 (ideal) | ±13 kHz (-40 to +85 °C) | ✅ <7% of the channel |

**Conclusion:** The physical imperfections of the hardware remain **within the operating margins** of the PTAC design. The ≈542 kHz channel width and the CC1101 autocal provide enough margin to absorb crystal tolerances, thermal drift and register offsets without loss of communication.

---

## 🔗 LAYER 2 — LINK

### Reed-Solomon RS(240,178)

It is the main **Forward Error Correction (FEC)** mechanism. It can correct up to **31 erroneous bytes** per 240-byte transmitted block. It is a **shortening of RS(255,193)**: same 62 parity symbols and same capacity t = 31, with 15 virtual symbols (zeros) that are not transmitted.

| Parameter | Symbol | Value | Meaning |
|---|---|---|---|
| Block length | n | 240 | Shortened from 255 (15 virtual symbols) |
| Data symbols | k | 178 | Useful payload per block (176 B of info + 2 B CRC-16) |
| Parity symbols | 2t | 62 | Added redundancy |
| Correction capacity | t | 31 | Correctable symbol errors |
| Bits per symbol | s | 8 | One byte per symbol |
| **Overhead** | — | **34.8% over data (25.8% of the codeword)** | n/k − 1 (parity/codeword = 62/240) |
| **Code rate** | — | **0.742** | k/n |

### Why RS(240,178) and not RS(255,193)?

The hard constraint is the **CC1101 maximum packet: 255 bytes** (PKTLEN register in variable mode; the 64 B FIFOs are served with streaming, see §Layer 1). The PTAC over-the-wire packet is:

```
[SOH:1][len:2][interleaved RS codeword:240]  =  243 bytes ≤ 255 ✓
```

With RS(255,193) the packet would be 258 bytes (and 259 if interleaved in a 16×16 matrix with 1 byte of padding) — **impossible to transmit** in a single CC1101 packet. Furthermore, 240 = 15 × 16: the depth-16 interleaver matrix divides the block exactly, with no padding. The correction capacity t = 31 is preserved, which was the design goal.

| RS configuration | Overhead | Correction | Use |
|---|---|---|---|
| RS(255,239) | 6.7% | 8 symbols | DVB, low interference |
| RS(255,223) | 14.3% | 16 symbols | CD, DVD, Voyager |
| **RS(240,178)** | **34.8%** | **31 symbols** | **PTAC — high interference** |
| RS(255,127) | 100.8% | 64 symbols | Extremely degraded channels |

The 34.8% overhead is an **intentional tradeoff**: speed is sacrificed to guarantee integrity on noisy post-disaster RF channels.

### CRC-16 inside the FEC block

Unlike the classic design (CRC outside the FEC), PTAC places the CRC-16 **inside** the data area protected by RS. On reception, Reed-Solomon **corrects first** the channel errors and only then does the CRC validate the clean block. If the CRC validated before decoding, a single erroneous bit would discard the frame and the FEC would never get a chance to repair it — completely nullifying the investment of 31 bytes of redundancy.

```
TX:  [payload ≤176 B][CRC-16:2] → RS encode (+62 B parity) → interleave (same length) → [SOH][len] → radio
RX:  radio → codeword = packet[3:] → deinterleave → RS decode (corrects ≤31 B) → CRC-16 validates → payload
```

### RS shortening and short payloads

RS(240,178) is a **shortening of RS(255,193)**: the 15 missing information symbols are virtual zeros that the encoder/decoder assumes without transmitting them. In addition, the transmitted codeword is **variable in length**: an information payload of `m` bytes (m ≤ 176, plus 2 B of CRC) produces a codeword of `m + 2 + 62` bytes — only full 176-byte payloads produce the maximum 240-byte codeword. Combined with the CC1101 variable packet mode, control frames (SYN, ACK, META) do not pay the airtime cost of a full frame.

```
Full payload (176 B):  [D₀..D₁₇₅, CRC₀, CRC₁, P₀..P₆₁]   (240 B + headers)
50 B payload:          [D₀..D₄₉, CRC₀, CRC₁, P₀..P₆₁]    (114 B + headers)
```

### Interleaving (depth 16)

The **block interleaver** (depth=16) permutes the bytes *within each RS codeword* (row-wise write into a matrix of 16 rows × ⌈L/16⌉ columns, column-wise read). The permutation is defined by the codeword length L, **with no padding and no header**: the output measures exactly L bytes, and the full 240 B codeword is an exact 16 × 15 matrix.

**No byte outside RS can discard a correctable frame.** Up to v1.1, the interleaver prepended 2 bytes of original length (`orig_len`), and the `[SOH][len]` envelope was validated strictly. Those 5 bytes travelled outside Reed-Solomon, so **a single erroneous byte in them discarded the frame** even if RS could correct the codeword. Today `orig_len` does not exist, and `SOH`/`len` are only hints: the receiver takes the codeword from the actual length of the packet delivered by the CC1101. Reproducible simulation of the link pipeline (`python tools/fer_byte_errors.py`, 1500 full frames per point, seed 1, random and independent byte errors):

| P(erroneous byte) | Mean errors/frame | FER v1.1 (245 B) | Current FER (243 B) |
|---|---|---|---|
| 1 % | 2.4 | 5.1 % | 0.0 % |
| 3 % | 7.3 | 13.5 % | 0.0 % |
| 5 % | 12.2 | 21.6 % | 0.0 % |
| 8 % | 19.4 | 34.7 % | 0.1 % |
| 10 % | 24.3 | 46.1 % | 6.9 % |

In v1.1, 100 % of the losses up to 5 % were due to the header. Now the FER follows the theoretical RS limit (P[errors > 31]). It is a software simulation, not an RF measurement.

> **Technical honesty note (BUG-39):** since each PTAC packet carries **a single** RS codeword, the permutation occurs within that single block — and Reed-Solomon corrects symbol errors regardless of their position within the block. Therefore interleaving **adds no extra burst protection today**: a burst of N consecutive bytes on air is still N symbol errors on the same codeword after deinterleaving. Real burst protection requires interleaving **several** codewords (future work, v2.0). The interleaver stays in the pipeline because its cost is nil and it enables that improvement without changing the over-the-wire format.

### CRC-16-CCITT

- **Polynomial**: 0x1021
- **Initial value**: 0xFFFF
- **Per link packet** (in addition to the CC1101 hardware CRC-16)
- Defense in depth: if the hardware CRC fails, the software CRC detects it

### Where the RS decoder runs

The entire link layer (RS, CRC, interleaving) runs on the **Pi Zero 2W** (Python, `reedsolo` library) — the RP2040 only transports bytes between the UART and the CC1101 (it does not implement FEC). The decoding time per block is negligible compared to the packet's airtime (~8 ms at 250 kbps) and to the system's real bottleneck: the airtime/TDD budget. The UART is now **binary @ 921600** (firmware 0.7.0); the hex@115200 figures (~43 ms/frame) are **obsolete**. Lab RF measured ≈14–15 kbps (2026-09-23; see §Metrics and Throughput).

---

## 📦 LAYER 3 — TRANSPORT

### Flow control: Selective-Repeat ARQ

| Parameter | Value |
|---|---|
| ARQ type | Selective-Repeat (retransmits only failed frames) |
| Sliding window | 16 frames |
| Block acknowledgment (block ACK) | `ARQ_ACK_EVERY` = 16: the RX responds once every 16 DATA frames (and also on the last frame, on repairs and after stream pauses) |
| Maximum retries | 5 per frame |
| ACK timeout | Adaptive (EWMA, α=0.125, β=0.25, margin 4·RTTVAR; floor 0.2 s / ceiling 10 s) |
| SYN-ACK timeout | 2000 ms per attempt; SYN retransmitted up to 5 times. Once attempts are exhausted, the TX **continues in simplex mode** with a warning (not a fatal error) |
| FILE_META handshake | META-ACK; the TX retransmits META up to 5 times (BUG-31). If the RX already has chunks `[0, seq)` of that file (`.part` from an interrupted transfer), it replies `META-ACK`+`seq:2` and the TX resumes from `seq`, even with a new session or a restart (see `docs/protocol/application_layer.md`) |
| FILE_END handshake | FILE_ACK; the TX retransmits END up to 5 times and the RX can complete by contiguity if END is lost (BUG-22) |
| RX progress budget | No fixed budget: the 500 s one was abolished (BUG-36). The DATA phase no-progress budget is **derived from the remaining deadline** of `--timeout` when the data phase starts. The session bound is `ARQ_SESSION_TIMEOUT_S` = 300 s (default of `receive --timeout`, which bounds handshake + data) |
| Reactive gap-NACK | If contiguity does not advance within 1500 ms (`ARQ_RX_NACK_IDLE_MS`), the RX requests exactly the seqs it is missing: payload `b"G"[count:1][seq:2 BE]×count` (max 60 seqs per frame), with ≥1000 ms between NACKs and max 64 NACKs/session. The legacy `b"OOO"` NACK is also accepted |
| Foreign frames | Frames from another session are discarded with no ACK and no buffering (`frames_foreign_dropped`, BUG-23): they do not reset the no-progress budget |

### Session flow (no formal FSM)

There is no formal state machine in the code. `SessionState` (`ptac/transport/arq.py`) is an 8-member enum of which only **5 are ever assigned**: `IDLE`, `TX_DATA`, `TX_END`, `COMPLETED`, `FAILED` (the other 3 — `SYN_SENT`, `SYNCED`, `WAIT_ACK` — are reserved for a future handshake and are never assigned). There is no receive FSM either. The actual flow is:

```
TX: validation → SHA-256 hash → LZ4 compression → SYN (SESSION_OPEN ×N, max 5)
    ──(no SYN-ACK: continues in simplex with a warning)──►
    FILE_META → META-ACK (max 5; may ask to resume from a chunk)
    → TX_DATA (window 16, block-ACK every 16 frames)
    → TX_END (FILE_END ×N, max 5) → waits for FILE_ACK
    → COMPLETED  (retries exhausted / no progress → FAILED)

RX: waits for SYN (skipped with --skip-syn) → SYN-ACK
    → FILE_META → schema validation → META-ACK (with resume seq)
    → RX_DATA (staging to disk: .part + chunk map)
    → FILE_END (or complete contiguous buffer) → decompression + SHA-256 (+optional HMAC)
    → FILE_ACK only if the hash matches (BUG-38) → COMPLETED / FAILED
```

### Packet types (FrameType)

| Type | Value | Direction | Purpose |
|---|---|---|---|
| DATA | 0x01 | TX→RX | Fragmented data |
| ACK | 0x02 | RX→TX | Positive acknowledgment (also carries the `SYN-ACK`, `META-ACK`, `DUP` markers) |
| NACK | 0x03 | RX→TX | Negative acknowledgment. Actual payload: gap-NACK `b"G"[count:1][seq:2 BE]×count` (max 60) or legacy `b"OOO"`. An unrecoverable frame is treated as a **loss** (recovered by the RTO or the gap-NACK); there is no "unrepairable NACK" |
| SESSION_OPEN | 0x10 | TX→RX | Session start (SYN) |
| SESSION_CLOSE | 0x11 | TX→RX / RX→TX | Session close (defined, unused: neither emitted nor processed) |
| FILE_META | 0x20 | TX→RX | File metadata (JSON) |
| FILE_DATA | 0x21 | TX→RX | File data (`FileTransfer` API; the CLI uses DATA) |
| FILE_END | 0x22 | TX→RX | End of transmission (END) |
| FILE_ACK | 0x23 | RX→TX | Transport-level acknowledgment of FILE_END |
| HEARTBEAT | 0x30 | TX→RX / RX→TX | Keepalive (defined, unused: neither emitted nor processed) |
| ABORT | 0xFF | TX→RX / RX→TX | Abort session (defined, unused: neither emitted nor processed) |

### Adaptive EWMA timeout

The timeout is not fixed. It is recalculated dynamically:

```
SRTT = (1 − α) × SRTT + α × RTT_sample    (α = 0.125)
RTTVAR = (1 − β) × RTTVAR + β × |RTT_sample − SRTT|    (β = 0.25)
Timeout = SRTT + 4 × RTTVAR   (bounded to [0.2 s … 10 s])
```

This lets PTAC adapt to varying channel conditions without aborting prematurely or waiting unnecessarily.

### Fragmentation and reassembly

- Each compressed data chunk is fragmented into units of ≤**162 bytes** (`PAYLOAD_MAX_SIZE`, derived: 178 RS data − 2 CRC − 6 ARQ header `[type:1][seq:2][sid_len:1][payload_len:2]` − 8 binary session-ID = 16 hex)
- The receiver reassembles in order using the sequence number
- Block acknowledgment: one ACK every 16 frames (`ARQ_ACK_EVERY`); gaps are requested with the reactive gap-NACK (1500 ms without contiguity advancing)
- The RX stages accepted chunks to disk (`.part` + chunk map, keyed by seq offset), with O(64 KiB) RAM, so a crash leaves a resumable `.part` — never a truncated final file
- The **FlowController** manages the whole pipeline

---

## 📄 LAYER 4 — APPLICATION

### LZ4 compression

| Property | Value |
|---|---|
| Algorithm | LZ4 (block linked mode) |
| Block size | 64 KB |
| Typical ratio (PDF/text) | 30-50% |
| Typical ratio (binaries) | 10-20% |
| Compression speed | Hundreds of MB/s |
| Content checksum | Yes (xxHash32) |

**Why LZ4 and not zlib/gzip?** LZ4 prioritizes speed over compression ratio. On a Pi Zero 2W (512 MB RAM, limited CPU), compressing/decompressing in real time is critical. LZ4 is orders of magnitude faster than zlib with acceptable ratios.

### End-to-end integrity: SHA-256

- **Computed over the original file** (before compressing)
- Transmitted as part of the metadata (FileMetadata JSON)
- The receiver recomputes the hash after decompressing
- If the hashes do not match → **file discarded** (log "Error 0x05": log string, not transmitted code)

### Authentication: HMAC-SHA256/64 (optional)

- **Pre-shared key** (PSK) between sender and receiver
- The effective key may come from `ptac_config.yaml` (`hmac_key`) or from `--hmac-key`; the CLI flag takes precedence. A key in the YAML, with no flags, activates HMAC end to end
- HMAC is active **if and only if** an effective key exists: `hmac_enabled` alone authenticates nothing, and `main.py config` never reports "enabled" without an applicable key
- It authenticates the sender **without encrypting** the content
- Field/amateur stance (DS 523/2006): the payload remains readable; the lab is SRD (RE 1985)
- Length: 64 bits (8 bytes) of HMAC tag
- A misaligned configuration is never silent: a receiver with a key and no `m` in the metadata → warns that the sender may not have authenticated; `m` present and receiver without a key → warns that the sender was **NOT** authenticated (the tag is ignored). In both cases the file is still delivered — acceptance is governed by the SHA-256 — but the operator is warned. Only with a matching key at both ends is "sender authenticated" recorded

### File metadata (FileMetadata JSON)

Canonical over-the-wire schema (short keys to fit in the ARQ payload):

```json
{"f": "mapa_tactico.pdf", "s": 1572864, "c": 892314, "h": "e3b0c44298fc1c149afbf4c8996fb924…(64 hex)", "m": "a1b2c3d4e5f60708", "o": "Estacion-A"}
```

| Key | Meaning |
|---|---|
| `f` | File name (sanitized, no path) |
| `s` | Original size in bytes |
| `c` | Compressed size in bytes (the RX validates it when parsing: integer and `0 < c <= MAX_FILE_SIZE`; otherwise `MetadataError` before allocating memory) |
| `h` | Full SHA-256 of the original (64 hex) |
| `m` | HMAC-SHA256/64 tag (optional) |
| `o` | Origin: sending station name (optional, max 16 bytes UTF-8; dropped if it does not fit with ≥16 B free for the name) |

**Name budget.** The metadata must fit in an ARQ payload (`PAYLOAD_MAX_SIZE` = 162 B) and the `f` budget is measured over the **serialized JSON** (quotes, backslashes and control characters are escaped, so one byte of the name can cost several bytes on air). The name is trimmed until the serialized JSON really fits; a legal name is always sent, truncated if necessary, with the extension preserved and without cutting UTF-8 characters in half.

### File size limit

- **7.5 MB** (`MAX_FILE_SIZE` = 7,864,320 bytes). The 16-bit sequence ceiling is 65535 chunks × 162 B ≈ **10.6 MB**; the 7.5 MB limit sits below it on purpose (safety margin). Receiver memory is **not** the reason: the RX stages to disk (`.part`) with O(64 KiB) RAM
- For larger files: split into multiple transfers
- Laboratory toggle: `--no-size-limit` disables the limit (visible warning; the BUG-06 65535-fragment guard remains active)
- Future work: extend to 4 bytes → limit of ~490 GB

### Simplex mode (no SYN handshake)

`--skip-syn` (sender and receiver) omits the SESSION_OPEN/SYN-ACK handshake: the sender transmits directly and the receiver starts waiting for FILE_META. Useful in tactical operation when the receiver is already listening. The FILE_META→META-ACK handshake (BUG-31) **is kept in both modes**. **Risk:** there is no channel arbitration — multi-sender collisions are not detected.

### Half-duplex turnaround (Windows→Ubuntu failure)

Each node has a single half-duplex radio and runs one host↔Pico command at a time. After transmitting, the sender only listens once its host re-arms RX: 13.6 ms measured on Linux (`tools/host_latency.py`). The receiver's ACK goes out about 27 ms after receiving the frame. A sending host slower than that goes deaf exactly when **every** ACK arrives: it fails as a sender and receives fine. That explains why Ubuntu→Windows works and Windows→Ubuntu does not, and why the failure follows the host when the nodes are swapped. There are three defenses:

1. **Serial port:** reassigning `ser.timeout` reconfigured the port on every read. On Windows that is a full `SetCommState`, which is forwarded to the Pico over USB. Now the timeout is set only once.
2. **Reply guard** (`ARQ_REPLY_GUARD_MS` = 20 ms, `receive --reply-guard-ms`): the receiver waits that long, counted from when it heard the frame, before replying. With the guard, a sender turnaround of up to ~48 ms is tolerated; without it, the link dies from ~28 ms. It costs ~10 % of throughput between two Linux hosts.
3. **The ACK listener does not hog the radio:** it does not listen if nothing is in flight, and if the sender has the next frame ready, it listens for at most `min(2·SRTT, 0.5 s)`. It used to be able to take the radio from the sender and sit for a full window of 2·ack_timeout (4 s at the start) with nothing to hear. That was the "fast for about 8 frames (~1.1 KB), then it stops" pattern.

All of this is reproduced with `create_loopback_pair(half_duplex=True, pico_timing=(PicoTiming(), PicoTiming()))`, a loopback faithful to the measured timings. In that simulation, 8 KB with the sender arriving late to the radio went from 0.99 kbps (20 stalls, 29 retransmissions) to 5.8 kbps (0 and 0). **It still needs to be validated on hardware with the Windows node.**

---

## 🔄 COMPLETE TRANSMISSION FLOW

### TX pipeline (14 steps)

```
1. Operator selects the file
2. System validates size ≤ 7.5 MB    ──→ if exceeded: REJECT
3. SHA-256 of the original (done BEFORE compressing: main.py hashes first and compresses afterwards)
4. LZ4 compression of the file
5. Construction of the FileMetadata JSON
6. Session open: SYN → SYN-ACK ──→ on timeout: continue in simplex
   (visible warning; it is not a fatal error)
7. FILE_META → META-ACK              ──→ up to 5 retries; exhausted: TransportError (BUG-31)
8. Fragmentation into chunks ≤ 162 bytes
9. For each fragment:
   a. CRC-16 over the information bytes (inside the FEC block)
   b. RS(240,178) encoding
   c. Interleaving (depth=16)
   d. [SOH][len] envelope + transmission via CC1101
      (the firmware prepends the length byte and streams the FIFO, BUG-37)
10. Waits for ACK/NACK (adaptive timeout)
11. On NACK or timeout: retransmit    ──→ max 5 retries
12. FILE_END on completing all fragments ──→ retransmission until FILE_ACK (max 5, BUG-22)
13. FILE_ACK is sent **after** the SHA-256 matches (BUG-38) — verification
    if the hash fails the file is discarded and the TX does not record success
14. Log to SQLite (sessions, transfer_logs, metrics)
```

### RX pipeline (inverse steps)

```
0. Waits for SESSION_OPEN (SYN) → SYN-ACK     (skipped with --skip-syn)
0b. Waits for FILE_META → schema validation → META-ACK (BUG-31)
    (duplicate METAs during the data phase are re-answered with META-ACK)
1. Reception of the physical packet via CC1101 (firmware: RX FIFO streaming;
   hardware CRC-16 — CRC/overflow/truncation failures are reported as
   frame loss, not as a fatal error)
2. Reading of the [SOH][len] envelope
3. Deinterleaving (depth=16)
4. RS decoding (syndromes → Berlekamp-Massey → Chien + Forney)
                                     ──→ if unrepairable: frame lost (ARQ retransmits)
5. CRC-16-CCITT verification of the repaired block
                                     ──→ if it fails: frame lost (ARQ retransmits)
6. ACK sent (block-ACK every 16 frames; re-ACK if the frame is a duplicate)
7. Staging to disk (`.part` + chunk map, keyed by seq-number offset; O(64 KiB) RAM — the in-memory buffer is bounded by the window)
8. FILE_END (or complete contiguous buffer, BUG-22) → FILE_ACK deferred until SHA-256
9. Reassembly of fragments (stream from the `.part`)
10. LZ4 decompression (streaming, with O(64 KiB) RAM)
11. SHA-256 computation and verification (exact 256-bit equality)
                                      ──→ on mismatch: file discarded (log "Error 0x05";
                                          the RX session ends up failed and FILE_ACK is withheld — BUG-38)
11b. HMAC-SHA256/64 verification (optional: only if there is an effective key and an `m` tag;
     misaligned configuration → operator warning, never silent)
12. Log to SQLite
```

---

## 🗄️ DATABASE AND PERSISTENCE

### Engine: SQLite 3 (WAL mode)

Three tables for full traceability of every transfer:

#### `sessions` table

| Column | Type | Description |
|---|---|---|
| session_id | TEXT PK | Random 64-bit (16 hex, `SESSION_ID_BYTES`) |
| peer_address | TEXT | Address of the peer node |
| started_at | REAL | Start timestamp |
| ended_at | REAL | Close timestamp (NULL while the session is open) |
| file_name | TEXT | File name |
| file_size | INTEGER | Size in bytes |
| file_hash | TEXT | SHA-256 of the original |
| status | TEXT | Actual values: `open` (creation), `transferring`, `completed`, `failed` (there is no cancelled state) |

#### `transfer_logs` table

| Column | Type | Description |
|---|---|---|
| log_id | INTEGER PK | Auto-incremental |
| session_id | TEXT FK | Reference to sessions |
| frame_seq | INTEGER | Sequence number |
| frame_type | TEXT | Frame type (FrameType name, e.g. "DATA") |
| direction | TEXT | TX or RX |
| timestamp | REAL | Event timestamp |
| notes | TEXT | Additional notes |

#### `metrics` table

| Column | Type | Description |
|---|---|---|
| session_id | TEXT PK | Session ID |
| frames_sent | INTEGER | Total frames sent |
| frames_acked | INTEGER | Acknowledged frames |
| frames_retransmitted | INTEGER | Retransmitted frames |
| nacks_sent | INTEGER | Gap-NACKs emitted by this node (RX) |
| nacks_received | INTEGER | Gap-NACKs received and served (TX) |
| frames_foreign_dropped | INTEGER | Frames from another session discarded |
| bytes_sent | INTEGER | Total bytes transmitted |
| bytes_payload | INTEGER | Useful bytes (payload) |
| start_time | REAL | Start timestamp |
| end_time | REAL | End timestamp |
| fer | REAL | Frame Error Rate |
| pdr | REAL | Packet Delivery Ratio |
| throughput_bps | REAL | Throughput in bps |
| latency_ms | REAL | Total latency in ms |
| rx_quality_frames | INTEGER | Frames with radio telemetry (0 = no data, loopback/old firmware) |
| lqi_avg | REAL | Mean LQI (0..127, lower = better) |
| lqi_max | INTEGER | Worst LQI of the transfer |
| rssi_avg_dbm | REAL | Mean RSSI in dBm |
| foff_avg_hz | REAL | Mean carrier offset (FREQEST × 1587 Hz) |

---

## ⚖️ REGULATORY FRAMEWORK

PTAC operates under Chilean telecommunications legislation:

| Regulation | Relevance to PTAC |
|---|---|
| **Law 18.168** — General Telecommunications Law | General framework. **Art. 36 is sanctionary** (reprimand / fine / revocation), **not** the encryption ban. |
| **Supreme Decree 523/2006** — Amateur Radio Regulations | Prohibits transmitting **encoded to conceal the meaning** between amateur stations. Applies in amateur/field mode, not automatically to the SRD laboratory. |
| **Exempt Resolution 1985/2017** — Short Range Devices | **Laboratory** regime: 0 dBm / 1 mW, 430–440 and/or 433.05–434.79 MHz, ≤10 mW, license-free. |

### "Authenticity without Concealment" paradigm

**Field / amateur radio** stance (DS 523/2006). In the **laboratory** PTAC operates as an SRD (RE 1985/2017); the amateur ban **is not automatically activated**. The clear-text design is maintained either way:

- ✅ **Plaintext** payload (readable by any receiver on the frequency)
- ✅ **SHA-256** to verify integrity (it does not conceal the content, it only verifies it)
- ✅ **Optional HMAC-SHA256/64** to authenticate the sender (it does not encrypt)
- ✅ **CRC-16** for corruption detection (it is not encryption)
- ❌ No AES, ChaCha20 or any application-layer encryption

---

## 📊 METRICS AND THROUGHPUT

### Effective throughput

| Metric | Value |
|---|---|
| Raw bitrate (air) | 250 kbps |
| Link efficiency (162 B payload / 243 B over the wire) | 66.7% |
| Current UART | **Binary @ 921600** (firmware 0.7.0); there is no more hex ASCII overhead |
| Lab RF throughput (2026-10-26) | **35–38 kbps of payload** on air (90.7–90.7–98.6 kbps effective with LZ4 2.6×; FER 1.2–1.4 %, PDR 98.5–98.7 %; SHA-256 OK) |
| Lab RF throughput (2026-09-23, historical) | **≈14–15 kbps** — air transfers with SHA-256 OK (20 KB ≈14.4; 200 KB ≈14.9), per-frame ACK |
| hex@115200 throughput (historical) | **~20-25 kbps** — **obsolete** estimate; replaced by the lab measurement |
| Estimated effective throughput (degraded channel) | **~10-20 kbps** (estimate) |

> The UART is no longer the bottleneck (firmware **0.7.0** binary @ 921600). The theoretical air ceiling is ~167 kbps of payload (66.7 % of 250 kbps). Measured in the laboratory: **35–38 kbps of payload** on 2026-10-26 (2044 chunks of 162 B in 71.08 s, FER 1.40 %, PDR 98.6 %; 57.9 kbps of raw airtime = 23 % of the channel) and 14–15 kbps on 2026-09-23 with per-frame ACK. The ~20–25 kbps figures **required hex @ 115200** and are obsolete. **Mind the metric:** `throughput_bps` divides original file bytes by time, so it includes the LZ4 gain (2.6× on that HTML: 90.7–90.7–98.6 kbps effective); to compare links, the payload figure is quoted. Systematic FER/PDR/range campaigns remain open.

### Estimated transmission time

| File size | LZ4 (30%) | Estimated time @ ≈35–38 kbps of payload (measured lab rate 2026-10-26; estimate) |
|---|---|---|
| 500 KB | 350 KB | ~1.3 minutes |
| 1 MB | 700 KB | ~2.5 minutes |
| 2 MB | 1.4 MB | ~5 minutes |
| 5 MB | 3.5 MB | ~12.5 minutes |
| 7.5 MB | 5.25 MB | ~18.8 minutes |

### Throughput comparison

| Technology | Effective throughput | PTAC is... |
|---|---|---|
| LoRa (SF12) | ~300 bps (it can send files, very slow) | ~124× faster (vs 35–38 kbps of payload measured in the lab) |
| LoRa (SF7) | **~5.5 kbps** (LoRa **does** send files at SF7) | ~6.8× faster (same measured baseline) |
| Meshtastic | ~1-3 kbps | **~12–37× faster** (same measured baseline) |

### Target quality metrics

| Metric | Laboratory | Field |
|---|---|---|
| Integrity (SHA-256) | **100% match or file discarded** | N/A at this stage (field = future) |
| Packet Delivery Ratio (PDR) | ≥ 98% | ≥ 95% |
| Frame Error Rate (FER) | ≤ 2% | ≤ 5% |
| Successful RS correction | 100% (≤31 errors) | ≥ 95% |

### RS coding gain (theoretical estimate, unmeasured)

On paper, the RS(240,178) code can provide on the order of **~6 dB** of coding gain (typical theoretical value for t=31 at moderate BER). **There is no measurement of this gain in PTAC**, so the following figures are theoretical projections, not demonstrated capabilities:
- Operate with ~4× less transmit power (**estimate**), **or**
- Increase range by ~2× (in free space, ~6 dB per doubling of distance; **estimate**), **or**
- Tolerate more interference while keeping the same BER (qualitative)

What was measured in the laboratory is the behavior of the whole pipeline (simulated FER and 35–38 kbps of payload throughput on air, 2026-10-26); the FER/PDR campaigns that would allow quantifying the real gain remain open.

---

## 🗓️ METHODOLOGY AND ROADMAP

### Hybrid methodology: Scrum + V-Model

| Framework | Purpose |
|---|---|
| **Scrum** | Sprint management, incremental deliveries, adaptation |
| **V-Model** | Verification and validation of each layer before integrating |

Each layer of the protocol is developed, unit-tested and validated **before** being integrated with the layer above, following the V-model.

### Roadmap (April – November 2026)

| Sprint | Period | Duration | Deliverable |
|---|---|---|---|
| **Sprint 0** | April (Wk 1-2) | 2 wk | Documentation, detailed design, environment setup |
| **Sprint 1** | April (Wk 3-5) | 3 wk | Python simulation of the protocol (RS, CRC, fragmentation, LoopbackRadio) |
| **Sprint 2** | May (Wk 6-8) | 3 wk | Pi Pico firmware for CC1101, SPI driver, physical frames |
| **Sprint 3** | May-Jun (Wk 9-11) | 3 wk | End-to-end integration Pi Zero 2W ↔ Pi Pico, first transfers |
| **Sprint 4** | June (Wk 12-14) | 3 wk | Formal validation (FER, PDR, throughput, latency) |
| **Sprint 5** | Aug–Nov 2026 | — | Lab validation ≤100 m, final documentation |

**Buffer:** 2 weeks distributed to absorb hardware contingencies.

### Development tools

| Tool | Category | Purpose |
|---|---|---|
| Python 3.x | Main language | PTAC stack on Pi Zero 2W |
| MicroPython | Firmware | CC1101 control on RP2040 |
| VS Code | Editor | Multi-language environment with extensions |
| Git + Gitea | Version control | Local offline repository |
| draw.io / PlantUML / Mermaid | UML modeling | Architecture diagrams |
| Pytest | Testing | Unit and integration tests |
| RTL-SDR | Instrumentation | RF spectrum inspection |
| Sigrok PulseView | Logic analyzer | SPI and RF frame verification |
| SQLite | Database | Embedded persistence |

---

## ⚠️ RISKS AND MITIGATIONS

| ID | Risk | Probability | Impact | Mitigation |
|---|---|---|---|---|
| R1 | The 7.5 MB limit is insufficient for high-resolution blueprints | Medium | High | Extend the sequence to 4 bytes in v2.0. In v1.0, split files into multiple transfers |
| R2 | Exposure of sensitive data due to lack of encryption (legal restriction) | High | Medium | **Optional** HMAC-SHA256/64 with an effective PSK (today: `--hmac-key` or `hmac_key` in YAML; mandatory in all modes only in v2.0). Document the legal restriction in the operator manual |
| R3 | Collisions if multiple nodes transmit simultaneously (TDD without coordination) | Medium | High | Implement LBT (Listen Before Talk) using the CC1101 RSSI. Evaluate CSMA/CA in v2.0 |
| R4 | RP2040 firmware as a single point of failure | Low | High | No mitigation implemented today (no watchdog or heartbeat in firmware 0.7.0); watchdog and UART keepalive remain future work |
| R5 | Amateur radio license (Aspirant CD3ILE) legally required | Medium | Critical | Document it in the deployment guide. Explore migration to 868 MHz (license-free in Chile) in v2.0 |

### Non-Risks

- **NR1 — Modularity:** The 4 layers are independent modules (decoupled by import convention) and the `CC1101RadioBase` ABC allows swapping the radio for loopback: isolated per-layer testing. The `tests/` suite (308 tests) confirms it.
- **NR2 — COTS components:** Raspberry Pi, RP2040 and CC1101 have extensive documentation, active communities and stable supply chains.
- **NR3 — Defense in depth:** CRC-16 (in-FEC) → RS(240,178) → CC1101 HW CRC (optional in the radio) → SHA-256 end-to-end. Even if one mechanism fails, the others protect.

---

## 🧪 TEST PLAN (4 LEVELS)

| Level | Type | What it tests | Tool |
|---|---|---|---|
| **Level 1** | Unit | CRC-16, RS(240,178), Interleaving, LZ4, SHA-256, ARQ, SessionManager | Pytest |
| **Level 2** | Integration | Full link pipeline, Selective-Repeat ARQ, FileTransfer pipeline | Pytest |
| **Level 3** | End-to-End | Full transmission with LoopbackRadio, error injection, SHA-256 verification, SQLite metrics | test_e2e.py |
| **Level 4** | Field (future) | Transmission with real hardware, range measurement, RTL-SDR inspection, ISM interference | RTL-SDR, logic analyzer |

### Smoke Test (10 points)

Quick health validation of the stack. **It is not a separate executable script**: the 10 points are covered as pytest tests inside `tests/test_ptac.py` (along with the rest of the suite):
1. Config — constants and enumerations
2. CRC-16 — computation and verification
3. Reed-Solomon — encoding/decoding
4. Interleaving — interleave/deinterleave
5. Link framing — full TX/RX pipeline
6. ARQ frames — serialization/deserialization
7. Flow control — fragmentation/reassembly
8. Session management — SQLite CRUD
9. LZ4 + SHA-256 — compression + integrity
10. LoopbackRadio — simulated transmission

### Simulated channel semantics (LoopbackRadio)

What exactly each test-harness parameter models (BUG-25 —
so as not to overstate the robustness validated in software):

| Parameter | Model | What it is NOT |
|---|---|---|
| `ber` | **Real BER**: each received bit is flipped with probability `ber`. Packet survival = `(1-ber)^(8·bytes)`. BER 1 % destroys ~100 % of 243 B packets | — |
| `error_rate` | **Per-packet corruption rate**: with probability `error_rate` *a single byte* (or a burst) of the packet is corrupted. `error_rate=0.01` equals BER ≈ 5×10⁻⁶, not BER 1 % | It is not BER |
| `burst_error_len` | Length of the contiguous corrupted burst when `error_rate` triggers | It does not model fading |
| `latency_ms` | Fixed one-way propagation delay | It does not model jitter |
| `half_duplex` | Shared medium (`SharedMedium`): each TX occupies the channel for its real airtime (`bytes·8 / 250 kbps`); overlapping TXs **collide and both are lost**; a node never hears itself | The default mode (queues/TCP) is full-duplex: DATA and ACKs *never* collide |

**Warning:** in the default mode (full-duplex), TX/ACK collisions and the
multi-node scenario (2 TX + 2 RX on the same frequency) are
invisible. Multi-node robustness claims must be validated with
`--half-duplex` or on hardware.

---

## 🔮 LIMITATIONS AND FUTURE WORK

### Known limitations (v1.0)

| Limitation | Impact |
|---|---|
| P2P topology only (2 nodes) | No mesh networks or multi-hop |
| Half-duplex TDD | No simultaneous bidirectional transmission |
| ~7.5 MB maximum per file | Large files require multiple transfers |
| Resumption after link drop | An interrupted transfer resumes from the last chunk (`.part` + chunk map, card #73); a permanent drop requires a new send attempt |
| No encryption (legal restriction) | The content is visible to any radio on the frequency |
| Requires an amateur radio license | Legal entry barrier in Chile |
| Single fixed channel | No frequency hopping or dynamic channel selection |
| Intra-codeword interleaving (BUG-39) | No real protection against long bursts today; requires multi-codeword interleaving (v2.0) |
| FILE_ACK vs SHA-256 (BUG-38) | **Fixed in the application path:** FILE_ACK is sent only if the hash matches; otherwise the file is discarded and the TX does not record success. The unit-level ARQ (`defer_file_ack=False`) still ACKs at the transport level. |
| RX timeout (BUG-36) | **Fixed:** `--timeout` bounds the whole session (handshake + data phase). The DATA phase no-progress budget is derived from the remaining deadline when FILE_META is received (before: a fixed 500 s even when `--timeout 300` was configured). |
| Lab throughput | **35–38 kbps of payload** (log 2026-10-26; 90.7–90.7–98.6 kbps effective with LZ4 2.6×). Historical 14–15 kbps (2026-09-23). Hex ~20–25 kbps obsolete. Bottleneck: airtime/TDD. |
| Scope of this stage | **Lab ≤100 m at 0 dBm.** Several km LOS and a field SENAPRED radio are future work. |

### Future work

- **Done (v0.6):** Graphical interface (Tkinter, `ptac/gui.py`) and TUI (`ptac/tui.py`) for operators — already implemented, with live progress
- **v1.5:** LBT (Listen Before Talk) to avoid collisions
- **v2.0:** 4-byte sequence → limit of ~490 GB per file
- **v2.0:** Mandatory HMAC-SHA256/64 in all modes
- **v2.0:** 2-3 hop mesh topology (store-and-forward)
- **v2.0:** Frequency hopping for robustness against interference
- **v2.0:** Migration to the 868 MHz band (no license requirement in Chile)
- **v2.0:** CC1101 hardware convolutional FEC as an additional layer
- **v2.0:** Multi-codeword interleaving for real burst protection (BUG-39) — **D=4 feasibility analysis documented** in [`docs/protocol/future_multicodeword_interleaving.md`](docs/protocol/future_multicodeword_interleaving.md): cheap in CPU/RAM, but with an adverse failure mode under severe fading (1 lost packet corrupts all 4 codewords of the block); deferred until the channel error profile is measured
- **Done (firmware 0.7.0):** Binary UART @ 921600 (no hex). Lab RF measured 35–38 kbps of payload (2026-10-26; 14–15 kbps on 2026-09-23); FER/PDR/range campaigns remain
- **Future:** Broadcast support (1 TX → multiple simultaneous RXs)
- **Future:** Controlled-loss compression for images
- **Future:** "Low battery" mode with reduced power and speed

---

## 📁 PROJECT STRUCTURE

The project repository contains the Python stack (`ptac/`), the firmware (`firmware/`), the CLI entry point (`main.py`), the tests (`tests/`), tools (`tools/`) and the documentation (`docs/`):

### `ptac/` — Python stack on the Pi Zero 2W

The 4-layer protocol implemented as independent libraries. It contains the configuration modules, physical layer (radio), link layer (Reed-Solomon, CRC, interleaving), transport layer (ARQ, flow control), application layer (LZ4, SHA-256, metadata) and persistence (SQLite).

### `firmware/` — RP2040 firmware in MicroPython

Low-level code that runs on the Raspberry Pi Pico (MicroPython, **0.7.0**). It controls the CC1101 via SPI at 8 MHz —including streaming the 64 B FIFOs for packets up to 255 B (BUG-37)— and exposes a **binary UART protocol at 921600 8N1**. It includes the complete CC1101 SPI driver and the entry point with the command protocol (0x01–0x0E plus CMD_RX = 0x13).

### `tests/` — Automated tests

Unit, integration and end-to-end tests using Pytest (308 tests in `tests/test_ptac.py`, `test_firmware_framing.py`, `test_firmware_streaming.py`, `test_gui.py`, `test_rx_quality.py`, `test_telemetry.py`, `test_ui_progress.py`; the 9-scenario E2E suite is `tests/test_e2e.py`).

### `main.py` — CLI and front-ends

Entry point with **7 subcommands** (`send`, `identify`, `receive`, `status`, `config`, `test`, `info`) and ~50 command-line flags (including `--skip-syn`, `--hmac-key`, `--no-size-limit`, `--reply-guard-ms`, `--half-duplex`, telemetry…). With no subcommands it launches the **GUI** (Tkinter, `ptac/gui.py`) and with `--tui` the **TUI** (`ptac/tui.py`); both are already implemented. `identify` sends identification in **Morse/CW** (CMD_MORSE = 0x0A in the firmware) and `send --identify` prepends it to the transfer.

### `tools/` and telemetry

`ptac/app/telemetry.py` writes live telemetry in **JSONL** (`ptac_telemetry.jsonl`, samples every `--telemetry-interval-ms`, default 250 ms) and `tools/telemetry_analyze.py` analyzes it (HTML/CSV report). There are also laboratory utilities: `fer_byte_errors.py` (FER simulation of the link pipeline), `freq_calibrate.py`, `rf_probe.py`, `host_latency.py`, `gdo_wiring_probe.py`.

### `docs/` — Engineering technical documentation

Modular and standardized structure of technical specifications:

| Directory / Document | Contents |
|---|---|
| [`docs/README.md`](docs/README.md) | Documentation center and master index. |
| [`docs/architecture/`](docs/architecture/) | 4-layer architecture, Kruchten 4+1 Views, ATAM evaluation and vector diagrams. |
| [`docs/protocol/`](docs/protocol/) | Detailed specifications of the Physical, Link (RS/CRC/Interleaving), Transport (ARQ) and Application (LZ4/SHA-256) layers. |
| [`docs/hardware/`](docs/hardware/) | Bill of materials (BOM < $60 USD), SPI/UART wiring schematics and RP2040 firmware guide. |
| [`docs/engineering/`](docs/engineering/) | Chilean regulatory framework (Law 18.168 Art. 36 = penalties; DS 523 = amateur ban; RE 1985 = lab SRD), tests and benchmarks. |

---

## 📚 MAIN REFERENCES

### Chilean regulations
- Law No. 18.168 — General Telecommunications Law (1982)
- Decree No. 523/2006 — Amateur Radio Service Regulations (SUBTEL)
- Exempt Resolution No. 1985/2017 — Short Range Devices (SUBTEL)

### Technical datasheets
- Texas Instruments — CC1101 Low-Power Sub-1 GHz RF Transceiver (SWRS061H)
- Raspberry Pi Foundation — RP2040 Datasheet

### Algorithms and protocols
- Lin & Costello — Error Control Coding (2nd ed., 2004) — Reed-Solomon fundamentals
- RFC 2104 — HMAC: Keyed-Hashing for Message Authentication
- FIPS PUB 180-4 — Secure Hash Standard (SHA-256)
- NASA/CCSDS 131.0-B-3 — TM Synchronization and Channel Coding (Reed-Solomon)
- AX.25 Link Access Protocol for Amateur Packet Radio (v2.2)
- APRS Protocol Specification (Bob Bruninga, WB4APR)

### Reference libraries
- radiolib — C++ library for wireless modules (CC1101 support)
- reedsolo — Reed-Solomon FEC in Python (pip)
- lz4 — Python bindings for LZ4 compression (pip)

---

## 🧭 GLOSSARY

| Term | Definition |
|---|---|
| **ACK** | Acknowledgment — reception confirmation |
| **ARQ** | Automatic Repeat Request — automatic retransmission request |
| **BER** | Bit Error Rate — bit error rate |
| **CC1101** | Sub-GHz RF transceiver from Texas Instruments |
| **CRC** | Cyclic Redundancy Check — integrity verification by cyclic redundancy |
| **EWMA** | Exponentially Weighted Moving Average — moving average with exponential weight |
| **FEC** | Forward Error Correction — forward error correction |
| **FER** | Frame Error Rate — frame error rate |
| **GFSK** | Gaussian Frequency Shift Keying — Gaussian frequency shift keying modulation |
| **HMAC** | Hash-based Message Authentication Code — hash-based authentication code |
| **ISM** | Industrial, Scientific and Medical — license-free frequency band |
| **LBT** | Listen Before Talk — listen before transmitting |
| **LOS** | Line of Sight — line of sight |
| **LZ4** | High-speed lossless compression algorithm |
| **NACK** | Negative Acknowledgment — negative confirmation (requests retransmission) |
| **P2P** | Peer-to-Peer — direct communication between peers without central infrastructure |
| **PDR** | Packet Delivery Ratio — packet delivery ratio |
| **RS** | Reed-Solomon — error-correcting code |
| **SHA-256** | Secure Hash Algorithm of 256 bits |
| **SPI** | Serial Peripheral Interface — serial communication bus |
| **SUBTEL** | Undersecretariat of Telecommunications of Chile |
| **SYN** | Synchronization — session start packet |
| **TDD** | Time Division Duplex — time division duplex |
| **UART** | Universal Asynchronous Receiver-Transmitter |

---

## 📌 ERROR CODES

The values exist only as the **`ErrorCode`** enum in `ptac/config.py` (specification definition): **they are never transmitted over the air nor raised as exceptions**. The "Error 0x0X" strings that appear in the logs are log text, not over-the-wire codes.

| Code | Enum member | Description (specification) |
|---|---|---|
| 0x00 | SUCCESS | Success |
| 0x02 | TIMEOUT_END_ACK | END-ACK timeout |
| 0x03 | MAX_RETRANSMISSIONS | Maximum retransmissions reached |
| 0x05 | SHA256_MISMATCH | SHA-256 does not match (appears as a log string; the file is discarded) |
| 0x06 | HMAC_INVALID | Invalid HMAC (appears as a log string; the file is discarded) |
| 0xFF | UNKNOWN | Unknown error |

The enum also defines four members with no real use (`TIMEOUT_SYN_ACK`, `RS_IRREPARABLE`, `SESSION_ABORTED`, `BUFFER_FULL`): they are neither emitted nor processed, and `BUFFER_FULL` is never raised. An unrepairable Reed-Solomon frame is treated as **frame loss** (recovered by the RTO or the gap-NACK), never as an "unrepairable NACK".

---

> **This document is intended to be the single source of truth about PTAC for any AI assistant working on the codebase.**
