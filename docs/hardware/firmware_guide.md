# 💾 Microcontroller Firmware Guide (RP2040)

The Raspberry Pi Pico executes dedicated MicroPython firmware (**v0.6.0**, binary UART @ **921600**) located in `firmware/`. It acts as an asynchronous bridge between the host computer's serial port and the CC1101's SPI bus (SPI @ **8 MHz**).

---

## ⚡ Key Firmware Responsibilities

1. **SPI Driver Management:** Implements full register configuration for 2-GFSK at 250 kbps, carrier calibration, and power table indexing.
2. **FIFO Streaming Engine (BUG-37):** The CC1101 hardware FIFOs are only **64 bytes** deep, while PTAC wire packets reach **243 bytes**. The firmware dynamically drains RX FIFO and feeds TX FIFO using threshold polling to prevent overflow/underflow.
3. **Station Identification (Morse CW):** Implements automated on-off keying to transmit radio amateur callsign identifiers via Morse code.

---

## 🛠️ Flashing & Installation

### Option A: Automatic Flashing via `mpremote` (Recommended)
```bash
cd firmware/
chmod +x flash.sh
./flash.sh
```

### Option B: Manual Flashing
1. Mount the Pico in bootloader mode (hold `BOOTSEL` while connecting USB).
2. Copy standard MicroPython `.uf2` image to the `RPI-RP2` mass storage drive.
3. Copy `firmware/cc1101_spi.py` and `firmware/main.py` to the root filesystem of the Pico:
```bash
mpremote cp cc1101_spi.py : && mpremote cp main.py :
mpremote reset
```

### Visual Verification
Upon successful boot, the onboard LED flashes **3 times**, indicating initialization of SPI and readiness on UART.
