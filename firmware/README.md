# PTAC Firmware for Raspberry Pi Pico

This directory contains the MicroPython firmware for the Raspberry Pi Pico (RP2040), designed to act as the radio controller (the interface between the Pi Zero 2W and the CC1101 module) within the PTAC project.

Driver physical constants (`cc1101_spi.py`): **2-GFSK** at **250 kbps**, deviation **±127 kHz**, 433 MHz band, **SPI bus at 8 MHz**.

## Hardware Requirements

- Raspberry Pi Pico (RP2040)
- Texas Instruments CC1101 RF module (433 MHz)
- 433 MHz antenna (connected to the CC1101)

## Connections (Pinout)

The SPI connections between the Pi Pico and the CC1101 module are (bus **SPI at 8 MHz**,
`baudrate=8_000_000` in `cc1101_spi.py`; the CC1101 supports up to ~10 MHz):

| Raspberry Pi Pico | CC1101 | Function |
|-------------------|--------|---------|
| `GP2` (Pin 4)     | `SCLK` | SPI Clock |
| `GP3` (Pin 5)     | `MOSI` | SPI Master Out Slave In |
| `GP4` (Pin 6)     | `MISO` | SPI Master In Slave Out |
| `GP5` (Pin 7)     | `CSN`  | SPI Chip Select |
| `GP6` (Pin 9)     | `GDO0` | Interrupt/Sync word |
| `GP7` (Pin 10)    | `GDO2` | Optional |
| `3V3(OUT)` (Pin 36)| `VCC` | Power (3.3V, do NOT use 5V!) |
| `GND` (Pin 38 or 3)| `GND`  | Common ground |

## Installation

