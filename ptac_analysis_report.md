# 🔍 Complete PTAC Analysis — Code vs Specification

> **Historical snapshot (May/June 2026).** This document describes the state of the code on that date. Its "non-functional hardware" conclusions and the register values it cites correspond to that snapshot, not to the current code. Several findings (CRC outside the FEC, RS(255,193) as the wire code, truncated SHA-256, hex UART @ 115200 / firmware v0.2.0) have been fixed.
>
> **Current state (2026-10-27, firmware 0.7.0):**
>
> | Topic | Current value | Evidence |
> |---|---|---|
> | Frequency | `FREQ2/1/0 = 0x10/0xB1/0x4D` → 433.95 MHz | `firmware/cc1101_spi.py:212-214` |
> | Modulation | `MDMCFG2 = 0x13` → 2-GFSK, 30/32 sync | `firmware/cc1101_spi.py:217` |
> | Packet | `PKTCTRL0 = 0x05` → variable length + `CRC_EN=1` | `firmware/cc1101_spi.py:207` |
> | RX state | `PKTCTRL1 = 0x04` → `APPEND_STATUS=1`, `CRC_AUTOFLUSH=0` | `firmware/cc1101_spi.py:206` |
> | Radio CRC | Informative: bad CRC → `ST_CRCFAIL` → RS; it is **not** discarded before the FEC | `firmware/main.py:432-439`, `ptac/radio/cc1101.py:658-668` |
> | RX order | deinterleave → RS(240,178) → CRC-16-CCITT | `ptac/link/codec.py:356-388` |
> | UART / firmware | Binary @ 921600, firmware 0.7.0 | `firmware/main.py:61` |
>
> **Operating rule:** do not enable `PKTCTRL1` bit 3 (`0x0C`): it reintroduces the CRC discard before Reed-Solomon.

