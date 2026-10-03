# 📡 Physical Layer Specification (Layer 1)

The Physical Layer manages radio frequency modulation, frequency synthesis, frame synchronization, and hardware FIFO streaming on the Texas Instruments CC1101 sub-1 GHz transceiver.

---

## 📻 RF Parameters & Modulation

| Parameter | Value | Technical Justification |
|---|---|---|
| **Center Frequency** | 433.95 MHz | Standard ISM / Amateur band in Chile (430–440 MHz). |
| **Modulation Format** | 2-GFSK | Gaussian FSK shapes phase transitions, reducing adjacent channel spectral splatter. |
| **Raw Bitrate** | 250 kbps | Maximum reliable rate on CC1101 for 2-GFSK modulation. |
| **Frequency Deviation** | $\pm 127$ kHz | DEVIATN=0x62: $(8+2)\cdot 2^6 \cdot f_{xtal}/2^{17} \approx 126.95$ kHz (SWRS061). Modulation index $h = 2 f_{dev}/250\,\text{kbps} \approx 1.02$. |
| **Channel Bandwidth (RX filter)** | ≈542 kHz | `MDMCFG4=0x2D`: $f_{xosc}/(8\cdot(4+M)\cdot 2^{E}) = 26\,\text{MHz}/48 \approx 541.7$ kHz (SWRS061). Matches ±127 kHz deviation @ 250 kbps. |
| **Sync Word** | `0xD391` (16-bit) | High auto-correlation metric; prevents false packet triggers from thermal noise. |
| **Output Power** | 0 dBm (Lab default) | Up to +12 dBm supported; configured for short-range compliance in testing. |
| **Duplexing Mode** | Semi-duplex TDD | Single-channel Time-Division Duplexing. |

---

## 🔬 Hardware Realities & RF Characteristics

### 1. Oscillator Tolerance & Frequency Offsets
The CC1101 module relies on a standard **26.0 MHz reference crystal**. Commercial COTS modules exhibit $\pm 10$ to $\pm 30$ ppm frequency tolerances at 25 °C.

$$\text{Maximum Offset at 433.95 MHz} = 433.95\text{ MHz} \times 30\times 10^{-6} = \pm 13.0\text{ kHz}$$

- **RTL-SDR Observations:** Empirical lab measurements with RTL-SDR revealed an offset of $\sim 40$ kHz ($\sim 92$ ppm), absorbed safely by the ≈542 kHz receiver channel filter.
- **Register Calculation:**
  $$\text{FREQ} = \frac{f_{\text{target}}}{f_{\text{crystal}}} \times 2^{24} = \frac{433.95\times 10^6}{26\times 10^6} \times 16777216 = \text{0x10B14D}$$
  `FREQ2 = 0x10`, `FREQ1 = 0xB1`, `FREQ0 = 0x4D`.

### 2. Spurious Emissions & Harmonics
- **2nd Harmonic (867.9 MHz):** $-40$ to $-50$ dBc.
- **3rd Harmonic (1301.85 MHz):** $-50$ to $-60$ dBc.
- **PLL Spurs:** $-60$ to $-70$ dBc.
All emissions comply with international sub-GHz ISM regulations at 0 dBm power levels.

### 3. PLL Lock Time & Thermal Drift
- **Transition IDLE $\rightarrow$ TX / RX:** $\sim 40\ \mu$s (typical), $150\ \mu$s (max).
- **Temperature Coefficient:** Parabolic AT-cut crystal curve ($\pm 13$ kHz drift between $-40$ °C and $+85$ °C).
- **Auto-calibration:** Handled automatically on state transitions via register `MCSM0 = 0x18`.
