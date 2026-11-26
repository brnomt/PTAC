# 📦 Packet Binary Specification & Wire Formats

This document specifies the exact byte-by-byte wire formats across all protocol layers.

---

## 1. CC1101 Over-the-Air (OTA) Frame

Operates in **Variable Packet Length Mode** (`PKTLEN = 0xFF`, `PKTCTRL0 = 0x05`):

```
┌──────────────┬──────────────┬──────────────┬────────────────────────┬──────────────┐
│ Preamble     │ Sync Word    │ Length Byte  │ Link Layer Payload     │ Hardware CRC │
│ (4 Bytes)    │ (4 Bytes)    │ (1 Byte)     │ (Variable <= 243 B)    │ (2 Bytes)    │
│ 0xAA 0xAA... │ 0xD3 91 D3 91 │ N (<= 243)   │ FEC Data (plaintext)   │ CC1101 HW    │
└──────────────┴──────────────┴──────────────┴────────────────────────┴──────────────┘
```

Sync is **30/32 bits** (`MDMCFG2 = 0x13`): the 16-bit register value `0xD391` is
repeated to a 32-bit (4-byte) sync field on air, tolerating up to 2 bit errors.
Preamble is **4 bytes** (`MDMCFG1 = 0x22`).

`PKTCTRL1 = 0x04` appends the 2 status bytes (RSSI, LQI|CRC_OK) and leaves CRC
autoflush **off**: a frame that fails the hardware CRC is still delivered to the
host and reported as `ST_CRCFAIL`, so the host's Reed-Solomon decoder can still
repair it.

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

The code is **RS(255,193) shortened to RS(240,178)**: 15 leading information
symbols are fixed at zero and never transmitted, so the codeword on the wire is
240 B (see `link_layer_fec.md` §Shortened Code & Virtual Padding). 240 = 15 × 16
is also the largest multiple of the interleaving depth that fits
`255 − 3 = 252` B, which is why the shortening is 15 and not 32: shortening
further only costs payload, it does not add correction (t stays 31).

### Maximum Byte Budget for Full DATA Frame
- SOH Header: `1 Byte` (`0x01`)
- Wire Frame Length: `2 Bytes` (`>H`)
- RS Codeword: `240 Bytes` (176 B Payload + 2 B CRC-16 + 62 B RS Parity)
- **Total Wire Frame Size:** **243 Bytes** ($\le 255$ Byte hardware limit $\checkmark$)

---

## 3. Transport Layer ARQ Packet Format

The unencoded payload before Link Layer processing — the `ARQFrame` wire format
(all fields big-endian):

```
┌────────────┬───────────────┬────────────────┬────────────────┬──────────────────┬─────────────────────┐
│ Frame Type │ Sequence Num  │ Session ID Len │ Payload Length │ Session ID       │ Fragment Data       │
│ (1 Byte)   │ (2 B Big-End) │ (1 Byte)       │ (2 B Big-End)  │ (8 B binary)     │ (Variable <= 162 B) │
│ e.g. 0x01  │ uint16        │ 0x88           │ uint16         │ raw random bytes │ Raw / LZ4 Chunks    │
└────────────┴───────────────┴────────────────┴────────────────┴──────────────────┴─────────────────────┘
```

- **Header = 6 bytes + session ID**: `[type:1][seq:2][sid_len:1][payload_len:2]`.
- **`sid_len` bit 7** flags a binary session ID (canonical form: `0x80 | 8`); the
  low 7 bits are the ID length. The canonical ID is 8 random bytes
  (`SESSION_ID_BYTES` = 8, 16 hex characters in the host API), sent raw so it
  costs 8 B per frame instead of 16.
- **Payload ≤ 162 B** (`PAYLOAD_MAX_SIZE` = 178 − 2 CRC − 6 header − 8 ID).
- The whole frame (176 B for a full DATA frame) is what the link layer feeds to
  CRC-16 + RS(240,178).

---

## 4. Host ↔ MCU UART Bridge Protocol

