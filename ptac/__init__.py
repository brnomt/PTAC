# -*- coding: utf-8 -*-
"""
PTAC — Protocolo de Transmisión de Archivos Críticos
=====================================================

A 4-layer RF protocol stack for critical file transfer
over 433.95 MHz using CC1101 transceivers.

Hardware: Pi Zero 2W (host) + Pi Pico RP2040 (radio MCU) + CC1101

Layers:
  1. Physical  — CC1101 radio driver (UART ↔ Pico)
  2. Link      — Reed-Solomon RS(240,178) (shortened RS(255,193)), CRC-16-CCITT, interleaving
  3. Transport — Selective-Repeat ARQ, sliding window, EWMA timeout
  4. Application — LZ4 compression, SHA-256 integrity, file metadata
"""

__version__ = "1.0.0"
__author__ = "Bruno Moraga Torres"