> **Analysis performed**: 30 May 2026  
> **Files analyzed**: 19 source files, 2 test files, firmware, YAML  
> **Reference**: [PTAC.md](file:///home/brnomt/Desktop/PTAC/PTAC.md)

---

## 📊 Executive Summary

| Category | Status |
|---|---|
| **Project structure** | ✅ Complete — 4 layers + firmware + tests + sessions |
| **Config vs spec compliance** | ✅ ~95% — correct parameters, 3 extra FrameTypes |
| **Simulation (LoopbackRadio)** | ⚠️ Functional with reservations — bugs in transport/link |
| **Real hardware** | 🔴 NOT functional — critical bugs in firmware |
| **Total bugs** | **23+**: 8 critical, 8 moderate, 7+ minor |

---

## 🔴 CRITICAL BUGS (8)

### C1 — Wrong frequency registers in firmware
**File**: [cc1101_spi.py](file:///home/brnomt/Desktop/PTAC/firmware/cc1101_spi.py)

> [!CAUTION]
> The FREQ registers set **~432.98 MHz instead of 433.95 MHz** — error of ~1 MHz.

> **Current state (0.7.0): fixed.** `FREQ2/1/0 = 0x10/0xB1/0x4D` → 433.95 MHz (`firmware/cc1101_spi.py:212-214`). The block below is the historical finding.

```
Code in May/June 2026:  FREQ2=0x10, FREQ1=0xA7, FREQ0=0x62  → 432.98 MHz
Correct:                FREQ2=0x10, FREQ1=0xB1, FREQ0=0x4D  → 433.95 MHz

Calculation: FREQ = (433,950,000 × 65,536) / 26,000,000 = 1,093,965 = 0x10B14D
```

---

### C2 — GFSK modulation (2-level) instead of 4-FSK
**File**: [cc1101_spi.py](file:///home/brnomt/Desktop/PTAC/firmware/cc1101_spi.py)

> [!CAUTION]
> `MDMCFG2 = 0x13` → MOD_FORMAT = 001 = **GFSK (2-level)**, not 4-FSK. 4-FSK requires MOD_FORMAT = 100.

> **Current state (0.7.0): not a defect.** The CC1101 does support 2-level GFSK (in addition to 2-FSK, 4-FSK, ASK/OOK and MSK). The current spec calls for 2-GFSK and `MDMCFG2 = 0x13` (GFSK, 30/32 sync bits) is the correct configuration (`firmware/cc1101_spi.py:217`). The historical note that the CC1101 "does not support 2-GFSK" is incorrect.

```diff
# Historical finding (May/June 2026), discarded: the current spec uses 2-GFSK.
-MDMCFG2 = 0x13
+MDMCFG2 = 0x43
```

> [!NOTE]
> Do not confuse the CC1101 hardware FEC (`MDMCFG1` bit 7, disabled) with Reed-Solomon. PTAC uses RS(240,178) in software at the link layer; the radio's built-in FEC does not participate.

---

### C3 — Hardware CRC and packet mode
**File**: [cc1101_spi.py](file:///home/brnomt/Desktop/PTAC/firmware/cc1101_spi.py)

> **Current state (0.7.0): fixed and extended.**
>
> `PKTCTRL0 = 0x05` (`firmware/cc1101_spi.py:207`):
> - bits 1:0 = `01` → **variable length mode** (the current wire format is variable, with a length byte)
> - bit 2 = `1` → **CRC_EN enabled**
>
> `PKTCTRL1 = 0x04` (`firmware/cc1101_spi.py:206`):
> - bit 2 = `1` → **APPEND_STATUS** (adds `[RSSI][LQI | CRC_OK<<7]`)
> - bit 3 = `0` → **CRC_AUTOFLUSH disabled**: the CC1101 does **not** flush the FIFO when the CRC fails; it delivers the demodulated payload with `CRC_OK=0`.
>
> The radio CRC is **informative, not a gate**. A packet with a bad CRC is answered as `ST_CRCFAIL | ST_QUALITY` with its bytes (`firmware/main.py:432-439`), the host accepts it (`ptac/radio/cc1101.py:658-668`) and passes it to Reed-Solomon. The protocol's CRC-16-CCITT travels **inside** the RS block and is validated **after** the correction (`ptac/link/codec.py:356-388`).
>
> ⚠️ **Do not set `PKTCTRL1 = 0x0C`**: it would enable `CRC_AUTOFLUSH` and discard in hardware exactly the packets the FEC must rescue.
>
> Historical finding (May/June 2026): the firmware at that time had `PKTCTRL0 = 0x01` (variable length, **without** CRC). This report's recommendation (`0x04`, fixed length) was also incorrect for the current wire format; the correct one is `0x05`.

---

### C4 — Status register reads send command strobes
**File**: [cc1101_spi.py](file:///home/brnomt/Desktop/PTAC/firmware/cc1101_spi.py)

> [!CAUTION]
> The status registers (0x30–0x3D) require the **burst bit (0x40)** to distinguish them from command strobes. The code uses `addr | 0x80` (read bit only), which sends a **strobe** instead of reading the register.

**Impact**:
- `verify_chip()` → sends SRES (reset!) instead of reading PARTNUM
- `get_marcstate()` → sends STX strobe instead of reading MARCSTATE
- `get_rssi()` → sends SRX instead of reading RSSI
- `receive()` → sends SFRX instead of reading RXBYTES

```diff
 # To read status registers, read+burst is required: addr | 0xC0
-partnum = self._spi_write(CC1101_PARTNUM | 0x80)
+partnum = self._spi_read_status(CC1101_PARTNUM)  # Use 0xC0 instead of 0x80
```

---

### C5 — Retry counter is always reset to 0 → infinite retries
**File**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

> [!CAUTION]
> `_transmit_frame()` always sets `retries=0` in `_outstanding`. When a frame is retransmitted, the counter is reset instead of incremented, so `max_retries=5` is **never reached**.

```python
# CURRENT (WRONG):
async def _transmit_frame(self, frame):
    ...
    self._outstanding[frame.seq] = (frame, 0, time.monotonic())  # ← ALWAYS 0

# In _retransmit_expired:
    await self._transmit_frame(frame)  # ← resets retries to 0
```

```diff
 # FIX: Increment retries on retransmission
-await self._transmit_frame(frame)
+self._outstanding[frame.seq] = (frame, retries + 1, time.monotonic())
+await self._radio_send(frame.to_bytes())
```

---

### C6 — EWMA uses α for both SRTT and RTTVAR (should use β for RTTVAR)
**File**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

> [!CAUTION]
> The spec says RTTVAR uses β (RFC 6298: β=0.25), but the code uses `α=0.125` for both.

```python
# CURRENT (WRONG):
self._rtt_dev += self._rtt_alpha * (abs(delta) - self._rtt_dev)  # ← uses alpha
```

```diff
-self._rtt_dev += self._rtt_alpha * (abs(delta) - self._rtt_dev)
+self._rtt_dev += self._rtt_beta * (abs(delta) - self._rtt_dev)  # β = 0.25
```

---

### C7 — `rstrip(b'\x00')` in decode corrupts binary files
**File**: [codec.py](file:///home/brnomt/Desktop/PTAC/ptac/link/codec.py)

> [!CAUTION]
> `decode_from_rx()` calls `clean_payload.rstrip(b"\x00")`, which **removes legitimate NULL bytes** at the end of binary files. A PDF, image or executable ending in 0x00 will be corrupted.

```diff
-clean_payload = clean_payload.rstrip(b"\x00")
+# The real size must be communicated via metadata, not via stripping
+# clean_payload keeps its full length
```

---

### C8 — Interleaver stores padded length instead of original length
**File**: [codec.py](file:///home/brnomt/Desktop/PTAC/ptac/link/codec.py)

> [!CAUTION]
> The interleaver's 2-byte header stores `len(data)` **after** padding. On deinterleave, `original_len` is the padded size, not the original → padding bytes remain.

```diff
 def interleave(self, data: bytes) -> bytes:
+    original_len = len(data)           # Capture BEFORE padding
     data = self._pad(data, self.depth)
     ...
-    return struct.pack(">H", len(data)) + bytes(out)  # Stores padded size
+    return struct.pack(">H", original_len) + bytes(out)  # Stores original
```

---

## 🟠 MODERATE BUGS (8)

### M1 — Double retransmission in `_ack_listener`
**File**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

`_retransmit_expired()` is called twice on timeout: once in the `except` and once unconditionally afterwards. Causes duplicate retransmissions.

---

### M2 — Infinite receiver loop if the sender dies
**File**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

`receive()` does `continue` on timeout with no upper limit → infinite loop if the link is lost.

---

### M3 — Receiver accepts any seq# without a bounded window
**File**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

There is no validation that the received seq# falls within `[recv_expected, recv_expected + window_size)`. Any seq# is accepted and buffered.

---

### M4 — Sender never sends FILE_END; receiver waits for it
**File**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

`send()` only sends DATA frames. `receive()` waits for FILE_END to finish. They are **mutually incompatible** — the receiver hangs waiting. It is assumed that the orchestrator (main.py) handles this separately.

---

### M5 — No NACK handling
**File**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

The spec defines NACK (0x03) as "request immediate retransmission". The receiver never sends NACKs and the sender does not process them in `_ack_listener`.

---

### M6 — No session state machine in transport
**File**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

Spec requires: `IDLE → SYN_SENT → SYNCED → TX_DATA → TX_END → WAIT_ACK → COMPLETED/FAILED`. There is no SessionState enum or state tracking in the transport layer. The logic is partially in main.py but not modularised.

---

### M7 — SQL injection in `update_session()`
**File**: [manager.py](file:///home/brnomt/Desktop/PTAC/ptac/sessions/manager.py)

```python
set_clause = ", ".join(f"{k} = ?" for k in kwargs)
# ← Column names interpolated directly into SQL
```

Column names come from `**kwargs` without whitelist validation.

---

### M8 — Silent exception swallow in `send_file()`
**File**: [file_transfer.py](file:///home/brnomt/Desktop/PTAC/ptac/app/file_transfer.py)

```python
try:
    await arq.send(chunks, session_id="")
except Exception:
    pass  # ALL errors silently swallowed
```

---

## 🟡 MINOR BUGS (7+)

| # | Bug | File | Impact |
|---|---|---|---|
| m1 | No `sleep_us()` between CS low and first SPI byte | firmware/cc1101_spi.py | SPI communication failures |
| m2 | RXBYTES overflow bit not masked (bit 7) | firmware/cc1101_spi.py | FIFO over-read |
| m3 | `from_bytes` min length check `< 7` should be `< 8` | ptac/link/codec.py | Off-by-one |
| m4 | `encode_for_tx` mutates `self.payload` (design smell) | ptac/link/codec.py | Confusing, error-prone |
| m5 | `asyncio.Lock()` created in `__init__` before the event loop | ptac/radio/cc1101.py | RuntimeError on Python 3.10+ |
| m6 | LoopbackRadio allows packets > 255 bytes (max=260) | ptac/radio/loopback.py | Hides padding bugs |
| m7 | No RESET/WAKE commands in PicoCC1101Radio | ptac/radio/cc1101.py | Spec gap |

---

## ✅ Specification Compliance

### Configuration — 20/20 parameters ✅

| Parameter | Spec | Code | ✓ |
|---|---|---|---|
| RS(n,k) | (255,193) | (255,193) | ✅ |
| RS 2t / t | 62 / 31 | 62 / 31 | ✅ |
| CRC Poly | 0x1021 | 0x1021 | ✅ |
| CRC Init | 0xFFFF | 0xFFFF | ✅ |
| Interleave Depth | 16 | 16 | ✅ |
| Sync Word | 0xD391 | 0xD391 | ✅ |
| Frequency | 433.95 MHz | 433.95 | ✅ |
| Modulation | 2-GFSK | 2-GFSK | ✅ |
| Data Rate | 250 kbps | 250 | ✅ |
| Channel BW | ≈542 kHz (`MDMCFG4=0x2D`) | ≈542 | ✅ |
| TX Power | 0 dBm | 0 | ✅ |
| Packet Length | 255 bytes | 255 | ✅ |
| UART Baud | 115200 | 115200 | ✅ |
| Window Size | 8 | 8 | ✅ |
| Max Retries | 5 | 5 | ✅ |
| SYN Timeout | 2000 ms | 2000 | ✅ |
| EWMA α | 0.125 | 0.125 | ✅ |
| LZ4 Block Size | 64 KB | 65536 | ✅ |
| Max File Size | ~7.5 MB | 7,864,320 | ✅ |
| HMAC Tag Len | 8 bytes | 8 | ✅ |

### Frame Types — 8/8 + 3 extras

| FrameType | Spec | Code | ✓ |
|---|---|---|---|
| DATA | 0x01 | 0x01 | ✅ |
| ACK | 0x02 | 0x02 | ✅ |
| NACK | 0x03 | 0x03 | ✅ |
| SESSION_OPEN | 0x10 | 0x10 | ✅ |
| FILE_META | 0x20 | 0x20 | ✅ |
| FILE_DATA | 0x21 | 0x21 | ✅ |
| FILE_END | 0x22 | 0x22 | ✅ |
| ABORT | 0xFF | 0xFF | ✅ |
| SESSION_CLOSE | — | 0x11 | ⚠️ Extra |
| FILE_ACK | — | 0x23 | ⚠️ Extra |
| HEARTBEAT | — | 0x30 | ⚠️ Extra |

### Error Codes — 10/10 ✅

All error codes (0x00–0x08, 0xFF) match exactly.

---

### Core Algorithms

| Algorithm | Implementation | Correct |
|---|---|---|
| CRC-16-CCITT | Bitwise, poly=0x1021, init=0xFFFF | ✅ Standard-compliant |
| Reed-Solomon | `reedsolo.RSCodec(62)` → RS(255,193) | ✅ Correct |
| Interleaving | Matrix transposition (rows×cols) | ✅ Mathematically correct |
| LZ4 | `lz4.frame.compress(block_linked=True, 64KB, content_checksum=True)` | ✅ |
| SHA-256 | `hashlib.sha256()` over the original | ✅ Before compressing |
| HMAC-SHA256/64 | `hmac.new(key, data, sha256).digest()[:8]` | ✅ Truncation to 64 bits |
| EWMA | SRTT + 4×RTTVAR | ✅ Correct formula (but β bug) |

### TX/RX Pipeline

| # | TX step | ✓ | # | RX step | ✓ |
|---|---|---|---|---|---|
| 1 | Select file | ✅ | 1 | Receive over radio | ✅ |
| 2 | Validate ≤ 7.5 MB | ✅ | 2 | CRC-16 verify | ✅ |
| 3 | Compress LZ4 | ✅ | 3 | Deinterleave | ✅ |
| 4 | SHA-256 original | ✅ | 4 | RS decode | ✅ |
| 5 | FileMetadata JSON | ✅ | 5 | ACK/NACK | ⚠️ |
| 6 | Fragment ≤193B | ✅ | 6 | Buffer + seq | ✅ |
| 7 | SESSION_OPEN | ✅ | 7 | Reassemble | ✅ |
| 8 | RS+IL+CRC+TX | ✅ | 8 | Decompress LZ4 | ✅ |
| 9 | Wait ACK/NACK | ⚠️ | 9 | SHA-256 verify | ✅ |
| 10 | Retransmit | ⚠️ | 10 | FILE_ACK | ✅ |
| 11 | FILE_END | ✅ | 11 | SQLite log | ✅ |
| 12-14 | Verify+ACK+Log | ✅ | | | |

### SQLite — 3/3 tables ✅

All tables (sessions, transfer_logs, metrics) with the spec's columns. WAL mode enabled. Foreign keys enabled.

### Tests — 10/10 Smoke Tests ✅

The 10 smoke test points are covered by `test_ptac.py` with 45 test functions.

---

## 🔬 Firmware: CC1101 Register Table

| Register | Current value (0.7.0) | Status | Note |
|---|---|---|---|
| FREQ2/1/0 | `0x10/0xB1/0x4D` → 433.95 MHz | ✅ | C1 fixed |
| MDMCFG2 | `0x13` → 2-GFSK, 30/32 sync | ✅ | Matches the spec |
| PKTCTRL0 | `0x05` → variable length + `CRC_EN=1` | ✅ | C3 fixed |
| PKTCTRL1 | `0x04` → `APPEND_STATUS=1`, `CRC_AUTOFLUSH=0` | ✅ | The radio CRC does not discard |
| PKTLEN | `0xFF` | ✅ | — |
| SYNC1/0 | `0xD391` | ✅ | — |
| MDMCFG4/3 | `0x2D/0x3B` → 250 kbps | ✅ | — |
| DEVIATN | `0x62` → ±127 kHz | ✅ | `(8+2)·2⁶·fxtal/2¹⁷ ≈ 126,95 kHz` (SWRS061) |
| Status regs | Read+Burst (`0xC0`) | ✅ | C4 fixed |

### CRC path on reception (current)

```
CC1101: CRC-16 OTA → CRC_OK in the LQI byte (informative, does not discard)
   └─ firmware: bad CRC → CRCError(payload) → ST_CRCFAIL | ST_QUALITY
        └─ host: accepts the payload → deinterleave → RS(240,178) → CRC-16-CCITT
             └─ if RS/CRC-16 fail: loss → ARQ retransmits
```

There are **two different CRCs**: the CC1101's CRC-16 (hardware, OTA, telemetry only) and the protocol's CRC-16-CCITT (`0x1021`/`0xFFFF`, software, inside the RS block). Only the second decides whether the Reed-Solomon correction was valid.

**Pre-FEC limits that do exist** (they are not the CRC): RX FIFO overflow, truncated packet and a corrupted CC1101 length byte. In those cases bytes were lost or the codeword boundary is unknown, so RS cannot recover them; the ARQ covers them (`firmware/cc1101_spi.py:795,837`, `ptac/link/codec.py:370-380`).

---

## 🏗️ Is the Protocol Functional?

### In Simulation (LoopbackRadio)

| Aspect | Status | Notes |
|---|---|---|
| LZ4 compression | ✅ | Correct round-trip |
| SHA-256 integrity | ✅ | Correct verification |
| RS encode/decode | ✅ | Up to 31 errors corrected |
| Interleaving | ⚠️ | Bug C8 in the length header |
| CRC-16 | ✅ | Correct detection |
| ARQ | ⚠️ | Infinite retries (C5), no NACK (M5) |
| File transfer | ⚠️ | Works for simple files, bugs in edge cases |
| SQLite logging | ✅ | Correct CRUD |

> [!IMPORTANT]
> **Simulation verdict**: The protocol transfers files successfully under ideal conditions (clean channel, exact chunks), but it has bugs that show up under adverse conditions (errors, short last chunk, binary files with trailing nulls).

### On Real Hardware

| Aspect | Status | Blocker |
|---|---|---|
| CC1101 radio | 🔴 | C1 (freq), C2 (mod), C3 (CRC/mode), C4 (status regs) |
| SPI communication | 🔴 | C4 (status reads = strobes) |
| FIFO management | ⚠️ | No overflow handling for > 64 bytes |
| UART protocol | ✅ | 9 commands implemented |

> [!CAUTION]
> **Hardware verdict (historical)**: The firmware has **4 critical bugs** that prevent any real RF communication. The CC1101 is not correctly configured in frequency, modulation, nor packet mode.

> **Current state (0.7.0):** this verdict no longer applies. C1–C4 are fixed and the RF link has transferred complete files verified with SHA-256.

---

## 🎯 Prioritized Correction Plan

> **Note (2026-10-27):** historical plan. In firmware 0.7.0, C1–C4 (frequency, modulation, `PKTCTRL0/PKTCTRL1`, status reads) are fixed; see the current register table above.

```mermaid
graph TD
    subgraph "🔴 Firmware (Day 1)"
        F1["C1: Fix FREQ registers"] 
        F2["C2: Fix MDMCFG2 → 4-FSK"]
        F3["C3: Fix PKTCTRL0 → Fixed+CRC"]
        F4["C4: Fix status reg reads (|0xC0)"]
    end
    subgraph "🔴 Transport (Day 2)"
        T1["C5: Fix retry counter"]
        T2["C6: Add β for RTTVAR"]
        T3["M1: Fix double retransmit"]
        T4["M2: Add receive timeout limit"]
        T5["M5: Implement NACK handling"]
    end
    subgraph "🔴 Link (Day 2)"
        L1["C7: Remove rstrip null"]
        L2["C8: Fix interleaver length header"]
    end
    subgraph "🟠 Integration (Day 3)"
        I1["M6: Session state machine"]
        I2["M7: SQL injection fix"]
        I3["M8: Fix exception handling"]
        I4["Add FIFO management"]
    end
    F1 --> F2 --> F3 --> F4
    T1 --> T2 --> T3
    L1 --> L2
    F4 --> I4
    T3 --> I1
```

| # | Bug | Effort | Impact |
|---|---|---|---|
| 1 | C1 — FREQ registers | 5 min | 🔴 Radio does not tune |
| 2 | C2 — MDMCFG2 modulation | 5 min | 🔴 Wrong modulation |
| 3 | C3 — PKTCTRL0 CRC+mode | 5 min | 🔴 No HW CRC + wrong mode |
| 4 | C4 — Status reg reads | 30 min | 🔴 SPI does not read correctly |
| 5 | C5 — Retry counter | 15 min | 🔴 Infinite retries |
| 6 | C6 — EWMA β | 10 min | 🔴 Timeout adapts badly |
| 7 | C7 — rstrip null | 5 min | 🔴 Corrupts binaries |
| 8 | C8 — Interleaver length | 15 min | 🔴 Incorrect deinterleave |
| 9 | M1 — Double retransmit | 10 min | 🟠 Bandwidth waste |
| 10 | M2 — Infinite receive | 15 min | 🟠 Receiver hang |
| 11 | M5 — NACK handling | 1-2 hrs | 🟠 Reactive retransmission |
| 12 | M6 — State machine | 2-3 hrs | 🟠 Traceability |
| 13 | M7 — SQL injection | 15 min | 🟠 Security |
| 14 | FIFO management | 3-4 hrs | 🟠 Packets > 64B on HW |

---

## 💡 Project Strengths

Despite the bugs, PTAC has a solid architectural base:

- ✅ **Modular architecture**: 4 well-separated layers with clean abstractions
- ✅ **20/20 config parameters** correct with respect to the spec
- ✅ **Correct core algorithms**: RS, CRC-16, LZ4, SHA-256, HMAC all correctly implemented
- ✅ **10/10 smoke tests** covered with 45 functions
- ✅ **Well-designed SQLite**: 3 tables, WAL mode, foreign keys, indexes
- ✅ **Elegant LoopbackRadio**: Design with asyncio.Queue pairs, error injection, latency simulation
- ✅ **Rich UI**: Dashboard with `rich` library, progress bars, link quality, metrics
- ✅ **Cross-platform**: Auto-detection of the serial port, per-OS fallbacks
- ✅ **HMAC-SHA256/64**: Complies with Law 18.168 (authenticity without encryption)
- ✅ **Complete TX pipeline**: All 14 spec steps implemented end-to-end

> [!TIP]
> The critical firmware bugs (C1-C4) are register fixes — **5-30 minutes** each. The transport bugs (C5-C6) are also targeted fixes. The project is closer to working than it looks.
