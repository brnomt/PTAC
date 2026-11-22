# Launcher de operador: TUI y GUI (card #78)

> Interfaz de configuración de PTAC. Dos *front-ends* (terminal y escritorio),
> **un solo camino de ejecución**.

---

## 1. Enrutado

`main.py` elige el lanzador cuando **no** se pasa un subcomando:

```bash
python3 main.py --tui      # TUI actual (textual, ptac/tui.py)
python3 main.py            # GUI (Tkinter, ptac/gui.py)  ← por defecto
python3 main.py send a.pdf # subcomando: sin lanzador, directo
```

* `--tui` fuerza la TUI de terminal.
* Sin subcomando se abre la GUI; si Tkinter falta o no hay display, **cae a la
  TUI** automáticamente (`_choose_launcher` en `main.py`).
* Cancelar la GUI (o la TUI) sale con código 0 sin ejecutar nada.

## 2. Un solo camino de ejecución

Ni la TUI ni la GUI implementan lógica de transferencia: ambas recogen
parámetros, los devuelven como un diccionario y `main.py` los aplica al mismo
`argparse.Namespace` y despacha a los mismos `cmd_send` / `cmd_receive` /
`cmd_identify` / `cmd_test`. La GUI es, por tanto, un *wrapper* de la TUI.

```
GUI/TUI ──► dict de lanzamiento ──► setattr(args, ...) ──► cmd_* (idénticos)
```

## 3. La GUI (`ptac/gui.py`)

* **stdlib**: solo `tkinter` (sin dependencias nuevas). Si Tk no está, el módulo
  se importa igual y `run_gui()` devuelve `None`.
* **Básico** — paridad con la TUI: modo (enviar / recibir / identificar / test),
  archivo y directorio de salida **con botón «Examinar…»** (selector del sistema),
  peer, callsign, hardware (UART, baudrate, loopback, simplex) y transporte
  (timeout, compresión, HMAC, DB, límite de tamaño).
* **Avanzado** — opciones que hoy solo existen como flags de CLI: `station`,
  `loopback_port`, `metrics_dir`, `reply_guard_ms`, telemetría
  (`telemetry_file`, `telemetry_interval_ms`, `no_telemetry`), logging
  (`log_level`, `log_file`) y config YAML; parámetros del modo `test`
  (`size`, `error_rate`, `ber`, `latency`, `half_duplex` y la longitud de ráfaga —
  flag CLI `--burst-errors`, que llega al `LoopbackRadio` como `burst_error_len`);
  y una sección **Herramientas** que reutiliza los scripts del repo:
  * *Analizar telemetría (.jsonl)* → `tools/telemetry_analyze.py` y abre el
    reporte HTML;
  * *Ver sesiones* → `main.py status`;
  * *Calibrar par* → `tools/freq_calibrate.py` (con `--apply` opcional).
* **Modelo puro y testeable**: `default_form()`, `load_form()`, `normalize()`
  viven fuera de Tk. `normalize()` valida y convierte tipos (incluida la **clave
  HMAC en hex de longitud par**, la validación que a la TUI le faltaba — card
  #77).

## 4. Persistencia

Ambos lanzadores comparten `~/.config/ptac/launcher.json` (card #17). La lista de
claves persistidas (`ptac/tui.py`) se amplió con las del modo avanzado, de modo
que los dos front-ends escriben un único esquema; la TUI ignora las que no tiene.

## 5. Alcance y decisiones

* El panel de transferencia en vivo **sigue mostrándose en la consola** al
  lanzar, igual que hoy: la GUI es un *launcher*, no un visor de transferencia.
  Esto evita duplicar el dashboard (`ptac/ui.py`, ver
  [`live_dashboard.md`](live_dashboard.md)) y mantener dos caminos.
* La *Web GUI* del Pi Zero 2W (hotspot + servidor web) es otra línea, fuera de
  esta tarjeta.
* La calibración automática (§#76) se integra aquí invocando el script actual;
  cuando #76 exista, la GUI apuntará a la versión desatendida.

## 6. Verificación

* `tests/test_gui.py` — 15 tests: modelo, validación, persistencia, enrutado
  (`--tui` / GUI / fallback) y un *smoke test* de la ventana real.
* Prueba end-to-end manual: un diccionario de lanzamiento con
  `command="test"` recorre `cmd_test` y completa una transferencia loopback con
  SHA-256 OK.
