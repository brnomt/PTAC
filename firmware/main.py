# -*- coding: utf-8 -*-
"""
PTAC — Pi Pico Firmware Entry Point (MicroPython)

Binary UART command protocol between host (Pi Zero 2W) and Pico (RP2040).
Replaces the old hex/text protocol (v0.2.0) to remove the ~2x hex overhead
that made the UART the throughput bottleneck (see card 62 / PTAC.md).

Frame format (host -> Pico), all integers little-endian:
    [CMD:1][LEN:2][PAYLOAD:LEN]
Commands:
    0x01 INIT    — Initialize and configure CC1101
    0x02 TX      — Transmit packet (raw bytes payload).  Since 0.7.0 the OK
                   means "whole frame in the radio FIFO, on the air", not "off
                   the air": the tail (≤64 B, ~2 ms) finishes while the next
                   command is read, and any command that touches the radio
                   waits for it first.  Commands are answered strictly in
                   order, so the host may write the next CMD_TX (or CMD_RX)
                   before reading this OK — USB/UART buffers hold it.
    0x13 RX      — Next packet heard, waiting up to timeout; payload = 2-byte LE
                   timeout_ms (0x13, NOT 0x03: 0x03 is Ctrl-C — see BUG-40).
                   From the first RX on the radio listens continuously and
                   banks packets between commands (0.5.0), so a packet that
                   lands while the host is busy is returned by the next RX.
    0x04 RSSI    — Read RSSI
    0x05 STATUS  — Read MARCSTATE
    0x06 RESET   — Reset CC1101
    0x07 SLEEP   — Sleep mode
    0x08 WAKE    — Wake from sleep
    0x09 VER     — Firmware version
    0x0A MORSE   — Send text as CW (Morse code) over RF
    0x0B REPL    — Drop to MicroPython >>> (mpremote / flash.sh)
    0x0C RXINFO  — Quality of the last packet heard: RSSI, LQI, CRC, FREQEST
    0x0D FREQOFF — Static carrier correction (FSCTRL0): [offset:1 signed]
                   [save:1 optional] — save=1 persists it to freqoff.txt
    0x0E ECHO    — Reply with the payload verbatim (host<->Pico link BER test)

Response format (Pico -> host):
    [STATUS:1][LEN:2][PAYLOAD:LEN]
Status:
    0x00 OK      — payload is the result
    0x01 ERR     — payload is an ASCII error message
    0x02 TIMEOUT — RX timeout / packet lost (loss-class, BUG-37)
"""

from machine import Pin
from cc1101_spi import CC1101, TimeoutError, CRCError
import gc
import micropython
import time
import sys
import struct
import uselect


class GoRepl(Exception):
    """Leave main() so the host gets MicroPython >>> (flash.sh / mpremote)."""


# ── Firmware version ────────────────────────────────────────────────────────
FIRMWARE_VERSION = "0.7.0"

# ── Command / status codes ─────────────────────────────────────────────────
CMD_INIT = 0x01
CMD_TX = 0x02
# 0x13, not 0x03: 0x03 is Ctrl-C.  MicroPython intercepts the interrupt char
# on stdin — it deletes the byte and schedules a KeyboardInterrupt — so every
# CMD_RX frame lost its opcode, the rest of the frame was parsed one byte off
# and the firmware wedged (BUG-40).  kbd_intr(-1) in main() is the actual fix;
# keeping RX off 0x03 also keeps the REPL usable if kbd_intr is ever restored.
CMD_RX = 0x13
CMD_RSSI = 0x04
CMD_STATUS = 0x05
CMD_RESET = 0x06
CMD_SLEEP = 0x07
CMD_WAKE = 0x08
CMD_VER = 0x09
CMD_MORSE = 0x0A
CMD_REPL = 0x0B  # drop to >>> so mpremote/flash.sh can copy files
CMD_RXINFO = 0x0C  # quality of the last packet heard (RSSI/LQI/CRC/FREQEST)
CMD_FREQOFF = 0x0D  # static carrier correction, FSCTRL0 (signed byte)
CMD_ECHO = 0x0E  # reply with the payload: measures host<->Pico link BER (card #68)

