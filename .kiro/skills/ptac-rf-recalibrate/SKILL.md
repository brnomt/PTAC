---
name: ptac-rf-recalibrate
description: Diagnose and recalibrate the PTAC CC1101 link (two Pico nodes) when throughput drops, frames are lost or CRC-bad, or after swapping boards/antennas. Restores the 2026-11-06 reference of ~50 kbps payload, FER under 2 %.
---

# PTAC RF link: diagnose and recalibrate

Reference result (2026-11-06, bench, nodes about 30 cm apart, RSSI about -32 dBm,
fw 0.7.0): 100 KB random file, `--compression none`, **50.5 kbps payload, FER 1.7 %,
SHA-256 identical**. Raw frames: 200/200 bit-perfect. Before the fix: 11.2 kbps, FER 18 %.

## The known root cause (check this first)

`firmware/cc1101_spi.py` `configure()` must have **`FSCTRL1 = 0x0C`** (IF 304.7 kHz).
With `0x06` (IF 152 kHz) and the 542 kHz RX filter, the lower FSK tone sits next to DC
and bits flip in the first ~20 bytes after the sync word (and in the length byte,
`229 -> 237`). Symptom: 5-25 % bad frames at any signal level, sometimes 70 %+.
If the file already has `0x0C` and the link is still bad, go to "Measure" below.

```
grep -n "FSCTRL1,"  firmware/cc1101_spi.py     # expect 0x0C
```

## Rules learned the hard way

- **Signal level is not the lever.** TX power from -30 to +10 dBm gave the same loss
  rate. Do not chase antennas or lower the PA first.
- **Do not trust `tools/freq_calibrate.py` blindly.** It sweeps FREQOFF on node **B**
  only, and before 2026-11-06 it mis-read the `0x80` quality flag that continuous-RX firmware
  ORs into OK/CRCFAIL (reported 0 frames received). That is fixed, but it still
  only corrects B.
- With IF 304 kHz the link is perfect for any FREQOFF of A from -40 to +80, so a
  per-board offset is optional. Node A is at +20 (31.7 kHz, `freqoff.txt` on the
  Pico), B at 0; this makes `FREQEST` about 0.
- A's receiver noise floor is about 10 dB above B's (-92 vs -102 dBm). Harmless at
  bench range; check A's antenna and cable routing before any distance test.
- Node enumeration order can change. Identify boards by
  `/dev/serial/by-id/` (A = `...d26614a5cf181c28`, B = `...152a3f44e8422484`),
  not by `ttyACM0/1`.
- `main.py send` and `receive` need the **same** `--compression`; a mismatch ends with
  `LZ4F_decompress ... frameType_unknown` on the receiver.

## Procedure

1. **Close anything holding the ports** (`fuser -v /dev/ttyACM*`).
2. **Reflash both nodes** with the repo firmware (restores any debug build, keeps
   `freqoff.txt`):
   ```
   python3 firmware/flash.py --port /dev/ttyACM0
   python3 firmware/flash.py --port /dev/ttyACM1
   ```
   Expect `firmware running: 0.7.0` for each.
3. **Measure the raw link** (no ARQ, no codec), 100 frames each way:
   ```
   python3 tools/rf_link_check.py --node-a /dev/ttyACM0 --node-b /dev/ttyACM1
   ```
   Healthy: `clean=100 crc_bad=0 lost=0` both ways, `freqest` within about +-5,
   exit code 0. Below 95/100 means the link is not healthy.
4. **End-to-end check** (matches the reference):
   ```
   head -c 100000 /dev/urandom > /tmp/r.bin
   python3 main.py receive --port /dev/ttyACM1 --db /tmp/rx.db --compression none --no-telemetry &
   python3 main.py send /tmp/r.bin --port /dev/ttyACM0 --db /tmp/tx.db \
       --metrics-dir /tmp/m --compression none --no-telemetry
   sha256sum /tmp/r.bin received/r.bin          # must match
   ```
   Read `/tmp/m/tx_*.json`: `throughput_bps` about 50 000, `fer` under 0.02.
   Delete `received/r.bin` afterwards.
5. If step 3 fails, use the diagnostics below.

## Diagnostics when the link is bad

Needed: a **temporary** debug build with a register-poke command. Do not commit it.

```
mkdir -p /tmp/fw && cp firmware/{main.py,cc1101_spi.py,flash.py} /tmp/fw/
```
In `/tmp/fw/main.py`, add before `HANDLERS = {`:
```python
def cmd_regpoke(payload):
    """[addr] read cfg reg; [addr,val] write (0x3E = PATABLE)."""
    a = payload[0]
    if len(payload) == 1:
        send_ok(("REG %02X=%02X" % (a, radio._spi_write(a))).encode()); return
    radio.abort_to_idle()
    if a == 0x3E:
        radio._spi_write_burst(a, bytes([payload[1]]) * 8)
    else:
        radio._select(); radio._spi.write(bytes([a, payload[1]])); radio._deselect()
    send_ok(b"POKED")
```
and register it as `0x0F: cmd_regpoke,` in `HANDLERS`. Flash both nodes with
`python3 /tmp/fw/flash.py --port ...`. Then, from a script (PicoSerialTransport):

- **Compare one register change at a time**: `CMD_INIT` on both nodes, poke the
  register(s), call `freq_calibrate.measure(tx, rx, 100)` both ways, compare
  clean counts. Registers that matter here: `FSCTRL1 0x0B`, `FOCCFG 0x19`,
  `BSCFG 0x1A`, `AGCCTRL2/1/0 0x1B-0x1D`, `MDMCFG1 0x13` (preamble bytes), `FREND1 0x21`.
  Results on 2026-11-06 (exact frames out of 200): baseline 109-178, preamble 8 B 173,
  AGC freeze 178, AGC target `0xC7` 180, **FSCTRL1 `0x0C` 200**, TI full set 200.
- **Where do errors fall?** Diff the received payload against the sent one. Errors
  clustered in the first bytes mean a demodulator settling problem (this bug).
  Errors spread through the frame mean SNR or interference.
- **Noise floor**: poke FREQ2/1/0 (`0x0D/0x0E/0x0F`, 396.7 Hz per LSB) and read
  `CMD_RSSI` 150 times per frequency on each node.
- **SPI clock** (8 MHz) was tested at 8/4/2/1 MHz: no effect.

**Always reflash the production firmware afterwards** (step 2) and confirm
command `0x0F` answers `unknown command: 15`.

## Hardware reality checks

- `/dev/ttyACM*` missing for a node means USB lost it (cable, hub, power). Replug and
  check `lsusb | grep 2e8a`. This happened to node B on 2026-11-06 at 12:08 right
  after the benchmark.
- The firmware keeps `freqoff.txt` across reflashes. To read it:
  `python3 firmware/flash.py --repl --port P`, then
  `python3 -m mpremote connect P fs cp :freqoff.txt /dev/stdout`, then reflash.
