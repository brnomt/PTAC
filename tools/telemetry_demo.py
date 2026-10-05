#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Demostración independiente — Telemetría PTAC
=============================================

Demuestra, sin radio ni hardware, las dos salidas del módulo de telemetría
**a la vez**:

  1. Escritura de ``ptac_telemetry.jsonl`` (JSON Lines) con ``flush()`` por
     muestra y ``fsync()`` periódico.
  2. Un **lector concurrente** que recorre el archivo *mientras* se escribe y
     valida línea a línea, probando que la lectura segura en paralelo funciona.
  3. Panel ANSI de 2 líneas actualizado in-place en la consola.

La fuente de datos es un enlace simulado que imita una transferencia real:
throughput ~15 kbps con jitter, un valle de rendimiento correlacionado con un
aumento de la desviación de frecuencia (FREQEST), un pico de FER de ventana y
un evento de ``RXFIFO_OVERFLOW`` — exactamente las correlaciones que el log
debe permitir analizar.

Uso::

    python3 tools/telemetry_demo.py                       # 6 s, 100 ms, lo más similar a una TTY
    python3 tools/telemetry_demo.py --force-console       # pinta el panel aunque stdout no sea TTY
    python3 tools/telemetry_demo.py --duration 4 --interval 250 --out /tmp/t.jsonl
