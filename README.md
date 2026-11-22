# 🎯 PTAC - Protocolo de Transmisión de Archivos Críticos

> **PoC experimental funcional** — sistema embebido hardware-software: protocolo de 4 capas sobre plataforma de hardware base, con validación RF de laboratorio (≤100 m a 0 dBm). UNAB, Ingeniería en Computación e Informática.
>
> **Encuadre:** el **objeto principal** es PTAC (arquitectura, capas, integridad, trazabilidad, comportamiento). El hardware (Pi Zero 2W + Pico + CC1101) es la **plataforma experimental** de implementación y validación —dentro del alcance—, no un producto industrial certificado. No se diseña RF de antenas/propagación de campo (trabajo futuro). Disciplina: computación / ingeniería de software; RS como algoritmo sobre GF(2⁸).
>
> **Naturaleza:** no es radio operacional SENAPRED. Evidencia: 308 tests + E2E 9 escenarios (loopback); lab RF **35–38 kbps de payload** en aire (90,7–98,6 kbps efectivos con LZ4 2,6×, FER 1,4 %, SHA-256 OK; 2026-10-26). Campañas FER/PDR/alcance de campo siguen abiertas. Catástrofes = motivación / trabajo futuro.
>
> **Normativo:** restricciones legales informan el diseño (p. ej. sin cifrado; HMAC opcional). Certificación/habilitación comercial = fuera de esta etapa. Lab: RE 1985/2017 SRD ≤10 mW / 0 dBm. Campo futuro: permiso experimental SUBTEL (`compliance/`).
>
> *Autenticidad sin Ocultamiento* — Integrity > Robustness > Speed. SHA-256: match or discard.

