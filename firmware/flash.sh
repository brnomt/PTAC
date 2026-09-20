#!/usr/bin/env bash
# Script para flashear el firmware PTAC en el Raspberry Pi Pico (MicroPython)
# Requiere Python 3 y pip

set -e

echo "=================================================="
echo " PTAC — Instalador de Firmware en Pi Pico"
echo "=================================================="

# Verificar si mpremote está instalado
if ! command -v mpremote &> /dev/null; then
    echo "[!] mpremote no está instalado. Instalando..."
    python3 -m pip install mpremote
fi

cd "$(dirname "$0")"

echo "[*] Buscando dispositivos MicroPython conectados..."
mpremote connect list

echo ""
echo "[*] Copiando cc1101_spi.py..."
mpremote cp cc1101_spi.py :

echo "[*] Copiando main.py..."
mpremote cp main.py :

echo ""
echo "[*] Soft-reboot (Ctrl-D) so main.py leaves REPL/raw-REPL and runs."
echo "=================================================="
# mpremote reset alone can leave raw REPL (">") — host VER then fails.
mpremote soft-reset || mpremote reset
sleep 1.5
echo "[*] Done. LED should blink 3x; host VER should see 0.3.0."
