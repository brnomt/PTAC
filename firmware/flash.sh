#!/usr/bin/env bash
# Flash PTAC firmware onto a Pico running MicroPython.
set -euo pipefail

MP_UF2_URL="https://micropython.org/resources/firmware/RPI_PICO-20260824-v1.29.0.uf2"
NUKE_UF2_URL="https://datasheets.raspberrypi.com/soft/flash_nuke.uf2"
MP_UF2="${TMPDIR:-/tmp}/RPI_PICO-v1.29.0.uf2"
NUKE_UF2="${TMPDIR:-/tmp}/flash_nuke.uf2"
MNT="/run/media/${USER}/RPI-RP2"

echo "=================================================="
echo " PTAC — Instalador de Firmware en Pi Pico"
echo "=================================================="

if ! command -v mpremote &> /dev/null; then
    echo "[!] mpremote no está instalado. Instalando..."
    python3 -m pip install mpremote
fi

cd "$(dirname "$0")"

ensure_uf2() {
    if [[ ! -f "$MP_UF2" ]]; then
        echo "[*] Descargando MicroPython UF2..."
        curl -fsSL -o "$MP_UF2" "$MP_UF2_URL"
    fi
    if [[ ! -f "$NUKE_UF2" ]]; then
        echo "[*] Descargando flash_nuke UF2..."
        curl -fsSL -o "$NUKE_UF2" "$NUKE_UF2_URL"
    fi
}

wait_mount() {
    local i
    for i in $(seq 1 40); do
        if [[ -f "$MNT/INFO_UF2.TXT" ]]; then
            return 0
        fi
        if lsusb 2>/dev/null | grep -q '2e8a:0003'; then
            local dev
            dev="$(lsblk -o NAME,LABEL -nr 2>/dev/null | awk '$2=="RPI-RP2"{print "/dev/"$1; exit}')"
            [[ -n "$dev" ]] && udisksctl mount -b "$dev" >/dev/null 2>&1 || true
        fi
        sleep 0.5
    done
    return 1
}

bootsel_reinstall() {
    ensure_uf2
    echo ""
    echo "[!] mpremote no pudo entrar al raw REPL (firmware no liberó el puerto)."
    echo "[*] Mantené BOOTSEL, conectá el USB, soltá. Esperando RPI-RP2..."
    wait_mount || {
        echo "[!] Timeout sin BOOTSEL."
        exit 1
    }
    echo "[*] Nuke filesystem..."
    cp "$NUKE_UF2" "$MNT/" && sync
    sleep 2
    wait_mount || {
        echo "[!] Pico no volvió a BOOTSEL post-nuke."
        exit 1
    }
    echo "[*] Flasheando MicroPython 1.29..."
    cp "$MP_UF2" "$MNT/" && sync
    local i
    for i in $(seq 1 30); do
        sleep 0.5
        [[ -e /dev/ttyACM0 ]] && break
    done
    sleep 1
    PORT="/dev/ttyACM0"
    echo "[*] MicroPython limpio en $PORT"
}

PORT="$(python3 - <<'PY'
import glob, sys
ports = sorted(glob.glob("/dev/ttyACM*"))
if not ports:
    sys.exit(0)
print(ports[0])
PY
)"

if [[ -z "${PORT}" ]]; then
    bootsel_reinstall
else
    echo "[*] Puerto: $PORT"
    echo "[*] Liberando REPL (CMD_REPL, luego Ctrl-C)..."
    python3 - "$PORT" <<'PY' || true
import sys, time, serial
port = sys.argv[1]
s = serial.Serial(port, 115200, timeout=0.3, dsrdtr=False)
time.sleep(0.1)
s.reset_input_buffer()
s.write(bytes([0x0B, 0x00, 0x00]))  # CMD_REPL — la única puerta al >>>
time.sleep(0.3)
# El firmware corre con kbd_intr(-1): Ctrl-C solo sirve DESPUÉS de CMD_REPL,
# que restaura kbd_intr(3) al salir del loop (BUG-40).
s.write(b"\r\x03\x03\x01")
time.sleep(0.4)
print("[*] probe:", repr(s.read(80)))
s.close()
PY
fi

copy_fw() {
    local port="$1"
    echo "[*] Copiando cc1101_spi.py..."
    mpremote connect "$port" cp cc1101_spi.py :
    echo "[*] Copiando main.py..."
    mpremote connect "$port" cp main.py :
}

if ! copy_fw "${PORT:-/dev/ttyACM0}" 2>/tmp/ptac-flash.err; then
    cat /tmp/ptac-flash.err >&2 || true
    bootsel_reinstall
    copy_fw /dev/ttyACM0
fi

PORT="$(ls /dev/ttyACM* 2>/dev/null | head -1 || true)"
PORT="${PORT:-/dev/ttyACM0}"

echo ""
echo "[*] Hard-reset para correr main.py"
python3 - "$PORT" <<'PY'
import sys, time, serial, glob, subprocess
# soft-reset leaves >>> ; machine.reset() re-runs main.py
subprocess.run(
    ["mpremote", "connect", sys.argv[1], "exec", "--no-follow",
     "import machine; machine.reset()"],
    capture_output=True,
)
time.sleep(2.0)
port = (sorted(glob.glob("/dev/ttyACM*")) or [sys.argv[1]])[0]
s = serial.Serial(port, 115200, timeout=0.6, dsrdtr=False)
time.sleep(1.0)
s.reset_input_buffer()
s.write(bytes([0x09, 0x00, 0x00]))
time.sleep(0.4)
r = s.read(32)
print("[*] VER", repr(r))
s.close()
if not r.startswith(b"\x00") or b"0.3." not in r:
    raise SystemExit("VER fail — firmware not running?")
PY

echo "[*] Done."
echo "=================================================="
