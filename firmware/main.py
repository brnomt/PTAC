# -*- coding: utf-8 -*-
"""
PTAC — Pi Pico Firmware Entry Point (MicroPython)

Command protocol over UART0 (USB serial / GP0-GP1):
  Host (Pi Zero 2W) -> Pico:  text command terminated by newline
  Pico -> Host:               response terminated by newline

Commands:
  INIT              — Initialize and configure CC1101
  TX:<hex>          — Transmit packet (hex-encoded bytes)
  RX:<timeout_ms>   — Receive packet with timeout
  RSSI              — Read RSSI
  STATUS            — Read MARCSTATE
  RESET             — Reset CC1101
  SLEEP             — Sleep mode
  WAKE              — Wake from sleep
  VER               — Firmware version
  MORSE:<text>      — Send text as CW (Morse code) over RF
"""

from machine import Pin
from cc1101_spi import CC1101, TimeoutError
import time
import sys
import select
import binascii

# ── Firmware version ────────────────────────────────────────────────────────
FIRMWARE_VERSION = "0.2.0"

# ── LED for status indication ───────────────────────────────────────────────
led = Pin("LED", Pin.OUT)

# ── Initialize CC1101 ───────────────────────────────────────────────────────
radio = CC1101(spi_bus=0, cs_pin=5, gdo0_pin=6, gdo2_pin=7)


# ── Command handlers ────────────────────────────────────────────────────────

def cmd_init():
    """Initialize the CC1101 with PTAC configuration."""
    try:
        info = radio.initialize()
        return f"OK INIT partnum=0x{info['partnum']:02X} version=0x{info['version']:02X} marcstate={info['marcstate']}"
    except Exception as e:
        return f"ERR INIT {e}"


def cmd_tx(hex_data: str):
    """Transmit a packet. hex_data is hex-encoded bytes (e.g., 'AABBCC')."""
    try:
        payload = bytes.fromhex(hex_data)
        if len(payload) > 255:
            return f"ERR TX payload too long ({len(payload)} > 255)"
        radio.send(payload)
        return f"OK TX {len(payload)} bytes"
    except TimeoutError:
        return "ERR TX timeout"
    except Exception as e:
        return f"ERR TX {e}"


def cmd_rx(timeout_ms: int):
    """Receive a packet with timeout."""
    try:
        packet = radio.receive(timeout_ms=timeout_ms)
        hex_packet = binascii.hexlify(packet).decode()
        return f"OK RX {hex_packet}"
    except TimeoutError as e:
        return f"ERR RX timeout: {e}"
    except ValueError as e:
        # Loss-class failure (CRC fail, FIFO overflow, truncated packet):
        # report it as a timeout so the host's ARQ treats the frame as
        # lost and retransmits, instead of surfacing a radio fault (BUG-37).
        return f"ERR RX timeout (packet lost: {e})"
    except Exception as e:
        return f"ERR RX {e}"


def cmd_rssi():
    """Read RSSI."""
    raw, dbm = radio.get_rssi()
    return f"OK RSSI raw={raw} dbm={dbm:.1f}"


def cmd_status():
    """Read MARCSTATE."""
    state, name = radio.get_marcstate()
    return f"OK STATUS marcstate={name} ({state})"


def cmd_reset():
    """Reset the CC1101."""
    radio.reset()
    return "OK RESET"


def cmd_sleep():
    """Put CC1101 to sleep."""
    radio.sleep()
    return "OK SLEEP"


def cmd_wake():
    """Wake CC1101."""
    radio.wake()
    return "OK WAKE"


def cmd_ver():
    """Firmware version."""
    return f"OK VER {FIRMWARE_VERSION}"


def cmd_morse(text: str):
    """Send CW Morse code."""
    try:
        radio.send_morse(text)
        return "OK MORSE"
    except Exception as e:
        return f"ERR MORSE {e}"


# ── Command dispatch ────────────────────────────────────────────────────────

COMMANDS = {
    "INIT": cmd_init,
    "TX": cmd_tx,
    "RX": cmd_rx,
    "RSSI": cmd_rssi,
    "STATUS": cmd_status,
    "RESET": cmd_reset,
    "SLEEP": cmd_sleep,
    "WAKE": cmd_wake,
    "VER": cmd_ver,
    "MORSE": cmd_morse,
}


def dispatch(line: str) -> str:
    """Parse and execute a command line. Returns response string."""
    try:
        line = line.strip()
        if not line:
            return "ERR empty command"

        parts = line.split(":", 1)
        cmd_name = parts[0].upper()
        arg = parts[1] if len(parts) > 1 else ""

        handler = COMMANDS.get(cmd_name)
        if handler is None:
            return f"ERR unknown command: {cmd_name}"

        # Special handling for commands with arguments
        if cmd_name == "TX":
            if not arg:
                return "ERR TX missing hex data"
            return handler(arg)
        elif cmd_name == "RX":
            try:
                timeout = int(arg) if arg else 2000
            except ValueError:
                return f"ERR RX invalid timeout: {arg}"
            return handler(timeout)
        elif cmd_name == "MORSE":
            if not arg:
                return "ERR MORSE missing text"
            return handler(arg)
        else:
            return handler()
    except Exception as e:
        return f"ERR dispatch: {e}"


# ── Main loop ───────────────────────────────────────────────────────────────

def main():
    """Main firmware loop — process UART commands from host."""
    led.value(1)  # LED on = firmware running

    # Flash LED 3 times to indicate startup
    for _ in range(3):
        led.value(0)
        time.sleep_ms(100)
        led.value(1)
        time.sleep_ms(100)

    print("PTAC Pico Firmware v" + FIRMWARE_VERSION)
    print("READY")

    while True:
        # Check if data is available on stdin (USB serial)
        if select.select([sys.stdin], [], [], 0.01)[0]:
            line = sys.stdin.readline()
            if line:
                response = dispatch(line)
                print(response)
                led.toggle()  # Toggle LED on each command


if __name__ == "__main__":
    main()