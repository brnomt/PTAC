# 📦 Transport Layer & ARQ Specification (Layer 3)

The Transport Layer manages end-to-end file fragmentation, flow control, sequence numbering, and reliable delivery via Selective-Repeat Automatic Repeat Request (ARQ).

---

## 🔄 Selective-Repeat ARQ Parameters

| Parameter | Value | Description |
|---|---|---|
| **Window Size ($W$)** | 16 frames | `ARQ_WINDOW_SIZE` — number of outstanding unacknowledged frames in flight. Note: the shipped `ptac_config.yaml` sets `transport.window_size: 8`, so runs with `--config ptac_config.yaml` use $W=8$. |
| **Block ACK** | every 16 DATA frames | `ARQ_ACK_EVERY` — the receiver answers once per block (plus the last frame, repairs, and stream pauses) instead of ACKing every frame on the half-duplex link. `1` restores per-frame ACK. `ack_every` is clamped to the window size (`max(1, min(ack_every, window_size))`), so with the shipped YAML block ACKs fire every 8 frames. |
| **Max Retransmissions** | 5 attempts | Maximum retransmit attempts per frame before the session fails. |
| **Sequence Space** | 16-bit ($0 - 65535$) | Sequence numbers; a transfer of more than 65535 chunks is rejected, and `MAX_FILE_SIZE` = 7,864,320 B (~7.5 MB) keeps files below that ceiling. |
| **Payload Chunk Size** | $\le 162$ bytes | `PAYLOAD_MAX_SIZE` = $178\text{ B (RS Data)} - 2\text{ B (CRC)} - 6\text{ B (ARQ Header)} - 8\text{ B (Session ID)}$. |
| **Timeout Policy** | Dynamic EWMA (data phase) | Exponentially Weighted Moving Average RTO estimation. Handshake timers are fixed — see below. |

---

## ⏱️ Adaptive EWMA Timeout Calculation

Timeouts dynamically adapt to variable RF conditions based on Round-Trip Time (RTT) samples:

$$SRTT = (1 - \alpha) \cdot SRTT + \alpha \cdot RTT_{\text{sample}} \quad (\alpha = 0.125)$$
$$RTTVAR = (1 - \beta) \cdot RTTVAR + \beta \cdot |RTT_{\text{sample}} - SRTT| \quad (\beta = 0.250)$$
$$RTO = SRTT + 4 \cdot RTTVAR$$

- **SYN-ACK Timeout:** **fixed 2.0 s per attempt** — the handshake is not covered by the EWMA adaptation. The SYN is transmitted up to 5 times in total (`ARQ_MAX_RETRIES`: 1 initial + 4 retransmissions); if no SYN-ACK ever arrives, the transmitter proceeds anyway (simplex-style) with a warning (non-fatal).
- **FILE_META Handshake:** Transmitter retries `FILE_META` up to 5 times (2.0 s per attempt) until receiving `META-ACK`. `META-ACK` + `seq:2 BE` asks the sender to resume an interrupted transfer at `seq` (`send(..., start_seq=seq)`: chunks below it count as acknowledged).
- **FILE_END Handshake:** Receiver confirms end of stream with `FILE_ACK`; the sender retransmits `FILE_END` until then, up to `ARQ_FILE_END_MAX_RETRIES` (5). On the application path `FILE_ACK` is sent only after SHA-256 (and HMAC, if configured) and the disk write succeed (BUG-38).

---

## 🔀 Session State Machine (as implemented)

There is **no receive-side state machine**. `SessionState` (`ptac/transport/arq.py`) has 8 members, of which only 5 are ever assigned: `IDLE`, `TX_DATA`, `TX_END`, `COMPLETED`, `FAILED`. `SYN_SENT`, `SYNCED` and `WAIT_ACK` are reserved for a future handshake and are never set.

```
[TX — SessionState]
IDLE -> TX_DATA -> TX_END -> COMPLETED
           │          │
           └──────────┴───> FAILED   (max retries / session timeout / FILE_END never acknowledged)
```

**TX flow:** `SESSION_OPEN` (SYN, ≤ 5 attempts at a fixed 2.0 s; on timeout the transfer continues simplex-style) → `FILE_META` (≤ 5 attempts until `META-ACK`) → sliding-window data (`DATA` frames, block ACK every `ARQ_ACK_EVERY` — 16 by default, 8 with the shipped `ptac_config.yaml` — selective repeat, gap-NACK repairs) → `FILE_END` (retransmitted until `FILE_ACK`) → `COMPLETED`.

**RX flow (phases of `receive()` / `receive_file`, not states):** wait for SYN (skipped with `--skip-syn`) → answer `SYN-ACK` → wait for `FILE_META` and validate it → answer `META-ACK` (plus `seq:2 BE` when resuming) → accept `DATA`/`FILE_DATA` within the window → complete on `FILE_END` or on a contiguous expected chunk count → verify SHA-256 (and HMAC, if configured) and promote the file → **only then** send `FILE_ACK` (BUG-38). On integrity failure `FILE_ACK` is withheld and the session is marked failed.

---

## 📋 Transport Frame Types (`FrameType`)

