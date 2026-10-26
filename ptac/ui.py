# -*- coding: utf-8 -*-
"""
PTAC Terminal UI — Live Transfer Dashboard
============================================

Rich-based terminal interface for monitoring file transfers in real time.

Provides:
  - ``TransferDisplay``       — Live dashboard with progress bars, stats & logs
  - ``TransferDisplayFallback`` — Plain-print fallback when ``rich`` is absent
  - ``format_transfer_summary`` — Pretty post-transfer summary panel
  - ``print_banner``           — ASCII art PTAC banner

The module is safe to import even when ``rich`` is not installed:
``RICH_AVAILABLE`` is exposed so callers can branch as needed.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from typing import Any, Deque, Dict, Optional

from ptac import __version__

logger = logging.getLogger(__name__)

# ── Graceful rich import ──────────────────────────────────────────────────────

try:
    from rich.console import Console
    from rich.layout import Layout
    from rich.live import Live
    from rich.panel import Panel
    from rich.progress import (
        BarColumn,
        Progress,
        TextColumn,
        TimeRemainingColumn,
    )
    from rich.table import Table
    from rich.text import Text

    RICH_AVAILABLE = True
except ImportError:  # pragma: no cover
    RICH_AVAILABLE = False


# ═══════════════════════════════════════════════════════════════════════════════
#  Constants
# ═══════════════════════════════════════════════════════════════════════════════

_PTAC_BANNER = r"""
  ██████╗ ████████╗ █████╗  ██████╗
  ██╔══██╗╚══██╔══╝██╔══██╗██╔════╝
  ██████╔╝   ██║   ███████║██║
  ██╔═══╝    ██║   ██╔══██║██║
  ██║        ██║   ██║  ██║╚██████╗
  ╚═╝        ╚═╝   ╚═╝  ╚═╝ ╚═════╝