"""

import argparse
import asyncio
import json
import os
import random
import sys
import time

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ptac.app.telemetry import (  # noqa: E402
    FIFO_SIZE,
    RadioTelemetry,
    RawCounters,
    TelemetryRecorder,
    read_host_memory,
)


class SimulatedLink:
    """Enlace PTAC simulado: contadores acumulados que crecen en tiempo real.

    Cada llamada a :meth:`snapshot` avanza los contadores según el tiempo
    transcurrido, de modo que el throughput instantáneo que calcula el
    recolector refleja la tasa simulada.  Incluye un valle de rendimiento
    correlacionado con FREQEST y un overflow de FIFO, para que el panel y el
    log muestren advertencias reales.
    """

    def __init__(self, base_kbps: float = 15.0, seed: int = 7) -> None:
        self._rng = random.Random(seed)
        self._t0 = time.monotonic()
        self._last = self._t0
        self.base_kbps = base_kbps
        # Contadores acumulados (los que el resto del stack ya mantiene).
        self.bytes = 0
        self.sent = 0
        self.acked = 0
        self.retries = 0
        self.dropped = 0
        self.ovf = 0
        self.unf = 0
        self._frame_acc = 0.0
        self._overflow_done = False

    def snapshot(self) -> RawCounters:
        now = time.monotonic()
        dt = max(now - self._last, 1e-9)
        self._last = now
        elapsed = now - self._t0

        # ── Valle de rendimiento entre t=2.0 s y t=3.2 s ──────────────────
        # Se acompaña de un salto de frecuencia y de más reintentos: es la
        # correlación que el analista (o una IA) debe poder descubrir en el log.
        in_valley = 2.0 <= elapsed <= 3.2
        rate = self.base_kbps * (0.35 if in_valley else 1.0)
        rate += self._rng.uniform(-1.5, 1.5)
        rate = max(0.0, rate)

        self.bytes += int(rate * 1000 / 8 * dt)  # kbps → bytes/s

        # ── Tramas: se acumula la parte fraccionaria para no perder tramas ─
        # Los reintentos se extraen *por trama* (no por muestra) para que el
        # FER de ventana represente una probabilidad real de retransmisión.
        p_retx = 0.35 if in_valley else 0.02
        new_frames = int(self._frame_acc + (rate * 1000 / 8 * dt) / 162.0)  # 162≈PAYLOAD_MAX_SIZE
        self._frame_acc += (rate * 1000 / 8 * dt) / 162.0 - new_frames
        for _ in range(new_frames):
            self.sent += 1
            if self._rng.random() < 0.9:
                self.acked += 1
            if self._rng.random() < p_retx:
                self.retries += 1
            if self._rng.random() < (0.10 if in_valley else 0.01):
                self.dropped += 1

        # ── Evento puntual de overflow de FIFO RX ─────────────────────────
        if elapsed >= 2.6 and not self._overflow_done:
            self.ovf += 1
            self._overflow_done = True

        # ── Telemetría de radio (valores "cacheados") ─────────────────────
        freq_khz = 0.8 + elapsed * 1.8 + (1.5 if in_valley else 0.0)
        marc = "TX" if (self.sent % 4 < 2) else "RX"
        heap_free, gc_pauses = read_host_memory()
        radio = RadioTelemetry(
            rssi_dbm=-55.0 + self._rng.uniform(-6, 6) - (8 if in_valley else 0),
            lqi=int(46 + self._rng.uniform(-8, 12) + (10 if in_valley else 0)),
            freq_dev_khz=freq_khz,
            marcstate=marc,
            rx_fifo=self._rng.randint(0, 20) if marc == "RX" else 0,
            tx_fifo=self._rng.randint(0, FIFO_SIZE) if marc == "TX" else 0,
            rx_overflow=self.ovf,
            tx_underflow=self.unf,
        )
        return RawCounters(
            bytes_done=self.bytes,
            frames_sent=self.sent,
            frames_acked=self.acked,
            retries=self.retries,
            frames_dropped=self.dropped,
            radio=radio,
            heap_free=heap_free,
            gc_pauses=gc_pauses,
        )


async def tail_reader(path: str, stop: asyncio.Event, stats: dict) -> None:
    """Lee el ``.jsonl`` concurrentemente y valida cada línea JSON.

    Lee en un hilo aparte (``asyncio.to_thread``) para no bloquear el event
    loop; prueba que el ``flush()`` por muestra hace visibles las líneas
    completas mientras la escritura sigue en curso.
    """
    pos = 0
    seen = 0
    invalid = 0
    while not stop.is_set():
        try:
            pos, seen, invalid = await asyncio.to_thread(_drain, path, pos, seen, invalid)
        except OSError:
            pass
        stats.update(lines=seen, invalid=invalid)
        await asyncio.sleep(0.05)
    # Última pasada tras detener la escritura, para no perder la cola.
    try:
        _, seen, invalid = _drain(path, pos, seen, invalid)
    except OSError:
        pass
    stats.update(lines=seen, invalid=invalid)


def _drain(path: str, pos: int, seen: int, invalid: int) -> tuple:
    with open(path, "r", encoding="utf-8") as f:
        f.seek(pos)
        for line in f:
            if not line.endswith("\n"):
                break  # línea aún incompleta: se leerá en la próxima pasada
            line = line.strip()
            if not line:
                continue
            try:
                json.loads(line)
                seen += 1
            except ValueError:
                invalid += 1
        return f.tell(), seen, invalid


async def run(args) -> int:
    path = os.path.abspath(args.out)
    # Empezar de cero para que la demo sea reproducible.
    with open(path, "w", encoding="utf-8"):
        pass

    link = SimulatedLink(base_kbps=args.kbps, seed=args.seed)
    recorder = TelemetryRecorder(
        source=link,
        path=path,
        interval_ms=args.interval,
        fsync_interval_s=args.fsync,
        console=not args.no_console,
        force_console=args.force_console,
        session_id="DEMO-" + format(int(time.time()), "x"),
    )

    print("═" * 72)
    print("  PTAC · Demo de Telemetría (enlace simulado, sin radio)")
    print(f"  archivo : {path}")
    print(f"  cadencia: {args.interval} ms   ·   duración: {args.duration} s   ·   "
          f"fsync cada {args.fsync} s")
    print("═" * 72)
    if not args.no_console and not args.force_console and not sys.stdout.isatty():
        print("  (stdout no es TTY: sólo se emitirán advertencias; usa --force-console)")
    print()

    stats: dict = {"lines": 0, "invalid": 0}
    stop = asyncio.Event()
    reader = asyncio.create_task(tail_reader(path, stop, stats))

    recorder.start()
    try:
        await asyncio.sleep(args.duration)
    finally:
        await recorder.stop()
        stop.set()
        await reader

    # ── Validación final: releer todo el archivo y comprobar el formato ──
    with open(path, "r", encoding="utf-8") as f:
        lines = [ln for ln in (l.strip() for l in f) if ln]
    parsed = []
    bad = 0
    for ln in lines:
        try:
            parsed.append(json.loads(ln))
        except ValueError:
            bad += 1
    meta = parsed[0] if parsed and parsed[0].get("kind") == "meta" else None
    samples = [p for p in parsed if p.get("kind") == "sample"]
    warned = [s for s in samples if s.get("warn")]

    print()
    print("═" * 72)
    print("  Resultado")
    print("═" * 72)
    print(f"  Líneas escritas .......... {len(lines)}")
    print(f"  JSON inválidos ........... {bad}")
    print(f"  Líneas leídas en paralelo  {stats['lines']}  "
          f"(inválidas durante la lectura: {stats['invalid']})")
    print(f"  Metadatos de corrida ..... {'sí' if meta else 'no'}")
    print(f"  Muestras ................. {len(samples)}")
    print(f"  Muestras con advertencia . {len(warned)}  "
          f"(flags: {sorted({s['flags'] for s in warned}) if warned else '—'})")
    if samples:
        last = samples[-1]
        print(f"  Última muestra ........... t_ms={last['t_ms']} "
              f"tput={last['tput_kbps']} kbps avg={last['tput_avg_kbps']} kbps "
              f"fer_win={last['fer_win']} bytes={last['bytes']}")
    ok = bad == 0 and stats["invalid"] == 0 and len(samples) >= 1
    print()
    print("  " + ("✓ Demo OK: JSONL válido y legible en paralelo mientras se escribía"
                   if ok else "✗ Demo con fallos"))
    print("═" * 72)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Demo de telemetría PTAC (sin hardware)")
    p.add_argument("--out", default=os.path.join(PROJECT_ROOT, "ptac_telemetry.jsonl"),
                   help="ruta del .jsonl de salida")
    p.add_argument("--duration", type=float, default=6.0, help="duración en segundos")
    p.add_argument("--interval", type=int, default=100, help="cadencia de muestreo (ms)")
    p.add_argument("--fsync", type=float, default=1.0, help="intervalo de fsync (s)")
    p.add_argument("--kbps", type=float, default=15.0, help="throughput simulado (kbps)")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--no-console", action="store_true", help="no pintar el panel")
    p.add_argument("--force-console", action="store_true",
                   help="pintar el panel aunque stdout no sea una TTY")
    return p


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(run(build_parser().parse_args())))
    except KeyboardInterrupt:
        print("\nInterrumpido.")
        sys.exit(130)
