# -*- coding: utf-8 -*-
"""
PTAC Application Layer — Telemetría y monitoreo en tiempo real
================================================================

Módulo de **telemetría local** para el nodo PTAC.  Captura el estado de una
transmisión a intervalos regulares, lo vuelca a un log estructurado para
análisis con IA (``ptac_telemetry.jsonl``) y, a la vez, pinta un panel compacto
en la consola para monitoreo humano en vivo.

Principio de diseño (crítico):
    Este módulo es **estrictamente de sólo lectura**.  No envía nada por radio,
    no altera el protocolo, ni el formato por cable, ni el flujo de
    comunicación.  Vive en la capa de aplicación del nodo y observa estado que
    el resto del stack ya expone (contadores del ARQ, calidad de trama del
    CC1101, contadores del driver de radio).  Si un dato no está disponible,
    el campo se registra como ``null`` en vez de inventar un valor.

Cómo se obtiene cada dato sin robar el radio:
    * ``NodeTelemetrySource`` lee los contadores del nodo **en memoria**
      (``node.active_arq``, ``node._rxq``), exactamente como ya lo hace el
      dashboard de ``main.py``.  Nunca hace I/O de radio dentro del lazo de
      muestreo: un ``CMD_STATUS`` cada 100 ms competiría con la transferencia.
    * Los registros de hardware que hoy no viajan por el enlace (MARCSTATE,
      ocupación de FIFO, flags de overflow/underflow) se aceptan mediante un
      ``radio_telemetry_fn`` opcional que devuelve valores **cacheados**.  Si no
      se configura, quedan en ``null`` y el campo ``radio_ok`` del ``meta``
      indica que no hay telemetría de radio.

Estructura del archivo (JSON Lines puro, un JSON autocontenido por línea)::

    {"kind":"meta", ...}                       # 1ª línea: configuración de la corrida
    {"kind":"sample","n":1,"t_ms":250, ...}    # una muestra por línea, luego

API principal:
    * :class:`TelemetryRecorder` — el muestreador concurrente (tarea asyncio).
    * :class:`NodeTelemetrySource` — adaptador listo para un ``PTACNode`` real.
    * :class:`CallableSource` — fuente genérica desde un callable.
    * :func:`read_host_memory` — heap/RAM disponible y contador de GC del host.

Ejemplo de integración (sin alterar el flujo existente)::

    from ptac.app.telemetry import NodeTelemetrySource, TelemetryRecorder

    recorder = TelemetryRecorder(
        source=NodeTelemetrySource(node),
        path="ptac_telemetry.jsonl",
        interval_ms=250,
    )
    recorder.start()          # lanza la tarea de muestreo en el event loop
    try:
        metrics = await node.send_file(path)
    finally:
        await recorder.stop()  # flush + fsync finales
"""

from __future__ import annotations

import asyncio
import gc
import json
import logging
import os
import shutil
import socket
import sys
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Deque, Dict, List, Optional, Protocol, TextIO

logger = logging.getLogger(__name__)

# ── Valores por defecto (configurables en el constructor) ────────────────────

DEFAULT_INTERVAL_MS = 250          # cadencia de muestreo pedida en el enunciado
DEFAULT_FSYNC_INTERVAL_S = 1.0     # durabilidad: fsync como máximo cada 1 s
DEFAULT_WINDOW_SAMPLES = 20        # ventana móvil del FER
DEFAULT_PATH = "ptac_telemetry.jsonl"

FIFO_SIZE = 64                     # CC1101: 64 B por FIFO (TX y RX)
# Umbrales de FER alineados con los KPI del proyecto (lab ≤2 %, campo ≤5 %).
FER_WARN = 0.05
FER_ALERT = 0.10

# Códigos ANSI mínimos; no dependemos de ninguna librería de color.
_ESC = "\033["
_RESET = "\033[0m"
_RED = "\033[1;31m"
_YELLOW = "\033[1;33m"
_GREEN = "\033[1;32m"
_DIM = "\033[2m"


# =====================================================================
#  Estructuras de datos
# =====================================================================


