# -*- coding: utf-8 -*-
"""
PTAC — CC1101 SPI Driver for Raspberry Pi Pico (MicroPython)

Implements low-level SPI communication with the CC1101 transceiver.
Handles register read/write, burst access, strobe commands, and FIFO ops.

Hardware wiring (Pico <-> CC1101):
    GP2  (SPI0 SCK)  -> SCLK
    GP3  (SPI0 TX)   -> MOSI (SI)
    GP4  (SPI0 RX)   -> MISO (SO)
    GP5  (SPI0 CSn)  -> CSN
    GP6              -> GDO0 (optional, interrupt/packet-ready)
    GP7              -> GDO2 (optional)

CC1101 SPI protocol:
    - Address byte: R/W | BURST | ADDR[5:0]
      R/W: 1=read, 0=write
      BURST: 1=burst access
    - SPI Mode 0 (CPOL=0, CPHA=0), max 10 MHz
"""

from machine import Pin, SPI
import time

# ── CC1101 Register Addresses ───────────────────────────────────────────────
# Configuration registers (write-only from SPI perspective)
CC1101_IOCFG2   = 0x00
CC1101_IOCFG1   = 0x01
CC1101_IOCFG0   = 0x02
CC1101_FIFOTHR  = 0x03
CC1101_SYNC1    = 0x04
CC1101_SYNC0    = 0x05
CC1101_PKTLEN   = 0x06
CC1101_PKTCTRL1 = 0x07
CC1101_PKTCTRL0 = 0x08
CC1101_ADDR     = 0x09
CC1101_CHANNR   = 0x0A
CC1101_FSCTRL1  = 0x0B
CC1101_FSCTRL0  = 0x0C
CC1101_FREQ2    = 0x0D
CC1101_FREQ1    = 0x0E
CC1101_FREQ0    = 0x0F
CC1101_MDMCFG4  = 0x10
CC1101_MDMCFG3  = 0x11
CC1101_MDMCFG2  = 0x12
CC1101_MDMCFG1  = 0x13
CC1101_MDMCFG0  = 0x14
CC1101_DEVIATN  = 0x15
CC1101_MCSM2    = 0x16
CC1101_MCSM1    = 0x17
CC1101_MCSM0    = 0x18
CC1101_FOCCFG   = 0x19
CC1101_BSCFG    = 0x1A
CC1101_AGCCTRL2 = 0x1B
CC1101_AGCCTRL1 = 0x1C
CC1101_AGCCTRL0 = 0x1D
CC1101_WOREVT1  = 0x1E
CC1101_WOREVT0  = 0x1F
CC1101_WORCTRL  = 0x20
CC1101_FREND1   = 0x21
CC1101_FREND0   = 0x22
CC1101_FSCAL3   = 0x23
CC1101_FSCAL2   = 0x24
CC1101_FSCAL1   = 0x25
CC1101_FSCAL0   = 0x26
CC1101_RCCTRL1  = 0x27
CC1101_RCCTRL0  = 0x28
CC1101_FSTEST   = 0x29
CC1101_PTEST    = 0x2A
CC1101_AGCTEST  = 0x2B
CC1101_TEST2    = 0x2C
CC1101_TEST1    = 0x2D
CC1101_TEST0    = 0x2E

# Status registers (read-only)
CC1101_PARTNUM    = 0x30  # Expected: 0x00
CC1101_VERSION    = 0x31  # Expected: 0x14 (v20) or similar
CC1101_FREQEST    = 0x32
CC1101_LQI        = 0x33
CC1101_RSSI       = 0x34
CC1101_MARCSTATE  = 0x35
CC1101_WORTIME1   = 0x36
CC1101_WORTIME0   = 0x37
CC1101_PKTSTATUS  = 0x38
CC1101_VCO_VC_DAC = 0x39
CC1101_TXBYTES    = 0x3A
CC1101_RXBYTES    = 0x3B
CC1101_RCCTRL1_STAT = 0x3C
CC1101_RCCTRL0_STAT = 0x3D

# Strobe commands
CC1101_SRES     = 0x30  # Reset chip
CC1101_SFSTXON  = 0x31  # Enable/calibrate frequency synthesizer
CC1101_SXOFF    = 0x32  # Turn off crystal oscillator
CC1101_SCAL     = 0x33  # Calibrate frequency synthesizer & turn it off
CC1101_SRX      = 0x34  # Enable RX
CC1101_STX      = 0x35  # Enable TX
CC1101_SIDLE    = 0x36  # Exit RX/TX, turn off freq synthesizer
CC1101_SWOR     = 0x38  # Start automatic RX polling (Wake-on-Radio)
CC1101_SPWD     = 0x39  # Enter power-down mode
CC1101_SFRX     = 0x3A  # Flush RX FIFO
CC1101_SFTX     = 0x3B  # Flush TX FIFO
CC1101_SWORRST  = 0x3C  # Reset real-time clock
CC1101_SNOP     = 0x3D  # No operation

# FIFO access
CC1101_TXFIFO   = 0x3F  # Write-only
CC1101_RXFIFO   = 0x3F  # Read-only (same address, different R/W)

# SPI addressing
CC1101_WRITE_SINGLE = 0x00
CC1101_READ_SINGLE  = 0x80
CC1101_WRITE_BURST  = 0x40
CC1101_READ_BURST   = 0xC0

