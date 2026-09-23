#!/usr/bin/env bash
# Thin wrapper — the flasher itself lives in flash.py so Linux, macOS and
# Windows share one implementation instead of a .sh and a .ps1 drifting apart.
#   ./flash.sh              → normal flash
#   ./flash.sh --bootsel    → nuke + reinstall MicroPython first
set -euo pipefail
exec "${PYTHON:-python3}" "$(dirname "$0")/flash.py" "$@"