@dataclass
class RadioTelemetry:
    """Estado de radio/CC1101 en un instante (todos los campos opcionales).

    Las unidades están elegidas para que correlacionar variables sea directo
    (p. ej. caída de ``tput_kbps`` vs. aumento de ``freq_dev_khz``).
    """

    rssi_dbm: Optional[float] = None      # potencia recibida
    lqi: Optional[int] = None             # Link Quality Indication (0..127, menor = mejor)
    freq_dev_khz: Optional[float] = None  # desviación de frecuencia (FREQEST), kHz
    marcstate: Optional[str] = None       # estado de la FSM del CC1101: TX/RX/IDLE/…
    rx_fifo: Optional[int] = None         # bytes ocupados en la FIFO RX (0..64)
    tx_fifo: Optional[int] = None         # bytes ocupados en la FIFO TX (0..64)
    rx_overflow: int = 0                  # contador acumulado de RXFIFO_OVERFLOW
    tx_underflow: int = 0                 # contador acumulado de TXFIFO_UNDERFLOW


@dataclass
class RawCounters:
    """Contadores acumulados leídos de la fuente en un instante.

    Es la única entrada que necesita :class:`TelemetryRecorder`.  Todo lo
    derivado (throughput instantáneo/promedio, FER acumulado/de ventana) se
    calcula a partir de las diferencias entre muestras.
    """

    bytes_done: int = 0                   # bytes transferidos (estimado o exacto)
    frames_sent: int = 0                  # tramas enviadas (acumulado)
    frames_acked: int = 0                 # tramas confirmadas (acumulado)
    retries: int = 0                      # reintentos ARQ acumulados
    frames_dropped: int = 0               # tramas descartadas/pérdidas (acumulado)
    radio: RadioTelemetry = field(default_factory=RadioTelemetry)
    heap_free: Optional[int] = None       # RAM/heap disponible en bytes
    gc_pauses: Optional[int] = None       # número de pausas de GC (si aplica)


@dataclass
class TelemetrySample:
    """Una línea del JSONL.  Nombres breves pero descriptivos.

    Cada línea es autocontenida: incluye el identificador de sesión y los
    contadores acumulados, de modo que un analista (o una IA) pueda reconstruir
    la serie temporal sin depender de las líneas vecinas.
    """

    kind: str                    # "sample"
    n: int                       # número de muestra
    sid: str                     # id de sesión (correlación con SQLite)
    t_ms: int                    # timestamp relativo al inicio (ms)
    tput_kbps: float             # throughput instantáneo (ventana = intervalo)
    tput_avg_kbps: float         # throughput promedio acumulado
    bytes: int                   # bytes transferidos (acumulado)
    fer: float                   # FER acumulado  = retries / sent
    fer_win: float               # FER de ventana móvil
    sent: int                    # tramas enviadas (acumulado)
    acked: int                   # tramas confirmadas (acumulado)
    dropped: int                 # tramas descartadas (acumulado)
    retx: int                    # reintentos ARQ (acumulado)
    rssi: Optional[float]        # dBm
    lqi: Optional[int]
    freq_dev_khz: Optional[float]
    marc: Optional[str]          # MARCSTATE
    rx_fifo: Optional[int]       # 0..64
    tx_fifo: Optional[int]       # 0..64
    ovf: int                     # RXFIFO_OVERFLOW acumulado
    unf: int                     # TXFIFO_UNDERFLOW acumulado
    heap_free: Optional[int]     # bytes
    gc: Optional[int]            # pausas de GC acumuladas
    warn: bool                   # ¿esta muestra disparó advertencia?
    flags: str                   # etiquetas de la advertencia: "OVF", "UNF", "FER"

    def to_json(self) -> str:
        """Serializa a una sola línea JSON (sin saltos embebidos)."""
        return json.dumps(asdict(self), ensure_ascii=False, separators=(",", ":"))


class TelemetrySource(Protocol):
    """Contrato de una fuente de telemetría: ``snapshot()`` sin I/O."""

    def snapshot(self) -> RawCounters:
        ...  # pragma: no cover