ST_OK = 0x00
ST_ERR = 0x01
ST_TIMEOUT = 0x02
# Payload arrived but the CC1101 CRC failed.  Sent up anyway: the host's link
# layer carries RS(240,178) to repair it and a CRC-16 to verify the repair.
ST_CRCFAIL = 0x03
# Flag on ST_OK / ST_CRCFAIL (0.5.2): the payload ends with 3 quality bytes —
# [RSSI raw][LQI | CRC_OK<<7][FREQEST] — of the packet it carries.  Fetching
# them with a separate CMD_RXINFO after every frame was a second host<->Pico
# round trip that, measured on hardware, cut throughput from 14.5 to 4.7 kbps.
ST_QUALITY = 0x80

# ── LED for status indication ───────────────────────────────────────────────
led = Pin("LED", Pin.OUT)

# ── ARGB status LED (WS2812 on GP16, present on the knockoff Pico boards) ───
# `neopixel` is frozen into the MicroPython RP2 build: nothing to install, no
# compilation.  Measured on this hardware, one pixel write costs 160 us (the
# 24-bit bitstream at 800 kHz plus the reset latch), not the ~30 us the bit count
# alone suggests.  Harmless against a ~120 ms frame cycle, but the same order as
# the 2 ms of headroom the 64-byte FIFO buys at 250 kbps — which is where GC
# pauses were corrupting packets earlier today.  So the colour is written only at
# state transitions, never inside the TX refill or the RX drain.
# UNVERIFIED on the project's boards.  Driving a WS2812 write on 16 candidate
# pins lit nothing, and neither did driving 23 pins as plain digital outputs
# high and low (a conventional common-anode/cathode RGB), so on these particular
# knockoffs the RGB package looks soldered but not wired to any GPIO.  The code
# stays because it is inert when wrong — NeoPixel on an unconnected pin writes
# into the void and the probe is wrapped — and because fixing it is one number
# once a multimeter finds the pin.  Meanwhile GP25 still carries the real
# indication: three blinks at boot, a toggle per command processed.
STATUS_PIN = 16
STATUS_BRIGHTNESS = 0.35   # 35%: these LEDs are painfully bright at full scale

STATUS_COLORS = {
    "boot":  (255, 255, 255),  # white  — firmware starting
    "idle":  (0, 0, 255),      # blue   — up, waiting for a host command
    "tx":    (0, 255, 0),      # green  — transmitting
    "rx":    (0, 255, 255),    # cyan   — listening
    "loss":  (255, 170, 0),    # amber  — RX timeout / packet lost (expected)
    "error": (255, 0, 0),      # red    — radio or command error
    "repl":  (255, 0, 255),    # magenta— left the loop, REPL is live
}

_status_np = None


def status_init():
    """Probe for the ARGB LED.  A board without one simply gets no colours."""
    global _status_np
    try:
        import neopixel
        _status_np = neopixel.NeoPixel(Pin(STATUS_PIN), 1)
    except Exception:
        _status_np = None


def status(state):
    """Show *state* on the ARGB LED — never fatal, never in a hot loop."""
    if _status_np is None:
        return
    try:
        r, g, b = STATUS_COLORS.get(state, (0, 0, 0))
        k = STATUS_BRIGHTNESS
        _status_np[0] = (int(r * k), int(g * k), int(b * k))
        _status_np.write()
    except Exception:
        pass

# Lazy — constructing SPI at import is fine, but keep radio out of module
# import side-effects that run before USB CDC is opened by the host.
radio = None


# ── Binary framing I/O ──────────────────────────────────────────────────────

_stdin_poll = None

