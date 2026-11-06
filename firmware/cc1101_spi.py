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

Protocolo UART (binario, 921600 8N1 — ver main.py para el framing):
  - Host -> Pico:  [CMD:1][LEN:2 LE][PAYLOAD:LEN]
  - Pico -> Host:  [STATUS:1][LEN:2 LE][PAYLOAD:LEN]

Comandos (payloads binarios, sin hex):
  0x01 INIT              — inicializar y configurar el CC1101
  0x02 TX:<raw bytes>    — transmitir paquete (payload = bytes crudos)
  0x13 RX:<timeout_ms>   — recibir paquete con timeout (payload = 2B LE)
  0x04 RSSI              — leer nivel de señal actual
  0x05 STATUS            — leer estado del CC1101 (MARCSTATE)
  0x06 RESET             — reiniciar el CC1101
  0x07 SLEEP             — poner CC1101 en modo sleep
  0x08 WAKE              — despertar CC1101
  0x09 VER               — versión del firmware
  0x0A MORSE             — enviar texto como CW (Morse)
"""

class TimeoutError(Exception):
    """Exception raised when an operation times out."""
    pass


class CRCError(ValueError):
    """Packet arrived with a bad CC1101 CRC — the payload is kept anyway.

    The link layer above carries RS(240,178), which can repair up to 31 wrong
    bytes per block, plus its own CRC-16 to decide whether the repair worked.
    Dropping the frame here threw away the only frames that FEC exists to
    rescue, which on a marginal link is the difference between transferring and
    not transferring.  CRC_AUTOFLUSH is off (PKTCTRL1=0x04), so the bytes are
    still in the FIFO for us to hand up.  Stays a ValueError so existing
    loss-class handling keeps working if nobody looks at .payload.
    """

    def __init__(self, payload):
        super().__init__("CRC check failed on received packet")
        self.payload = payload

from machine import Pin, SPI
import gc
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
CC1101_PATABLE  = 0x3E         # PA power table (burst write, 8 bytes)
CC1101_FIFO_RD  = 0x80 | 0x3F  # Burst read FIFO
CC1101_FIFO_WR  = 0x40 | 0x3F  # Burst write FIFO

# PA table entries for 433 MHz (CC1101 datasheet, Table 39).
# FREND0 = 0x10 → PA_POWER = 0 → the radio uses PA index 0.
CC1101_PA_LEVELS_433 = {
    10:  0xC2,   # +10 dBm  (default 0xC6 ≈ +10 dBm also)
     7:  0xCB,   # +7 dBm
     5:  0x85,   # +5 dBm
     0:  0x51,   # 0 dBm
    -10: 0x34,   # -10 dBm (lowest listed for 433 MHz)
}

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

_TX_DONE_STATES = (MARCSTATE_IDLE, MARCSTATE_RX, MARCSTATE_RX_END,
                   MARCSTATE_RX_RST, MARCSTATE_RXFIFO_OVERFLOW)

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
        (CC1101_FIFOTHR,  0x07),   # TX FIFO thr≈33 B — refill early while streaming
        (CC1101_SYNC1,    0xD3),   # Sync word high byte
        (CC1101_SYNC0,    0x91),   # Sync word low byte (0xD391)
        (CC1101_PKTLEN,   0xFF),   # Max packet length (variable length mode)
        (CC1101_PKTCTRL1, 0x04),   # Append status, no addr check
        (CC1101_PKTCTRL0, 0x05),   # Variable length mode, CRC-16 enabled
        (CC1101_ADDR,     0x00),   # Device address (not used)
        (CC1101_CHANNR,   0x00),   # Channel 0
        # IF = 0x0C * fxosc/2^10 = 304.7 kHz. The RX filter is 542 kHz wide, so
        # the signal must sit at IF ~ BW/2: with 152 kHz the lower FSK tone
        # (IF - 127 kHz deviation = 25 kHz) fell next to DC and the first bytes
        # after the sync word flipped bits (bench 2026-11-06: 90 % -> 100 % exact
        # frames, and FREQOFF stopped mattering). 0x0C is TI's value for 250 kbps.
        (CC1101_FSCTRL1,  0x0C),
        (CC1101_FSCTRL0,  0x00),
        (CC1101_FREQ2,    0x10),   # Base frequency = 433.95 MHz
        (CC1101_FREQ1,    0xB1),
        (CC1101_FREQ0,    0x4D),
        (CC1101_MDMCFG4,  0x2D),   # CHANBW≈541.7 kHz (E=0,M=2); DRATE_E=13 → 250 kbps
        (CC1101_MDMCFG3,  0x3B),   # DRATE_M[7:0]
        (CC1101_MDMCFG2,  0x13),   # 2-GFSK, 30/32 sync bits
        (CC1101_MDMCFG1,  0x22),   # FEC disabled, 4 preamble bytes
        (CC1101_MDMCFG0,  0xF8),   # Channel spacing (not critical)
        (CC1101_DEVIATN,  0x62),   # Deviation = 127 kHz ((8+2)·2^6·fxtal/2^17, SWRS061)
        (CC1101_MCSM2,    0x07),   # RX_TIME = 0, timeout disabled
        # CCA_MODE=0 (always clear), RXOFF_MODE=RX, TXOFF_MODE=RX: the radio
        # stays listening after a packet and drops straight back into RX after
        # a TX — no host round trip in which the node is deaf (continuous RX).
        # send() always strobes STX from IDLE, so CCA never gates it anyway.
        (CC1101_MCSM1,    0x0F),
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
            baudrate=8_000_000,  # 8 MHz (CC1101 abs max ~10 MHz) — refill FIFO before RF drains it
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
        # Pre-allocated FIFO write buffer (1 address byte + a full FIFO) so the
        # TX refill loop never allocates — see _fifo_write_fast.
        self._txbuf = bytearray(1 + self.FIFO_SIZE)
        self._txmv = memoryview(self._txbuf)
        # Same for RX: a whole wire frame (length + 255 payload + RSSI/LQI) so
        # the drain loop never allocates either.  self._spi.read(n) used to
        # build a fresh object per burst and bytearray.extend kept regrowing,
        # which fed the GC mid-packet and overflowed the 64-byte RX FIFO.
        self._alloc_rx()
        self._rdcmd = bytes([CC1101_FIFO_RD | 0xC0])
        # Pre-built SPI buffers for the hot paths: status reads and strobes.
        self._sw = bytearray(2)
        self._sr = bytearray(2)
        self._st = bytearray(1)
        # Quality of the last packet heard — see receive().
        self.last_rssi_raw = None
        self.last_lqi = None
        self.last_crc_ok = None
        self.last_freqest = None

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

    def _status_once(self, addr):
        """One status-register read, allocation-free (pre-built 2-byte buffers).

        Measured on the PTAC boards: the old per-call ``bytes([...])`` +
        ``bytearray(2)`` (+ a closure) cost 287 µs a read, and the drain loop
        does several per pass — at 250 kbps the 64-byte RX FIFO fills in 2 ms.
        No CS settle sleep: CHIP_RDYn is only slow out of SLEEP/XOFF, and the
        TX hot path has run without it since BUG-37.
        """
        w = self._sw
        w[0] = addr | 0xC0
        self._cs.value(0)
        self._spi.write_readinto(w, self._sr)
        self._cs.value(1)
        return self._sr[1]

    def _spi_read_status(self, addr, stable=True):
        """Read a status register (0x30-0x3D). Requires read+burst bit (0xC0).

        Two-byte transaction: header clocks out chip status; dummy clocks the
        register value.

        *stable*: when True (init/VERSION/MARCSTATE), repeat until two reads
        match (CC1101 errata).  When False (TXBYTES/RXBYTES in the streaming
        hot path), return a single read — the errata loop was so slow the TX
        FIFO underflowed mid-frame and RX starved the host (cmd=0x3 silence).
        """
        res1 = self._status_once(addr)
        if not stable:
            return res1
        for _ in range(8):
            res2 = self._status_once(addr)
            if res1 == res2:
                return res1
            res1 = res2
        raise RuntimeError("SPI status read unstable (CC1101 wiring?)")

    def _spi_read_burst(self, addr, n):
        """Burst read from FIFO or configuration."""
        self._select()
        time.sleep_us(1)
        self._spi.write(bytes([addr | 0xC0]))
        result = self._spi.read(n)
        self._deselect()
        return result

    def _command_strobe(self, strobe):
        """Send a command strobe (allocation-free)."""
        self._st[0] = strobe
        self._cs.value(0)
        self._spi.write(self._st)
        self._cs.value(1)

    # ── Public API ───────────────────────────────────────────────────────

    def reset(self):
        """Hardware reset the CC1101 via SRES strobe."""
        self._select()
        self._spi.write(bytes([CC1101_SRES]))
        self._deselect()
        time.sleep_ms(5)  # Wait for reset to complete
        self._initialized = False
        self._listen = self._armed = self._tx_pending = False
        self._rxq_count = 0  # nothing heard before a reset belongs to anyone

    def configure(self, config=None):
        """Write the full PTAC configuration to CC1101 registers."""
        if config is None:
            config = self.PTAC_CONFIG

        for addr, value in config:
            self._spi_write(addr, value)

        self._initialized = True

    def set_tx_power_dbm(self, dbm: int):
        """Write the PATABLE so TX output ≈ dbm at 433 MHz (index 0 active).

        FREND0 = 0x10 keeps PA_POWER = 0, so the first table entry is what
        the PA actually uses. -10 dBm ≈ 100 m range drop of 20 dB vs +10 dBm.
        """
        entry = CC1101_PA_LEVELS_433.get(dbm)
        if entry is None:
            raise ValueError(f"unsupported TX power {dbm} dBm; "
                             f"valid: {sorted(CC1101_PA_LEVELS_433, reverse=True)}")
        # PATABLE is 8 bytes; fill all with the same setting (single-index PA).
        self._spi_write_burst(CC1101_PATABLE, bytes([entry]) * 8)

    def verify_chip(self):
        """Verify CC1101 is present by reading PARTNUM and VERSION."""
        partnum = self._spi_read_status(CC1101_PARTNUM)
        version = self._spi_read_status(CC1101_VERSION)
        return partnum, version  # Expected: partnum=0x00, version=0x14 (or similar)

    def _read_volatile(self, addr):
        """Status register that moves on its own while in RX (FREQEST, RSSI).

        The errata double-read in _spi_read_status(stable=True) assumes the
        value is settled; in continuous RX the FOC keeps re-estimating FREQEST
        on noise (FOCCFG FOC_BS_CS_GATE=0) and RSSI tracks the channel, so two
        reads may never agree — that raised "SPI status read unstable" and
        killed transfers on firmware 0.5.0.  Take agreement if it comes,
        otherwise the latest read: a slightly stale value, never an exception.
        """
        prev = self._spi_read_status(addr, stable=False)
        for _ in range(3):
            cur = self._spi_read_status(addr, stable=False)
            if cur == prev:
                break
            prev = cur
        return prev

    def get_marcstate(self):
        """Read the current MARCSTATE (radio state machine)."""
        state = self._read_volatile(CC1101_MARCSTATE)  # RX↔RX_END while listening
        return state, MARCSTATE_NAMES.get(state, "UNKNOWN")

    def get_rssi(self):
        """Read RSSI register (raw value)."""
        raw = self._read_volatile(CC1101_RSSI)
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
        # Floating MISO reads 0x00/0x00 — PARTNUM check alone is not enough.
        if version == 0x00:
            raise RuntimeError(
                "CC1101 not detected: VERSION=0x00 (check SPI wiring / 3V3)"
            )

        self.configure()
        self._command_strobe(CC1101_SIDLE)
        time.sleep_ms(1)

        # PATABLE default ≈ +10 dBm at 433 MHz; set the intended TX power.
        # 0 dBm: lab mode per ptac/config.py RF_TX_POWER_DBM, inside the SRD
        # limit (10 mW EIRP). Tested at -10 dBm on 2026-11-06 and it was strictly
        # worse (A→B went from 6 CRC-failures to 11 timeouts), so the short-range
        # frame loss on the bench was NOT receiver saturation — it was a crystal
        # offset in node A, fixed with FREQOFF (see firmware/README.md).
        self.set_tx_power_dbm(0)

        state, name = self.get_marcstate()
        return {
            "partnum": partnum,
            "version": version,
            "marcstate": name,
        }

    # The CC1101 TX/RX FIFOs are 64 bytes each, while PTAC wire frames
    # reach 245 bytes.  Both directions must therefore *stream*: feed the
    # TX FIFO as the radio drains it over the air, and drain the RX FIFO
    # as bytes land (BUG-37).
    FIFO_SIZE = 64

    # The last frame is wholly in the TX FIFO but may still be on the air
    # (0.7.0, see send()).  Class default: tests build the driver via __new__.
    _tx_pending = False

    # Continuous RX (speed plan, point 3): received packets are banked here as
    # they land, so the radio never has to wait for the host's next CMD_RX to
    # be listening.  Pre-allocated — the drain loop must not allocate (GC).
    RXQ_SLOTS = 8
    def _alloc_rx(self):
        """Frame buffers + RX queue + listen state (called from __init__)."""
        self._rxbuf = bytearray(1 + 255 + 2)  # scratch: packet dropped, queue full
        self._rxmv = memoryview(self._rxbuf)
        self._rxq_buf = [bytearray(1 + 255 + 2) for _ in range(self.RXQ_SLOTS)]
        self._rxq_mv = [memoryview(b) for b in self._rxq_buf]
        self._rxq_freqest = bytearray(self.RXQ_SLOTS)
        self._rxq_head = 0
        self._rxq_count = 0
        self._listen = False  # host asked to receive at least once
        self._armed = False   # radio known to be in RX with a clean FIFO

    def abort_to_idle(self):
        """Flush FIFOs and force IDLE — recover after underflow / Ctrl-C."""
        self._armed = False  # service_rx() re-arms if the host is listening
        self._tx_pending = False
        try:
            self._command_strobe(CC1101_SFTX)
            self._command_strobe(CC1101_SFRX)
            self._command_strobe(CC1101_SIDLE)
            time.sleep_ms(1)
        except Exception:
            pass

    def _txbytes_fast(self):
        """Single-shot TXBYTES read (no errata loop, no allocation)."""
        return self._status_once(CC1101_TXBYTES)

    def _fifo_read_into(self, dest):
        """Burst-read the RX FIFO straight into *dest* without allocating.

        Counterpart of _fifo_write_fast: no CS settle delay, no fresh buffer per
        burst, so a GC pass cannot land between the radio filling the FIFO and
        us emptying it (that showed up as RX FIFO overflows on long packets).
        """
        self._cs.value(0)
        self._spi.write(self._rdcmd)
        self._spi.readinto(dest)
        self._cs.value(1)

    def _fifo_write_fast(self, data):
        """Burst-write to TX FIFO without CS settle delay, without allocating.

        The refill path must not allocate: MicroPython's GC is triggered by
        allocation, and a collection landing inside the streaming loop stalls it
        long enough for the 250 kbps RF to drain the FIFO.  That showed up as
        underflows in a strictly periodic pattern (every ~14th packet, ~6 s
        apart) instead of at random.  ``bytes([addr]) + data`` used to copy the
        whole chunk into a fresh buffer on every single refill.
        """
        n = len(data)
        buf = self._txbuf
        buf[0] = CC1101_FIFO_WR
        buf[1:1 + n] = data
        self._cs.value(0)
        self._spi.write(self._txmv[:1 + n])
        self._cs.value(1)

    def send(self, payload: bytes):
        """Transmit a packet via the CC1101 (variable packet length mode).

        The length byte the CC1101 requires as the first FIFO byte is
        prepended here — callers pass only the raw payload (BUG-37).
        Payloads larger than the 64-byte FIFO are streamed in as the
        radio transmits.  SPI is kept tight: no errata retries / sleeps
        on the refill path (underflow at 250 kbps otherwise).

        Returns once the last byte is in the FIFO, not when it has left the
        antenna (0.7.0): from there the packet cannot underflow and finishes on
        its own, and the up-to-64 bytes still queued are ~2 ms of air the
        firmware spends reading the host's next command instead of polling.
        Whatever touches the radio next finishes this TX first (_tx_wait), so
        there is still one packet on the air at a time and none is cut short.
        """
        if not self._initialized:
            raise RuntimeError("CC1101 not initialized")
        if not payload:
            raise ValueError("Empty payload")
        if len(payload) > 255:
            raise ValueError(f"Payload too long: {len(payload)} bytes (max 255)")

        frame = bytes([len(payload)]) + payload
        view = memoryview(frame)  # slice without copying on the refill path
        self._tx_wait()

        # Always via IDLE: SFTX/SFRX are only legal there, and IDLE→TX
        # recalibrates.  0.5.0/0.5.1 tried STX straight from RX on 3 of 4 TXs
        # to skip the ~0.8 ms calibration; on hardware a packet starting to land
        # between the "nothing pending" check and the strobe made the radio
        # ignore STX, sit in RX and overflow — "TX timeout: FIFO stalled
        # (MARCSTATE=0x11 RXFIFO_OVERFLOW, fast=True)" killed the transfer.
        # Half duplex: a packet half-heard when the host decided to talk is lost
        # either way; flushing it keeps it out of the next RX.
        self._command_strobe(CC1101_SIDLE)
        self._command_strobe(CC1101_SFTX)
        self._command_strobe(CC1101_SFRX)

        # No GC here: firmware/main.py disables automatic collection and runs
        # it at points where no FIFO needs servicing (see GC policy there).

        # Prime the entire FIFO before arming TX so RF does not race an empty queue.
        first = min(self.FIFO_SIZE, len(frame))
        self._fifo_write_fast(view[:first])
        offset = first
        self._command_strobe(CC1101_STX)

        start = time.ticks_ms()
        while offset < len(frame):
            if time.ticks_diff(time.ticks_ms(), start) > 500:
                state = self._spi_read_status(CC1101_MARCSTATE, stable=False)
                self.abort_to_idle()
                raise TimeoutError(
                    "TX timeout: FIFO stalled while streaming "
                    f"(MARCSTATE=0x{state:02X} {MARCSTATE_NAMES.get(state, '?')})")
            txbytes = self._txbytes_fast()
            if txbytes & 0x80:
                self.abort_to_idle()
                raise RuntimeError("TX FIFO underflow while streaming")
            free = self.FIFO_SIZE - (txbytes & 0x7F)
            # Keep FIFO ≥ ~half full whenever possible (refill early).
            if free >= 8 or (free > 0 and offset + free >= len(frame)):
                n = min(free, len(frame) - offset)
                self._fifo_write_fast(view[offset:offset + n])
                offset += n
            # else: FIFO still full enough — spin (no sleep; RF is draining)

        self._armed = False
        self._tx_pending = True
        self._tx_t0 = time.ticks_ms()

    def _tx_poll(self):
        """One look at a pending TX: True once it is over (or there was none)."""
        if not self._tx_pending:
            return True
        state = self._spi_read_status(CC1101_MARCSTATE, stable=False)
        # TXOFF_MODE=RX: a finished TX lands in RX, not IDLE.  The RX states
        # count too: completion may be seen late (a GC pause before the next
        # TX), by when a packet can be landing or have overflowed the FIFO.
        if state in _TX_DONE_STATES:
            self._tx_pending = False
            if not self._listen:
                self._command_strobe(CC1101_SIDLE)
            # Already back in RX: the reply can land now.  An overflowed FIFO
            # needs the flush only _arm() gives it.
            self._armed = self._listen and state != MARCSTATE_RXFIFO_OVERFLOW
            return True
        if state == MARCSTATE_TXFIFO_UNDERFLOW:
            self._tx_pending = False
            self.abort_to_idle()
            raise RuntimeError("TX FIFO underflow")
        if time.ticks_diff(time.ticks_ms(), self._tx_t0) > 500:
            self._tx_pending = False
            self.abort_to_idle()
            raise TimeoutError("TX timeout: radio stuck in TX state")
        return False

    def _tx_wait(self):
        """Block until the pending TX, if any, has left the antenna."""
        while not self._tx_poll():
            time.sleep_us(20)

    def _arm(self):
        """IDLE → flush → RX.  IDLE→RX also recalibrates the synthesiser."""
        self._command_strobe(CC1101_SIDLE)
        self._command_strobe(CC1101_SFRX)
        self._command_strobe(CC1101_SRX)
        self._armed = True

    def _fail_rx(self):
        """Drop a broken packet; the next service_rx()/receive() re-arms."""
        self._command_strobe(CC1101_SIDLE)
        self._command_strobe(CC1101_SFRX)
        self._armed = False

    def _packet_pending(self):
        """Bytes in the RX FIFO (or its overflow flag), or a sync word found.

        Over SPI, not over GDO0.  Measured on the PTAC boards: forcing IOCFG2
        high lights GP6 while forcing IOCFG0 high lights nothing, i.e. the pin
        the driver was told is GDO0 is really the chip's GDO2, carrying
        IOCFG2=0x07 ("packet received, CRC OK"), which never asserts for a
        payload past the 64-byte FIFO.  PKTSTATUS bit 3 (SFD) is the same sync
        flag over SPI, so RX does not depend on any GDO pin being wired.
        """
        if self._spi_read_status(CC1101_RXBYTES, stable=False) & 0xFF:
            return True
        return bool(self._spi_read_status(CC1101_PKTSTATUS, stable=False) & 0x08)

    def service_rx(self):
        """Main-loop hook: keep listening and bank any packet that lands.

        Called between host commands, so a packet that arrives while the host
        is busy (decoding, writing to disk, building the ACK) is not lost to a
        deaf radio — it waits in the queue for the next CMD_RX.  A broken
        packet here is just a loss; the ARQ retransmits it.  Returns whether
        the radio is listening, i.e. whether the caller must keep polling fast.
        Never waits out a TX tail: it only notices when the tail is done.
        """
        if not self._tx_poll():
            return True  # still on the air: look again on the next pass
        if not self._listen:
            return False
        if not self._armed:
            self._arm()
        if self._packet_pending():
            try:
                self._drain_to_queue()
            except (ValueError, TimeoutError):
                pass
        return True

    def receive(self, timeout_ms: int = 2000) -> bytes:
        """Return the next packet heard, waiting up to *timeout_ms*.

        Starts continuous listening on first use: from then on the radio
        stays in RX between calls (RXOFF/TXOFF_MODE=RX) and service_rx()
        banks packets, so this returns at once when one is already queued.

        Raises:
            TimeoutError: Nothing heard within timeout_ms, or the packet
                stream stalled mid-reception.
            CRCError: Radio CRC failed — the payload is attached for the
                host's FEC to try (a ValueError subclass).
            ValueError: Packet lost — FIFO overflowed or the packet ended
                truncated.  Loss-class: the host maps it to a timeout so ARQ
                retransmits instead of crashing.
        """
        if not self._initialized:
            raise RuntimeError("CC1101 not initialized")
        self._listen = True  # first, so finishing a TX leaves the radio in RX
        self._tx_wait()
        start = time.ticks_ms()
        while not self._rxq_count:
            if not self._armed:
                self._arm()
            if self._packet_pending():
                self._drain_to_queue()
                continue
            if time.ticks_diff(time.ticks_ms(), start) > timeout_ms:
                raise TimeoutError("RX timeout: no sync word detected")
        return self._pop()

    def _pop(self) -> bytes:
        """Hand out the oldest banked packet and expose its quality."""
        slot = self._rxq_head
        buf = self._rxq_buf[slot]
        self._rxq_head = (slot + 1) % self.RXQ_SLOTS
        self._rxq_count -= 1
        length = buf[0]
        lqi_byte = buf[1 + length + 1]
        # Keep the quality metrics: RSSI is power and has looked fine (-55 dBm)
        # while the link was unusable, so power was never the question.  LQI is
        # how hard the demodulator had to work (lower is better) and FREQEST is
        # the estimated carrier offset of what we just heard, 1587 Hz per LSB
        # signed — the two numbers that separate "weak" from "dirty".  Stored
        # per slot: with a queue, "the last packet heard" is not the one being
        # returned.
        self.last_rssi_raw = buf[1 + length]
        self.last_lqi = lqi_byte & 0x7F
        self.last_crc_ok = bool(lqi_byte & 0x80)
        self.last_freqest = self._rxq_freqest[slot]
        payload = bytes(buf[1:1 + length])
        if not self.last_crc_ok:
            raise CRCError(payload)
        return payload

    def quality_bytes(self) -> bytes:
        """[RSSI raw][LQI | CRC_OK<<7][FREQEST] of the packet last handed out."""
        return bytes((self.last_rssi_raw & 0xFF,
                      (self.last_lqi & 0x7F) | (0x80 if self.last_crc_ok else 0),
                      self.last_freqest & 0xFF))

    def _drain_to_queue(self):
        """Read one packet out of the RX FIFO as it lands, into the queue.

        Drains the 64-byte FIFO *while* the packet arrives, so packets longer
        than the FIFO are reassembled (BUG-37).  Never reads past this packet's
        last byte: in continuous RX the next packet can already be landing
        behind it in the same FIFO.
        """
        if self._rxq_count < self.RXQ_SLOTS:
            slot = (self._rxq_head + self._rxq_count) % self.RXQ_SLOTS
            buf, mv = self._rxq_buf[slot], self._rxq_mv[slot]
        else:
            slot = -1  # queue full: still drain (or the FIFO wedges), then drop
            buf, mv = self._rxbuf, self._rxmv

        # On-air layout in variable-length mode with appended status
        # (PKTCTRL1=0x04):  [length][payload × length][RSSI][LQI|CRC_OK]
        total = 0
        expected = None   # 1 + length + 2, once the length byte is in
        eop_since = None  # first tick with end-of-packet and a dry FIFO
        drain_start = time.ticks_ms()
        while True:
            # Deadline first, for EVERY path through the loop: a RXBYTES that
            # kept reporting bytes (read with stable=False — no errata
            # double-read, too slow here) used to spin forever and the firmware
            # stopped answering the host entirely.
            if time.ticks_diff(time.ticks_ms(), drain_start) > 500:
                self._fail_rx()
                raise TimeoutError("RX timeout: packet stream stalled")
            rxbytes = self._spi_read_status(CC1101_RXBYTES, stable=False)
            if rxbytes & 0x80:  # overflow: bytes were lost — packet is garbage
                self._fail_rx()
                raise ValueError("RX FIFO overflow during reception")
            n = rxbytes & 0x7F
            if n:
                if expected is None:
                    # Length byte first, then — in the same pass, no extra
                    # RXBYTES poll (each SPI call costs ~130 µs in MicroPython
                    # and the FIFO lasts 2 ms) — the rest of what is already
                    # there, never more than this packet owes: in continuous RX
                    # the next packet can be landing right behind it.
                    self._fifo_read_into(mv[0:1])
                    total = 1
                    expected = 1 + buf[0] + 2
                    n -= 1
                    # FREQEST now, mid-packet, while the FOC is locked on this
                    # sender: after the packet the radio stays in RX and the
                    # estimator wanders on noise (measured: −135..+17 kHz
                    # scatter read at the end).  One plain read — the errata
                    # double-read never settles on a moving register.
                    freqest = self._spi_read_status(CC1101_FREQEST, stable=False)
                # Never more than this packet still owes — which also bounds a
                # garbage RXBYTES to the frame buffer (expected ≤ 258 = len(buf)).
                n = min(n, expected - total)
                if n:
                    self._fifo_read_into(mv[total:total + n])
                    total += n
                if total >= expected:
                    break
                eop_since = None
            else:
                # FIFO dry: more bytes in flight, or the packet ended.  SFD
                # (PKTSTATUS bit 3) de-asserts at the end of the packet; allow
                # a short grace after it falls for the status bytes to land.
                if self._spi_read_status(CC1101_PKTSTATUS, stable=False) & 0x08:
                    eop_since = None
                elif eop_since is None:
                    eop_since = time.ticks_ms()
                elif time.ticks_diff(time.ticks_ms(), eop_since) > 5:
                    break
                time.sleep_us(100)

        if expected is None or total < expected:
            self._fail_rx()
            raise ValueError(
                f"Truncated packet: got {total} of {expected or '?'} bytes"
            )
        if slot < 0:
            return  # dropped: the host is not draining the queue
        self._rxq_freqest[slot] = freqest
        self._rxq_count += 1

    def set_freq_offset(self, freqoff: int) -> int:
        """Program FSCTRL0 (FREQOFF): a static carrier correction, 1587 Hz/LSB.

        Same units as FREQEST, signed 8-bit, so a measured offset can be written
        straight back.  This is calibration the hardware genuinely needs: the two
        PTAC boards' crystals differ by tens of kHz, which at 250 kbps is a large
        fraction of the 127 kHz deviation and shifts the demodulator's decision
        threshold until bits flip wholesale (measured: LQI 127, the worst
        possible value, at -55 dBm).  Both TX and RX use this synthesiser, so
        correcting a board pulls both of its directions toward nominal.
        """
        if not -128 <= freqoff <= 127:
            raise ValueError(f"FREQOFF out of range: {freqoff}")
        self._tx_wait()
        self._select()
        time.sleep_us(1)
        self._spi.write(bytes([CC1101_FSCTRL0, freqoff & 0xFF]))
        self._deselect()
        self.freq_offset = freqoff
        if self._armed:
            # Continuous RX never passes through IDLE, so the synthesiser would
            # keep the old offset until the next calibration: re-arm (IDLE→RX
            # recalibrates) so a calibration sweep measures what it just set.
            self._arm()
        return freqoff

    def sleep(self):
        """Put CC1101 into sleep mode (SPWD)."""
        self._tx_wait()  # the host's last frame (often a FILE_ACK) must not be cut
        self._listen = self._armed = False
        self._command_strobe(CC1101_SPWD)

    def wake(self):
        """Wake CC1101 from sleep and recalibrate."""
        self._tx_wait()
        self._command_strobe(CC1101_SIDLE)
        time.sleep_ms(1)
        self._command_strobe(CC1101_SCAL)
        time.sleep_ms(1)

    def send_morse(self, callsign: str, wpm: int = 20):
        """Send a callsign or message in CW (Morse code) using OOK/ASK modulation.
        
        Uses direct TX mode control to key the carrier on/off.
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
        
        # Ensure we start in IDLE state
        self._tx_wait()
        self._command_strobe(CC1101_SIDLE)
        time.sleep_ms(1)
        
        for char in callsign.upper():
            if char in MORSE_CODE:
                code = MORSE_CODE[char]
                for symbol in code:
                    # Key down - enter TX mode (carrier ON)
                    self._command_strobe(CC1101_STX)
                    time.sleep_us(500)  # Wait for PLL lock (~500 us typical)
                    time.sleep_ms(dot_ms if symbol == '.' else dot_ms * 3)
                    
                    # Key up - exit TX mode (carrier OFF)
                    self._command_strobe(CC1101_SIDLE)
                    time.sleep_us(100)  # Brief settling time
                    time.sleep_ms(dot_ms) # Intra-character gap
                    
                time.sleep_ms(dot_ms * 2) # Inter-character gap (total 3 dot times)
            elif char == ' ':
                time.sleep_ms(dot_ms * 6) # Inter-word gap (total 7 dot times)
        
        # Ensure we're idle at the end
        self._command_strobe(CC1101_SIDLE)

    def close(self):
        """Power down the CC1101."""
        self._command_strobe(CC1101_SPWD)
        self._spi.deinit()
        self._initialized = False