1.  **Flash MicroPython onto the Pico**:
    - Hold the `BOOTSEL` button on the Pico while you connect it to the PC via USB.
    - Download the official MicroPython UF2 file from [micropython.org](https://micropython.org/download/rp2-pico/).
    - Copy the `.uf2` file to the `RPI-RP2` drive that appeared on your computer. The Pico will reboot.

2.  **Copy the firmware files**:
    You can use `mpremote` (recommended) or the Thonny IDE to copy the files.

    *Using mpremote:*
    ```bash
    pip install mpremote
    
    # Copy the SPI driver
    mpremote cp cc1101_spi.py :
    
    # Copy the main loop as main.py (so it runs on boot)
    mpremote cp main.py :
    ```

3.  **Verify operation**:
    The Pico will blink its built-in LED 3 times on startup and then stay on, indicating that the firmware is ready.

## UART Protocol (binary, 921600 8N1)

The firmware communicates with the host (Pi Zero 2W) through a binary protocol
with length framing, with no ASCII hex (the text/hex protocol of ≤0.2.0
doubled the bytes and capped throughput at ~20 kbps — card 62).

Format (all integers little-endian):

    Host -> Pico:  [CMD:1][LEN:2][PAYLOAD:LEN]
    Pico -> Host:  [STATUS:1][LEN:2][PAYLOAD:LEN]
       STATUS: 0x00 OK, 0x01 ERR, 0x02 TIMEOUT (lost RX frame, BUG-37),
               0x03 CRCFAIL (the CC1101 CRC failed; the payload is still delivered
               so that the host's RS(240,178) can repair it),
               0x80 QUALITY (flag ORed into OK/CRCFAIL in CMD_RX: the payload
               ends with 3 quality bytes [RSSI raw][LQI|CRC_OK<<7][FREQEST])

Commands:

| CMD | Name    | Payload (host -> Pico)                 | Response (Pico -> host)        |
|-----|---------|----------------------------------------|---------------------------------|
| 0x01| INIT    | —                                      | `INIT partnum=.. version=.. marcstate=..` |
| 0x02| TX      | raw packet bytes (≤255)                | `TX N bytes` (whole frame in the FIFO, see below) |
| 0x13| RX      | 2 bytes LE: timeout_ms                 | raw packet received          |
| 0x04| RSSI    | —                                      | `RSSI raw=.. dbm=..`            |
| 0x05| STATUS  | —                                      | `STATUS marcstate=..`           |
| 0x06| RESET   | —                                      | `RESET`                         |
| 0x07| SLEEP   | —                                      | `SLEEP`                         |
| 0x08| WAKE    | —                                      | `WAKE`                          |
| 0x09| VER     | —                                      | version (e.g. `0.7.0`)         |
| 0x0A| MORSE   | ASCII text                             | `MORSE`                         |
| 0x0B| REPL    | —                                      | `REPL` (leaves the loop to `>>>`) |
| 0x0C| RXINFO  | —                                      | `RXINFO rssi_raw=.. lqi=.. crc_ok=.. freqest=.. foff_hz=..` (last packet heard) |
| 0x0D| FREQOFF | `[offset:1 signed][save:1]`            | `FREQOFF n (Hz)`                |
| 0x0E| ECHO    | any bytes (≤512)                       | the same payload (BER test of the host↔Pico link) |

`RX` is `0x13` and not `0x03` on purpose: the firmware runs with
`micropython.kbd_intr(-1)` because MicroPython intercepts `0x03` (Ctrl-C) on
stdin, discards it and schedules a `KeyboardInterrupt` — that erased bytes in the
middle of the frame and desynchronized the stream (BUG-40). The only door to the
`>>>` is `CMD_REPL` (0x0B), which restores `kbd_intr(3)` on exit.

### CMD_TX Pipelining (0.7.0)

The firmware answers commands strictly in order, and since 0.7.0 the `OK` of
`TX` means "the whole frame is in the CC1101 FIFO and on air", not
"finished transmitting": the queue (≤64 B, ~2 ms at 250 kbps) drains on its own
while the firmware reads the next command, and every command that touches the
radio (`TX`, `RX`, `SLEEP`, `WAKE`, `FREQOFF`, `MORSE`) waits first for it to
finish. There are never two packets on air and one is never cut short.

With firmware ≥ 0.7.0 the host writes frame N+1 (or the ACK's `CMD_RX`) before
reading the `OK` of frame N, with at most one outstanding response: the next
frame is already waiting in the USB buffer when the radio is released and the
host↔Pico round trip leaves the critical path. A failure of frame N arrives on
the next call, with the same recovery (`INIT`). A/B measurement on hardware:
`python3 tools/host_latency.py` ("TX 245 B" vs "TX 245 B pipelined").

The host `PicoCC1101Radio` (ptac/radio/cc1101.py) implements this protocol
automatically. The baudrate is configured in `ptac_config.yaml`
(`hardware.uart_baudrate`, default 921600).

### host↔Pico link: USB-CDC (default) or hardware UART (card #68)

By default the firmware talks over **USB-CDC** (`stdin`/`stdout`), where the baudrate
is irrelevant. That channel has a ceiling: `sys.stdin.buffer` does not expose how many
bytes are available and has no partial read (`read(n)` and `readinto()` block
until the n bytes arrive; see `stdio_buffer_read` in MicroPython), so the only
safe read is `read(1)` after a poll: 0.084 ms/byte, ~20 ms per 245 B frame.
There is no way to read "in chunks" over USB-CDC without reintroducing the BUG-40 hang.

The hardware UART does expose `uart.any()`, and the firmware reads chunks bounded by
what has already been received (it never blocks). To enable it:

1. Wire Pico GP0 (TX) → Pi Zero GPIO15 (RX), Pico GP1 (RX) ← Pi Zero GPIO14 (TX), common GND.
   On the Pi: enable the hardware UART (`enable_uart=1`, serial console disabled);
   `hardware.uart_port: /dev/serial0` in `ptac_config.yaml`.
2. In `firmware/main.py` set `HOST_UART_BAUD = 921600` and reflash.
   The REPL stays on USB, so `mpremote` / `flash.sh` keep working.
3. **Before using it**, measure the link BER (with no flow control, a single lost byte
   is corruption): `python3 tools/host_latency.py --echo 2000`. It must report `0 bad`;
   if not, go back to `HOST_UART_BAUD = 0` or lower the baudrate.

## Per-board frequency calibration (mandatory with new modules)

The crystals of the CC1101 modules do not match each other. At 250 kbps the
deviation is 127 kHz, so a few tens of kHz of error shifts the demodulator's
decision threshold and bits flip en masse. It shows up as `LQI 127` (the worst
possible value) with **excellent RSSI**: power never reveals this problem.

With both nodes on the same host:

```bash
python3 tools/freq_calibrate.py --node-a /dev/ttyACM0 --node-b /dev/ttyACM1 --apply
```

It sweeps `FSCTRL0` (FREQOFF) on node B, measures both directions at each step and
persists the best value in `freqoff.txt` **on the board itself**, so the
correction travels with the module. The firmware applies it on boot and after
every `INIT` (which rewrites the whole register table).

Reference measurement on the project boards (229-byte payload):

| Node B FREQOFF | A→B | B→A |
|---:|---:|---:|
| -28 | 12/12 | 12/12 |
| -16 | 12/12 | 12/12 |
| -4  | 12/12 | 0/9   |
| 0   | 12/12 | 0/4   |

### Current bench calibration (2026-11-06)

Both boards were reflashed and recalibrated. Result:

| Node | `freqoff.txt` | Hz | Justification |
|---|---:|---:|---|
| A (`/dev/ttyACM0`) | **+20** | +31.7 kHz | Its crystal is off by ~73 ppm; without correction, A→B gave 0/12 clean frames and with +20 it gives 14/16 |
| B (`/dev/ttyACM1`) | **0** | 0 Hz | Already aligned: the sweep on B is flat between −25 and +25 kHz |

**Mind the direction of the sweep.** `freq_calibrate.py` corrects node **B**;
on this bench the deviation was in **A**, so the script reported false
optima (it even applied −63 kHz over empty data). The correct calibration was
obtained by sweeping `FREQOFF` on A and measuring both directions:

| A FREQOFF | Hz | A→B | B→A | total |
|---:|---:|---:|---:|---:|
| 0  | 0 | 5/16 | 14/16 | 19 |
| 16 | +25.4 kHz | 11 | 12 | 23 |
| **20** | **+31.7 kHz** | **14** | **14** | **28** |
| 24 | +38.1 kHz | 12 | 9 | 21 |
| 28 | +44.4 kHz | 16 | 7 | 23 |
| 32 | +50.8 kHz | 16 | 2 | 18 |

End-to-end verification: 6,000-byte transfer with identical SHA-256
(`main.py send` + `receive`, 5.9 kbps of payload).

### Root cause of the lost frames: FSCTRL1 (2026-11-06, same day)

The calibration above treated a symptom. With `FSCTRL1 = 0x06` (IF = 152 kHz)
and a 542 kHz RX filter, the low FSK tone (IF − 127 kHz = 25 kHz) fell almost
on DC: any crystal or AGC deviation flipped bits in the first bytes after the sync
word (most bad frames differed only in the length byte and in the first ~20 bytes).
TI's value for 250 kbps is `0x0C` (IF = 304.7 kHz) and it was left in `configure()`.

| Bench, 229 B, ~−32 dBm | Exact frames | 100 KB transfer (no LZ4) |
|---|---:|---|
| `FSCTRL1 = 0x06` | ~90 % (sometimes 23 %) | 11.2 kbps, FER 18 % |
| `FSCTRL1 = 0x0C` | 200/200 | **50.5 kbps**, FER 1.7 %, identical SHA-256 |

With IF = 304 kHz the link gives 30/30 in both directions for any `FREQOFF`
of A between −40 and +80 (±127 kHz); `+20` on A only leaves `FREQEST` ≈ 0. The sweep
above is no longer needed for the link to work.

To see the quality numbers of a live link, `CMD_RXINFO` (0x0C)
returns `rssi_raw`, `lqi`, `crc_ok` and `freqest` of the last packet received.