# =====================================================================
#  Fuentes de datos
# =====================================================================


class CallableSource:
    """Fuente genérica: envuelve un callable que devuelve ``RawCounters``/dict.

    Útil para simular, para tests y para inyectar cualquier contador externo
    sin acoplar el recolector a una implementación concreta.
    """

    def __init__(self, fn: Callable[[], Any], name: str = "callable") -> None:
        self._fn = fn
        self.name = name

    def snapshot(self) -> RawCounters:
        return _coerce(self._fn())


class NodeTelemetrySource:
    """Adaptador de sólo lectura sobre un ``PTACNode`` real.

    Lee los contadores que el nodo ya mantiene en memoria —los mismos que
    alimentan el dashboard en vivo— y nunca realiza I/O de radio:

    * Tramos enviadas/confirmadas/reintentadas/descartadas ← ``node.active_arq``.
    * RSSI/LQI/desviación de frecuencia ← media acumulada de ``node._rxq``,
      que el nodo ya rellena con ``get_rx_quality()`` al recibir cada trama.
    * Errores de radio (pérdidas de trama) ← contadores del driver.

    ``bytes`` se estima como *tramas de datos × PAYLOAD_MAX_SIZE*: es exacto
    salvo el último chunk parcial, que puede quedar ligeramente sobrevalorado.
    Para un conteo exacto, pasar ``bytes_fn``.

    ``radio_telemetry_fn`` debe devolver valores **cacheados** (no hacer I/O):
    el lazo de muestreo corre cada 100–250 ms y una consulta serie por muestra
    competiría con la transferencia.
    """

    def __init__(
        self,
        node: Any,
        bytes_fn: Optional[Callable[[Any], int]] = None,
        radio_telemetry_fn: Optional[Callable[[], RadioTelemetry]] = None,
        session_id: str = "",
    ) -> None:
        self._node = node
        self._bytes_fn = bytes_fn
        self._radio_fn = radio_telemetry_fn
        self._sid_override = session_id
        self.name = "node"

    @property
    def session_id(self) -> str:
        """Id de sesión actual, descubierto de sólo lectura desde el ARQ.

        El nodo genera el id *dentro* de ``send_file``/``receive_file``, así que
        no está disponible al construir la fuente.  Se descubre en cada muestra:
        el RX lo expone en ``arq._rx_session_id``; el TX, mientras hay tramas en
        vuelo, en la sesión de su primera trama pendiente.  Es *best effort*: si
        aún no hay sesión, devuelve ``""`` (nunca un valor inventado).
        """
        if self._sid_override:
            return self._sid_override
        arq = getattr(self._node, "active_arq", None)
        if arq is None:
            return ""
        sid = getattr(arq, "_rx_session_id", "")
        if sid:
            return sid
        outstanding = getattr(arq, "_outstanding", None)
        if isinstance(outstanding, dict):
            for value in outstanding.values():
                frame = value[0] if isinstance(value, tuple) and value else value
                sid = getattr(frame, "session_id", "")
                if sid:
                    return sid
        return ""

    def snapshot(self) -> RawCounters:
        # Import perezoso: evita acoplar el módulo a config y previene ciclos.
        from ptac.config import PAYLOAD_MAX_SIZE

        node = self._node

        sent = acked = retx = dropped = 0
        recv_count = 0
        arq = getattr(node, "active_arq", None)
        if arq is not None:
            m = arq.get_metrics()
            sent = int(m.get("frames_sent", 0))
            acked = int(m.get("frames_acked", 0))
            retx = int(m.get("frames_retransmitted", 0))
            dropped = int(m.get("frames_foreign_dropped", 0))
            # El RX lleva el número de chunks aceptados; el TX avanza por ACKs.
            recv_count = int(getattr(arq, "_recv_count", 0))

        # Calidad de las tramas oídas (media acumulada; None si no hay telemetría).
        rssi = lqi = freq_khz = None
        q = getattr(node, "_rxq", None)
        if q is not None and getattr(q, "frames", 0):
            rssi = q.rssi_sum / q.frames
            lqi = int(round(q.lqi_sum / q.frames))
            freq_khz = (q.foff_sum / q.frames) / 1000.0

        # Pérdidas a nivel radio (CRC/overflow/truncamiento) contadas por el driver.
        radio = getattr(node, "radio", None)
        dropped += int(getattr(radio, "_rx_errors", 0))

        if self._bytes_fn is not None:
            bytes_done = int(self._bytes_fn(node))
        else:
            # Minus the chunks a resumed transfer started with: they were not
            # moved this session, and counting them made tput open at hundreds
            # of kbps and decay like 1/t (looked like a link degrading).
            resumed = int(getattr(arq, "start_seq", 0)) if arq is not None else 0
            data_frames = max(acked, recv_count) - resumed
            bytes_done = max(0, data_frames) * PAYLOAD_MAX_SIZE

        radio_tel = self._radio_fn() if self._radio_fn is not None else RadioTelemetry()
        heap_free, gc_pauses = read_host_memory()

        return RawCounters(
            bytes_done=bytes_done,
            frames_sent=sent,
            frames_acked=acked,
            retries=retx,
            frames_dropped=dropped,
            radio=radio_tel,
            heap_free=heap_free,
            gc_pauses=gc_pauses,
        )