# Host link (card #68).  0 = USB-CDC through stdin/stdout (default).  Set to a
# baud rate (921600) to talk to the host over hardware UART0 instead: GP0 = TX,
# GP1 = RX, crossed to the Pi Zero's GPIO15/GPIO14 (/dev/serial0), common GND.
#
# Why: stdin.buffer has no "bytes available" and no partial read.  MicroPython's
# stdio_buffer_read() loops mp_hal_stdin_rx_chr() `size` times, so read(n) AND
# readinto(buf) both block until all n arrive — the deadline-less hang of BUG-40.
# On USB-CDC the only safe read is read(1) after a poll, 0.084 ms/byte measured
# (~20 ms per 245 B frame, 70% of the frame cost).  machine.UART.any() does give
# the count, so UART reads whole chunks bounded by what is already there and can
# never block.  No flow control on the wire: run tools/host_latency.py --echo
# (CMD_ECHO) and confirm zero errors before leaving this on.  The REPL stays on
# USB, so mpremote / flash.sh still work in UART mode.
HOST_UART_BAUD = 0
HOST_UART_ID = 0
HOST_UART_TX = 0
HOST_UART_RX = 1
_uart = None

# Largest legal payload: TX caps at 255 bytes, so anything past this is a
# desynced stream, not a frame.  Bounding it is what keeps a bogus length from
# parking the firmware in a read that never completes (BUG-40).
MAX_PAYLOAD = 512
# Once the first byte of a frame has landed the rest is already on the wire:
# 515 bytes at 921600 baud is ~6 ms, so 1 s is a generous stall deadline.
FRAME_TIMEOUT_MS = 1000


def _open_uart():
    from machine import UART
    # rxbuf 1024: the default 256 is smaller than one max frame (3 + 512).
    # txbuf 1024: a 245 B reply then leaves by IRQ instead of blocking ~2.7 ms
    # at 921600 baud — time in which a listening radio would not be drained.
    return UART(HOST_UART_ID, baudrate=HOST_UART_BAUD, tx=Pin(HOST_UART_TX),
                rx=Pin(HOST_UART_RX), rxbuf=1024, txbuf=1024)


def _poll_stdin():
    global _stdin_poll
    if _stdin_poll is None:
        _stdin_poll = uselect.poll()
        _stdin_poll.register(_uart if _uart is not None else sys.stdin,
                             uselect.POLLIN)
    return _stdin_poll


def _drain_stdin(quiet_ms: int = 20) -> None:
    """Discard input until the link goes quiet — resync after a bad frame.

    Without this, the tail of a malformed frame becomes the header of the
    next one and the desync is permanent.
    """
    poll = _poll_stdin()
    for _ in range(4096):  # hard cap: never loop forever on a chatty host
        if not poll.poll(quiet_ms):
            return
        if _uart is not None:
            waiting = _uart.any()
            if waiting:
                _uart.read(waiting)
        else:
            sys.stdin.buffer.read(1)


def _read_exact_uart(n: int, timeout_ms: int) -> bytes:
    """UART twin of read_exact(): whole chunks, each bounded by any()."""
    deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
    buf = bytearray()
    poll = _poll_stdin()
    while len(buf) < n:
        waiting = _uart.any()
        if waiting:
            # Never asks for more than is already buffered, so it cannot block
            # — the property USB-CDC's stdin lacks.
            buf += _uart.read(min(waiting, n - len(buf))) or b""
        elif time.ticks_diff(deadline, time.ticks_ms()) <= 0:
            raise TimeoutError("frame read timeout")
        else:
            poll.poll(5)  # sleeps until a byte lands
    return bytes(buf)


def read_exact(n: int, timeout_ms: int) -> bytes:
    """Read exactly *n* bytes from the host link with a deadline, or raise TimeoutError."""
    if _uart is not None:
        return _read_exact_uart(n, timeout_ms)
    deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
    buf = bytearray()
    poll = _poll_stdin()
    read = sys.stdin.buffer.read
    while len(buf) < n:
        # ipoll(), not poll(): poll() builds a fresh list of tuples on every
        # call, and at one call per byte that churn measured 0.155 ms/byte —
        # 39 ms of framing for a 240-byte frame, which makes the UART the
        # bottleneck again, the very thing the binary protocol existed to avoid.
        # ipoll() is documented as allocation-free and reuses its tuple.
        ready = False
        for _ in poll.ipoll(20):
            ready = True
            break
        if not ready:
            if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                raise TimeoutError("frame read timeout")
            continue
        # read(1), never read(n - len(buf)): the poll only promises that ONE
        # byte is ready, while read(n) blocks until all n arrive and ignores the
        # deadline above.  That is how a single desynced length (0xD000) parked
        # the firmware forever, answering nothing — not even CMD_VER (BUG-40).
        # ponytail: one readiness check per byte is the cost floor here —
        # MicroPython exposes no "bytes available" for stdin, so beating it
        # needs a readinto() with partial-read semantics, or a real UART.
        chunk = read(1)
        if chunk:
            buf += chunk
    return bytes(buf)


