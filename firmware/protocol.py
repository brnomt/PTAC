# -*- coding: utf-8 -*-
"""
PTAC — Pi Pico Firmware: UART Protocol (MicroPython)

Serial protocol between Raspberry Pi Zero 2W (host) and Pi Pico (RF co-processor).

Frame format (binary, host → Pico and Pico → host):
    ┌───────┬──────┬─────────┬──────────┬────────┐
    │ Magic │ Cmd  │ Payload │ Payload  │ CRC-8  │
    │ 0xAB  │ 1 B  │ Length  │ 0..252 B │ 1 B    │
    │ 1 B   │      │ 1 B     │          │        │
    └───────┴──────┴─────────┴──────────┴────────┘

Commands (host → Pico):
    T — Transmit packet (payload = raw bytes to send over RF)
    R — Receive packet  (payload = timeout_ms as 2-byte little-endian)
    I — Initialize      (payload = empty — resets & configures CC1101)
    S — Status          (payload = empty — returns RSSI, LQI, MARC state)
    F — Flush           (payload = empty — flush RX FIFO, go to RX mode)

Responses (Pico → host):
    t — TX done          (payload = empty)
    r — RX data          (payload = received bytes)
    n — RX timeout       (payload = empty, no packet received)
    i — Init done        (payload = partnum:version as 2 bytes)
    s — Status           (payload = RSSI(1B) + LQI(1B) + MARC(1B))
    f — Flush done       (payload = empty)
    e — Error            (payload = error message as ASCII)

Baud rate: 115200 (configurable via BAUD constant)
"""

import struct
from machine import UART, Pin

# ── Constants ─────────────────────────────────────────────────────────────
MAGIC = 0xAB
BAUD = 115200
MAX_PAYLOAD = 252

# Commands (host → Pico)
CMD_TX   = ord('T')
CMD_RX   = ord('R')
CMD_INIT = ord('I')
CMD_STAT = ord('S')
CMD_FLUSH = ord('F')

# Responses (Pico → host)
RSP_TX_OK    = ord('t')
RSP_RX_DATA  = ord('r')
RSP_RX_TIMEO = ord('n')
RSP_INIT_OK  = ord('i')
RSP_STATUS   = ord('s')
RSP_FLUSH_OK = ord('f')
RSP_ERROR    = ord('e')

# ── CRC-8 (Dallas/Maxim) ──────────────────────────────────────────────────

def _crc8(data: bytes) -> int:
    """CRC-8-ATM (poly 0x07)."""
    crc = 0x00
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


# ── Frame encode / decode ─────────────────────────────────────────────────

def encode_frame(cmd: int, payload: bytes) -> bytes:
    """Build a protocol frame ready for UART TX."""
    plen = len(payload)
    if plen > MAX_PAYLOAD:
        raise ValueError(f"Payload too long: {plen} > {MAX_PAYLOAD}")
    header = bytes([MAGIC, cmd, plen])
    crc_input = bytes([cmd, plen]) + payload
    crc = _crc8(crc_input)
    return header + payload + bytes([crc])


def decode_frame(data: bytes) -> tuple[int, bytes] | None:
    """
    Try to decode a frame. Returns (cmd, payload) or None if invalid.
    Handles partial / corrupted frames gracefully.
    """
    if len(data) < 4:
        return None
    if data[0] != MAGIC:
        return None
    cmd = data[1]
    plen = data[2]
    if len(data) < 3 + plen + 1:
        return None  # incomplete
    payload = data[3:3 + plen]
    received_crc = data[3 + plen]
    crc_input = bytes([cmd, plen]) + payload
    expected_crc = _crc8(crc_input)
    if received_crc != expected_crc:
        return None  # CRC mismatch
    return cmd, payload


# ── Protocol handler ──────────────────────────────────────────────────────