def _coerce(raw: Any) -> RawCounters:
    """Normaliza la salida de una fuente a ``RawCounters`` (dict o dataclass)."""
    if isinstance(raw, RawCounters):
        return raw
    if isinstance(raw, dict):
        data = dict(raw)
        radio = data.pop("radio", None)
        if isinstance(radio, dict):
            radio = RadioTelemetry(**radio)
        elif radio is None:
            radio = RadioTelemetry()
        return RawCounters(radio=radio, **data)
    raise TypeError(f"Telemetry source returned {type(raw).__name__}, expected RawCounters/dict")


# =====================================================================
#  Estado del host (heap libre / pausas de GC)
# =====================================================================


def host_identity() -> str:
    """Name of this machine, to attribute a telemetry log to the host that wrote it.

    ``sys.platform`` is the same string on every Windows box, so two hosts
    could not be told apart in a log — and "this host does 30 kbps, that one
    does 3" is a question *about which host*.  Never raises: telemetry must not
    be able to sink a transfer, so any failure degrades to ``"?"``.
    """
    try:
        return socket.gethostname() or "?"
    except Exception:  # noqa: BLE001
        return "?"


def read_host_memory() -> tuple:
    """Devuelve ``(heap_free_bytes, gc_pauses)`` del host, o ``(None, None)``.

    Honestidad sobre la medición:
      * Linux (Pi Zero 2W con CPython): ``heap_free`` = ``MemAvailable`` de
        ``/proc/meminfo`` (RAM realmente disponible, no una estimación).
      * MicroPython: ``gc.mem_free()`` para el heap libre.
      * CPython: no existe una API pública de "heap libre"; ``gc_pauses`` se
        aproxima con el total de colecciones de ``gc.get_stats()``.
      * Si no aplica, ambos campos van en ``None`` — nunca se inventa un valor.
    """
    heap_free: Optional[int] = None
    gc_pauses: Optional[int] = None

    # MicroPython primero: sys.implementation.name == "micropython".
    try:
        if sys.implementation.name == "micropython":  # type: ignore[attr-defined]
            heap_free = int(gc.mem_free())
            return heap_free, gc_pauses
    except (AttributeError, ValueError):
        pass

    # Linux: RAM disponible real.
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    heap_free = int(line.split()[1]) * 1024  # kB → bytes
                    break
    except (OSError, ValueError, IndexError):
        heap_free = None

    # CPython: nº de corridas de GC (suma de las tres generaciones).
    try:
        stats = gc.get_stats()
        gc_pauses = sum(s.get("collections", 0) for s in stats)
    except (AttributeError, TypeError):
        gc_pauses = None

    return heap_free, gc_pauses


# =====================================================================
#  Recolector de telemetría
# =====================================================================


