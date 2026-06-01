# -*- coding: utf-8 -*-
"""
PTAC — Pi Pico Firmware: CC1101 SPI Driver (MicroPython)

Este módulo controla el transceptor CC1101 conectado al Pi Pico vía SPI.
Expone comandos por UART para que el Pi Zero 2W (host) envíe/reciba paquetes.

Hardware:
  - Pi Pico (RP2040)
  - CC1101 (433.95 MHz, 2-GFSK, 250 kbps)
  - SPI0: SCK=GP2, MOSI=GP3, MISO=GP4, CSN=GP5
  - GDO0=GP6 (interrupción de paquete recibido), GDO2=GP7 (opcional)

Protocolo UART (115200 8N1):
  - Host -> Pico:  comando + newline
  - Pico -> Host: respuesta + newline

Comandos:
  INIT              — inicializar y configurar el CC1101
  TX:<hex_bytes>    — transmitir paquete (bytes en hex)
  RX:<timeout_ms>   — recibir paquete con timeout
  RSSI              — leer nivel de señal actual
  STATUS            — leer estado del CC1101 (MARCSTATE)
  RESET             — reiniciar el CC1101
  SLEEP             — poner CC1101 en modo sleep
  WAKE              — despertar CC1101
"""

class TimeoutError(Exception):
    """Exception raised when an operation times out."""
    pass

from machine import Pin, SPI
import time
import select
import sys

# ─── CC1101 Register Map (subset) ───────────────────────────────────────────

# Configuration registers
CC1101_IOCFG0   = 0x00
CC1101_IOCFG2   = 0x02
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

# Status registers
CC1101_PARTNUM     = 0x30
CC1101_VERSION     = 0x31
CC1101_FREQEST     = 0x32
CC1101_LQI         = 0x33
CC1101_RSSI        = 0x34
CC1101_MARCSTATE   = 0x35
CC1101_WORTIME1    = 0x36
CC1101_WORTIME0    = 0x37
CC1101_PKTSTATUS   = 0x38
CC1101_VCO_VC_DAC  = 0x39
CC1101_TXBYTES     = 0x3A
CC1101_RXBYTES     = 0x3B
CC1101_RCCTRL1_STAT = 0x3C
CC1101_RCCTRL0_STAT = 0x3D

# Command strobes
CC1101_SRES    = 0x30
CC1101_SFSTXON = 0x31
CC1101_SXOFF   = 0x32
CC1101_SCAL    = 0x33
CC1101_SRX     = 0x34
CC1101_STX     = 0x35
CC1101_SIDLE   = 0x36
CC1101_SWOR    = 0x38
CC1101_SPWD    = 0x39
CC1101_SFRX    = 0x3A
CC1101_SFTX    = 0x3B
CC1101_SWORRST = 0x3C
CC1101_SNOP    = 0x3D

# Burst access
CC1101_FIFO_RD  = 0x80 | 0x3F  # Burst read FIFO
CC1101_FIFO_WR  = 0x40 | 0x3F  # Burst write FIFO

# MARCSTATE values
MARCSTATE_SLEEP       = 0x00
MARCSTATE_IDLE        = 0x01
MARCSTATE_XOFF        = 0x02
MARCSTATE_VCOON_MC    = 0x03
MARCSTATE_REGON_MC    = 0x04
MARCSTATE_MANCAL      = 0x05
MARCSTATE_VCOON       = 0x06
MARCSTATE_REGON       = 0x07
MARCSTATE_STARTCAL    = 0x08
MARCSTATE_BWBOOST     = 0x09
MARCSTATE_FS_LOCK     = 0x0A
MARCSTATE_IFADCON     = 0x0B
MARCSTATE_ENDCAL      = 0x0C
MARCSTATE_RX          = 0x0D
MARCSTATE_RX_END      = 0x0E
MARCSTATE_RX_RST      = 0x0F
MARCSTATE_TXRX_SWITCH = 0x10
MARCSTATE_RXFIFO_OVERFLOW = 0x11
MARCSTATE_FSTXON      = 0x12
MARCSTATE_TX          = 0x13
MARCSTATE_TX_END      = 0x14
MARCSTATE_RXTX_SWITCH = 0x15
MARCSTATE_TXFIFO_UNDERFLOW = 0x16