Firmware **v0.7.0** uses a **binary** command protocol over serial at **921600 8N1** (the text/hex protocol @ 115200 is retired). Frames: host→Pico `[CMD:1][LEN:2 LE][PAYLOAD]`; Pico→host `[STATUS:1][LEN:2 LE][PAYLOAD]`. Responses are binary — the old text command/response table is obsolete.

**Status bytes:** `0x00` OK · `0x01` ERR (payload = ASCII message) · `0x02` TIMEOUT (loss-class) · `0x03` CRCFAIL (bad hardware CRC; payload still delivered so the host FEC can repair it) · `0x80` QUALITY flag, OR-able onto OK/CRCFAIL: the payload then ends with 3 quality bytes `[RSSI raw][LQI | CRC_OK<<7][FREQEST signed, 1587 Hz/LSB]`.

| Command | Code | Payload | Response | Description |
|---|---|---|---|---|
| `INIT` | `0x01` | — | `OK` `INIT partnum=… version=… marcstate=…` / `ERR` | Resets and configures CC1101 registers for 2-GFSK 250 kbps; re-applies the stored `FREQOFF`. |
| `TX` | `0x02` | raw bytes (≤ 255) | `OK` `TX n bytes` / `ERR` | Streams payload bytes to the CC1101 TX FIFO and modulates carrier. Since v0.7.0 `OK` = whole frame in the FIFO (tail still airing); see pipelining below. |
| `RX` | `0x13` | `timeout_ms:2 LE` | `OK`+`QUALITY` `packet + quality` / `CRCFAIL`+`QUALITY` / `TIMEOUT` / `ERR` | Enters receive mode for up to the timeout and returns the packet heard (`0x13`, not `0x03` — `0x03` is Ctrl-C to MicroPython). |
| `RSSI` | `0x04` | — | `OK` `RSSI raw=… dbm=…` | Returns current Received Signal Strength Indicator. |
| `STATUS` | `0x05` | — | `OK` `STATUS marcstate=NAME (id)` | Returns the CC1101 MARCSTATE. |
| `RESET` | `0x06` | — | `OK` `RESET` | Performs hardware reset of CC1101. |
| `SLEEP` | `0x07` | — | `OK` `SLEEP` | Puts radio into low-power sleep state. |
| `WAKE` | `0x08` | — | `OK` `WAKE` | Wakes radio from sleep state (recalibrates). |
| `VER` | `0x09` | — | `OK` `0.7.0` | Queries firmware version string. |
| `MORSE` | `0x0A` | ASCII text | `OK` `MORSE` / `ERR` | Transmits CW station identification in Morse code (default 20 wpm). |
| `REPL` | `0x0B` | — | `OK` `REPL` (then drops to MicroPython `>>>`) | Lets `mpremote`/`flash.sh` copy files; restores Ctrl-C handling on exit. |
| `RXINFO` | `0x0C` | — | `OK` `RXINFO rssi_raw=… lqi=… crc_ok=… freqest=… foff_hz=…` | Quality of the last packet heard (RSSI, LQI, CRC, FREQEST @ 1587 Hz/LSB). |
| `FREQOFF` | `0x0D` | `offset:1 signed` [`save:1`] | `OK` `FREQOFF v (N Hz)` [` saved`] / `ERR` | Static carrier correction written to `FSCTRL0`; `save=1` persists it to `freqoff.txt` and it is re-applied after every `INIT`. |
| `ECHO` | `0x0E` | raw bytes | `OK` payload verbatim | Host↔Pico link BER test. |

**CMD_TX pipelining (v0.7.0).** Replies come back strictly in command order, so the host (`PicoCC1101Radio`, enabled on firmware ≥ 0.7.0) writes frame N+1 — or the `CMD_RX` of a block-ACK turnaround — before reading frame N's `OK`, with at most one reply owed. The next frame waits in the Pico's USB buffer when the radio frees up, taking the host↔Pico round trip off the per-frame path. The firmware finishes a pending TX before any command that touches the radio, so there is still exactly one packet on the air and none is cut short. A failure of frame N surfaces on the next call, after the usual `INIT` recovery. The RF frame format is unchanged.