class TelemetryRecorder:
    """Muestreador concurrente: volcado JSONL + panel ANSI in-place.

    Parameters
    ----------
    source : TelemetrySource | Callable[[], Any]
        Fuente de contadores.  Puede ser un objeto con ``snapshot()`` o un
        callable simple que devuelva ``RawCounters``/``dict``.
    path : str
        Ruta del archivo ``.jsonl`` de salida.
    interval_ms : int
        Cadencia de muestreo en milisegundos (p. ej. 100 o 250).
    fsync_interval_s : float
        Cada cuánto forzar ``fsync`` para lectura concurrente segura.
    window : int
        Tamaño (en muestras) de la ventana móvil del FER.
    console : bool
        Si ``False`` no se pinta panel (sólo se escribe el archivo).
    stream : TextIO, optional
        Flujo de salida del panel (por defecto ``sys.stdout``).
    force_console : bool
        Pinta el panel aunque el flujo no sea una TTY (útil para tests/demo).
    session_id : str
        Identificador de sesión; si la fuente expone ``session_id``, éste gana.
    header : bool
        Escribe una primera línea ``{"kind":"meta", ...}`` con la configuración.
    """

    def __init__(
        self,
        source: Any,
        path: str = DEFAULT_PATH,
        interval_ms: int = DEFAULT_INTERVAL_MS,
        fsync_interval_s: float = DEFAULT_FSYNC_INTERVAL_S,
        window: int = DEFAULT_WINDOW_SAMPLES,
        console: bool = True,
        stream: Optional[TextIO] = None,
        force_console: bool = False,
        session_id: str = "",
        header: bool = True,
    ) -> None:
        if interval_ms < 10:
            raise ValueError("interval_ms debe ser >= 10 ms")
        self.source = source if hasattr(source, "snapshot") else CallableSource(source)
        self.path = path
        self.interval_ms = interval_ms
        self.interval_s = interval_ms / 1000.0
        self.fsync_interval_s = fsync_interval_s
        self.console = console
        self.force_console = force_console
        self._stream = stream if stream is not None else sys.stdout
        # Id de sesión explícito (opcional).  Si no se da, se reevalúa por
        # muestra desde la fuente (permite correlación dinámica sin reabrir).
        self.session_id = session_id
        self._write_header = header

        # Estado interno del lazo de muestreo.
        self._fh: Optional[TextIO] = None
        self._t0: float = 0.0
        self._last_t: float = 0.0
        self._last_bytes: int = 0
        self._last_sent: int = 0
        self._last_retx: int = 0
        self._last_ovf: int = 0
        self._last_unf: int = 0
        self._fetch_failed: int = 0
        self._n: int = 0
        self._last_fsync: float = 0.0
        self._window: Deque[tuple] = deque(maxlen=window)
        self._conf_warn = False

        self._panel_lines = 0
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self.started = False

    # ── ciclo de vida ─────────────────────────────────────────────────

    def start(self) -> None:
        """Abre el archivo y lanza la tarea de muestreo (requiere event loop)."""
        if self.started:
            return
        loop = asyncio.get_running_loop()  # falla ruidosamente si no hay loop
        self._open()
        self._t0 = self._last_t = time.monotonic()
        self._last_fsync = self._t0
        self._stop = asyncio.Event()
        self._task = loop.create_task(self._run())
        self.started = True

    async def stop(self) -> None:
        """Detiene el muestreo y garantiza flush + fsync + cierre."""
        self._stop.set()
        if self._task is not None:
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self._finalize()

    async def __aenter__(self) -> "TelemetryRecorder":
        self.start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.stop()

    def _open(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        # buffering=1 → line-buffered: cada muestra completa queda visible para
        # un lector concurrente en cuanto se escribe, sin esperar al cierre.
        self._fh = open(self.path, "a", encoding="utf-8", buffering=1)
        if self._write_header:
            meta = {
                "kind": "meta",
                "v": 1,
                "sid": self.session_id,
                "interval_ms": self.interval_ms,
                "window": self._window.maxlen,
                "host": sys.platform,
                # sys.platform is "win32" on *every* Windows box, so a log
                # could not be attributed to the host that wrote it — and the
                # whole "one host does 30 kbps, the other does 3" question is
                # a question about *which* host.
                "node": host_identity(),
                "ts": time.time(),
            }
            self._fh.write(json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + "\n")
            self._fh.flush()

    def _finalize(self) -> None:
        """Flush + fsync + cierre idempotente; cierra el panel con un salto."""
        if self._fh is not None:
            try:
                self._fh.flush()
                os.fsync(self._fh.fileno())
            except (OSError, ValueError):
                pass
            try:
                self._fh.close()
            except (OSError, ValueError):
                pass
            self._fh = None
        if self.console and self._panel_lines:
            try:
                self._stream.write("\n")
                self._stream.flush()
            except (OSError, ValueError):
                pass
            self._panel_lines = 0
        self.started = False

    # ── bucle ─────────────────────────────────────────────────────────

    async def _run(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    self.sample_once()
                except Exception:  # noqa: BLE001 — la telemetría jamás debe ser fatal
                    logger.exception("Fallo al tomar una muestra de telemetría")
                # El fsync se descarga a un hilo: en una SD lenta puede tardar
                # decenas de ms y no debe frenar el bucle de la transferencia.
                if self.fsync_interval_s and (
                    time.monotonic() - self._last_fsync >= self.fsync_interval_s
                ):
                    await asyncio.to_thread(self._flush_and_fsync)
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=self.interval_s)
                except asyncio.TimeoutError:
                    pass
            # Muestra final + durabilidad antes de salir.
            try:
                self.sample_once()
            except Exception:  # noqa: BLE001
                logger.exception("Fallo en la muestra final de telemetría")
            await asyncio.to_thread(self._flush_and_fsync)
        except asyncio.CancelledError:
            await asyncio.to_thread(self._flush_and_fsync)
            raise

    # ── muestreo ──────────────────────────────────────────────────────

    def sample_once(self) -> TelemetrySample:
        """Toma, deriva, escribe y pinta una muestra.  Síncrono y determinista.

        Se expone como método público para poder testear sin event loop ni
        esperas y para integraciones que quieran muestrear bajo demanda.
        """
        if self._fh is None:
            self._open()
            self._t0 = self._last_t = time.monotonic()
            self._last_fsync = self._t0

        now = time.monotonic()
        raw = self.source.snapshot()

        # Tasas y deltas.  Se recortan a >=0 para tolerar contadores que se
        # reinicien (p. ej. una nueva sesión ARQ) sin producir negativos raros.
        dt = max(now - self._last_t, 1e-6)
        d_bytes = max(raw.bytes_done - self._last_bytes, 0)
        d_sent = max(raw.frames_sent - self._last_sent, 0)
        d_retx = max(raw.retries - self._last_retx, 0)
        d_ovf = max(raw.radio.rx_overflow - self._last_ovf, 0)
        d_unf = max(raw.radio.tx_underflow - self._last_unf, 0)

        elapsed = max(now - self._t0, 1e-6)
        tput_inst = d_bytes * 8.0 / 1000.0 / dt              # kbps instantáneo
        tput_avg = raw.bytes_done * 8.0 / 1000.0 / elapsed   # kbps promedio
        fer = raw.retries / max(raw.frames_sent, 1)          # misma definición que el stack

        # FER de ventana móvil sobre deltas (no acumulados), para detectar un
        # empeoramiento reciente aunque el acumulado siga bajo.
        self._window.append((d_sent, d_retx))
        win_sent = sum(s for s, _ in self._window)
        win_retx = sum(r for _, r in self._window)
        fer_win = win_retx / max(win_sent, 1)

        flags: List[str] = []
        if d_ovf:
            flags.append("OVF")
        if d_unf:
            flags.append("UNF")
        if fer_win > FER_WARN:
            flags.append("FER")
        warn = bool(flags)

        self._n += 1
        # El id puede aparecer recién entrada la fase de datos; se reevalúa por
        # muestra salvo que el llamador haya fijado uno explícito.
        sid = self.session_id or getattr(self.source, "session_id", "") or ""
        sample = TelemetrySample(
            kind="sample",
            n=self._n,
            sid=sid,
            t_ms=int(round(elapsed * 1000)),
            tput_kbps=round(tput_inst, 3),
            tput_avg_kbps=round(tput_avg, 3),
            bytes=raw.bytes_done,
            fer=round(fer, 5),
            fer_win=round(fer_win, 5),
            sent=raw.frames_sent,
            acked=raw.frames_acked,
            dropped=raw.frames_dropped,
            retx=raw.retries,
            rssi=None if raw.radio.rssi_dbm is None else round(raw.radio.rssi_dbm, 1),
            lqi=raw.radio.lqi,
            freq_dev_khz=None if raw.radio.freq_dev_khz is None else round(raw.radio.freq_dev_khz, 2),
            marc=raw.radio.marcstate,
            rx_fifo=raw.radio.rx_fifo,
            tx_fifo=raw.radio.tx_fifo,
            ovf=raw.radio.rx_overflow,
            unf=raw.radio.tx_underflow,
            heap_free=raw.heap_free,
            gc=raw.gc_pauses,
            warn=warn,
            flags=",".join(flags),
        )

        self._write_line(sample)
        self._render(sample)

        # Desplazar el estado "anterior" para la próxima diferencia.
        self._last_t = now
        self._last_bytes = raw.bytes_done
        self._last_sent = raw.frames_sent
        self._last_retx = raw.retries
        self._last_ovf = raw.radio.rx_overflow
        self._last_unf = raw.radio.tx_underflow
        return sample

    def _write_line(self, sample: TelemetrySample) -> None:
        """Escribe una línea y hace flush para lectura concurrente inmediata."""
        if self._fh is None:
            return
        try:
            self._fh.write(sample.to_json() + "\n")
            self._fh.flush()
        except (OSError, ValueError) as exc:
            logger.error("Telemetría: no se pudo escribir en %s: %s", self.path, exc)

    def _flush_and_fsync(self) -> None:
        if self._fh is None:
            return
        try:
            self._fh.flush()
            os.fsync(self._fh.fileno())
            self._last_fsync = time.monotonic()
        except (OSError, ValueError) as exc:
            logger.debug("Telemetría: fsync falló: %s", exc)

    # ── panel en consola ──────────────────────────────────────────────

    def _should_paint(self) -> bool:
        if not self.console:
            return False
        if self.force_console:
            return True
        try:
            return bool(self._stream.isatty())
        except (AttributeError, ValueError):
            return False

    def _render(self, s: TelemetrySample) -> None:
        """Pinta el panel in-place.  Fuera de TTY sólo se emiten advertencias."""
        if not self._should_paint():
            # Redirigido a archivo/pipe: imprimir cada 250 ms llenaría el log de
            # ruido; sólo se deja constancia de las advertencias (estado nuevo).
            if self.console and (s.warn or s.ovf or s.unf) and not self._conf_warn:
                self._conf_warn = True
                try:
                    self._stream.write(self._plain_line(s, alert=True) + "\n")
                    self._stream.flush()
                except (OSError, ValueError):
                    pass
            return
        self._conf_warn = False
        lines = self._panel_text(s)
        try:
            if self._panel_lines:
                self._stream.write(f"{_ESC}{self._panel_lines}A")  # subir al inicio del bloque
            # Fallback 120: la línea del enunciado mide ~100 caracteres; con el
            # default de 80 se cortaba el campo State.  En una terminal estrecha
            # el truncado a *width* es lo máximo que se puede respetar.
            width = shutil.get_terminal_size((120, 24)).columns
            for ln in lines:
                self._stream.write("\r\033[K" + ln[:width] + "\n")
            self._panel_lines = len(lines)
            self._stream.flush()
        except (OSError, ValueError):
            pass

    def _panel_text(self, s: TelemetrySample) -> List[str]:
        """Dos líneas: formato pedido + detalle de correlación."""
        alert = bool(s.flags)
        color = _RED if ("OVF" in s.flags or "UNF" in s.flags or s.fer_win > FER_ALERT) else (
            _YELLOW if alert else _GREEN
        )
        tag = ("!! " + s.flags + " ") if alert else ""

        fifo = s.tx_fifo if (s.marc or "").upper().startswith("TX") else s.rx_fifo
        fifo_txt = f"{fifo}/{FIFO_SIZE}" if fifo is not None else "n/a"

        line1 = (
            f"{tag}[{_mmss(s.t_ms)}] | Throughput: {s.tput_kbps:5.1f} kbps "
            f"| FER: {s.fer_win:.3f} | RSSI: {_fmt_rssi(s.rssi)} "
            f"| FreqDev: {_fmt_freq(s.freq_dev_khz)} "
            f"| FIFO: {fifo_txt} | State: {s.marc or 'n/a'}"
        )
        line2 = (
            f"  {_DIM}#{s.n:<5d}{_RESET} avg {s.tput_avg_kbps:5.1f} kbps | "
            f"winFER {s.fer_win:.3f} avgFER {s.fer:.3f} | "
            f"sent {s.sent} ack {s.acked} retx {s.retx} drop {s.dropped} | "
            f"LQI {_fmt(s.lqi)} RXQ {_fmt(s.rx_fifo)} TXQ {_fmt(s.tx_fifo)} "
            f"| heap {_fmt_mem(s.heap_free)} gc {_fmt(s.gc)} | "
            f"bytes {s.bytes}"
        )
        return [f"{color}{line1}{_RESET}", line2]

    def _plain_line(self, s: TelemetrySample, alert: bool = False) -> str:
        fifo = s.tx_fifo if (s.marc or "").upper().startswith("TX") else s.rx_fifo
        return (
            f"[{_mmss(s.t_ms)}] tput={s.tput_kbps:.1f} kbps fer_win={s.fer_win:.3f} "
            f"rssi={_fmt_rssi(s.rssi)} freq={_fmt_freq(s.freq_dev_khz)} "
            f"fifo={fifo if fifo is not None else 'n/a'}/{FIFO_SIZE} "
            f"state={s.marc or 'n/a'} flags={s.flags or '-'}"
        )


# =====================================================================
#  Formateadores del panel
# =====================================================================


def _mmss(t_ms: int) -> str:
    total = t_ms // 1000
    return f"{total // 60:02d}:{total % 60:02d}"


def _fmt(v: Optional[int]) -> str:
    return "n/a" if v is None else str(v)


def _fmt_rssi(v: Optional[float]) -> str:
    return "n/a" if v is None else f"{v:.0f} dBm"


def _fmt_freq(v: Optional[float]) -> str:
    return "n/a" if v is None else f"{v:+.1f} kHz"


def _fmt_mem(v: Optional[int]) -> str:
    if v is None:
        return "n/a"
    if v >= 1024 * 1024:
        return f"{v / 1024 / 1024:.0f}MB"
    return f"{v / 1024:.0f}KB"


# =====================================================================
#  Helper de conveniencia
# =====================================================================


def attach_telemetry(node: Any, **kwargs: Any) -> TelemetryRecorder:
    """Crea un :class:`TelemetryRecorder` ya enlazado a un ``PTACNode``.

    Atajo para el punto de integración típico::

        rec = attach_telemetry(node, path="ptac_telemetry.jsonl", interval_ms=100)
        rec.start()
    """
    return TelemetryRecorder(source=NodeTelemetrySource(node), **kwargs)


__all__ = [
    "RadioTelemetry",
    "RawCounters",
    "TelemetrySample",
    "TelemetryRecorder",
    "TelemetrySource",
    "NodeTelemetrySource",
    "CallableSource",
    "read_host_memory",
    "attach_telemetry",
    "DEFAULT_INTERVAL_MS",
    "DEFAULT_FSYNC_INTERVAL_S",
    "DEFAULT_PATH",
    "FIFO_SIZE",
    "FER_WARN",
    "FER_ALERT",
]
