# 📦 Packet Binary Specification & Wire Formats

This document specifies the exact byte-by-byte wire formats across all protocol layers.

---

## 1. CC1101 Over-the-Air (OTA) Frame

Operates in **Variable Packet Length Mode** (`PKTLEN = 0xFF`, `PKTCTRL0 = 0x05`):

```
┌──────────────┬──────────────┬──────────────┬────────────────────────┬──────────────┐
│ Preamble     │ Sync Word    │ Length Byte  │ Link Layer Payload     │ Hardware CRC │
│ (4 Bytes)    │ (2 Bytes)    │ (1 Byte)     │ (Variable <= 243 B)    │ (2 Bytes)    │
│ 0xAA 0xAA... │ 0xD3 0x91    │ N Bytes      │ FEC Data (plaintext)   │ CC1101 HW    │
└──────────────┴──────────────┴──────────────┴────────────────────────┴──────────────┘
```

---

## 2. Link Layer Frame Envelope (Wire Format)

The payload delivered from the Raspberry Pi Zero 2W to the radio subsystem:

```
┌──────────┬──────────────┬───────────────────────────────────────────┐
│ SOH      │ Frame Length │ Interleaved RS(240,178) Codeword          │
│ (1 Byte) │ (2 B Big-End)│ (Variable <= 240 Bytes)                   │
│ 0x01     │ uint16       │ [Data 176 B | CRC 2 B | Parity 62 B]      │
└──────────┴──────────────┴───────────────────────────────────────────┘
```

`SOH` and `Frame Length` are the only bytes outside Reed-Solomon. The receiver
treats them as **hints**: the codeword is `packet[3:]`, taken from the length the
CC1101 actually delivered. One corrupted byte there therefore can no longer
discard a frame that RS can correct. The interleaver adds **no header and no
padding**: the permutation (16 rows × ⌈L/16⌉ columns, row-write/column-read) is
defined by the codeword length L alone. v1.1 carried a 2-byte `Orig Length`
here, and it caused 100 % of the frame losses at 1–5 % byte-error rate (see
PTAC.md §Interleaving).

### Maximum Byte Budget for Full DATA Frame
- SOH Header: `1 Byte` (`0x01`)
- Wire Frame Length: `2 Bytes` (`>H`)
- RS Codeword: `240 Bytes` (176 B Payload + 2 B CRC-16 + 62 B RS Parity)
- **Total Wire Frame Size:** **243 Bytes** ($\le 255$ Byte hardware limit $\checkmark$)

---

## 3. Transport Layer ARQ Packet Format

The unencoded payload before Link Layer processing:

```
┌──────────────┬──────────────┬────────────────────────────────┬─────────────────────┐
│ Frame Type   │ Sequence Num │ Session UUID                   │ Fragment Data       │
│ (1 Byte)     │ (2 B Big-End)│ (32 Bytes ASCII Hex)           │ (Variable <= 138 B) │
│ e.g. 0x01    │ uint16       │ 128-bit Random UUID string     │ Raw / LZ4 Chunks    │
└──────────────┴──────────────┴────────────────────────────────┴─────────────────────┘
```

---

## 4. Host ↔ MCU UART Bridge Protocol

Firmware **v0.3.0** uses a **binary** command protocol over serial at **921600 8N1** (text/hex @ 115200 retired). Frames: host→Pico `[CMD:1][LEN:2 LE][PAYLOAD]`; Pico→host `[STATUS:1][LEN:2 LE][PAYLOAD]` (0x00 OK, 0x01 ERR, 0x02 TIMEOUT). Historical hex table below is obsolete; commands are now 0x01 INIT … 0x0A MORSE, VER returns `0.3.0`.

| Command | Arguments | MCU Response | Description |
|---|---|---|---|
| `INIT` | None | `OK` / `ERR` | Resets and configures CC1101 registers for 2-GFSK 250 kbps. |
| `TX` | `<len> <hex_data>` | `OK` / `ERR` | Streams `<len>` bytes to CC1101 TX FIFO and modulates carrier. |
| `RX` | `<timeout_ms>` | `RX <len> <hex_data>` / `TIMEOUT` | Enters receive mode and drains RX FIFO upon packet arrival. |
| `RSSI` | None | `RSSI <dBm>` | Returns latest Received Signal Strength Indicator in dBm. |
| `STATUS` | None | `STATE <IDLE/TX/RX>` | Returns current radio state machine state. |
| `MORSE` | `<callsign> <wpm>` | `OK` | Transmits CW station identification in Morse code. |
| `VER` | None | `0.3.0` (binary protocol) | Queries firmware version string. |
| `RESET`| None | `OK` | Performs hardware reset of CC1101. |
| `SLEEP`| None | `OK` | Puts radio into low-power sleep state. |
| `WAKE` | None | `OK` | Wakes radio from sleep state. |
