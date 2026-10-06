#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests for the Tkinter launcher (card #78).

Two layers:
  * the **model** — defaults, persistence, ``normalize`` validation — is plain
    Python and runs anywhere;
  * the **routing** in ``main.py`` — ``--tui`` forces the terminal UI, no
    subcommand uses the GUI, and the GUI falls back to the TUI when Tk is gone;
  * a **window smoke test** that only runs when a display and Tk are available
    (it is skipped otherwise), proving the window builds and produces the same
    launch dict the TUI does.
"""

import os
import sys
import tempfile
import types
import unittest
from unittest import mock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import ptac.gui as gui  # noqa: E402
import ptac.tui as tui  # noqa: E402


class ModelTest(unittest.TestCase):

    def test_defaults_include_tui_parity_and_advanced_keys(self):
        form = gui.default_form()
        for key in ("command", "file", "output_dir", "peer", "callsign", "port",
                    "baudrate", "loopback", "skip_syn", "timeout", "compression",
                    "hmac_key", "db", "no_size_limit"):
            self.assertIn(key, form, key)
        for key in ("station", "reply_guard_ms", "telemetry_file",
                    "telemetry_interval_ms", "no_telemetry", "log_level",
                    "size", "error_rate", "ber", "half_duplex"):
            self.assertIn(key, form, key)

    def test_send_requires_an_existing_file(self):
        form = gui.default_form()
        form["command"] = "send"
        form["file"] = ""
        with self.assertRaises(ValueError):
            gui.normalize(form)
        form["file"] = os.path.join(PROJECT_ROOT, "no_such_file.bin")
        with self.assertRaises(ValueError):
            gui.normalize(form)

    def test_identify_requires_callsign(self):
        form = gui.default_form()
        form["command"] = "identify"
        form["callsign"] = ""
        with self.assertRaises(ValueError):
            gui.normalize(form)

    def test_hmac_key_must_be_even_hex(self):
        form = gui.default_form()
        form["command"] = "receive"
        form["hmac_key"] = "zz"
        with self.assertRaises(ValueError):
            gui.normalize(form)
        form["hmac_key"] = "abc"  # odd length
        with self.assertRaises(ValueError):
            gui.normalize(form)
        form["hmac_key"] = "a1b2"
        self.assertEqual(gui.normalize(form)["hmac_key"], "a1b2")

    def test_normalize_coerces_types_and_empty_reply_guard(self):
        form = gui.default_form()
        form.update({"command": "test", "size": "12345", "error_rate": "0.25",
                     "baudrate": "115200", "half_duplex": True, "reply_guard_ms": ""})
        out = gui.normalize(form)
        self.assertEqual(out["size"], 12345)
        self.assertEqual(out["baudrate"], 115200)
        self.assertAlmostEqual(out["error_rate"], 0.25)
        self.assertTrue(out["half_duplex"])
        self.assertIsNone(out["reply_guard_ms"])  # "" → auto (firmware default)

    def test_normalize_rejects_out_of_range_numbers(self):
        form = gui.default_form()
        form["command"] = "receive"
        form["baudrate"] = "0"
        with self.assertRaises(ValueError):
            gui.normalize(form)

    def test_identify_mirrors_callsign(self):
        form = gui.default_form()
        form["command"] = "send"
        form["file"] = os.path.abspath(__file__)
        form["callsign"] = "CD3ILE"
        form["identify"] = ""
        self.assertEqual(gui.normalize(form)["identify"], "CD3ILE")


class PersistenceTest(unittest.TestCase):

    def test_load_form_restores_saved_preferences(self):
        from ptac.tui import save_settings
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "launcher.json")
            with mock.patch.object(tui, "SETTINGS_PATH", path):
                save_settings({
                    "command": "receive", "output_dir": "/data/rx",
                    "hmac_key": "deadbeef", "telemetry_interval_ms": 100,
                })
                form = gui.load_form()
        self.assertEqual(form["command"], "receive")
        self.assertEqual(form["output_dir"], "/data/rx")
        self.assertEqual(form["hmac_key"], "deadbeef")
        self.assertEqual(form["telemetry_interval_ms"], 100)
        # Untouched keys keep their defaults.
        self.assertEqual(form["port"], "auto")

    def test_advanced_keys_are_persisted(self):
        """The TUI's key list was extended so both front-ends share one schema."""
        for key in ("station", "telemetry_file", "log_level", "half_duplex"):
            self.assertIn(key, tui._PERSISTED_KEYS, key)


class RoutingTest(unittest.TestCase):
    """main._choose_launcher: --tui vs GUI, with TUI fallback."""

    def _args(self, tui_flag):
        return types.SimpleNamespace(tui=tui_flag)

    def test_tui_flag_forces_the_terminal_ui(self):
        import main
        sentinel = object()
        with mock.patch.object(tui, "run_tui", lambda: sentinel), \
             mock.patch.object(gui, "gui_available", lambda: True), \
             mock.patch.object(gui, "run_gui", lambda form=None: "GUI"):
            self.assertIs(main._choose_launcher(self._args(True)), sentinel)

    def test_no_flag_uses_the_gui_when_available(self):
        import main
        with mock.patch.object(gui, "gui_available", lambda: True), \
             mock.patch.object(gui, "run_gui", lambda form=None: {"command": "send"}):
            self.assertEqual(main._choose_launcher(self._args(False)), {"command": "send"})

    def test_falls_back_to_tui_when_tk_is_missing(self):
        import main
        sentinel = object()
        with mock.patch.object(gui, "gui_available", lambda: False), \
             mock.patch.object(tui, "run_tui", lambda: sentinel):
            self.assertIs(main._choose_launcher(self._args(False)), sentinel)

    def test_falls_back_to_tui_when_gui_cannot_open_a_display(self):
        import main
        sentinel = object()

        def boom(form=None):
            raise RuntimeError("no display")

        with mock.patch.object(gui, "gui_available", lambda: True), \
             mock.patch.object(gui, "run_gui", boom), \
             mock.patch.object(tui, "run_tui", lambda: sentinel):
            self.assertIs(main._choose_launcher(self._args(False)), sentinel)

    def test_parser_exposes_the_tui_flag(self):
        import main
        parser = main.build_parser()
        self.assertFalse(parser.parse_args([]).tui)
        self.assertTrue(parser.parse_args(["--tui"]).tui)


class GuiSmokeTest(unittest.TestCase):
    """Builds the real window when a display is present; skipped otherwise."""

    def test_window_builds_and_produces_a_launch_dict(self):
        if not gui.gui_available():
            self.skipTest("Tkinter no disponible")
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as exc:  # noqa: BLE001 — no display in CI
            self.skipTest(f"sin display: {exc}")

        src = os.path.abspath(__file__)
        form = gui.default_form()
        form.update({"command": "send", "file": src})
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(tui, "SETTINGS_PATH", os.path.join(tmp, "s.json")):
            try:
                window = gui.LauncherWindow(root, form)
                root.update()
                self.assertEqual(len(window.nb.tabs()), 2)  # Básico + Avanzado
                self.assertIn("telemetry_file", window.vars)
                window._launch()  # validates, saves, sets result, closes root
                self.assertEqual(window.result["command"], "send")
                self.assertEqual(window.result["file"], src)
            finally:
                try:
                    root.destroy()
                except Exception:  # noqa: BLE001
                    pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