![PTAC](https://img.shields.io/badge/PTAC-Protocol-blue.svg) ![Hardware](https://img.shields.io/badge/Hardware-Pi_Zero_2W_+_Pico-green.svg) ![RF](https://img.shields.io/badge/RF-433.95_MHz-orange.svg)

---

## 📖 Table of Contents
1. [Overview](#-overview)
2. [Hardware Architecture](#-hardware-architecture)
3. [Installation & Flashing](#-installation--flashing)
   - [Host Setup (Raspberry Pi Zero 2W)](#host-setup-raspberry-pi-zero-2w)
   - [Firmware Setup (Raspberry Pi Pico)](#firmware-setup-raspberry-pi-pico)
4. [CLI Usage Guide](#-cli-usage-guide)
5. [How It Works (The 4-Layer Stack)](#-how-it-works)
6. [Development & Testing](#-development--testing)
7. [Technical Documentation (`docs/`)](docs/README.md)

---

## 🌋 Overview

**PTAC** is an **experimental functional PoC** of an **embedded hardware-software system**: a 4-layer RF file-transfer protocol on a base hardware platform, with laboratory validation **up to 100 m at 0 dBm**. The primary object of development and evaluation is the protocol; the selected hardware is the experimental platform used to implement and validate it. It is **not** a fielded SENAPRED radio. Disaster coordination remains **motivation / future work**.

Operating in the **433.95 MHz** ISM band using **2-GFSK at 250 kbps**, the stack prioritizes integrity over speed. A received file is accepted only if its **SHA-256 matches the original bit-for-bit**; otherwise it is **discarded**. Reed-Solomon FEC and Selective-Repeat ARQ protect the link.

> 🔬 **Validated vs. open.** Loopback: 308 tests + 9-scenario E2E. Lab RF (2026-10-26): **35–38 kbps of payload on air** (90.7–98.6 kbps effective on a 2.6×-compressible file, FER 1.4 %, PDR 98.6 %, SHA-256 OK); earlier per-frame-ACK runs measured 14–15 kbps (2026-09-23). Field range and systematic RF FER/PDR campaigns remain open — not product guarantees.

> ⚡ Firmware **v0.7.0** uses a **binary UART protocol at 921600 baud** (no hex ASCII). Lab RF measured ≈**14–15 kbps** with per-frame ACK (2026-09-23) and **35–38 kbps of payload** with block ACK (2026-10-26), always with SHA-256 OK; older ~20–25 kbps figures were hex@115200 estimates. See [`PTAC.md`](PTAC.md) → "Métricas y Rendimiento".

---

## 🔩 Hardware Architecture

The hardware is a **proposed base / minimal functional test bench** for laboratory validation — cheap and portable — and each PTAC node costs under **$60 USD**. It consists of three main components. Note: this is the minimum functional hardware for lab validation; the **operator final** is responsible for antennas and RF deployment (future work), not this project.

| Component | Role | Specifications |
|---|---|---|
| **Raspberry Pi Zero 2W** | Main Host / Orchestrator | Runs the Python PTAC stack, SQLite, and CLI. |
| **Raspberry Pi Pico (RP2040)** | Radio Controller | Runs MicroPython firmware (**v0.7.0**) to manage real-time SPI communication with the radio. |
| **CC1101 (Texas Instruments)** | RF Transceiver | 433.95 MHz, 2-GFSK, 250 kbps, 0 dBm (lab mode). |

### Wiring Diagram (Pico ↔ CC1101)

| Raspberry Pi Pico | CC1101 | Function |
|-------------------|--------|---------|
| `GP2` (Pin 4)     | `SCLK` | SPI Clock |
| `GP3` (Pin 5)     | `MOSI` | SPI Master Out Slave In |
| `GP4` (Pin 6)     | `MISO` | SPI Master In Slave Out |
| `GP5` (Pin 7)     | `CSN`  | SPI Chip Select |
| `GP6` (Pin 9)     | `GDO0` | Interrupt / Sync word detection |
| `3V3(OUT)` (Pin 36)| `VCC` | Power (3.3V, **DO NOT USE 5V!**) |
| `GND` (Pin 38)    | `GND`  | Common Ground |

*The Pi Zero 2W connects to the Pi Pico via USB (binary Serial/UART at **921600** bps, firmware v0.7.0).*

---

## 🛠️ Installation & Flashing

### Host Setup (Raspberry Pi Zero 2W)

1. Clone the repository and install the Python dependencies:
   ```bash
   git clone <URL-del-repositorio>
   cd PTAC
   pip install -r requirements.txt
   ```
   *(Core dependencies: `reedsolo`, `lz4`, `pyserial`, `pyserial-asyncio`. Optional: `pyyaml` for config, `rich` + `textual` for the terminal UI.)*

2. Generate the default configuration file:
   ```bash
   python3 main.py config --generate
   ```

### Firmware Setup (Raspberry Pi Pico)

The Pico runs a custom MicroPython firmware (**v0.7.0**, binary UART @ 921600) that acts as a UART-to-SPI bridge for the CC1101, including 64-byte FIFO streaming for packets larger than 64 B (BUG-37).

1. **Install MicroPython on the Pico**:
   - Hold the `BOOTSEL` button on the Pico while plugging it into your computer via USB.
   - Download the official MicroPython `.uf2` file from [micropython.org](https://micropython.org/download/rp2-pico/).
   - Drag and drop the `.uf2` file onto the `RPI-RP2` drive that appears.

2. **Flash the PTAC Firmware**:
   We provide a helper script using `mpremote` to copy the firmware files to the Pico.
   ```bash
   cd firmware/
   ./flash.sh
   ```
   *On Windows run the same flasher directly — `flash.sh` is just a
   wrapper around it, so there is one implementation for every OS:*
   ```powershell
   python .\firmware\flash.py
   python .\firmware\flash.py --bootsel   # recover a board with a broken filesystem
   ```
   *It needs `pyserial` and `mpremote` (`python -m pip install pyserial mpremote`).*

3. **Verify**: The Pico's onboard LED will flash 3 times on boot, indicating the firmware is running and waiting for UART commands from the Host.

---

## 💻 CLI Usage Guide

The `main.py` script is the primary entry point for using the PTAC protocol.

### Send a File
```bash
python3 main.py send /path/to/tactical_map.pdf
```
*Key options:*
- `--peer`: address/name of the receiving node, recorded locally (default: "RF")
- `--station`: this station's name, sent in FILE_META so the receiver records it as its peer (default: the `--identify` callsign, else the hostname)
- `--compression`: override compression algorithm (default: `lz4`)
- `--skip-syn`: simplex mode (omit the SYN/SYN-ACK handshake)
- `--no-size-limit`: disable the ~7.5 MB limit (lab toggle)
- `--hmac-key`: HMAC-SHA256/64 pre-shared key (hex). The effective key comes from this flag or, when it is absent, from `hmac_key` in `ptac_config.yaml`; the CLI flag takes precedence. HMAC is active only when an effective key exists — a key in the YAML alone (no flags) activates HMAC end-to-end, while `hmac_enabled` without a key signs nothing
- `--identify <callsign>`: transmit Morse code ID before sending
- `--baudrate`: UART baudrate (default: auto)
- `--loopback`: run in loopback simulation mode (no hardware)

### Receive a File
```bash
python3 main.py receive --output-dir ./received_files
```
*Options: `--skip-syn`, `--hmac-key`, `--timeout`, `--loopback`, `--baudrate`, `--compression`, `--reply-guard-ms` (default 20: wait this long after hearing a frame before replying, so a slow sender host has re-armed RX).*

`--timeout` (default 300 s) bounds the **whole receive session**: the SYN/FILE_META
waits *and* the DATA phase, whose no-progress budget is derived from the deadline
remaining when FILE_META arrives (BUG-36).

### Identify Station (Morse)
```bash
python3 main.py identify <callsign>
```

### View Transfer Status & Metrics
All transfers are logged to a local SQLite database (`ptac_sessions.db`).
```bash
# List all historical sessions
python3 main.py status

# View detailed metrics for a specific session
python3 main.py status --session-id <UUID>
```

### Run an End-to-End Simulation
You can test the entire protocol stack entirely in software (without a Pi Pico or CC1101) by using the Loopback Radio simulator:
```bash
python3 main.py test --size 50000 --error-rate 0.01 --burst-errors 8 --half-duplex
```
*Options: `--size`, `--error-rate`, `--ber`, `--burst-errors`, `--latency`, `--half-duplex`, `--compression`, `--live` / `--no-live`.*

On an interactive terminal this draws a **compact live dashboard for both ends of the
simulated link at once** — Node A (TX) and Node B (RX) side by side, each with its own
bars, ARQ counters, FER/PDR, rates and RTT/RTO, plus one shared log panel underneath
(the compact form of the single-node dashboard used by `send`/`receive`). It is on
only when stdout is a terminal; `--live` forces it (one final snapshot when output is
redirected) and `--no-live` disables it.

The exit code is `0` only when the transfer completes and the SHA-256 matches. A failed transfer (TX or RX error) or a hash mismatch returns a non-zero exit code, so CI and scripts can trust it.

### System Info
```bash
python3 main.py info
```

---

## 🧠 How It Works

PTAC implements a custom 4-layer OSI-inspired stack tailored for critical RF environments.

### 1. Application Layer
- **Compression**: Files are compressed using LZ4 to reduce airtime.
- **Integrity**: A complete SHA-256 hash of the *original* file is calculated before transmission. Lab success = exact match; otherwise the file is discarded. `FILE_ACK` is sent only after the hash succeeds (BUG-38).
- **Metadata**: JSON metadata (name, size, hash) is sent in a dedicated `FILE_META` frame.

### 2. Transport Layer (ARQ)
- **Fragmentation**: The compressed file is fragmented into small chunks (≤162 bytes).
- **Selective-Repeat ARQ**: Uses a sliding window (size 16, block ACK every 16 frames). If a packet is lost, only that specific packet is retransmitted (NACK), up to 5 times.
- **Adaptive Timeout**: Uses an Exponentially Weighted Moving Average (EWMA) based on the round-trip time (RTT) to dynamically adjust ACK timeouts.

### 3. Link Layer (FEC & Interleaving)
This layer ensures that corrupted bits over the air can be repaired without needing a retransmission.
- **Reed-Solomon RS(240,178)**: a shortened RS(255,193) code that corrects up to 31 bytes per 240-byte block (34.8% overhead).
- **CRC-16 inside the FEC block** ("CRC-inside-FEC"): Reed-Solomon corrects first, then the CRC validates the cleaned block — so FEC always gets a chance to repair before validation.
- **Block Interleaving (depth 16)**: scatters errors *within* each codeword. Currently single-codeword (no extra burst protection — see BUG-39); kept for future multi-codeword interleaving at zero cost.
- **Software CRC-16-CCITT**: added on top of the CC1101's hardware CRC as defense-in-depth.

### 4. Physical Layer
- **CC1101 Driver**: The Pi Pico firmware configures the CC1101 registers via SPI for 2-GFSK at 250 kbps, handles variable-length packet transmission (with 64-byte FIFO streaming), and reads RSSI/LQI metrics.

---

## 🧪 Development & Testing

We use `pytest` for rigorous unit and integration testing.

```bash
# Run the full test suite (308 tests; run it on tests/ — the loose test_*.py
# scripts in the repo root are not part of the suite and fail on import)
python3 -m pytest tests/ -v

# Run the End-to-End (E2E) protocol pipeline test
python3 tests/test_e2e.py --suite
```

### Self-Tests
Each layer module contains an executable `__main__` block that acts as a standalone sandbox test:
```bash
python3 -m ptac.link.codec       # Tests CRC, RS, and Interleaving
python3 -m ptac.transport.arq    # Tests ARQ logic and Window management
```

---

*Developed by Bruno Moraga Torres — Ingeniería en Computación e Informática, UNAB (2026).*
