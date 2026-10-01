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
- **FILE_META Handshake:** Transmitter retries `FILE_META` up to 5 times until receiving `META-ACK`. `META-ACK` + `seq:2 BE` asks the sender to resume an interrupted transfer at `seq` (`send(..., start_seq=seq)`: chunks below it count as acknowledged).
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
| `NACK` | `0x03` | RX $\rightarrow$ TX | Retransmission request. **Gap NACK** (`b"G"` + list of missing seqs, see below) when contiguity stalls; legacy `b"OOO"` (seq = next expected) when a frame lands beyond the receive window. |
| `SESSION_OPEN` | `0x10` | TX $\rightarrow$ RX | Session initiation handshake (SYN). |
| `SESSION_CLOSE`| `0x11` | Bidirectional | Graceful session termination. |
| `FILE_META` | `0x20` | TX $\rightarrow$ RX | Canonical JSON file metadata and SHA-256 hash. |
| `FILE_DATA` | `0x21` | TX $\rightarrow$ RX | Dedicated file transfer stream. |
| `FILE_END` | `0x22` | TX $\rightarrow$ RX | End-of-transmission delimiter. |
| `FILE_ACK` | `0x23` | RX $\rightarrow$ TX | Final transport-layer delivery confirmation. |
| `HEARTBEAT` | `0x30` | Bidirectional | Link keepalive and RSSI probing. |
| `ABORT` | `0xFF` | Bidirectional | Immediate session cancellation. |

### Reactive gap NACK (card #72)

* **Trigger (RX):** no advance of contiguity (`_recv_expected`) for `ARQ_RX_NACK_IDLE_MS` (1500 ms) **and** at least one frame buffered ahead of a hole. The timer measures time since contiguity last moved, not since the last frame arrived. Buffered frames that do not fill the hole cannot keep resetting it.
* **Payload:** `b"G" [count:1] [seq:2 BE] × count`, up to 60 seqs (122 B ≤ 138 B).
* **Limits:** at most one NACK per `ARQ_NACK_MIN_INTERVAL_MS` (1000 ms) and `ARQ_NACK_MAX_PER_SESSION` (64) per session. Once the budget is spent, the RX falls back on the no-progress budget, so a NACK storm is impossible.
* **TX:** every listed seq that is still outstanding is retransmitted in one pass, once each (duplicates and unknown seqs are ignored). NACKed seqs are then served before RTO-expired ones. A malformed payload yields no retransmission and never raises.
* **A frame the FEC cannot repair is dropped as a loss.** No NACK or error code (`0x04`) goes on air for it; the gap NACK (or the RTO) recovers it.
* **Metrics:** `nacks_sent` (RX), `nacks_received` (TX), and `frames_retransmitted` are stored in `TransferMetrics`, SQLite, and `metrics/*.json`.


---

## 🔑 Session ID binding (card #71)

* **Generation:** TX only, `os.urandom(16).hex()` (32 ASCII hex chars) per transfer. Carried in every ARQ frame header (DATA, ACK, NACK, control), inside the FEC/CRC-protected region.
* **Adoption (RX):** duplex — from the `SESSION_OPEN`; simplex (`--skip-syn`) — from the first valid `FILE_META`.
* **Re-binding window:** until `FILE_META` is accepted, the **last SYN wins**. A SYN with a new id means the sender restarted; the RX re-adopts it and marks the old session `failed`. A SYN with the same id (lost SYN-ACK) is re-answered. After `FILE_META` the id is locked for the rest of the transfer.
* **After binding:** any frame with another id is dropped before it reaches the reassembly buffer, before any ACK/NACK, and without counting as progress (a busy channel cannot mask a dead sender). Drops are counted in `frames_foreign_dropped` (ARQ metrics, `TransferMetrics`, SQLite `metrics` table, `metrics/*.json`) and logged at INFO once per session.
* **No "accept any session" mode:** `SelectiveRepeatARQ.receive()` requires a non-empty `session_id`.
* **Session boundary:** `SelectiveRepeatARQ.reset_session()` runs at the start of every `send()`/`receive()` and clears all per-session state (buffers, outstanding frames, ids, counters).
* **Known ceiling:** the id authenticates nothing. Any station that hears the SYN can impersonate the sender before `FILE_META`. A non-forgeable binding would need an RX-generated nonce echoed by TX, which breaks simplex mode. Use the HMAC PSK when sender authenticity matters.