"""

_LOG_MAX = 15  # Máximo de mensajes de log visibles


# ═══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════════════════


def _format_bytes(n: int) -> str:
    """Formato legible de bytes (e.g. ``1.23 KiB``)."""
    for unit in ("B", "KiB", "MiB", "GiB"):
        if abs(n) < 1024.0:
            return f"{n:.2f} {unit}" if unit != "B" else f"{n} {unit}"
        n /= 1024.0  # type: ignore[assignment]
    return f"{n:.2f} TiB"


def _format_time(seconds: float) -> str:
    """Formato ``mm:ss`` o ``hh:mm:ss``."""
    if seconds < 0:
        return "--:--"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _fer_style(fer: float) -> str:
    """Color semáforo para Frame Error Rate."""
    if fer > 0.3:
        return "bold red"
    if fer > 0.1:
        return "bold yellow"
    return "bold green"


def _rssi_style(rssi: float) -> str:
    """Color semáforo para RSSI (dBm)."""
    if rssi < -80:
        return "bold red"
    if rssi < -60:
        return "bold yellow"
    return "bold green"


def _link_quality_bar(fer: float, width: int = 20) -> str:
    """Barra visual de calidad de enlace basada en FER.

    Returns a unicode bar string of *width* characters.
    """
    quality = max(0.0, min(1.0, 1.0 - fer))
    filled = int(quality * width)
    return "█" * filled + "░" * (width - filled)


def _level_style(level: str) -> str:
    """Estilo ``rich`` para el nivel de log."""
    level = level.upper()
    if level in ("ERROR", "CRITICAL"):
        return "bold red"
    if level == "WARNING":
        return "bold yellow"
    if level == "DEBUG":
        return "dim"
    return "bold cyan"


# ═══════════════════════════════════════════════════════════════════════════════
#  TransferDisplay — Live dashboard (rich)
# ═══════════════════════════════════════════════════════════════════════════════


if RICH_AVAILABLE:

    class _LiveRenderable:
        """Rebuilds the layout on every refresh.

        ``Live(refresh_per_second=4)`` re-renders whatever object it was given,
        and a ``Layout`` is a finished tree of panels — so the clock and the ETA
        froze at whatever they were when something last called ``_refresh()``.
        Rich calls ``__rich__`` on each refresh, so building the layout there
        makes the dashboard genuinely live.
        """

        def __init__(self, build) -> None:
            self._build = build

        def __rich__(self):
            return self._build()


    class TransferDisplay:
        """Panel de transferencia en vivo usando ``rich.live.Live``.

        Parameters
        ----------
        mode : str
            ``"TX"`` o ``"RX"``.
        file_name : str
            Nombre del archivo en transferencia.
        file_size : int
            Tamaño original del archivo (bytes).
        total_frames : int
            Número total de frames esperados.
        session_id : str, optional
            Identificador de sesión PTAC.
        """

        def __init__(
            self,
            mode: str,
            file_name: str,
            file_size: int,
            total_frames: int,
            session_id: str = "",
        ) -> None:
            self.mode = mode.upper()
            self.file_name = file_name
            self.file_size = file_size
            self.total_frames = total_frames
            self.session_id = session_id or "—"
            self.status = "IDLE"

            # ── progress state ────────────────────────────────────────
            self._bytes_done: int = 0
            self._frames_done: int = 0

            # ── stats ────────────────────────────────────────────────
            self._stats: Dict[str, Any] = {
                "frames_sent": 0,
                "frames_acked": 0,
                "retransmissions": 0,
                "fer": 0.0,
                "pdr": 1.0,
                "throughput_bps": 0.0,
                "payload_bps": 0.0,
                "rssi_dbm": None,
                "rs_corrections": 0,
                "crc_errors": 0,
                "compression_ratio": 0.0,
            }

            # ── logs ──────────────────────────────────────────────────
            self._logs: Deque[str] = deque(maxlen=_LOG_MAX)
            self._start_time: float = time.time()

            # ── rich objects ──────────────────────────────────────────
            self._console = Console()
            self._live: Optional[Live] = None

        # ── public API ────────────────────────────────────────────────

        def start(self) -> None:
            """Inicia el dashboard en vivo."""
            self._start_time = time.time()
            self._live = Live(
                _LiveRenderable(self._build_layout),
                console=self._console,
                refresh_per_second=4,
                transient=True,
            )
            self._live.start()

        def stop(self) -> None:
            """Detiene el dashboard en vivo."""
            if self._live is not None:
                self._live.stop()
                self._live = None

        def update_target(
            self,
            file_name: Optional[str] = None,
            file_size: Optional[int] = None,
            total_frames: Optional[int] = None,
        ) -> None:
            """Adopt the real transfer target once it is known.

            The receiver cannot know any of this before FILE_META arrives, so it
            starts with placeholders (1 byte, 1 frame, "(waiting…)").  Without
            this they stayed on screen for the entire transfer and the progress
            bars read "0 B / 1 B".
            """
            if file_name:
                self.file_name = file_name
            if file_size is not None and file_size > 0:
                self.file_size = file_size
            if total_frames is not None and total_frames > 0:
                self.total_frames = total_frames
            self._refresh()

        def update_progress(self, bytes_done: int, frames_done: int) -> None:
            """Actualiza las barras de progreso.

            Parameters
            ----------
            bytes_done : int
                Bytes transferidos hasta ahora.
            frames_done : int
                Frames completados (enviados o recibidos+ACK).
            """
            self._bytes_done = bytes_done
            self._frames_done = frames_done
            self._refresh()

        def update_stats(self, **kwargs: Any) -> None:
            """Actualiza estadísticas arbitrarias.

            Accepted keyword arguments match the keys of the internal
            stats dict: ``frames_sent``, ``frames_acked``,
            ``retransmissions``, ``fer``, ``pdr``, ``throughput_bps``,
            ``payload_bps``,
            ``rssi_dbm``, ``rs_corrections``, ``crc_errors``,
            ``compression_ratio``.
            """
            for key, value in kwargs.items():
                if key in self._stats:
                    self._stats[key] = value
                else:
                    # Silently dropping these hid typos and new metrics alike:
                    # the value simply never appeared and nothing said why.
                    logger.warning(
                        "TransferDisplay.update_stats: unknown metric %r ignored", key
                    )
            self._refresh()

        def add_log(self, message: str, level: str = "INFO") -> None:
            """Agrega un mensaje al panel de log.

            Parameters
            ----------
            message : str
                Texto del mensaje.
            level : str
                Nivel de log (``INFO``, ``WARNING``, ``ERROR``, …).
            """
            ts = time.strftime("%H:%M:%S")
            self._logs.append(f"[{_level_style(level)}][{ts}] {level}: {message}[/]")
            self._refresh()

        def set_status(self, status: str) -> None:
            """Cambia el estado del header.

            Parameters
            ----------
            status : str
                Uno de ``CONNECTING``, ``TRANSFERRING``, ``COMPLETE``,
                ``FAILED``, etc.
            """
            self.status = status.upper()
            self._refresh()

        # ── internal ──────────────────────────────────────────────────

        def _refresh(self) -> None:
            """Repaint now.

            Must NOT ``update(self._build_layout())``: that swapped the
            self-rebuilding ``_LiveRenderable`` for a static Layout on the very
            first call (``set_status("CONNECTING")``), so from then on the clock,
            ETA and stats froze between events — the panel was not live at all.
            """
            if self._live is not None:
                self._live.refresh()

        def _build_layout(self) -> Layout:
            """Construye el layout completo del dashboard.

            Card #18: los tamaños fijos anteriores (6+4+~15+6+17 ≈ 48 filas)
            desbordaban una terminal 80×24 — Rich recortaba por abajo y los
            paneles se superponían visualmente.  Ahora las secciones flexibles
            (body/logs) reparten el espacio disponible con mínimos que caben
            exactamente en 24 filas: 3+4+9+4+4 = 24.
            """
            layout = Layout()
            layout.split_column(
                Layout(name="header", size=3),
                Layout(name="progress", size=4),
                Layout(name="body", ratio=3, minimum_size=9),
                Layout(name="link_quality", size=4),
                Layout(name="logs", ratio=2, minimum_size=4),
            )

            layout["header"].update(self._build_header())
            layout["progress"].update(self._build_progress())
            layout["body"].update(self._build_stats_table())
            layout["link_quality"].update(self._build_link_quality())
            layout["logs"].update(self._build_log_panel())

            return layout

        # ── header ────────────────────────────────────────────────────

        def _build_header(self) -> Panel:
            """Panel superior: logo, modo, sesión y estado."""
            mode_color = "green" if self.mode == "TX" else "cyan"

            status_colors = {
                "IDLE": "dim white",
                "CONNECTING": "bold yellow",
                "TRANSFERRING": "bold green",
                "COMPLETE": "bold green",
                "FAILED": "bold red",
            }
            status_style = status_colors.get(self.status, "bold white")

            header_text = Text()
            header_text.append("PTAC", style="bold magenta")
            header_text.append(f" v{__version__}  ", style="dim")
            header_text.append(f"Mode: ", style="white")
            header_text.append(f"{self.mode}", style=f"bold {mode_color}")
            header_text.append(f"  │  Session: ", style="white")
            header_text.append(f"{self.session_id[:16]}", style="dim cyan")
            header_text.append(f"  │  Status: ", style="white")
            header_text.append(f"{self.status}", style=status_style)

            return Panel(
                header_text,
                title="[bold magenta]━━━ PTAC Transfer Dashboard ━━━[/]",
                border_style="magenta",
            )

        # ── progress bars ─────────────────────────────────────────────

        def _build_progress(self) -> Panel:
            """Barras de progreso: bytes y frames."""
            table = Table.grid(expand=True)
            table.add_column(ratio=1)

            # Barra de bytes
            byte_pct = (
                (self._bytes_done / self.file_size * 100)
                if self.file_size > 0
                else 0
            )
            byte_bar = self._make_bar(byte_pct)
            table.add_row(
                Text.assemble(
                    ("  📦 Bytes  ", "bold white"),
                    (byte_bar, "green"),
                    (
                        f"  {_format_bytes(self._bytes_done)}"
                        f" / {_format_bytes(self.file_size)}"
                        f"  ({byte_pct:.1f}%)",
                        "white",
                    ),
                )
            )

            # Barra de frames
            frame_pct = (
                (self._frames_done / self.total_frames * 100)
                if self.total_frames > 0
                else 0
            )
            frame_bar = self._make_bar(frame_pct)
            table.add_row(
                Text.assemble(
                    ("  📡 Frames ", "bold white"),
                    (frame_bar, "cyan"),
                    (
                        f"  {self._frames_done}"
                        f" / {self.total_frames}"
                        f"  ({frame_pct:.1f}%)",
                        "white",
                    ),
                )
            )

            return Panel(table, title="[bold]Progress[/]", border_style="blue")

        @staticmethod
        def _make_bar(pct: float, width: int = 30) -> str:
            """Genera una barra de progreso unicode."""
            filled = int(pct / 100 * width)
            return "█" * filled + "░" * (width - filled)

        # ── stats table ───────────────────────────────────────────────

        def _build_stats_table(self) -> Panel:
            """Tabla de estadísticas en tiempo real.

            Dos pares métrica/valor por fila (card #18) — el panel cabe en
            9 filas, condición necesaria para que el layout completo quepa
            en una terminal de 24 filas.
            """
            table = Table(
                show_header=False,
                expand=True,
                border_style="dim",
                padding=(0, 1),
            )
            table.add_column("M1", style="bold white", ratio=2)
            table.add_column("V1", justify="right", ratio=2)
            table.add_column("M2", style="bold white", ratio=2)
            table.add_column("V2", justify="right", ratio=2)

            elapsed = time.time() - self._start_time
            fer = self._stats["fer"]
            pdr = self._stats["pdr"]
            throughput = self._stats["throughput_bps"]
            payload = self._stats["payload_bps"]
            rssi = self._stats["rssi_dbm"]
            comp = self._stats["compression_ratio"]

            # Estimación de tiempo restante
            if self.file_size > 0 and self._bytes_done > 0:
                rate = self._bytes_done / max(elapsed, 1e-6)
                remaining = (self.file_size - self._bytes_done) / rate
            else:
                remaining = -1

            retx = self._stats["retransmissions"]
            retx_text = f"[bold yellow]{retx}[/]" if retx > 0 else "0"
            rssi_text = (
                f"[{_rssi_style(rssi)}]{rssi:.0f} dBm[/]"
                if rssi is not None
                else "[dim]N/A[/]"
            )

            table.add_row(
                "File", f"[bold]{self.file_name}[/]",
                "Size", _format_bytes(self.file_size),
            )
            # "Sent"/"ACKed" are meaningless on the receiving side.
            sent_label = "Frames Sent" if self.mode == "TX" else "Frames Received"
            ack_label = "Frames ACKed" if self.mode == "TX" else "ACKs Sent"
            table.add_row(
                sent_label, str(self._stats["frames_sent"]),
                ack_label, str(self._stats["frames_acked"]),
            )
            table.add_row("Retransmissions", retx_text, "", "")
            table.add_row(
                "FER", f"[{_fer_style(fer)}]{fer:.4f}[/]",
                "PDR", f"[{_fer_style(1 - pdr)}]{pdr:.4f}[/]",
            )
            # Two rates on purpose: "Payload" is what crossed the air
            # (compressed chunks); "Effective" is the file rate the operator
            # sees (original bytes) and exists only because LZ4 shrank the file.
            # A single "Throughput" hid that they differ by the compression
            # ratio (2.6x on the 2026-10-26 HTML: 38 kbps vs 98 kbps).
            table.add_row(
                "Payload", f"[bold cyan]{payload / 1000:.2f} kbps[/]",
                "Effective (LZ4)", f"[bold green]{throughput / 1000:.2f} kbps[/]",
            )
            table.add_row(
                "RSSI", rssi_text,
                "Compression", f"[bold]{comp:.1%}[/]" if comp > 0 else "—",
            )
            table.add_row(
                "Elapsed", _format_time(elapsed),
                "ETA",
                _format_time(remaining) if remaining >= 0 else "[dim]calculating…[/]",
            )

            return Panel(
                table,
                title="[bold]📊 Transfer Statistics[/]",
                border_style="green",
            )

        # ── link quality ──────────────────────────────────────────────

        def _build_link_quality(self) -> Panel:
            """Panel de calidad de enlace: barra visual + RS/CRC."""
            fer = self._stats["fer"]
            quality = max(0.0, min(1.0, 1.0 - fer))
            bar = _link_quality_bar(fer, width=30)

            q_style = _fer_style(fer)
            quality_text = Text()
            quality_text.append("  Link Quality  ", style="bold white")
            quality_text.append(bar, style=q_style)
            quality_text.append(f"  {quality:.0%}", style=q_style)
            quality_text.append("\n")
            quality_text.append(
                f"  RS Corrections: {self._stats['rs_corrections']}",
                style="cyan",
            )
            quality_text.append("    ")
            quality_text.append(
                f"CRC Errors: {self._stats['crc_errors']}",
                style="yellow" if self._stats["crc_errors"] > 0 else "green",
            )

            return Panel(
                quality_text,
                title="[bold]📶 Link Quality[/]",
                border_style="yellow",
            )

        # ── log panel ─────────────────────────────────────────────────

        def _build_log_panel(self) -> Panel:
            """Últimos mensajes de log."""
            if self._logs:
                log_text = Text.from_markup("\n".join(self._logs))
            else:
                log_text = Text("  (no messages yet)", style="dim")

            return Panel(
                log_text,
                title="[bold]📋 Log[/]",
                border_style="dim",
            )


# ═══════════════════════════════════════════════════════════════════════════════
#  DisplayLogHandler — route log records into the dashboard
# ═══════════════════════════════════════════════════════════════════════════════


class DisplayLogHandler(logging.Handler):
    """Feed every log record into the dashboard's log panel.

    While a rich ``Live`` is running it owns the screen: anything written to
    stdout by the ordinary StreamHandler is painted over by the next refresh, so
    warnings that matter — "FILE_META attempt 3/5 not acknowledged",
    "Retransmit seq=…", "SYN-ACK timeout" — flashed for a fraction of a second
    and vanished unreadable.  The panel is the only place they survive.

    Records at WARNING and above are also kept so they can be replayed after the
    display is torn down: the Live is transient, so tearing it down erases the
    panel along with everything in it.
    """

    def __init__(self, display: Any, keep_max: int = 200) -> None:
        super().__init__()
        self._display = display
        self._kept: Deque[str] = deque(maxlen=keep_max)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            self._display.add_log(message, level=record.levelname)
            if record.levelno >= logging.WARNING:
                ts = time.strftime("%H:%M:%S", time.localtime(record.created))
                self._kept.append(f"  [{ts}] {record.levelname}: {message}")
        except Exception:  # noqa: BLE001 — logging must never break a transfer
            pass

    def replay_warnings(self, limit: int = 40) -> None:
        """Print the warnings and errors the transient display took with it."""
        if not self._kept:
            return
        kept = list(self._kept)[-limit:]
        print(f"\n  ── {len(self._kept)} warning(s)/error(s) during this transfer ──")
        for line in kept:
            print(line)
        print()


def attach_log_panel(display: Any, level: Optional[int] = None) -> DisplayLogHandler:
    """Send library logs to *display* instead of over it, for the Live's lifetime.

    The stdout handler is detached while the dashboard owns the terminal — two
    writers on one screen is what made the log unreadable in the first place.
    File handlers are left alone, so ``--log-file`` still captures everything.
    *level* defaults to the root logger's, so ``--log-level DEBUG`` puts the
    per-frame trace (TX seq / ACK seq) in the panel too.
    """
    root = logging.getLogger()
    handler = DisplayLogHandler(display)
    handler.setLevel(root.getEffectiveLevel() if level is None else level)
    handler._suspended = [  # type: ignore[attr-defined]
        h for h in root.handlers
        if isinstance(h, logging.StreamHandler)
        and not isinstance(h, logging.FileHandler)
    ]
    for h in handler._suspended:  # type: ignore[attr-defined]
        root.removeHandler(h)
    root.addHandler(handler)
    return handler


def detach_log_panel(handler: Optional[DisplayLogHandler]) -> None:
    """Undo attach_log_panel and put the console handler back."""
    if handler is None:
        return
    root = logging.getLogger()
    root.removeHandler(handler)
    for h in getattr(handler, "_suspended", []):
        root.addHandler(h)


# ═══════════════════════════════════════════════════════════════════════════════
#  TransferDisplayFallback — plain-print fallback
# ═══════════════════════════════════════════════════════════════════════════════


class TransferDisplayFallback:
    """Alternativa sin dependencias para terminales sin ``rich``.

    Provee la misma interfaz pública que :class:`TransferDisplay` pero
    emite mensajes con ``print``.
    """

    def __init__(
        self,
        mode: str,
        file_name: str,
        file_size: int,
        total_frames: int,
        session_id: str = "",
    ) -> None:
        self.mode = mode.upper()
        self.file_name = file_name
        self.file_size = file_size
        self.total_frames = total_frames
        self.session_id = session_id or "—"
        self.status = "IDLE"
        self._bytes_done = 0
        self._frames_done = 0
        self._stats: Dict[str, Any] = {}
        self._start_time = time.time()

    def start(self) -> None:
        """Imprime encabezado de transferencia."""
        print(f"\n{'=' * 60}")
        print(f"  PTAC v{__version__}  |  Mode: {self.mode}  |  Session: {self.session_id[:16]}")
        print(f"  File: {self.file_name} ({_format_bytes(self.file_size)})")
        print(f"{'=' * 60}")
        self._start_time = time.time()

    def stop(self) -> None:
        """Imprime pie de transferencia (idempotente)."""
        if getattr(self, "_stopped", False):
            return
        self._stopped = True
        elapsed = time.time() - self._start_time
        print(f"\n{'─' * 60}")
        print(f"  Transfer {self.status} — elapsed {_format_time(elapsed)}")
        print(f"{'─' * 60}\n")

    def update_target(
        self,
        file_name: Optional[str] = None,
        file_size: Optional[int] = None,
        total_frames: Optional[int] = None,
    ) -> None:
        """Adopt the real transfer target (same contract as TransferDisplay)."""
        if file_name:
            self.file_name = file_name
        if file_size is not None and file_size > 0:
            self.file_size = file_size
        if total_frames is not None and total_frames > 0:
            self.total_frames = total_frames
        print(f"\n  File: {self.file_name} ({_format_bytes(self.file_size)},"
              f" {self.total_frames} frames)")

    def update_progress(self, bytes_done: int, frames_done: int) -> None:
        """Imprime progreso en línea."""
        self._bytes_done = bytes_done
        self._frames_done = frames_done
        byte_pct = (bytes_done / self.file_size * 100) if self.file_size > 0 else 0
        frame_pct = (
            (frames_done / self.total_frames * 100) if self.total_frames > 0 else 0
        )
        print(
            f"\r  Bytes: {_format_bytes(bytes_done)}/{_format_bytes(self.file_size)}"
            f" ({byte_pct:.1f}%)"
            f"  |  Frames: {frames_done}/{self.total_frames}"
            f" ({frame_pct:.1f}%)",
            end="",
            flush=True,
        )

    def update_stats(self, **kwargs: Any) -> None:
        """Almacena stats (se imprimen al detenerse)."""
        self._stats.update(kwargs)

    def add_log(self, message: str, level: str = "INFO") -> None:
        """Imprime un mensaje de log."""
        ts = time.strftime("%H:%M:%S")
        print(f"\n  [{ts}] {level}: {message}")

    def set_status(self, status: str) -> None:
        """Establece el estado actual."""
        self.status = status.upper()
        print(f"\n  >> Status: {self.status}")


# ═══════════════════════════════════════════════════════════════════════════════
#  format_transfer_summary
# ═══════════════════════════════════════════════════════════════════════════════


def _quality_text(d: dict) -> str:
    """LQI/RSSI/carrier offset averaged over the frames this node heard."""
    return (
        f"LQI {d['lqi_avg']:.1f} (worst {d['lqi_max']}) · "
        f"RSSI {d['rssi_avg_dbm']:.1f} dBm · "
        f"Δf {d['foff_avg_hz'] / 1000:+.1f} kHz · {d['rx_quality_frames']} frames"
    )


def format_transfer_summary(metrics: Any, mode: str = "TX") -> str:
    """Genera un resumen formateado al finalizar la transferencia.

    Parameters
    ----------
    metrics : TransferMetrics
        Dataclass con las métricas finales (de ``ptac.config``).
    mode : str
        ``"TX"`` o ``"RX"``.

    Returns
    -------
    str
        Cadena renderizada.  Cuando ``rich`` está disponible se usa un
        ``Panel`` + ``Table``; en caso contrario, texto plano.
    """
    d = metrics.to_dict() if hasattr(metrics, "to_dict") else vars(metrics)

    duration = d.get("end_time", 0) - d.get("start_time", 0)
    fer = d.get("fer", 0.0)
    pdr = d.get("pdr", 0.0)
    throughput = d.get("throughput_bps", 0.0)

    if RICH_AVAILABLE:
        table = Table(
            show_header=False,
            expand=True,
            border_style="dim",
            padding=(0, 2),
        )
        table.add_column("Metric", style="bold white", ratio=1)
        table.add_column("Value", justify="right", ratio=1)

        mode_style = "green" if mode.upper() == "TX" else "cyan"
        table.add_row("Mode", f"[bold {mode_style}]{mode.upper()}[/]")
        table.add_row("Session", d.get("session_id", "—"))
        table.add_row("Frames Sent", str(d.get("frames_sent", 0)))
        table.add_row("Frames ACKed", str(d.get("frames_acked", 0)))
        table.add_row(
            "Retransmissions",
            f"[yellow]{d.get('frames_retransmitted', 0)}[/]",
        )
        table.add_row("Bytes Sent", _format_bytes(d.get("bytes_sent", 0)))
        table.add_row("Payload Size", _format_bytes(d.get("bytes_payload", 0)))
        table.add_row("FER", f"[{_fer_style(fer)}]{fer:.4f}[/]")
        table.add_row("PDR", f"[{_fer_style(1 - pdr)}]{pdr:.4f}[/]")
        if duration > 0 and d.get("bytes_sent", 0):
            # What crossed the air (compressed payload), not the file rate.
            table.add_row(
                "Payload throughput",
                f"[bold cyan]{d['bytes_sent'] * 8 / duration / 1000:.2f} kbps[/]",
            )
        table.add_row(
            "Effective (LZ4)",
            f"[bold green]{throughput / 1000:.2f} kbps[/]",
        )
        table.add_row(
            "Latency (avg)",
            f"{d.get('latency_ms', 0):.1f} ms",
        )
        table.add_row("Duration", _format_time(duration))
        if d.get("rx_quality_frames", 0):
            table.add_row("Link quality (heard)", _quality_text(d))

        console = Console(record=True)
        panel = Panel(
            table,
            title="[bold magenta]━━━ PTAC Transfer Summary ━━━[/]",
            border_style="magenta",
            padding=(1, 2),
        )
        console.print(panel)
        return console.export_text()

    # Fallback: texto plano
    lines = [
        "=" * 50,
        "  PTAC Transfer Summary",
        "=" * 50,
        f"  Mode:            {mode.upper()}",
        f"  Session:         {d.get('session_id', '—')}",
        f"  Frames Sent:     {d.get('frames_sent', 0)}",
        f"  Frames ACKed:    {d.get('frames_acked', 0)}",
        f"  Retransmissions: {d.get('frames_retransmitted', 0)}",
        f"  Bytes Sent:      {_format_bytes(d.get('bytes_sent', 0))}",
        f"  Payload:         {_format_bytes(d.get('bytes_payload', 0))}",
        f"  FER:             {fer:.4f}",
        f"  PDR:             {pdr:.4f}",
        *([f"  Payload tput:    {d['bytes_sent'] * 8 / duration / 1000:.2f} kbps"]
          if duration > 0 and d.get("bytes_sent", 0) else []),
        f"  Effective (LZ4): {throughput / 1000:.2f} kbps",
        f"  Latency (avg):   {d.get('latency_ms', 0):.1f} ms",
        f"  Duration:        {_format_time(duration)}",
    ]
    if d.get("rx_quality_frames", 0):
        lines.append(f"  Link quality:    {_quality_text(d)}")
    lines.append("=" * 50)
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════════════════
#  print_banner
# ═══════════════════════════════════════════════════════════════════════════════


def print_banner() -> None:
    """Imprime el banner ASCII de PTAC con información de versión.

    Card #18: el arte ASCII se centra *en bloque* (mismo padding izquierdo
    para todas las líneas, calculado desde la línea más ancha).  Centrar
    línea por línea (``justify="center"`` sobre un Text multilínea) dejaba
    cada fila con un offset distinto porque las filas del arte tienen
    anchos diferentes.
    """
    lines = _PTAC_BANNER.strip("\n").splitlines()
    max_len = max(len(line) for line in lines)

    if RICH_AVAILABLE:
        from rich.padding import Padding

        console = Console()
        pad = max(0, (console.size.width - max_len) // 2)
        art = Text("\n".join(lines), style="bold magenta")
        console.print(Padding(art, (0, 0, 0, pad)))
        subtitle = Text.assemble(
            ("Protocolo de Transmisión de Archivos Críticos", "bold white"),
            ("  │  ", "dim"),
            (f"v{__version__}", "bold cyan"),
            ("  │  ", "dim"),
            ("433.95 MHz  •  CC1101  •  RS(240,178)", "dim"),
        )
        console.print(subtitle, justify="center")
        console.print("Bruno Moraga T.", justify="center", style="dim")
        console.print()
    else:
        import shutil
        width = shutil.get_terminal_size((80, 24)).columns
        pad = max(0, (width - max_len) // 2)
        for line in lines:
            print(" " * pad + line)
        print(f"Protocolo de Transmisión de Archivos Críticos  │  v{__version__}  │  433.95 MHz  •  CC1101  •  RS(240,178)".center(width))
        print("Bruno Moraga T.".center(width))
        print()


# ═══════════════════════════════════════════════════════════════════════════════
#  Self-test / Demo
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import random

    print_banner()

    # Seleccionar implementación según disponibilidad de rich
    DisplayClass = TransferDisplay if RICH_AVAILABLE else TransferDisplayFallback

    # ── Demo: transferencia simulada ──────────────────────────────────
    total_bytes = 524_288   # 512 KiB
    total_frames = 68

    display = DisplayClass(
        mode="TX",
        file_name="firmware_v3.2.bin",
        file_size=total_bytes,
        total_frames=total_frames,
        session_id="a1b2c3d4e5f60718",
    )

    display.start()
    display.set_status("CONNECTING")
    time.sleep(0.5)
    display.add_log("SYN enviado al peer", level="INFO")
    display.set_status("TRANSFERRING")

    # Simular progreso
    for i in range(1, total_frames + 1):
        chunk = total_bytes // total_frames
        bytes_so_far = min(chunk * i, total_bytes)
        frames_so_far = i

        fer = random.uniform(0.0, 0.05) if i < total_frames * 0.8 else random.uniform(0.05, 0.15)
        retx = random.randint(0, 2) if fer > 0.05 else 0

        display.update_progress(bytes_so_far, frames_so_far)
        display.update_stats(
            frames_sent=i + retx,
            frames_acked=i,
            retransmissions=retx,
            fer=fer,
            pdr=1.0 - fer,
            throughput_bps=random.uniform(18_000, 25_000),
            rssi_dbm=random.uniform(-75, -45),
            rs_corrections=random.randint(0, 3),
            crc_errors=random.randint(0, 1) if fer > 0.1 else 0,
            compression_ratio=0.62,
        )

        if i == total_frames // 2:
            display.add_log("50% — halfway there", level="INFO")
        if retx > 0:
            display.add_log(f"Frame {i}: {retx} retransmisión(es)", level="WARNING")

        time.sleep(0.08)

    display.set_status("COMPLETE")
    display.add_log("Transferencia completa ✓", level="INFO")
    time.sleep(1)
    display.stop()

    # ── Demo: resumen final ───────────────────────────────────────────
    from ptac.config import TransferMetrics

    demo_metrics = TransferMetrics(
        session_id="a1b2c3d4e5f60718",
        frames_sent=72,
        frames_acked=68,
        frames_retransmitted=4,
        bytes_sent=498_000,
        bytes_payload=524_288,
        start_time=time.time() - 12.5,
        end_time=time.time(),
        fer=0.056,
        pdr=0.944,
        throughput_bps=22_400,
        latency_ms=183.8,
    )

    print(format_transfer_summary(demo_metrics, mode="TX"))