| Type Name | Hex Code | Direction | Functional Purpose |
|---|---|---|---|
| `DATA` | `0x01` | TX $\rightarrow$ RX | Fragmented file data payload (the type the sender always emits). |
| `ACK` | `0x02` | RX $\rightarrow$ TX | Positive acknowledgment. Payloads: `b"OK"` + cumulative high-water mark (`seq:2 LE`), `b"DUP"` + mark (re-ACK of a duplicate), `b"SYN-ACK"`, `b"META-ACK"` [+ `seq:2 BE`]. |
| `NACK` | `0x03` | RX $\rightarrow$ TX | Retransmission request. **Gap NACK** (`b"G"` + list of missing seqs, see below) when contiguity stalls; legacy `b"OOO"` (seq = next expected) when a frame lands beyond the receive window. |
| `SESSION_OPEN` | `0x10` | TX $\rightarrow$ RX | Session initiation handshake (SYN). |
| `SESSION_CLOSE`| `0x11` | — | Defined in the enum, **never emitted nor processed**. |
| `FILE_META` | `0x20` | TX $\rightarrow$ RX | Canonical JSON file metadata and SHA-256 hash. |
| `FILE_DATA` | `0x21` | TX $\rightarrow$ RX | Accepted by the receiver alongside `DATA`; the sender never emits it. |
| `FILE_END` | `0x22` | TX $\rightarrow$ RX | End-of-transmission delimiter; answered with `FILE_ACK` (payload `b"END"`). |
| `FILE_ACK` | `0x23` | RX $\rightarrow$ TX | Final transport-layer delivery confirmation (on the application path only after SHA-256/HMAC, BUG-38). |
| `HEARTBEAT` | `0x30` | — | Defined in the enum, **never emitted nor processed**. |
| `ABORT` | `0xFF` | — | Defined in the enum, **never emitted nor processed**. |

> **`ErrorCode` (specification enum):** the values `0x00`–`0x08` and `0xFF` defined in `ptac/config.py` are never transmitted and never raised. Strings such as "Error 0x02/0x05/0x06" appear only in logs and exception messages. In particular `RS_IRREPARABLE` never reaches the air: a frame the FEC cannot repair is a plain *loss*, recovered by the gap NACK or the RTO. `BUFFER_FULL` is never raised at all.

### Reactive gap NACK (card #72)

* **Trigger (RX):** no advance of contiguity (`_recv_expected`) for `ARQ_RX_NACK_IDLE_MS` (1500 ms) **and** at least one frame buffered ahead of a hole. The timer measures time since contiguity last moved, not since the last frame arrived. Buffered frames that do not fill the hole cannot keep resetting it.
* **Payload:** `b"G" [count:1] [seq:2 BE] × count`, up to 60 seqs (122 B ≤ 162 B).
* **Limits:** at most one NACK per `ARQ_NACK_MIN_INTERVAL_MS` (1000 ms) and `ARQ_NACK_MAX_PER_SESSION` (64) per session. Once the budget is spent, the RX falls back on the no-progress budget, so a NACK storm is impossible.
* **TX:** every listed seq that is still outstanding is queued and retransmitted **one at a time** — the lowest first, then one per incoming ACK — ahead of any RTO-expired pick. Repairs are deliberately *not* sent as a back-to-back burst: on the half-duplex link a burst collides with the receiver's own ACKs. Duplicates and unknown seqs are ignored. A malformed payload yields no retransmission and never raises.
* **A frame the FEC cannot repair is dropped as a loss.** No NACK and no error code goes on air for it; the gap NACK (or the RTO) recovers it.
* **Metrics:** `nacks_sent` (RX), `nacks_received` (TX), and `frames_retransmitted` are stored in `TransferMetrics`, SQLite, and `metrics/*.json`.


---

## 🔑 Session ID binding (card #71)

* **Generation:** TX only, `os.urandom(SESSION_ID_BYTES).hex()` with `SESSION_ID_BYTES` = 8 — 8 random bytes, carried through the API as 16 hex characters. On the wire the ARQ frame header carries the **8 raw bytes** (`sid_len` = `0x88`: bit 7 flags a binary ID, the low 7 bits are the length), inside the FEC/CRC-protected region. Every ARQ frame (DATA, ACK, NACK, control) carries it.
* **Adoption (RX):** duplex — from the `SESSION_OPEN`; simplex (`--skip-syn`) — from the first valid `FILE_META`.
* **Re-binding window:** until `FILE_META` is accepted, the **last SYN wins**. A SYN with a new id means the sender restarted; the RX re-adopts it and marks the old session `failed`. A SYN with the same id (lost SYN-ACK) is re-answered. After `FILE_META` the id is locked for the rest of the transfer.
* **After binding:** any frame with another id is dropped before it reaches the reassembly buffer, before any ACK/NACK, and without counting as progress (a busy channel cannot mask a dead sender). Drops are counted in `frames_foreign_dropped` (ARQ metrics, `TransferMetrics`, SQLite `metrics` table, `metrics/*.json`) and logged at INFO once per session.
* **No "accept any session" mode:** `SelectiveRepeatARQ.receive()` requires a non-empty `session_id`.
* **Session boundary:** `SelectiveRepeatARQ.reset_session()` runs at the start of every `send()`/`receive()` and clears all per-session state (buffers, outstanding frames, ids, counters).
* **Known ceiling:** the id authenticates nothing. Any station that hears the SYN can impersonate the sender before `FILE_META`. A non-forgeable binding would need an RX-generated nonce echoed by TX, which breaks simplex mode. Use the HMAC PSK when sender authenticity matters.