def read_command(timeout_ms: int = 200):
    """Block until a complete binary command frame is available.

    Returns (cmd, payload), or None on an idle link / malformed frame.

    The idle wait is bounded by *timeout_ms*; once the first byte lands the
    whole frame is read with FRAME_TIMEOUT_MS, so a frame that straddles the
    idle deadline is never torn in half.  A stalled or out-of-range frame
    drains the input instead of leaving its tail to be parsed as a header.
    """
    poll = _poll_stdin()
    # ipoll(), not poll(): this runs on every main-loop pass while listening,
    # and poll() allocates a fresh list each call — GC food (see read_exact).
    for _ in poll.ipoll(timeout_ms):
        break
    else:
        return None  # nothing at all arrived — idle link
    try:
        header = read_exact(3, FRAME_TIMEOUT_MS)
        cmd = header[0]
        length = struct.unpack("<H", header[1:3])[0]
        if length > MAX_PAYLOAD:
            # Desync, not a frame.  Report it so the host sees a framing fault
            # instead of a silent timeout, then realign.
            _drain_stdin()
            send_err(f"frame length out of range ({length})")
            return None
        if _uart is None and length:
            # One read for the whole payload, not one poll + read(1) per byte
            # (126 µs/byte = 31 ms for a 245 B DATA frame — the largest single
            # cost of a frame).  read(n) blocks until n bytes arrive with no
            # deadline, which is why BUG-40 banned it, but the danger there was
            # a *bogus* length (53248) that could never be satisfied.  Here the
            # length was just validated (≤ MAX_PAYLOAD) and the host writes
            # header + payload in one call.
            # ponytail: if the host dies mid-frame this read waits for the next
            # host's bytes (≤ 512 of them), eating one command, then resyncs.
            payload = sys.stdin.buffer.read(length)
        else:
            payload = read_exact(length, FRAME_TIMEOUT_MS) if length else b""
    except TimeoutError:
        _drain_stdin()
        return None
    return (cmd, payload)


def send_response(status: int, payload: bytes) -> None:
    """Send a binary response frame."""
    frame = struct.pack("<BH", status, len(payload)) + payload
    if _uart is not None:
        _uart.write(frame)
        return
    sys.stdout.buffer.write(frame)
    # MicroPython 1.29 FileIO buffer has no flush(); TextIOWrapper does.
    # Bare buffer.flush() crashed boot → REPL, empty VER replies.
    flush = getattr(sys.stdout, "flush", None)
    if flush is not None:
        flush()


def send_ok(payload: bytes = b"") -> None:
    send_response(ST_OK, payload)


def send_err(msg: str) -> None:
    send_response(ST_ERR, msg.encode("utf-8"))


# ── Command handlers ────────────────────────────────────────────────────────

def cmd_init(_payload=b""):
    """Initialize the CC1101 with PTAC configuration."""
    info = radio.initialize()
    # initialize() rewrites the whole register table, FSCTRL0 included, so the
    # board's stored carrier correction has to go back on afterwards.
    load_freq_offset()
    send_ok(
        f"INIT partnum=0x{info['partnum']:02X} version=0x{info['version']:02X} "
        f"marcstate={info['marcstate']}".encode("utf-8")
    )


