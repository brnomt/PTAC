# 📦 Transport Layer & ARQ Specification (Layer 3)

The Transport Layer manages end-to-end file fragmentation, flow control, sequence numbering, and reliable delivery via Selective-Repeat Automatic Repeat Request (ARQ).

---

## 🔄 Selective-Repeat ARQ Parameters

| Parameter | Value | Description |
|---|---|---|
| **Window Size ($W$)** | 8 frames | Number of outstanding unacknowledged frames in flight. |
| **Max Retransmissions** | 5 attempts | Maximum retransmit attempts per frame before session abort. |
| **Sequence Space** | 16-bit ($0 - 65535$) | Sequence numbers; wraparound guarded up to $\sim 7.5$ MB files. |
| **Payload Chunk Size** | $\le 138$ bytes | Derived from: $178\text{ B (RS Data)} - 2\text{ B (CRC)} - 6\text{ B (ARQ Header)} - 32\text{ B (UUID)}$. |
| **Timeout Policy** | Dynamic EWMA | Exponentially Weighted Moving Average RTO estimation. |

---

## ⏱️ Adaptive EWMA Timeout Calculation

Timeouts dynamically adapt to variable RF conditions based on Round-Trip Time (RTT) samples:

$$SRTT = (1 - \alpha) \cdot SRTT + \alpha \cdot RTT_{\text{sample}} \quad (\alpha = 0.125)$$
$$RTTVAR = (1 - \beta) \cdot RTTVAR + \beta \cdot |RTT_{\text{sample}} - SRTT| \quad (\beta = 0.250)$$
$$RTO = SRTT + 4 \cdot RTTVAR$$

- **SYN-ACK Timeout:** 2000 ms initial default. If expired, the transmitter automatically falls back to **simplex transmission mode** with a warning (non-fatal).
- **FILE_META Handshake:** Transmitter retries `FILE_META` up to 5 times until receiving `META-ACK`.
- **FILE_END Handshake:** Receiver confirms end of stream with `FILE_ACK`.

---

## 🔀 Session Finite State Machine (FSM)

```
[TX STATE MACHINE]
IDLE -> SYN_SENT -> SYNCED ──(SYN-ACK Timeout: Simplex Fallback)──┐
        │                                                         │
        ▼                                                         ▼
   META_SENT -> META_ACKED -> TX_DATA -> TX_END -> WAIT_FILE_ACK -> COMPLETED
        │                                  │
        └─── (Retries Exhausted) ──────────┴───────────────────────> FAILED

[RX STATE MACHINE]
IDLE -> LISTEN (SYN or FILE_META) -> META_VALIDATED (send META-ACK)
     -> RX_DATA -> FILE_END (or full contiguous buffer) -> send FILE_ACK
     -> VERIFY_SHA256 -> COMPLETED / FAILED
```

---

## 📋 Transport Frame Types (`FrameType`)

| Type Name | Hex Code | Direction | Functional Purpose |
|---|---|---|---|
| `DATA` | `0x01` | TX $\rightarrow$ RX | Fragmented file data payload. |
| `ACK` | `0x02` | RX $\rightarrow$ TX | Positive acknowledgment (also carries `SYN-ACK`, `META-ACK`, `DUP`). |
| `NACK` | `0x03` | RX $\rightarrow$ TX | Explicit negative acknowledgment requesting fast retransmission. |
| `SESSION_OPEN` | `0x10` | TX $\rightarrow$ RX | Session initiation handshake (SYN). |
| `SESSION_CLOSE`| `0x11` | Bidirectional | Graceful session termination. |
| `FILE_META` | `0x20` | TX $\rightarrow$ RX | Canonical JSON file metadata and SHA-256 hash. |
| `FILE_DATA` | `0x21` | TX $\rightarrow$ RX | Dedicated file transfer stream. |
| `FILE_END` | `0x22` | TX $\rightarrow$ RX | End-of-transmission delimiter. |
| `FILE_ACK` | `0x23` | RX $\rightarrow$ TX | Final transport-layer delivery confirmation. |
| `HEARTBEAT` | `0x30` | Bidirectional | Link keepalive and RSSI probing. |
| `ABORT` | `0xFF` | Bidirectional | Immediate session cancellation. |