# MarcState values
MARC_STATE_SLEEP        = 0x00
MARC_STATE_IDLE         = 0x01
MARC_STATE_XOFF         = 0x02
MARC_STATE_VCOON_MC     = 0x03
MARC_STATE_REGON_MC     = 0x04
MARC_STATE_MANCAL       = 0x05
MARC_STATE_VCOON        = 0x06
MARC_STATE_REGON        = 0x07
MARC_STATE_STARTCAL     = 0x08
MARC_STATE_BWBOOST      = 0x09
MARC_STATE_FS_LOCK      = 0x0A
MARC_STATE_IFADCON      = 0x0B
MARC_STATE_ENDCAL       = 0x0C
MARC_STATE_RX           = 0x0D
MARC_STATE_RX_END       = 0x0E
MARC_STATE_RX_RST       = 0x0F
MARC_STATE_TXRX_SWITCH  = 0x10
MARC_STATE_RXFIFO_OVERFLOW  = 0x11
MARC_STATE_FSTXON       = 0x12
MARC_STATE_TX           = 0x13
MARC_STATE_TX_END       = 0x14
MARC_STATE_RXTX_SWITCH  = 0x15
MARC_STATE_TXFIFO_UNDERFLOW = 0x16


class CC1101SPI:
    """Low-level SPI driver for CC1101 on Raspberry Pi Pico."""

    def __init__(self, sck=2, mosi=3, miso=4, csn=5, gdo0=6, gdo2=7):
        self._csn = Pin(csn, Pin.OUT, value=1)
        self._gdo0 = Pin(gdo0, Pin.IN)
        self._gdo2 = Pin(gdo2, Pin.IN)
        self._spi = SPI(
            0,
            baudrate=4_000_000,
            polarity=0,
            phase=0,
            bits=8,
            sck=Pin(sck),
            mosi=Pin(mosi),
            miso=Pin(miso),
        )
        self._tx_packets = 0
        self._rx_packets = 0
        self._tx_errors = 0
        self._rx_errors = 0

    # ── SPI primitives ──────────────────────────────────────────────────

    def _select(self):
        self._csn.value(0)

    def _deselect(self):
        self._csn.value(1)

    def _spi_transfer(self, data: bytes) -> bytes:
        """Full-duplex SPI transfer."""
        return self._spi.read(len(data), data)

    # ── Register access ─────────────────────────────────────────────────

    def write_reg(self, addr: int, value: int):
        """Write a single byte to a CC1101 register."""
        self._select()
        self._spi_transfer(bytes([CC1101_WRITE_SINGLE | addr, value]))
        self._deselect()

    def read_reg(self, addr: int) -> int:
        """Read a single byte from a CC1101 register."""
        self._select()
        result = self._spi_transfer(bytes([CC1101_READ_SINGLE | addr, 0x00]))
        self._deselect()
        return result[1]

    def write_burst(self, addr: int, data: bytes):
        """Write multiple bytes starting at a CC1101 register (burst mode)."""
        self._select()
        self._spi_transfer(bytes([CC1101_WRITE_BURST | addr]) + data)
        self._deselect()

    def read_burst(self, addr: int, length: int) -> bytes:
        """Read multiple bytes starting at a CC1101 register (burst mode)."""
        self._select()
        self._spi_transfer(bytes([CC1101_READ_BURST | addr]))
        result = self._spi.read(length, 0x00)
        self._deselect()
        return result

    # ── Strobe commands ─────────────────────────────────────────────────

    def strobe(self, cmd: int):
        """Send a strobe command to the CC1101."""
        self._select()
        self._spi_transfer(bytes([cmd]))
        self._deselect()

    def reset(self):
        """Hardware reset via SRES strobe."""
        self.strobe(CC1101_SRES)
        time.sleep_ms(1)

    # ── FIFO access ─────────────────────────────────────────────────────

    def write_tx_fifo(self, data: bytes):
        """Write packet data to TX FIFO (burst mode)."""
        self.write_burst(CC1101_TXFIFO, data)

    def read_rx_fifo(self, length: int) -> bytes:
        """Read packet data from RX FIFO (burst mode)."""
        return self.read_burst(CC1101_RXFIFO, length)

    # ── State helpers ───────────────────────────────────────────────────

    @property
    def marc_state(self) -> int:
        """Current MARC state (main radio state machine)."""
        return self.read_reg(CC1101_MARCSTATE) & 0x1F

    @property
    def rssi(self) -> int:
        """Raw RSSI register value."""
        return self.read_reg(CC1101_RSSI)

    @property
    def lqi(self) -> int:
        """Link Quality Indicator (last received packet)."""
        return self.read_reg(CC1101_LQI) & 0x7F

    @property
    def partnum(self) -> int:
        """Chip part number (should be 0x00)."""
        return self.read_reg(CC1101_PARTNUM)

    @property
    def version(self) -> int:
        """Chip version (should be 0x14 for CC1101 v20)."""
        return self.read_reg(CC1101_VERSION)

    @property
    def gdo0(self) -> int:
        return self._gdo0.value()

    @property
    def gdo2(self) -> int:
        return self._gdo2.value()

    # ── Statistics ──────────────────────────────────────────────────────

    def stats(self) -> dict:
        return {
            "tx_packets": self._tx_packets,
            "rx_packets": self._rx_packets,
            "tx_errors": self._tx_errors,
            "rx_errors": self._rx_errors,
            "rssi": self.rssi,
            "marc_state": self.marc_state,
        }

    def _inc_tx(self):  self._tx_packets += 1
    def _inc_rx(self):  self._rx_packets += 1
    def _inc_tx_err(self):  self._tx_errors += 1
    def _inc_rx_err(self):  self._rx_errors += 1