# ── GC policy ───────────────────────────────────────────────────────────────
# Measured on the PTAC boards (heap ~200 KB): gc.collect() takes 6.6 ms and
# gc.mem_free() 7.2 ms, both longer than the 2 ms the 64-byte FIFOs last at
# 250 kbps.  An automatic collection landing inside a packet underflows TX or
# overflows RX, and collecting before every TX cost 6.6 ms a frame.  So main()
# disables automatic GC and collects here: before a TX (half duplex — the
# radio is not receiving), once enough commands have run since the last one.
# The previous frame's tail may still be on the air then (0.7.0); harmless,
# it is wholly in the FIFO and needs no refills.
# ponytail: a command count stands in for bytes allocated (no cheap heap
# probe exists: mem_free() is the 7 ms scan).  GC_FORCE_CMDS is the backstop
# for a node that never TXs; with automatic GC off, running out of heap is a
# MemoryError, not a pause, so both numbers sit far below 200 KB / ~2 KB per
# command.
GC_TX_CMDS = 16
GC_FORCE_CMDS = 48
_cmds_since_gc = 0


def gc_point(before_tx: bool) -> None:
    global _cmds_since_gc
    if _cmds_since_gc >= (GC_TX_CMDS if before_tx else GC_FORCE_CMDS):
        gc.collect()
        _cmds_since_gc = 0


def cmd_tx(payload: bytes):
    """Transmit a packet (raw bytes); OK once it is wholly in the FIFO.

    A failure finishing the *previous* frame surfaces here, as this frame's
    ERR, after abort_to_idle(): the host recovers with INIT either way.
    """
    if len(payload) > 255:
        send_err(f"TX payload too long ({len(payload)} > 255)")
        return
    status("tx")
    gc_point(before_tx=True)
    try:
        radio.send(payload)
        send_ok(f"TX {len(payload)} bytes".encode("utf-8"))
        status("idle")
    except Exception as e:
        radio.abort_to_idle()
        status("error")
        send_err(f"TX {e}")


def cmd_rx(payload: bytes):
    """Receive a packet with timeout (payload = 2-byte LE timeout_ms)."""
    try:
        timeout_ms = struct.unpack("<H", payload)[0] if len(payload) >= 2 else 2000
    except (struct.error, ValueError):
        send_err("RX invalid timeout")
        return
    status("rx")
    try:
        packet = radio.receive(timeout_ms=timeout_ms)
        status("idle")
        send_response(ST_OK | ST_QUALITY, packet + radio.quality_bytes())
    except TimeoutError as e:
        # Report WHICH timeout: receive() raises both "no sync word detected"
        # (nothing recognisable on the air) and "packet stream stalled" (sync
        # was fine, the packet died mid-flight — e.g. a truncated TX).  The old
        # fixed b"RX timeout" collapsed the two and made the RF side of a failed
        # transfer undiagnosable.  Both messages still start with "RX timeout",
        # so host-side string checks are unaffected.  No abort_to_idle(): the
        # driver already recovered from a broken packet, and a plain "nothing
        # heard" must leave continuous RX listening, not flush a packet that
        # is landing right now.
        status("loss")
        send_response(ST_TIMEOUT, str(e).encode("utf-8") or b"RX timeout")
    except CRCError as e:
        # Bad CC1101 CRC, but the bytes are worth something: RS(240,178) in the
        # host's link layer can repair up to 31 wrong bytes per block and its
        # own CRC-16 decides whether the repair held.  Dropping these frames
        # discarded exactly the ones the FEC was bought for.  Must be caught
        # before ValueError — it is a subclass.
        status("loss")
        send_response(ST_CRCFAIL | ST_QUALITY, e.payload + radio.quality_bytes())
    except ValueError as e:
        # Loss-class failure (FIFO overflow, truncated packet): report as
        # TIMEOUT so the host's ARQ treats the frame as lost and retransmits,
        # instead of surfacing a radio fault (BUG-37).
        send_response(ST_TIMEOUT, f"RX timeout (packet lost: {e})".encode("utf-8"))
    except Exception as e:
        radio.abort_to_idle()
        status("error")
        send_err(f"RX {e}")


def cmd_rssi(_payload=b""):
    """Read RSSI."""
    raw, dbm = radio.get_rssi()
    send_ok(f"RSSI raw={raw} dbm={dbm:.1f}".encode("utf-8"))


def cmd_status(_payload=b""):
    """Read MARCSTATE."""
    state, name = radio.get_marcstate()
    send_ok(f"STATUS marcstate={name} ({state})".encode("utf-8"))


def cmd_reset(_payload=b""):
    """Reset the CC1101."""
    radio.reset()
    send_ok(b"RESET")


