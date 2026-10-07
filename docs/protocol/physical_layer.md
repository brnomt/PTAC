# 📡 Physical Layer Specification (Layer 1)

The Physical Layer manages radio frequency modulation, frequency synthesis, frame synchronization, and hardware FIFO streaming on the Texas Instruments CC1101 sub-1 GHz transceiver.

---

## 📻 RF Parameters & Modulation

| Parameter | Value | Technical Justification |
|---|---|---|
| **Center Frequency** | 433.95 MHz (nominal) | Standard ISM / Amateur band in Chile (430–440 MHz). The frequency actually synthesised and measured differs — see §1. |
| **Modulation Format** | 2-GFSK | Gaussian FSK shapes phase transitions, reducing adjacent channel spectral splatter. |
| **Raw Bitrate** | 250 kbps | Maximum reliable rate on CC1101 for 2-GFSK modulation. |
| **Frequency Deviation** | $\pm 127$ kHz | DEVIATN=0x62: $(8+2)\cdot 2^6 \cdot f_{xtal}/2^{17} \approx 126.95$ kHz (SWRS061). Modulation index $h = 2 f_{dev}/250\,\text{kbps} \approx 1.02$. |
| **Channel Bandwidth (RX filter)** | ≈542 kHz | `MDMCFG4=0x2D`: $f_{xosc}/(8\cdot(4+M)\cdot 2^{E}) = 26\,\text{MHz}/48 \approx 541.7$ kHz (SWRS061). Matches ±127 kHz deviation @ 250 kbps. |
| **Sync Word** | `0xD391` (16-bit) | High auto-correlation metric; prevents false packet triggers from thermal noise. |
| **Output Power** | 0 dBm (Lab default) | The PA table for 433 MHz tops out at **+10 dBm** (`CC1101_PA_LEVELS_433`, datasheet Table 39); configured for short-range compliance in testing. |
| **Host ↔ Radio Bus** | SPI @ 8 MHz | Below the CC1101 absolute maximum (~10 MHz); keeps FIFO refills ahead of the 250 kbps air rate. |
| **Duplexing Mode** | Semi-duplex TDD | Single-channel Time-Division Duplexing. |

---

## 🔬 Hardware Realities & RF Characteristics

### 1. Frequency Synthesis & Offsets
The CC1101 module relies on a standard **26.0 MHz reference crystal**. Commercial COTS modules exhibit $\pm 10$ to $\pm 30$ ppm frequency tolerances at 25 °C (30 ppm at 433.95 MHz = $\pm 13.0$ kHz). These are datasheet-typical figures; the module measured in the lab ran at $-38$ ppm (see below).

The datasheet formula for the carrier frequency is:

$$f_c = \frac{f_{xosc}}{2^{16}} \times \text{FREQ}$$

and the firmware programs **`FREQ2/1/0 = 0x10 / 0xB1 / 0x4D` = `0x10B14D` = 1 093 965** (`CC1101.PTAC_CONFIG`). Consequences:

- **Synthesised frequency:** $1\,093\,965 \times 26\,\text{MHz}/2^{16} = 434.007$ MHz. The nominal 433.95 MHz would need $\text{FREQ} = 1\,093\,821$ = `0x10B0BD`.
- **Register resolution:** LSB of `FREQ0` = $f_{xosc}/2^{16} \approx 396.7$ Hz; LSB of `FREQ1` ≈ 101.6 kHz.
- **RTL-SDR lab measurement:** 433.9906 MHz. The $+40.6$ kHz offset versus the nominal 433.95 MHz decomposes as:
  - $+57.1$ kHz — error of the programmed **FREQ word** (434.007 MHz synthesised for a 433.95 MHz target);
  - $-16.5$ kHz — **crystal** error of the measured module ($-38$ ppm);
  - $= +40.6$ kHz total.

Everything stays inside the ISM band 433.05–434.79 MHz, so there is no compliance issue.

### 2. Frequency Offset Measurement & Correction
- **`FREQEST` (status register 0x32):** signed per-frame carrier-offset estimate, **1587 Hz per LSB** with a 26 MHz crystal. The firmware returns it with every received packet (3 quality bytes appended to `CMD_RX` responses: RSSI raw, LQI|CRC_OK, FREQEST). `CMD_RXINFO` reports the same fields for the last packet heard as a **text** response (`RXINFO rssi_raw=… lqi=… crc_ok=… freqest=… foff_hz=…`), not as appended bytes.
- **`FREQOFF` → `FSCTRL0`:** static carrier correction in the same 1587 Hz/LSB units, programmed via `CMD_FREQOFF` (0x0D). With `save=1` the firmware persists it to `freqoff.txt` and re-applies it after every `INIT`, which rewrites the register table (`FSCTRL0` included). `tools/freq_calibrate.py` sweeps it.
- **`FOCCFG = 0x16`:** automatic frequency-offset compensation enabled in RX.

### 3. Spurious Emissions & Harmonics
Datasheet-typical figures (not measured on PTAC hardware):
- **2nd Harmonic (867.9 MHz):** $-40$ to $-50$ dBc.
- **3rd Harmonic (1301.85 MHz):** $-50$ to $-60$ dBc.
- **PLL Spurs:** $-60$ to $-70$ dBc.
All emissions comply with international sub-GHz ISM regulations at 0 dBm power levels.

### 4. PLL Lock Time & Thermal Drift
- **Transition IDLE $\rightarrow$ TX / RX:** $\sim 0.8$ ms measured, dominated by the synthesizer recalibration that `MCSM0 = 0x18` runs on every transition (PLL settling alone would be tens of µs). The firmware always transitions via IDLE (`SFTX`/`SFRX` before `STX`).
- **Temperature Coefficient:** Parabolic AT-cut crystal curve ($\pm 13$ kHz drift between $-40$ °C and $+85$ °C) — crystal-typical, not measured on PTAC hardware.
- **Auto-calibration:** Handled automatically on state transitions via register `MCSM0 = 0x18`.
