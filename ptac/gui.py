# -*- coding: utf-8 -*-
"""
PTAC GUI — Tkinter launcher (wrapper of the TUI)
================================================

A desktop front-end for the PTAC launcher (card #78).  It is a **wrapper**, not
a second code path: it collects exactly the same launch parameters as the TUI
(``ptac/tui.py``), returns the same dict shape, and ``main.py`` then runs the
*same* ``cmd_send`` / ``cmd_receive`` / ``cmd_identify`` / ``cmd_test`` with it.

Routing (added to ``main.py``)::

    python3 main.py --tui     # the current terminal UI
    python3 main.py           # this GUI (falls back to the TUI if Tk is gone)

Two zones in one window, one launch path:

* **Básico** — parity with the current TUI (mode, file, hardware, transport).
  The file / output-dir fields have a *Browse* button that opens the OS picker.
* **Avanzado** — options that today only exist as CLI flags (station, reply
  guard, telemetry log, log level/file, config), the loopback ``test`` mode
  parameters, and tools (telemetry report, sessions, crystal calibration).

Design constraints kept deliberately simple:

* stdlib only (``tkinter``); no new dependencies.
* the *model* (defaults, load/save, ``normalize``) is plain Python and testable
  with no display; only :class:`LauncherWindow` touches Tk.
* the GUI never reimplements transfer logic — it builds the Namespace and the
  existing ``cmd_*`` functions do the work, exactly like the TUI.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import webbrowser
from typing import Any, Callable, Dict, List, Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ptac import __version__            # noqa: E402
from ptac.tui import load_settings, save_settings  # noqa: E402

# Tk may be missing or its shared library may fail to load (headless builds):
# a GUI is optional, so any failure here means "no GUI", never a crash.
try:  # pragma: no cover - depends on the environment
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    TK_AVAILABLE = True
except Exception:  # noqa: BLE001
    TK_AVAILABLE = False


MODES = ("send", "receive", "identify", "test")
_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

# ── Defaults: superset of the TUI's fields plus the advanced ones ────────────
DEFAULTS: Dict[str, Any] = {
    # 1) parity with ptac/tui.py
    "command": "send",
    "file": "",
    "output_dir": "./received",
    "peer": "RF",
    "callsign": "",
    "identify": "",
    "port": "auto",
    "baudrate": 921600,
    "loopback": False,
    "skip_syn": False,
    "timeout": 300.0,
    "compression": "lz4",
    "hmac_key": "",
    "db": "ptac_sessions.db",
    "no_size_limit": False,
    # 2) advanced — options that today are CLI flags only
    "station": "",
    "loopback_port": 17012,
    "metrics_dir": "metrics",
    "reply_guard_ms": "",       # "" → leave the firmware-aware default
    "telemetry_file": "ptac_telemetry.jsonl",
    "telemetry_interval_ms": 250,
    "no_telemetry": False,
    "log_level": "INFO",
    "log_file": "",
    "config": "",
    # 3) loopback test mode
    "size": 5000,
    "error_rate": 0.0,
    "ber": 0.0,
    "burst_errors": 0,
    "latency": 0.0,
    "half_duplex": False,
}

_INT_KEYS = {
    "baudrate": (1200, 1_000_000),
    "loopback_port": (1, 65535),
    "telemetry_interval_ms": (10, 60_000),
    "size": (1, 100_000_000),
    "burst_errors": (0, 255),
}
_FLOAT_KEYS = {
    "timeout": (0.1, 86_400.0),
    "error_rate": (0.0, 1.0),
    "ber": (0.0, 1.0),
    "latency": (0.0, 100_000.0),
}
_BOOL_KEYS = ("loopback", "skip_syn", "no_size_limit", "half_duplex", "no_telemetry")
_STR_KEYS = (
    "command", "file", "output_dir", "peer", "callsign", "identify", "port",
    "compression", "hmac_key", "db", "station", "metrics_dir", "telemetry_file",
    "log_level", "log_file", "config",
)


def gui_available() -> bool:
    """True when Tkinter imported successfully (does not prove a display)."""
    return TK_AVAILABLE


def default_form() -> Dict[str, Any]:
    """A fresh, fully-populated form with defaults."""
    return dict(DEFAULTS)


def load_form() -> Dict[str, Any]:
    """Defaults overlaid with the persisted preferences (card #17 / #78)."""
    form = default_form()
    prefs = load_settings()
    for key in form:
        if key in prefs and prefs[key] not in (None, ""):
            form[key] = prefs[key]
    return form


def _to_int(value: Any, name: str, lo: int, hi: int) -> int:
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{name}: se esperaba un entero (recibido {value!r})")
    if not (lo <= n <= hi):
        raise ValueError(f"{name}: {n} fuera de rango [{lo}, {hi}]")
    return n


def _to_float(value: Any, name: str, lo: float, hi: float) -> float:
    try:
        n = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{name}: se esperaba un número (recibido {value!r})")
    if not (lo <= n <= hi):
        raise ValueError(f"{name}: {n} fuera de rango [{lo}, {hi}]")
    return n


def normalize(form: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and coerce *form* into the launch dict ``main.py`` consumes.

    Pure function (no Tk): the same dict the TUI returns, so ``main.py`` routes
    both front-ends through identical ``cmd_*`` code.  Raises ``ValueError``
    with a human-readable message so the GUI can show it in a dialog.
    """
    p = default_form()
    p.update(form or {})

    for key in _STR_KEYS:
        p[key] = str(p.get(key) or "").strip()

    for key, (lo, hi) in _INT_KEYS.items():
        p[key] = _to_int(p[key], key, lo, hi)
    for key, (lo, hi) in _FLOAT_KEYS.items():
        p[key] = _to_float(p[key], key, lo, hi)

    # reply guard: empty string means "leave it to the firmware-aware default"
    raw = str(p.get("reply_guard_ms") or "").strip()
    p["reply_guard_ms"] = _to_float(raw, "reply_guard_ms", 0.0, 500.0) if raw else None

    for key in _BOOL_KEYS:
        p[key] = bool(p.get(key))

    if p["command"] not in MODES:
        raise ValueError(f"Modo desconocido: {p['command']!r}")
    if p["compression"] not in ("lz4", "none"):
        raise ValueError(f"Compresión desconocida: {p['compression']!r}")
    if p["log_level"] not in _LOG_LEVELS:
        raise ValueError(f"Nivel de log desconocido: {p['log_level']!r}")

    # HMAC key is a hex string (this is the validation the TUI lacks, card #77).
    if p["hmac_key"]:
        if not re.fullmatch(r"[0-9a-fA-F]+", p["hmac_key"]):
            raise ValueError("La clave HMAC debe ser hexadecimal (0-9, a-f).")
        if len(p["hmac_key"]) % 2:
            raise ValueError("La clave HMAC en hex debe tener un número par de dígitos.")

    if p["command"] == "send" and not p["file"]:
        raise ValueError("El modo «enviar» requiere la ruta de un archivo.")
    if p["command"] == "send" and not os.path.isfile(p["file"]):
        raise ValueError(f"No existe el archivo a enviar:\n{p['file']}")
    if p["command"] == "receive" and not p["output_dir"]:
        p["output_dir"] = "./received"
    if p["command"] == "identify" and not p["callsign"]:
        raise ValueError("El modo «identify» requiere un indicativo (callsign).")
    if p["command"] == "test" and p["file"]:
        p["file"] = ""  # the loopback test generates its own payload

    # For a Morse pre-ID on a send, `identify` mirrors the callsign (TUI parity).
    p["identify"] = p["identify"] or p["callsign"]
    return p


# ═══════════════════════════════════════════════════════════════════════════════
#  Tkinter view
# ═══════════════════════════════════════════════════════════════════════════════


if TK_AVAILABLE:  # pragma: no cover - exercised only with a display

    class LauncherWindow:
        """The window.  Collects a form, validates it, exposes ``result``.

        ``result`` is the launch dict on *Launch*, or ``None`` on *Cancel* /
        window close — the same contract as ``ptac.tui.run_tui``.
        """

        def __init__(self, root: "tk.Tk", form: Optional[Dict[str, Any]] = None) -> None:
            self.root = root
            self.form = load_form() if form is None else dict(form)
            self.result: Optional[Dict[str, Any]] = None
            self.vars: Dict[str, Any] = {}

            root.title(f"PTAC · Launcher  v{__version__}")
            root.geometry("900x720")
            root.minsize(820, 600)
            self._style()
            self._build()
            self._on_mode_change()
            root.protocol("WM_DELETE_WINDOW", self._cancel)

        # ── look & feel ──────────────────────────────────────────────
        def _style(self) -> None:
            style = ttk.Style(self.root)
            if "clam" in style.theme_names():
                style.theme_use("clam")
            style.configure("TFrame", background="#f4f6fa")
            style.configure("Header.TFrame", background="#1f2a44")
            style.configure("Header.TLabel", background="#1f2a44",
                            foreground="white", font=("TkDefaultFont", 15, "bold"))
            style.configure("Sub.TLabel", background="#1f2a44",
                            foreground="#a9b6d6", font=("TkDefaultFont", 9))
            style.configure("Section.TLabelframe.Label",
                            font=("TkDefaultFont", 10, "bold"), foreground="#1f2a44")
            style.configure("Accent.TButton", font=("TkDefaultFont", 10, "bold"))
            style.configure("Hint.TLabel", foreground="#6b7488")
            self.root.configure(background="#f4f6fa")
            self.root.columnconfigure(0, weight=1)
            self.root.rowconfigure(1, weight=1)

        def _build(self) -> None:
            self._header()
            nb = ttk.Notebook(self.root)
            nb.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 6))
            nb.add(self._tab_basic(nb), text="  Básico  ")
            nb.add(self._tab_advanced(nb), text="  Avanzado  ")
            self.nb = nb
            self._footer()

        def _header(self) -> None:
            head = ttk.Frame(self.root, style="Header.TFrame", padding=(16, 12))
            head.grid(row=0, column=0, sticky="ew")
            ttk.Label(head, text="PTAC — Configuration & Launcher",
                      style="Header.TLabel").pack(anchor="w")
            ttk.Label(head,
                      text="Protocolo de Transmisión de Archivos Críticos   ·   "
                           "433.95 MHz  ·  CC1101  ·  RS(240,178)",
                      style="Sub.TLabel").pack(anchor="w")

        # ── helpers ──────────────────────────────────────────────────
        def _slider(self, parent: "ttk.Frame", key: str) -> "tk.StringVar":
            var = tk.StringVar(value=str(self.form.get(key, "")))
            self.vars[key] = var
            return var

        def _bvar(self, key: str) -> "tk.BooleanVar":
            var = tk.BooleanVar(value=bool(self.form.get(key, False)))
            self.vars[key] = var
            return var

        def _section(self, parent: "ttk.Frame", title: str, row: int) -> "ttk.LabelFrame":
            box = ttk.LabelFrame(parent, text=title, padding=(12, 8))
            box.grid(row=row, column=0, sticky="ew", pady=(0, 10))
            box.columnconfigure(1, weight=1)
            return box

        def _label(self, box: "ttk.LabelFrame", r: int, text: str) -> None:
            ttk.Label(box, text=text).grid(row=r, column=0, sticky="w", padx=(0, 10), pady=3)

        def _entry(self, box: "ttk.LabelFrame", r: int, key: str,
                   browse: Optional[Callable[[], None]] = None,
                   width: int = 44) -> None:
            var = self._slider(box, key)
            e = ttk.Entry(box, textvariable=var, width=width)
            e.grid(row=r, column=1, sticky="ew", pady=3)
            if browse is not None:
                ttk.Button(box, text="Examinar…", command=browse).grid(
                    row=r, column=2, padx=(8, 0), pady=3)

        def _switch(self, box: "ttk.LabelFrame", r: int, key: str) -> None:
            ttk.Checkbutton(box, variable=self._bvar(key),
                            text="(activado / desactivado)").grid(
                row=r, column=1, sticky="w", pady=3)

        def _hint(self, box: "ttk.LabelFrame", r: int, text: str) -> None:
            ttk.Label(box, text=text, style="Hint.TLabel", wraplength=560).grid(
                row=r, column=1, sticky="w", pady=(0, 2))

        def _scrollable(self, parent: "ttk.Frame") -> "ttk.Frame":
            """Return a vertically scrollable inner frame (Tk has none built in).

            Without this the lower sections were clipped on a 768-px screen:
            the transport block of the Básico tab was unreachable.
            """
            outer = ttk.Frame(parent)
            outer.pack(fill="both", expand=True)
            canvas = tk.Canvas(outer, highlightthickness=0, background="#f4f6fa")
            canvas.pack(side="left", fill="both", expand=True)
            bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
            bar.pack(side="right", fill="y")
            canvas.configure(yscrollcommand=bar.set)
            inner = ttk.Frame(canvas, padding=(12, 10))
            window = canvas.create_window((0, 0), window=inner, anchor="nw")

            def _sync(_event=None) -> None:
                canvas.configure(scrollregion=canvas.bbox("all"))

            def _resize(event) -> None:
                canvas.itemconfigure(window, width=event.width)

            inner.bind("<Configure>", _sync)
            canvas.bind("<Configure>", _resize)

            def _wheel(event) -> None:
                step = -1 if getattr(event, "delta", 0) > 0 else 1
                canvas.yview_scroll(step * 3, "units")

            # Linux/X11 delivers button-4/5 instead of <MouseWheel>.
            for seq, delta in (("<MouseWheel>", 0), ("<Button-4>", -3), ("<Button-5>", 3)):
                canvas.bind_all(seq, lambda e, d=delta: _wheel(e) if d == 0
                                else canvas.yview_scroll(d, "units"))
            return inner

        # ── tab 1: basic (TUI parity) ────────────────────────────────
        def _tab_basic(self, nb: "ttk.Notebook") -> "ttk.Frame":
            holder = ttk.Frame(nb)
            tab = self._scrollable(holder)
            tab.columnconfigure(0, weight=1)

            mode = self._section(tab, "1 · Modo general", 0)
            self._label(mode, 0, "Modo:")
            row = ttk.Frame(mode)
            row.grid(row=0, column=1, sticky="w")
            self.mode_var = tk.StringVar(value=str(self.form.get("command", "send")))
            for value, text in (("send", "Enviar archivo"), ("receive", "Recibir"),
                                 ("identify", "Identificar (Morse)"),
                                 ("test", "Test loopback")):
                ttk.Radiobutton(row, text=text, value=value, variable=self.mode_var,
                                command=self._on_mode_change).pack(side="left", padx=(0, 12))

            self._label(mode, 1, "Archivo a enviar:")
            self._entry(mode, 1, "file", self._browse_file)
            self._label(mode, 2, "Directorio de salida:")
            self._entry(mode, 2, "output_dir", self._browse_output)
            self._label(mode, 3, "Peer:")
            self._entry(mode, 3, "peer")
            self._label(mode, 4, "Callsign (Morse):")
            self._entry(mode, 4, "callsign")

            hw = self._section(tab, "2 · Hardware y RF", 1)
            self._label(hw, 0, "UART:")
            self._entry(hw, 0, "port")
            self._label(hw, 1, "Baudrate:")
            self._entry(hw, 1, "baudrate", width=16)
            self._label(hw, 2, "Frecuencia:")
            ttk.Label(hw, text="433.95 MHz   ·   2-GFSK   (fijo en firmware)").grid(
                row=2, column=1, sticky="w")
            self._label(hw, 3, "Loopback (sin radio):")
            self._switch(hw, 3, "loopback")
            self._label(hw, 4, "Simplex (omitir SYN):")
            self._switch(hw, 4, "skip_syn")

            tr = self._section(tab, "3 · Transporte y aplicación", 2)
            self._label(tr, 0, "Timeout RX (s):")
            self._entry(tr, 0, "timeout", width=16)
            self._label(tr, 1, "Compresión:")
            comp = tk.StringVar(value=str(self.form.get("compression", "lz4")))
            self.vars["compression"] = comp
            crow = ttk.Frame(tr)
            crow.grid(row=1, column=1, sticky="w")
            ttk.Radiobutton(crow, text="LZ4", value="lz4", variable=comp).pack(side="left", padx=(0, 12))
            ttk.Radiobutton(crow, text="Ninguna", value="none", variable=comp).pack(side="left")
            self._label(tr, 2, "HMAC key (hex, opcional):")
            self._entry(tr, 2, "hmac_key")
            self._label(tr, 3, "SQLite DB:")
            self._entry(tr, 3, "db")
            self._label(tr, 4, "Ignorar límite de tamaño:")
            self._switch(tr, 4, "no_size_limit")
            self._hint(tr, 5, "El panel de transferencia en vivo se muestra en la "
                              "consola al lanzar, igual que hoy.")
            tr.columnconfigure(1, weight=1)
            return holder

        # ── tab 2: advanced (flags the TUI does not expose) ──────────
        def _tab_advanced(self, nb: "ttk.Notebook") -> "ttk.Frame":
            holder = ttk.Frame(nb)
            tab = self._scrollable(holder)
            tab.columnconfigure(0, weight=1)

            adv = self._section(tab, "4 · Opciones avanzadas de transferencia", 0)
            self._label(adv, 0, "Station (nombre propio):")
            self._entry(adv, 0, "station")
            self._label(adv, 1, "Puerto loopback TCP:")
            self._entry(adv, 1, "loopback_port", width=16)
            self._label(adv, 2, "Directorio de métricas:")
            self._entry(adv, 2, "metrics_dir")
            self._label(adv, 3, "Reply guard (ms, vacío = auto):")
            self._entry(adv, 3, "reply_guard_ms", width=16)

            tel = self._section(tab, "5 · Telemetría", 1)
            self._label(tel, 0, "Archivo .jsonl:")
            self._entry(tel, 0, "telemetry_file")
            self._label(tel, 1, "Intervalo (ms):")
            self._entry(tel, 1, "telemetry_interval_ms", width=16)
            self._label(tel, 2, "Desactivar telemetría:")
            self._switch(tel, 2, "no_telemetry")

            log = self._section(tab, "6 · Logging y configuración global", 2)
            self._label(log, 0, "Nivel de log:")
            lvl = tk.StringVar(value=str(self.form.get("log_level", "INFO")))
            self.vars["log_level"] = lvl
            ttk.Combobox(log, textvariable=lvl, values=list(_LOG_LEVELS),
                         state="readonly", width=14).grid(row=0, column=1, sticky="w")
            self._label(log, 1, "Archivo de log:")
            self._entry(log, 1, "log_file", self._browse_log)
            self._label(log, 2, "Config YAML:")
            self._entry(log, 2, "config", self._browse_config)

            tst = self._section(tab, "7 · Parámetros del modo «test loopback»", 3)
            self._label(tst, 0, "Tamaño (bytes):")
            self._entry(tst, 0, "size", width=16)
            self._label(tst, 1, "Tasa de corrupción (0-1):")
            self._entry(tst, 1, "error_rate", width=16)
            self._label(tst, 2, "BER (0-1):")
            self._entry(tst, 2, "ber", width=16)
            self._label(tst, 3, "Ráfaga (bytes):")
            self._entry(tst, 3, "burst_errors", width=16)
            self._label(tst, 4, "Latencia (ms):")
            self._entry(tst, 4, "latency", width=16)
            self._label(tst, 5, "Medio half-duplex:")
            self._switch(tst, 5, "half_duplex")

            tools = self._section(tab, "8 · Herramientas", 4)
            bar = ttk.Frame(tools)
            bar.grid(row=0, column=0, columnspan=3, sticky="w")
            ttk.Button(bar, text="Analizar telemetría (.jsonl)…",
                       command=self._analyze_telemetry).pack(side="left", padx=(0, 8))
            ttk.Button(bar, text="Ver sesiones (status)",
                       command=self._show_sessions).pack(side="left", padx=(0, 8))
            ttk.Button(bar, text="Calibrar par (freq_calibrate)…",
                       command=self._calibrate).pack(side="left")
            return holder

        # ── footer: log + buttons ────────────────────────────────────
        def _footer(self) -> None:
            foot = ttk.Frame(self.root, padding=(12, 0, 12, 10))
            foot.grid(row=2, column=0, sticky="ew")
            foot.columnconfigure(0, weight=1)

            out = ttk.LabelFrame(foot, text="Salida de herramientas", padding=6)
            out.grid(row=0, column=0, sticky="ew", pady=(0, 8))
            out.columnconfigure(0, weight=1)
            self.log_text = tk.Text(out, height=5, wrap="word", state="disabled",
                                    background="#0f1216", foreground="#d7dde8",
                                    insertbackground="#d7dde8", relief="flat")
            self.log_text.grid(row=0, column=0, sticky="ew")
            sb = ttk.Scrollbar(out, orient="vertical", command=self.log_text.yview)
            sb.grid(row=0, column=1, sticky="ns")
            self.log_text.configure(yscrollcommand=sb.set)

            btns = ttk.Frame(foot)
            btns.grid(row=1, column=0, sticky="ew")
            self.status = ttk.Label(btns, text="Listo.", style="Hint.TLabel")
            self.status.pack(side="left")
            ttk.Button(btns, text="Lanzar PTAC", style="Accent.TButton",
                       command=self._launch).pack(side="right")
            ttk.Button(btns, text="Cancelar", command=self._cancel).pack(
                side="right", padx=(0, 8))

        # ── actions ──────────────────────────────────────────────────
        def _on_mode_change(self) -> None:
            # Every field stays editable; `normalize()` enforces what the chosen
            # mode actually requires (file for send, callsign for identify…).
            self.status.configure(text=f"Modo: {self.mode_var.get()}")

        def _browse_file(self) -> None:
            path = filedialog.askopenfilename(title="Archivo a enviar")
            if path:
                self.vars["file"].set(path)

        def _browse_output(self) -> None:
            path = filedialog.askdirectory(title="Directorio de salida")
            if path:
                self.vars["output_dir"].set(path)

        def _browse_log(self) -> None:
            path = filedialog.asksaveasfilename(title="Archivo de log",
                                                defaultextension=".log")
            if path:
                self.vars["log_file"].set(path)

        def _browse_config(self) -> None:
            path = filedialog.askopenfilename(
                title="Config YAML", filetypes=[("YAML", "*.yaml *.yml"), ("Todo", "*.*")])
            if path:
                self.vars["config"].set(path)

        def _collect(self) -> Dict[str, Any]:
            form = default_form()
            for key, var in self.vars.items():
                form[key] = var.get()
            form["command"] = self.mode_var.get()
            return form

        def _launch(self) -> None:
            try:
                launch = normalize(self._collect())
            except ValueError as exc:
                messagebox.showerror("PTAC — datos inválidos", str(exc))
                return
            save_settings(launch)
            self.result = launch
            self.root.destroy()

        def _cancel(self) -> None:
            self.result = None
            self.root.destroy()

        # ── tools (run the same scripts the CLI ships) ───────────────
        def _log(self, message: str) -> None:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", message + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        def _run_tool(self, cmd: List[str], on_done: Optional[Callable[[int], None]] = None) -> None:
            self._log("$ " + " ".join(cmd))
            self.status.configure(text="Ejecutando herramienta…")

            def worker() -> None:
                try:
                    proc = subprocess.Popen(
                        cmd, cwd=PROJECT_ROOT, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True, bufsize=1,
                    )
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        self.root.after(0, self._log, line.rstrip())
                    code = proc.wait()
                except Exception as exc:  # noqa: BLE001 — a tool must never kill the GUI
                    self.root.after(0, self._log, f"Error: {exc}")
                    code = -1
                self.root.after(0, self._log, f"[salida {code}]")
                if on_done is not None:
                    self.root.after(0, on_done, code)

            threading.Thread(target=worker, daemon=True).start()

        def _analyze_telemetry(self) -> None:
            jsonl = filedialog.askopenfilename(
                title="Telemetría a analizar",
                initialfile=str(self.form.get("telemetry_file", "ptac_telemetry.jsonl")),
                filetypes=[("JSON Lines", "*.jsonl"), ("Todo", "*.*")])
            if not jsonl:
                return
            base, _ = os.path.splitext(jsonl)
            html = base + "_report.html"
            tool = os.path.join(PROJECT_ROOT, "tools", "telemetry_analyze.py")

            def done(code: int) -> None:
                self.status.configure(text="Reporte generado." if code == 0 else "Análisis falló.")
                if code == 0 and os.path.isfile(html):
                    webbrowser.open("file://" + html)

            self._run_tool([sys.executable, tool, jsonl, "--html", html], done)

        def _show_sessions(self) -> None:
            self._run_tool([sys.executable, os.path.join(PROJECT_ROOT, "main.py"), "status"])

        def _calibrate(self) -> None:
            dlg = tk.Toplevel(self.root)
            dlg.title("Calibrar par de radios")
            dlg.transient(self.root)
            dlg.grab_set()
            ttk.Label(dlg, text="Puertos de los dos nodos (ambos en este host):").grid(
                row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 6))
            ttk.Label(dlg, text="Nodo A:").grid(row=1, column=0, sticky="w", padx=(12, 6))
            a = ttk.Entry(dlg, width=28); a.grid(row=1, column=1, sticky="ew", padx=(0, 12))
            ttk.Label(dlg, text="Nodo B:").grid(row=2, column=0, sticky="w", padx=(12, 6))
            b = ttk.Entry(dlg, width=28); b.grid(row=2, column=1, sticky="ew", padx=(0, 12))
            apply_var = tk.BooleanVar(value=False)
            ttk.Checkbutton(dlg, text="Persistir la corrección ganadora (--apply)",
                            variable=apply_var).grid(row=3, column=0, columnspan=2,
                                                     sticky="w", padx=12, pady=6)

            def run_cal() -> None:
                if not a.get().strip() or not b.get().strip():
                    messagebox.showwarning("Faltan datos", "Indica los dos puertos.")
                    return
                cmd = [sys.executable, os.path.join(PROJECT_ROOT, "tools", "freq_calibrate.py"),
                       "--node-a", a.get().strip(), "--node-b", b.get().strip()]
                if apply_var.get():
                    cmd.append("--apply")
                dlg.destroy()
                self._run_tool(cmd)

            ttk.Button(dlg, text="Calibrar", command=run_cal).grid(
                row=4, column=0, columnspan=2, pady=(0, 12))

    def run_gui(form: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Open the launcher; block until Launch/Cancel; return the launch dict.

        Returns ``None`` when the user cancels.  Raises if Tk cannot open a
        display — ``main.py`` catches that and falls back to the TUI.
        """
        root = tk.Tk()
        window = LauncherWindow(root, form)
        root.mainloop()
        return window.result

else:  # pragma: no cover - no Tk in this environment

    def run_gui(form: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        return None


__all__ = [
    "gui_available",
    "default_form",
    "load_form",
    "normalize",
    "run_gui",
    "DEFAULTS",
    "MODES",
]
