# Operator launcher: TUI and GUI (card #78)

> PTAC configuration interface. Two *front-ends* (terminal and desktop),
> **a single execution path**.

---

## 1. Routing

`main.py` chooses the launcher when **no** subcommand is passed:

```bash
python3 main.py --tui      # current TUI (textual, ptac/tui.py)
python3 main.py            # GUI (Tkinter, ptac/gui.py)  ← default
python3 main.py send a.pdf # subcommand: no launcher, direct
```

* `--tui` forces the terminal TUI.
* Without a subcommand the GUI opens; if Tkinter is missing or there is no display, it
  **falls back to the TUI** automatically (`_choose_launcher` in `main.py`).
* Cancelling the GUI (or the TUI) exits with code 0 without running anything.

## 2. A single execution path

Neither the TUI nor the GUI implements transfer logic: both collect
parameters, return them as a dictionary and `main.py` applies them to the same
`argparse.Namespace` and dispatches to the same `cmd_send` / `cmd_receive` /
`cmd_identify` / `cmd_test`. The GUI is, therefore, a *wrapper* of the TUI.

```
GUI/TUI ──► launch dict ──► setattr(args, ...) ──► cmd_* (identical)
```

## 3. The GUI (`ptac/gui.py`)

* **stdlib**: only `tkinter` (no new dependencies). If Tk is not available, the module
  still imports and `run_gui()` returns `None`.
* **Basic** — parity with the TUI: mode (send / receive / identify / test),
  file and output directory **with a "Browse…" button** (system picker),
  peer, callsign, hardware (UART, baudrate, loopback, simplex) and transport
  (timeout, compression, HMAC, DB, size limit).
* **Advanced** — options that today only exist as CLI flags: `station`,
  `loopback_port`, `metrics_dir`, `reply_guard_ms`, telemetry
  (`telemetry_file`, `telemetry_interval_ms`, `no_telemetry`), logging
  (`log_level`, `log_file`) and YAML config; parameters of the `test` mode
  (`size`, `error_rate`, `ber`, `latency`, `half_duplex` and the burst length —
  CLI flag `--burst-errors`, which reaches `LoopbackRadio` as `burst_error_len`);
  and a **Tools** section that reuses the repo scripts:
  * *Analyze telemetry (.jsonl)* → `tools/telemetry_analyze.py` and opens the
    HTML report;
  * *View sessions* → `main.py status`;
  * *Calibrate pair* → `tools/freq_calibrate.py` (with optional `--apply`).
* **Pure, testable model**: `default_form()`, `load_form()`, `normalize()`
  live outside Tk. `normalize()` validates and converts types (including the **HMAC
  key in even-length hex**, the validation the TUI was missing — card
  #77).

## 4. Persistence

Both launchers share `~/.config/ptac/launcher.json` (card #17). The list of
persisted keys (`ptac/tui.py`) was extended with those of the advanced mode, so
that both front-ends write a single schema; the TUI ignores the ones it does not have.

## 5. Scope and decisions

* The live transfer dashboard **is still shown in the console** when
  launching, as it is today: the GUI is a *launcher*, not a transfer viewer.
  This avoids duplicating the dashboard (`ptac/ui.py`, see
  [`live_dashboard.md`](live_dashboard.md)) and maintaining two paths.
* The *Web GUI* of the Pi Zero 2W (hotspot + web server) is another line, outside
  this card.
* Automatic calibration (§#76) is integrated here by invoking the current script;
  once #76 exists, the GUI will point to the unattended version.

## 6. Verification

* `tests/test_gui.py` — 15 tests: model, validation, persistence, routing
  (`--tui` / GUI / fallback) and a *smoke test* of the real window.
* Manual end-to-end test: a launch dictionary with
  `command="test"` goes through `cmd_test` and completes a loopback transfer with
  SHA-256 OK.