MARCSTATE_NAMES = {
    0x00: "SLEEP", 0x01: "IDLE", 0x02: "XOFF",
    0x03: "VCOON_MC", 0x04: "REGON_MC", 0x05: "MANCAL",
    0x06: "VCOON", 0x07: "REGON", 0x08: "STARTCAL",
    0x09: "BWBOOST", 0x0A: "FS_LOCK", 0x0B: "IFADCON",
    0x0C: "ENDCAL", 0x0D: "RX", 0x0E: "RX_END",
    0x0F: "RX_RST", 0x10: "TXRX_SWITCH", 0x11: "RXFIFO_OVERFLOW",
    0x12: "FSTXON", 0x13: "TX", 0x14: "TX_END",
    0x15: "RXTX_SWITCH", 0x16: "TXFIFO_UNDERFLOW",
}


class CC1101:
    """MicroPython driver for the CC1101 sub-1GHz transceiver."""

    # ── PTAC Radio Configuration (433.95 MHz, 2-GFSK, 250 kbps) ──────────
    # Generated with SmartRF Studio for 26 MHz crystal
    PTAC_CONFIG = [
        (CC1101_IOCFG0,   0x06),   # GDO0 asserts on sync word detection
        (CC1101_IOCFG2,   0x07),   # GDO2 asserts on packet CRC OK (optional)
        (CC1101_FIFOTHR,  0x47),   # RX FIFO threshold = 64 bytes, TX = 56
        (CC1101_SYNC1,    0xD3),   # Sync word high byte
        (CC1101_SYNC0,    0x91),   # Sync word low byte (0xD391)
        (CC1101_PKTLEN,   0xFF),   # Max packet length (variable length mode)
        (CC1101_PKTCTRL1, 0x04),   # Append status, no addr check
        (CC1101_PKTCTRL0, 0x05),   # Variable length mode, CRC-16 enabled
        (CC1101_ADDR,     0x00),   # Device address (not used)
        (CC1101_CHANNR,   0x00),   # Channel 0
        (CC1101_FSCTRL1,  0x06),   # IF = 152.3 kHz
        (CC1101_FSCTRL0,  0x00),
        (CC1101_FREQ2,    0x10),   # Base frequency = 433.95 MHz
        (CC1101_FREQ1,    0xB1),
        (CC1101_FREQ0,    0x50),
        (CC1101_MDMCFG4,  0x2D),   # DRATE_E = 13, DRATE_M = 45 → 250 kbps
        (CC1101_MDMCFG3,  0x3B),   # DRATE_M[7:0]
        (CC1101_MDMCFG2,  0x13),   # 2-GFSK, 30/32 sync bits
        (CC1101_MDMCFG1,  0x22),   # FEC disabled, 4 preamble bytes
        (CC1101_MDMCFG0,  0xF8),   # Channel spacing (not critical)
        (CC1101_DEVIATN,  0x62),   # Deviation = 158 kHz
        (CC1101_MCSM2,    0x07),   # RX_TIME = 0, timeout disabled
        (CC1101_MCSM1,    0x30),   # CCA_MODE=0, go to IDLE after TX/RX
        (CC1101_MCSM0,    0x18),   # Autocal on IDLE->TX/RX, PO_TIMEOUT=2
        (CC1101_FOCCFG,   0x16),   # Frequency offset comp
        (CC1101_BSCFG,    0x6C),   # Bit sync config
        (CC1101_AGCCTRL2, 0x43),   # AGC: 42 dB target
        (CC1101_AGCCTRL1, 0x40),   # Carrier sense relative threshold
        (CC1101_AGCCTRL0, 0x91),   # Filter length, wait time
        (CC1101_WOREVT1,  0x87),   # WOR (not used)
        (CC1101_WOREVT0,  0x6B),
        (CC1101_WORCTRL,  0xF8),
        (CC1101_FREND1,   0x56),   # PA power, LNA settings
        (CC1101_FREND0,   0x10),   # LODIV = /2
        (CC1101_FSCAL3,   0xE9),
        (CC1101_FSCAL2,   0x2A),
        (CC1101_FSCAL1,   0x00),
        (CC1101_FSCAL0,   0x1F),
        (CC1101_RCCTRL1,  0x41),
        (CC1101_RCCTRL0,  0x00),
        (CC1101_FSTEST,   0x59),
        (CC1101_PTEST,    0x7F),
        (CC1101_AGCTEST,  0x3F),
        (CC1101_TEST2,    0x81),
        (CC1101_TEST1,    0x35),
        (CC1101_TEST0,    0x09),
    ]

    def __init__(self, spi_bus=0, cs_pin=5, gdo0_pin=6, gdo2_pin=7):
        """Initialize SPI and GPIO for CC1101."""
        self._spi = SPI(
            spi_bus,
            baudrate=4_000_000,  # 4 MHz (CC1101 max is ~10 MHz)
            polarity=0,
            phase=0,
            bits=8,
            sck=Pin(2),
            mosi=Pin(3),
            miso=Pin(4),
        )
        self._cs = Pin(cs_pin, Pin.OUT, value=1)
        self._gdo0_pin_num = gdo0_pin
        self._gdo0 = Pin(gdo0_pin, Pin.IN)
        self._gdo2 = Pin(gdo2_pin, Pin.IN)
        self._initialized = False

    # ── SPI low-level helpers ────────────────────────────────────────────

    def _select(self):
        self._cs.value(0)

    def _deselect(self):
        self._cs.value(1)

    def _spi_write(self, addr, data=None):
        """Write to a register. If data is None, read the register."""
        self._select()
        time.sleep_us(1)
        if data is None:
            # Read: 2-byte full-duplex transaction
            # Byte 1: send addr|0x80, receive status byte
            # Byte 2: send dummy 0x00, receive register value
            wbuf = bytes([addr | 0x80, 0x00])
            rbuf = bytearray(2)
            self._spi.write_readinto(wbuf, rbuf)
            self._deselect()
            return rbuf[1]  # rbuf[0]=status, rbuf[1]=register value
        else:
            # Write: send addr, then data byte
            self._spi.write(bytes([addr, data]))
            self._deselect()
            return None

    def _spi_write_burst(self, addr, data):
        """Burst write to FIFO or configuration."""
        self._select()
        self._spi.write(bytes([addr | 0x40]) + data)
        self._deselect()

    def _spi_read_status(self, addr):
        """Read a status register (0x30-0x3D). Requires read+burst bit (0xC0).
        
        Implements CC1101 Silicon Errata workaround:
        Read the register until two consecutive reads match to avoid corrupted
        bytes caused by SPI/Crystal clock domain crossing.
        """
        self._select()
        time.sleep_us(1)
        res1 = self._spi.read(1, addr | 0xC0)
        self._deselect()
        
        while True:
            self._select()
            time.sleep_us(1)
            res2 = self._spi.read(1, addr | 0xC0)
            self._deselect()
            if res1 == res2:
                break
            res1 = res2
            
        return res1[0] if res1 else None

    def _spi_read_burst(self, addr, n):
        """Burst read from FIFO or configuration."""
        self._select()
        time.sleep_us(1)
        self._spi.write(bytes([addr | 0xC0]))
        result = self._spi.read(n)
        self._deselect()
        return result

    def _command_strobe(self, strobe):
        """Send a command strobe."""
        self._select()
        self._spi.write(bytes([strobe]))
        self._deselect()

    # ── Public API ───────────────────────────────────────────────────────

    def reset(self):
        """Hardware reset the CC1101 via SRES strobe."""
        self._select()
        self._spi.write(bytes([CC1101_SRES]))
        self._deselect()
        time.sleep_ms(5)  # Wait for reset to complete
        self._initialized = False

    def configure(self, config=None):
        """Write the full PTAC configuration to CC1101 registers."""
        if config is None:
            config = self.PTAC_CONFIG

        for addr, value in config:
            self._spi_write(addr, value)

        self._initialized = True

    def verify_chip(self):
        """Verify CC1101 is present by reading PARTNUM and VERSION."""
        partnum = self._spi_read_status(CC1101_PARTNUM)
        version = self._spi_read_status(CC1101_VERSION)
        return partnum, version  # Expected: partnum=0x00, version=0x14 (or similar)

    def get_marcstate(self):
        """Read the current MARCSTATE (radio state machine)."""
        state = self._spi_read_status(CC1101_MARCSTATE)
        return state, MARCSTATE_NAMES.get(state, "UNKNOWN")

    def get_rssi(self):
        """Read RSSI register (raw value)."""
        raw = self._spi_read_status(CC1101_RSSI)
        # RSSI_dBm = (raw / 2) - RSSI_offset (typically ~74 for 433 MHz)
        if raw >= 128:
            rssi_dbm = (raw - 256) / 2.0 - 74.0
        else:
            rssi_dbm = raw / 2.0 - 74.0
        return raw, rssi_dbm

    def initialize(self):
        """Full initialization sequence for PTAC operation."""
        self.reset()
        partnum, version = self.verify_chip()
        if partnum != 0x00:
            raise RuntimeError(f"CC1101 not detected: PARTNUM=0x{partnum:02X}")

        self.configure()
        self._command_strobe(CC1101_SIDLE)
        time.sleep_ms(1)

        state, name = self.get_marcstate()
        return {
            "partnum": partnum,
            "version": version,
            "marcstate": name,
        }

    def send(self, payload: bytes):
        """Transmit a packet via the CC1101.

        Args:
            payload: Raw bytes to transmit (max 255 bytes including length byte).
                     The first byte should be the packet length.
        """
        if not self._initialized:
            raise RuntimeError("CC1101 not initialized")

        if len(payload) > 255:
            raise ValueError(f"Payload too long: {len(payload)} bytes (max 255)")

        # Flush TX FIFO
        self._command_strobe(CC1101_SFTX)

        # Write packet to TX FIFO (variable length mode: first byte = length)
        self._spi_write_burst(CC1101_FIFO_WR, payload)

        # Enter TX mode
        self._command_strobe(CC1101_STX)

        # Wait for GDO0 to go high (sync word sent, packet transmitted)
        start = time.ticks_ms()
        while not self._gdo0.value():
            if time.ticks_diff(time.ticks_ms(), start) > 100:
                self._command_strobe(CC1101_SFTX)
                self._command_strobe(CC1101_SIDLE)
                raise TimeoutError("TX timeout: GDO0 never asserted")
            time.sleep_us(10)

        # Wait for GDO0 to go low (packet fully transmitted)
        while self._gdo0.value():
            if time.ticks_diff(time.ticks_ms(), start) > 200:
                break
            time.sleep_us(10)

        # Return to IDLE
        self._command_strobe(CC1101_SIDLE)

    def receive(self, timeout_ms: int = 2000) -> bytes:
        """Receive a packet from the CC1101.

        Args:
            timeout_ms: Maximum time to wait for a packet.

        Returns:
            Raw bytes received (excluding RSSI/LQI/CRC status bytes).

        Raises:
            TimeoutError: No packet received within timeout.
        """
        if not self._initialized:
            raise RuntimeError("CC1101 not initialized")

        # Flush RX FIFO
        self._command_strobe(CC1101_SFRX)

        # Enter RX mode
        self._command_strobe(CC1101_SRX)

        # Wait for GDO0 to go high (sync word detected)
        start = time.ticks_ms()
        while not self._gdo0.value():
            if time.ticks_diff(time.ticks_ms(), start) > timeout_ms:
                self._command_strobe(CC1101_SIDLE)
                raise TimeoutError("RX timeout: no sync word detected")

        # Wait for GDO0 to go low (packet fully received)
        while self._gdo0.value():
            if time.ticks_diff(time.ticks_ms(), start) > timeout_ms + 200:
                break
            time.sleep_us(10)

        # Read RX FIFO
        # First byte = packet length (in variable length mode)
        rxbytes = self._spi_read_status(CC1101_RXBYTES)
        rxbytes &= 0x7F  # Mask overflow bit (bit 7)
        if rxbytes == 0:
            self._command_strobe(CC1101_SIDLE)
            return b""

        # Read the full FIFO
        packet = self._spi_read_burst(CC1101_FIFO_RD, rxbytes)

        # Return to IDLE
        self._command_strobe(CC1101_SIDLE)

        # PKTCTRL1=0x04 appends 2 status bytes: RSSI + LQI|CRC_OK
        if rxbytes >= 3:
            lqi_byte = packet[-1]
            crc_ok = (lqi_byte & 0x80) != 0
            if not crc_ok:
                raise ValueError("CRC check failed on received packet")
            # Strip length byte (first) and status bytes (last 2)
            return bytes(packet[1:-2])
        
        # If packet too short for status bytes, return as-is
        return bytes(packet)

    def sleep(self):
        """Put CC1101 into sleep mode (SPWD)."""
        self._command_strobe(CC1101_SPWD)

    def wake(self):
        """Wake CC1101 from sleep and recalibrate."""
        self._command_strobe(CC1101_SIDLE)
        time.sleep_ms(1)
        self._command_strobe(CC1101_SCAL)
        time.sleep_ms(1)

    def send_morse(self, callsign: str, wpm: int = 20):
        """Send a callsign via CW (Morse code) using OOK/ASK modulation.
        
        Temporarily reconfigures the CC1101 to asynchronous serial mode
        and directly toggles the TX carrier via the GDO0 pin.
        """
        MORSE_CODE = {
            'A': '.-', 'B': '-...', 'C': '-.-.', 'D': '-..', 'E': '.',
            'F': '..-.', 'G': '--.', 'H': '....', 'I': '..', 'J': '.---',
            'K': '-.-', 'L': '.-..', 'M': '--', 'N': '-.', 'O': '---',
            'P': '.--.', 'Q': '--.-', 'R': '.-.', 'S': '...', 'T': '-',
            'U': '..-', 'V': '...-', 'W': '.--', 'X': '-..-', 'Y': '-.--',
            'Z': '--..', '0': '-----', '1': '.----', '2': '..---',
            '3': '...--', '4': '....-', '5': '.....', '6': '-....',
            '7': '--...', '8': '---..', '9': '----.', '/': '-..-.',
        }
        
        # Calculate dot time based on WPM (PARIS standard)
        dot_ms = int(1200 / wpm)
        
        # Save old configuration
        old_mdmcfg2 = self._spi_write(CC1101_MDMCFG2 | 0x80)
        old_pktctrl0 = self._spi_write(CC1101_PKTCTRL0 | 0x80)
        
        # Set CC1101 to OOK (0x30) and Asynchronous serial mode (0x32)
        self._spi_write(CC1101_MDMCFG2, 0x30)
        self._spi_write(CC1101_PKTCTRL0, 0x32)
        
        # Configure GDO0 as an output to drive the TX signal directly
        self._gdo0 = Pin(self._gdo0_pin_num, Pin.OUT, value=0)
        
        # Start TX (will output pure carrier when GDO0 is HIGH)
        self._command_strobe(CC1101_STX)
        time.sleep_ms(10) # Wait for PLL lock
        
        for char in callsign.upper():
            if char in MORSE_CODE:
                code = MORSE_CODE[char]
                for symbol in code:
                    self._gdo0.value(1) # Carrier ON
                    time.sleep_ms(dot_ms if symbol == '.' else dot_ms * 3)
                    self._gdo0.value(0) # Carrier OFF
                    time.sleep_ms(dot_ms) # Intra-character gap
                time.sleep_ms(dot_ms * 2) # Inter-character gap (1 + 2 = 3 total)
            elif char == ' ':
                time.sleep_ms(dot_ms * 6) # Inter-word gap (1 + 6 = 7 total)
                
        # Return to IDLE
        self._command_strobe(CC1101_SIDLE)
        
        # Restore pin and registers
        self._gdo0 = Pin(self._gdo0_pin_num, Pin.IN)
        self._spi_write(CC1101_IOCFG0, 0x06)
        self._spi_write(CC1101_MDMCFG2, old_mdmcfg2)
        self._spi_write(CC1101_PKTCTRL0, old_pktctrl0)
        self._spi_write(CC1101_FREND0, old_frend0)
        # Restore original PATABLE (single entry for normal operation)
        self._spi_write_burst(0x7E, bytes([0xC0]))

    def close(self):
        """Power down the CC1101."""
        self._command_strobe(CC1101_SPWD)
        self._spi.deinit()
        self._initialized = False