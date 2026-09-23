#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Flash PTAC firmware onto a Pico running MicroPython — Linux, macOS and Windows.

One implementation for every OS: the host stack already requires Python,
pyserial and mpremote, so there is nothing to install and no second script in a
second language to keep in sync (``flash.sh`` is a wrapper around this file).

    python3 firmware/flash.py                 # normal: copy firmware + verify
    python3 firmware/flash.py --port COM7     # skip auto-detection
    python3 firmware/flash.py --bootsel       # recover a bricked board (see below)

Normal path: find the Pico, ask the running firmware to release the REPL with
CMD_REPL (a bare Ctrl-C does NOT work — the firmware runs with
micropython.kbd_intr(-1), BUG-40), copy the two files with mpremote,
machine.reset() so main.py runs, then verify CMD_VER answers.

--bootsel path: for a board whose filesystem or MicroPython build is broken.
Hold BOOTSEL while plugging the USB in, release, and the RPI-RP2 drive appears
(a drive letter on Windows, /run/media or /media on Linux, /Volumes on macOS).
It then nukes the flash and reinstalls MicroPython before copying the firmware.
"""

import argparse
import glob
import os
import platform
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIRMWARE_FILES = ("cc1101_spi.py", "main.py")

MP_UF2_URL = "https://micropython.org/resources/firmware/RPI_PICO-20260824-v1.29.0.uf2"
NUKE_UF2_URL = "https://datasheets.raspberrypi.com/soft/flash_nuke.uf2"

PICO_VID = 0x2E8A
PICO_PIDS = {0x0005, 0x000A}

CMD_REPL_FRAME = b"\x0b\x00\x00"
CMD_VER_FRAME = b"\x09\x00\x00"
ST_OK = 0x00


def say(msg: str) -> None:
    print(f"[*] {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"[!] {msg}", flush=True)


# ── Port ────────────────────────────────────────────────────────────────────

def find_port(timeout: float = 10.0):
    """Return the Pico's serial port, waiting up to *timeout* for it to appear.

    Only a real VID:PID match counts: guessing "COM3" or "/dev/ttyACM0" when
    nothing is plugged in turns a missing board into a confusing open() error.
    """
    from serial.tools import list_ports

    deadline = time.monotonic() + timeout
    while True:
        ports = list(list_ports.comports())
        for p in ports:
            if p.vid == PICO_VID and p.pid in PICO_PIDS:
                return p.device
        # Windows sometimes reports the CDC without usable VID/PID metadata.
        for p in ports:
            if "circuitpython" in (p.description or "").lower():
                continue
            if p.vid == PICO_VID:
                return p.device
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.5)


def release_repl(port: str) -> None:
    """Get the running firmware out of its command loop so mpremote can work."""
    import serial

    try:
        with serial.Serial(port, 115200, timeout=0.3, dsrdtr=False) as s:
            time.sleep(0.1)
            s.reset_input_buffer()
            s.write(CMD_REPL_FRAME)  # the only door to >>> (BUG-40)
            s.flush()
            time.sleep(0.3)
            # CMD_REPL restores kbd_intr(3) on its way out, so Ctrl-C works now.
            s.write(b"\r\x03\x03\x01")
            s.flush()
            time.sleep(0.4)
            say(f"REPL probe: {s.read(80)!r}")
    except Exception as exc:
        warn(f"could not talk to {port} ({exc}) — trying mpremote anyway")


def mpremote(port: str, *args: str, check: bool = True):
    """Run mpremote as a module: on Windows it is often not on PATH."""
    cmd = [sys.executable, "-m", "mpremote", "connect", port, *args]
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def copy_firmware(port: str) -> None:
    for name in FIRMWARE_FILES:
        say(f"copying {name}…")
        mpremote(port, "cp", str(HERE / name), ":")


def expected_version() -> str:
    """Read FIRMWARE_VERSION out of main.py — never hardcode it twice."""
    for line in (HERE / "main.py").read_text().splitlines():
        if line.startswith("FIRMWARE_VERSION"):
            return line.split("=", 1)[1].strip().strip('"\'')
    return ""


def verify(port: str, expect: str = "") -> str:
    """Hard-reset so main.py runs, then check CMD_VER answers a real frame."""
    import serial

    expect = expect or expected_version()
    say("hard reset (machine.reset) so main.py runs…")
    mpremote(port, "exec", "--no-follow", "import machine; machine.reset()", check=False)
    time.sleep(2.0)
    port = find_port(timeout=15.0) or port  # may come back on another name
    time.sleep(1.0)
    with serial.Serial(port, 115200, timeout=1.0, dsrdtr=False) as s:
        time.sleep(0.5)
        s.reset_input_buffer()
        s.write(CMD_VER_FRAME)
        s.flush()
        header = s.read(3)
        if len(header) < 3:
            raise SystemExit(f"[!] no VER response from {port} — firmware not running?")
        status, length = struct.unpack("<BH", header)
        version = s.read(length).decode("utf-8", errors="replace")
        if status != ST_OK or expect not in version:
            raise SystemExit(f"[!] VER failed: status={status} version={version!r}")
        return version


# ── BOOTSEL recovery ────────────────────────────────────────────────────────

def find_rp2_volume():
    """Locate the mounted RPI-RP2 drive on any OS (it holds INFO_UF2.TXT)."""
    candidates = []
    system = platform.system()
    if system == "Windows":
        candidates = [Path(f"{letter}:/") for letter in "DEFGHIJKLMNOPQRSTUVWXYZ"]
    elif system == "Darwin":
        candidates = [Path("/Volumes/RPI-RP2")]
    else:
        user = os.environ.get("USER", "")
        candidates = [Path(p) for p in (
            *glob.glob(f"/run/media/{user}/RPI-RP2"),
            *glob.glob(f"/media/{user}/RPI-RP2"),
            *glob.glob("/media/RPI-RP2"),
            "/mnt/RPI-RP2",
        )]
    for path in candidates:
        try:
            if (path / "INFO_UF2.TXT").is_file():
                return path
        except OSError:
            continue
    return None


def wait_rp2_volume(timeout: float = 30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        vol = find_rp2_volume()
        if vol:
            return vol
        time.sleep(0.5)
    return None


def fetch(url: str, dest: Path) -> Path:
    if not dest.is_file():
        say(f"downloading {dest.name}…")
        urllib.request.urlretrieve(url, dest)  # noqa: S310 (fixed, known URLs)
    return dest


def bootsel_reinstall() -> None:
    tmp = Path(os.environ.get("TMPDIR") or os.environ.get("TEMP") or "/tmp")
    nuke = fetch(NUKE_UF2_URL, tmp / "flash_nuke.uf2")
    mp = fetch(MP_UF2_URL, tmp / "RPI_PICO-micropython.uf2")

    print("\n    Hold BOOTSEL, plug the USB in, release it. Waiting for RPI-RP2…\n")
    vol = wait_rp2_volume()
    if not vol:
        raise SystemExit("[!] RPI-RP2 never appeared — was BOOTSEL held down?")

    say(f"nuking the filesystem via {vol}")
    shutil.copy(nuke, vol)
    time.sleep(3.0)
    vol = wait_rp2_volume()
    if not vol:
        raise SystemExit("[!] board did not return to BOOTSEL after the nuke")

    say(f"installing MicroPython via {vol}")
    shutil.copy(mp, vol)
    time.sleep(2.0)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--port", help="serial port (default: auto-detect by VID:PID)")
    ap.add_argument("--bootsel", action="store_true",
                    help="nuke + reinstall MicroPython first (board in BOOTSEL)")
    ap.add_argument("--repl", action="store_true",
                    help="only release the REPL and exit, so mpremote can run "
                         "scripts on the board (the firmware runs kbd_intr(-1), "
                         "so mpremote cannot interrupt it by itself)")
    args = ap.parse_args()

    print("=" * 50)
    print(" PTAC — firmware installer for Raspberry Pi Pico")
    print(f" {platform.system()} · python {platform.python_version()}")
    print("=" * 50)

    try:
        import serial  # noqa: F401
    except ImportError:
        raise SystemExit("[!] pyserial missing: python -m pip install pyserial mpremote")

    import importlib.util
    if importlib.util.find_spec("mpremote") is None:
        # Checked up front: without it, the copy step fails with an mpremote
        # traceback that looks like a board problem instead of a missing tool.
        raise SystemExit("[!] mpremote missing: python -m pip install mpremote")

    if args.bootsel:
        bootsel_reinstall()

    port = args.port or find_port()
    if not port:
        raise SystemExit(
            "[!] no Pico found. Plug it in, or if its filesystem is broken run "
            "again with --bootsel."
        )
    say(f"port: {port}")

    if args.repl:
        release_repl(port)
        say("REPL released — mpremote can drive the board now. "
            "Re-run this script (no flags) afterwards to get the firmware back.")
        return 0

    if not args.bootsel:
        release_repl(port)

    try:
        copy_firmware(port)
    except subprocess.CalledProcessError as exc:
        warn(f"mpremote could not copy: {(exc.stderr or '').strip()}")
        raise SystemExit(
            "[!] the board did not release the REPL. Re-run with --bootsel "
            "(hold BOOTSEL while plugging the USB in)."
        )

    version = verify(port)
    say(f"firmware running: {version}")
    print("=" * 50)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
