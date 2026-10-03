# 🔩 Hardware Architecture, BOM & Pinout

This document details the hardware components, physical pin connections, and power distribution for assembling a standard PTAC node under USD 60 (radio stack alone ≈ USD 30).

> **Scope note.** This is the **proposed base hardware / minimum functional bench** for laboratory validation of the software protocol stack. It is not a field-hardened RF product: antenna optimization, RF front-end tuning, and real-world deployment are the responsibility of the final operator (future work). The BOM below is a reference build; unit prices are approximate and vary with market conditions. Cap. III lists the radio stack (&lt; USD 30); this table is the **full node** including storage and power (&lt; USD 60).

---

## 🛒 Bill of Materials (BOM)

| Component | Recommended Model | Function | Approx Cost (USD) |
|---|---|---|---|
| **Single Board Computer** | Raspberry Pi Zero 2W | Protocol stack orchestrator & SQLite DB | $15.00 |
| **Microcontroller** | Raspberry Pi Pico (RP2040) | Real-time SPI radio bridge & FIFO streaming | $4.00 |
| **RF Transceiver** | Texas Instruments CC1101 | Sub-1 GHz 2-GFSK transceiver module | $6.50 |
| **Antenna** | 433 MHz Omnidirectional SMA | Tuned sub-GHz whip antenna ($50\ \Omega$) | $4.00 |
| **Storage** | 16 GB MicroSD Card Class 10 | OS and session database storage | $5.00 |
| **Power Supply** | 5V / 2.5A USB Battery / LiPo | System power supply | $10.00 |
| **Cabling & Passives** | Dupont jumpers & Micro-USB cable | Serial & SPI interconnects | $2.50 |
| **Total Cost per Node** | — | Full node (radio + SD + power + cabling) | **&lt; USD 60** |

---

## 🔌 Pinout & Interconnect Diagram

### 1. Raspberry Pi Pico (RP2040) $\leftrightarrow$ CC1101 Transceiver (SPI)

| Pico Pin (RP2040) | Physical Pin | CC1101 Pin | Signal Name | Description |
|---|---|---|---|---|
| `GP2` | Pin 4 | `SCLK` | SPI Clock | SPI Clock ($\le 4$ MHz) |
| `GP3` | Pin 5 | `MOSI` | SPI MOSI | Master Out Slave In |
| `GP4` | Pin 6 | `MISO` | SPI MISO | Master In Slave Out |
| `GP5` | Pin 7 | `CSN` | Chip Select | Active-low chip select |
| `GP6` | Pin 9 | `GDO0` | Interrupt / Sync | Packet sync detection |
| `3V3(OUT)` | Pin 36 | `VCC` | Power (3.3V) | **DO NOT CONNECT TO 5V!** |
| `GND` | Pin 38 | `GND` | Ground | Common Ground Reference |

### 2. Raspberry Pi Zero 2W $\leftrightarrow$ Raspberry Pi Pico (Serial UART)
Connected via direct USB-OTG cable (emulated CDC-ACM Serial) or GPIO UART pins at **921600 baud, 8N1, binary framing (firmware v0.4.2)**.

```
┌─────────────────────────────────────────────────────────┐
│                       PTAC NODE                         │
│                                                         │
│  ┌──────────────────┐         UART 921600 binary           │
│  │ Raspberry Pi     │◄─────────────────────────────────►│
│  │ Zero 2W          │                                   │
│  │ (Python Stack)   │         ┌──────────────────────┐  │
│  └──────────────────┘         │ Raspberry Pi Pico    │  │
│                               │ (MicroPython FW)     │  │
│                               └──────────┬───────────┘  │
│                                          │ SPI ≤ 4 MHz  │
│                               ┌──────────▼───────────┐  │
│                               │ CC1101 Transceiver   │  │
│                               │ (433.95 MHz 2-GFSK)  │  │
│                               └──────────┬───────────┘  │
│                                          │              │
│                               ┌──────────▼───────────┐  │
│                               │ 433 MHz Antenna      │  │
│                               └──────────────────────┘  │
└─────────────────────────────────────────────────────────┘
```