def cmd_sleep(_payload=b""):
    """Put CC1101 to sleep."""
    radio.sleep()
    send_ok(b"SLEEP")


def cmd_wake(_payload=b""):
    """Wake CC1101."""
    radio.wake()
    send_ok(b"WAKE")


def cmd_ver(_payload=b""):
    """Firmware version."""
    send_ok(FIRMWARE_VERSION.encode("utf-8"))


def cmd_morse(payload: bytes):
    """Send CW Morse code (payload = ASCII text)."""
    try:
        # MicroPython decode() has no errors= kwarg
        text = payload.decode("utf-8")
        radio.send_morse(text)
        send_ok(b"MORSE")
    except Exception as e:
        send_err(f"MORSE {e}")


def cmd_rxinfo(_payload=b""):
    """Quality of the last packet heard.

    RSSI is power and stayed at -55 dBm while a link was unusable, so it never
    answered the question.  LQI is how hard the demodulator worked (lower is
    better) and FREQEST is the carrier offset it measured, signed, 1587 Hz per
    LSB with a 26 MHz crystal — together they separate a weak link from a dirty
    transmitter.
    """
    if radio is None or radio.last_lqi is None:
        send_err("RXINFO no packet heard yet")
        return
    freqest = radio.last_freqest
    if freqest > 127:  # 8-bit two's complement
        freqest -= 256
    send_ok(
        f"RXINFO rssi_raw={radio.last_rssi_raw} lqi={radio.last_lqi} "
        f"crc_ok={1 if radio.last_crc_ok else 0} freqest={freqest} "
        f"foff_hz={int(freqest * 1587)}".encode("utf-8")
    )


FREQOFF_FILE = "freqoff.txt"


def load_freq_offset():
    """Apply the board's stored carrier correction, if it has one.

    The calibration belongs to the board, not to the host: the two PTAC modules'
    crystals disagree by tens of kHz, each by its own amount, and at 250 kbps
    that is a large fraction of the 127 kHz deviation.  Keeping it on the Pico
    means a board carries its own correction wherever it is plugged in.
    """
    try:
        with open(FREQOFF_FILE) as fh:
            value = int(fh.read().strip())
    except (OSError, ValueError):
        return None
    try:
        radio.set_freq_offset(value)
        return value
    except Exception:
        return None


def cmd_freqoff(payload: bytes):
    """Set the carrier correction: [offset:1 signed][save:1 optional].

    1587 Hz per LSB, same units as the FREQEST that RXINFO reports, so a
    measured offset can be written straight back.  save=1 persists it so the
    board keeps its calibration across reboots.
    """
    if len(payload) < 1:
        send_err("FREQOFF needs 1 signed byte")
        return
    value = payload[0] - 256 if payload[0] > 127 else payload[0]
    save = len(payload) > 1 and payload[1] == 1
    try:
        radio.set_freq_offset(value)
    except Exception as e:
        send_err(f"FREQOFF {e}")
        return
    saved = ""
    if save:
        try:
            with open(FREQOFF_FILE, "w") as fh:
                fh.write(str(value))
            saved = " saved"
        except OSError as e:
            saved = f" NOT saved ({e})"
    send_ok(f"FREQOFF {value} ({int(value * 1587)} Hz){saved}".encode("utf-8"))


def cmd_echo(payload: bytes):
    """Return the payload unchanged — the host diffs it to measure link BER."""
    send_ok(payload)


def cmd_repl(_payload=b""):
    """Leave the binary loop so host tools can use raw REPL (flash.sh)."""
    status("repl")
    send_ok(b"REPL")
    raise GoRepl


HANDLERS = {
    CMD_INIT: cmd_init,
    CMD_TX: cmd_tx,
    CMD_RX: cmd_rx,
    CMD_RSSI: cmd_rssi,
    CMD_STATUS: cmd_status,
    CMD_RESET: cmd_reset,
    CMD_SLEEP: cmd_sleep,
    CMD_WAKE: cmd_wake,
    CMD_VER: cmd_ver,
    CMD_MORSE: cmd_morse,
    CMD_REPL: cmd_repl,
    CMD_RXINFO: cmd_rxinfo,
    CMD_FREQOFF: cmd_freqoff,
    CMD_ECHO: cmd_echo,
}