class ProtocolHandler:
    """
    Reads frames from UART, dispatches to CC1101, sends responses.

    Usage on Pico main.py:
        from cc1101_spi import CC1101, PTAC_CONFIG
        from protocol import ProtocolHandler

        radio = CC1101()
        radio.initialize(PTAC_CONFIG)

        handler = ProtocolHandler(radio)
        handler.run()
    """

    def __init__(self, radio, uart_id: int = 0, tx_pin: int = 0, rx_pin: int = 1):
        self._radio = radio
        self._uart = UART(uart_id, baudrate=BAUD, tx=Pin(tx_pin), rx=Pin(rx_pin))
        self._buf = bytearray()

    def _read_frame(self) -> tuple[int, bytes] | None:
        """Non-blocking read: accumulate UART bytes, try to decode a frame."""
        while self._uart.any():
            b = self._uart.read(1)
            if b:
                self._buf.append(b[0])

        # Try to find MAGIC
        while len(self._buf) > 0 and self._buf[0] != MAGIC:
            self._buf.pop(0)

        if len(self._buf) < 4:
            return None

        cmd = self._buf[1]
        plen = self._buf[2]
        frame_len = 3 + plen + 1  # MAGIC + cmd + plen + payload + crc
        if len(self._buf) < frame_len:
            return None  # wait for more bytes

        frame_bytes = bytes(self._buf[:frame_len])
        self._buf = self._buf[frame_len:]  # consume

        result = decode_frame(frame_bytes)
        if result is None:
            # CRC failed or invalid — discard and try again
            return None
        return result

    def _send_response(self, rsp_cmd: int, payload: bytes = b""):
        """Encode and send a response frame."""
        frame = encode_frame(rsp_cmd, payload)
        self._uart.write(frame)

    def _handle_init(self) -> bytes:
        """Initialize the radio and return chip info."""
        from cc1101_spi import PTAC_CONFIG
        self._radio.initialize(PTAC_CONFIG)
        partnum = self._radio.get_partnum()
        version = self._radio.get_version()
        return bytes([partnum, version])

    def _handle_tx(self, payload: bytes):
        """Transmit a packet."""
        self._radio.send_packet(payload)

    def _handle_rx(self, timeout_ms: int) -> bytes | None:
        """Receive a packet with timeout."""
        return self._radio.receive_packet(timeout_ms)

    def _handle_status(self) -> bytes:
        """Return RSSI, LQI, MARC state."""
        rssi = self._radio.get_rssi()
        lqi = self._radio.get_lqi()
        marc = self._radio.get_marc_state()
        return bytes([rssi, lqi, marc])

    def process_one(self):
        """Read one frame and dispatch. Non-blocking."""
        result = self._read_frame()
        if result is None:
            return
        cmd, payload = result

        try:
            if cmd == CMD_INIT:
                info = self._handle_init()
                self._send_response(RSP_INIT_OK, info)
            elif cmd == CMD_TX:
                self._handle_tx(payload)
                self._send_response(RSP_TX_OK)
            elif cmd == CMD_RX:
                # Payload = 2-byte little-endian timeout_ms
                if len(payload) >= 2:
                    timeout_ms = struct.unpack('<H', payload[:2])[0]
                else:
                    timeout_ms = 500
                data = self._handle_rx(timeout_ms)
                if data is not None:
                    self._send_response(RSP_RX_DATA, data)
                else:
                    self._send_response(RSP_RX_TIMEO)
            elif cmd == CMD_STAT:
                info = self._handle_status()
                self._send_response(RSP_STATUS, info)
            elif cmd == CMD_FLUSH:
                self._radio.idle()
                self._radio.flush_rx()
                self._radio._cmd_strobe(0x34)  # SRX — start RX
                self._send_response(RSP_FLUSH_OK)
            else:
                self._send_response(RSP_ERROR, f"Unknown cmd: {chr(cmd)}".encode())
        except Exception as exc:
            self._send_response(RSP_ERROR, str(exc).encode())

    def run(self):
        """Main loop: process frames forever."""
        while True:
            self.process_one()