def dispatch(cmd: int, payload: bytes) -> None:
    """Execute a command handler and send its response.

    Always passes *payload*; no-arg handlers accept ``_payload=b""`` and
    ignore it so INIT/RSSI/STATUS/RESET/SLEEP/WAKE/VER do not TypeError.
    """
    handler = HANDLERS.get(cmd)
    if handler is None:
        send_err(f"unknown command: {cmd}")
        return
    try:
        handler(payload)
    except GoRepl:
        raise
    except Exception as e:
        send_err(f"dispatch: {e}")


# ── Main loop ───────────────────────────────────────────────────────────────

def main():
    """Main firmware loop — process binary UART commands from host.

    Never falls through to the MicroPython ``>>>`` prompt: the only exit is
    CMD_REPL (GoRepl), which restores Ctrl-C handling on the way out so
    mpremote / flash.sh can drive the REPL.
    """
    global radio, _uart, _stdin_poll, _cmds_since_gc
    # USB CDC write before the host opens the port blocks forever and wedges
    # the whole CDC stack (mpremote: "could not enter raw repl", empty VER).
    time.sleep_ms(800)

    _uart = _open_uart() if HOST_UART_BAUD else None
    _stdin_poll = None  # re-register against whichever link is live

    # The command stream is binary: 0x03 is a legal byte (CRC, length, payload),
    # not Ctrl-C.  By default MicroPython intercepts the interrupt char on
    # stdin — the byte is DROPPED and a KeyboardInterrupt is scheduled — so any
    # frame containing 0x03 lost that byte, the remainder was parsed one byte
    # off, and the next bogus length parked the firmware in a read that never
    # returned: "No response from Pico for cmd=0x2" (BUG-40).
    # Not in UART mode: USB stdin carries no protocol bytes there, and leaving
    # Ctrl-C alive is what lets mpremote interrupt the loop.
    if _uart is None:
        micropython.kbd_intr(-1)

    status_init()
    status("boot")

    radio = CC1101(spi_bus=0, cs_pin=5, gdo0_pin=6, gdo2_pin=7)
    # Applied before INIT would overwrite FSCTRL0: initialize() rewrites the
    # whole config table, so re-apply after it too (cmd_init does).
    load_freq_offset()

    led.value(1)  # LED on = firmware running
    for _ in range(3):
        led.value(0)
        time.sleep_ms(100)
        led.value(1)
        time.sleep_ms(100)
    # ponytail: no boot banner write — host uses CMD_VER; banner blocked CDC
    status("idle")

    gc.collect()
    gc.disable()  # see GC policy: collections only at gc_point()

    try:
        while True:
            try:
                # Continuous RX: bank whatever the radio heard, then look at the
                # host link without blocking — at 250 kbps the 64-byte RX FIFO
                # fills in ~2 ms, so a 50 ms idle poll would overflow it.  A TX
                # tail still on the air counts as listening too: its end must be
                # noticed promptly.  Otherwise the old relaxed poll is fine.
                listening = radio.service_rx()
                cmd = read_command(timeout_ms=0 if listening else 50)
                if cmd is None:
                    continue
                command, payload = cmd
                _cmds_since_gc += 1
                gc_point(before_tx=False)  # backstop only; normal point is cmd_tx
                dispatch(command, payload)
                led.toggle()
            except GoRepl:
                # flash.sh / mpremote — return so >>> is available
                return
            except KeyboardInterrupt:
                # Only reachable for a Ctrl-C scheduled before kbd_intr(-1)
                # took effect (boot window).  Stay in the app loop.
                if radio:
                    radio.abort_to_idle()
                led.value(1)
            except Exception:
                if radio:
                    radio.abort_to_idle()
                led.value(1)
                status("error")
    finally:
        # Hand Ctrl-C back to the REPL, otherwise mpremote can never interrupt.
        micropython.kbd_intr(3)
        gc.enable()  # the REPL / mpremote expect normal automatic GC


if __name__ == "__main__":
    main()
