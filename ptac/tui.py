# -*- coding: utf-8 -*-
"""
PTAC — Interactive Terminal User Interface (TUI) Launcher
Uses 'textual' to provide a mouse-and-keyboard friendly configuration screen.
"""

import os
from typing import Any, Dict, Optional

try:
    from textual.app import App, ComposeResult
    from textual.containers import Container, Horizontal, VerticalScroll
    from textual.widgets import Header, Footer, Button, Input, RadioSet, RadioButton, Label, Switch
    from textual.binding import Binding
    TEXTUAL_AVAILABLE = True
except ImportError:
    TEXTUAL_AVAILABLE = False


if TEXTUAL_AVAILABLE:
    class PTACLauncherApp(App[Optional[Dict[str, Any]]]):
        """Textual application to gather PTAC launch parameters."""

        CSS = """
        Screen {
            align: center middle;
            background: $background;
        }
        #dialog {
            width: 80;
            height: 90%;
            border: thick $primary;
            background: $surface;
            layout: vertical;
        }
        #form_scroll {
            height: 1fr;
            padding: 0 2;
        }
        .row {
            height: 3;
            align-vertical: middle;
            margin-bottom: 1;
        }
        .section-title {
            text-align: left;
            text-style: bold;
            color: $accent;
            margin-top: 1;
            margin-bottom: 1;
            border-bottom: solid $primary-muted;
        }
        .title {
            text-align: center;
            text-style: bold;
            color: $secondary;
            padding: 1;
            border-bottom: heavy $primary;
        }
        .label-title {
            width: 22;
            content-align-vertical: middle;
            height: 3;
            color: $text;
        }
        .static-value {
            color: $success;
            text-style: bold;
            content-align-vertical: middle;
            height: 3;
            margin-right: 2;
        }
        .dim-label {
            color: $text-muted;
            content-align-vertical: middle;
            height: 3;
        }
        Input {
            width: 1fr;
        }
        RadioSet {
            height: auto;
            width: 1fr;
            layout: horizontal;
        }
        RadioButton {
            margin-right: 2;
        }
        #buttons {
            height: auto;
            align: right middle;
            padding: 1 2;
            border-top: solid $primary-muted;
            background: $surface-darken-1;
        }
        Button {
            margin-left: 2;
        }
        """

        BINDINGS = [
            Binding("q", "quit", "Quit", show=True),
            Binding("enter", "submit", "Start", show=True),
            Binding("down", "focus_next", "Next Field", show=False),
            Binding("up", "focus_previous", "Prev Field", show=False),
        ]

        def compose(self) -> ComposeResult:
            yield Header()
            with Container(id="dialog"):
                yield Label("PTAC - Configuration & Launcher", classes="title")
                
                with VerticalScroll(id="form_scroll"):
                    yield Label("1. General Mode", classes="section-title")
                    
                    with Horizontal(classes="row"):
                        yield Label("Mode:", classes="label-title")
                        with RadioSet(id="mode_select"):
                            yield RadioButton("Send File", id="mode_send", value=True)
                            yield RadioButton("Receive File", id="mode_receive")
                            yield RadioButton("Identify (Morse)", id="mode_identify")

                    with Horizontal(classes="row", id="row_file"):
                        yield Label("File Path:", classes="label-title")
                        yield Input(placeholder="/path/to/file", id="input_file")

                    with Horizontal(classes="row", id="row_output"):
                        yield Label("Output Dir:", classes="label-title")
                        yield Input(value="./rx", id="input_output")

                    with Horizontal(classes="row", id="row_peer"):
                        yield Label("Peer Address:", classes="label-title")
                        yield Input(value="RF", id="input_peer")

                    with Horizontal(classes="row"):
                        yield Label("Callsign (Morse):", classes="label-title")
                        yield Input(placeholder="e.g. CD3ILE", id="input_callsign")

                    yield Label("2. Hardware & RF", classes="section-title")

                    with Horizontal(classes="row"):
                        yield Label("UART Port:", classes="label-title")
                        yield Input(value="auto", id="input_port")

                    with Horizontal(classes="row"):
                        yield Label("Baudrate:", classes="label-title")
                        yield Input(value="115200", id="input_baudrate")

                    with Horizontal(classes="row"):
                        yield Label("Frequency:", classes="label-title")
                        yield Label("433.95 MHz", classes="static-value")
                        yield Label("(Requires Firmware Mod to change)", classes="dim-label")

                    with Horizontal(classes="row"):
                        yield Label("Modulation:", classes="label-title")
                        yield Label("2-GFSK", classes="static-value")
                        yield Label("(Requires Firmware Mod to change)", classes="dim-label")

                    with Horizontal(classes="row"):
                        yield Label("Loopback Mode:", classes="label-title")
                        yield Switch(value=False, id="switch_loopback")

                    yield Label("3. Transport & Application", classes="section-title")

                    with Horizontal(classes="row"):
                        yield Label("Timeout (s):", classes="label-title")
                        yield Input(value="300", id="input_timeout")

                    with Horizontal(classes="row"):
                        yield Label("Compression:", classes="label-title")
                        with RadioSet(id="comp_select"):
                            yield RadioButton("LZ4", id="comp_lz4", value=True)
                            yield RadioButton("None", id="comp_none")

                    with Horizontal(classes="row"):
                        yield Label("HMAC Key (Hex):", classes="label-title")
                        yield Input(placeholder="Optional security key", id="input_hmac")

                    with Horizontal(classes="row"):
                        yield Label("SQLite DB Path:", classes="label-title")
                        yield Input(value="ptac_sessions.db", id="input_db")

                # Buttons section
                with Horizontal(id="buttons"):
                    yield Button("Cancel", variant="error", id="btn_cancel")
                    yield Button("Launch PTAC", variant="success", id="btn_launch")
            
            yield Footer()

        def on_mount(self) -> None:
            self.title = "PTAC Configuration Wizard"
            self._update_visibility()

        def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
            if event.radio_set.id == "mode_select":
                self._update_visibility()

        def _update_visibility(self) -> None:
            mode = self.query_one("#mode_select", RadioSet).pressed_button.id
            self.query_one("#row_file").display = (mode == "mode_send")
            self.query_one("#row_peer").display = (mode == "mode_send")
            self.query_one("#row_output").display = (mode == "mode_receive")

            # Update button text based on mode
            btn = self.query_one("#btn_launch", Button)
            if mode == "mode_send":
                btn.label = "Send File >"
            elif mode == "mode_receive":
                btn.label = "Start Receiver >"
            elif mode == "mode_identify":
                btn.label = "Transmit Morse ID >"

        def on_button_pressed(self, event: Button.Pressed) -> None:
            if event.button.id == "btn_cancel":
                self.exit(None)
            elif event.button.id == "btn_launch":
                self.action_submit()

        def action_submit(self) -> None:
            mode_id = self.query_one("#mode_select", RadioSet).pressed_button.id
            mode_map = {"mode_send": "send", "mode_receive": "receive", "mode_identify": "identify"}
            command = mode_map.get(mode_id, "send")

            file_path = self.query_one("#input_file", Input).value.strip()
            
            if command == "send" and not file_path:
                self.query_one("#input_file", Input).focus()
                return

            try:
                baud = int(self.query_one("#input_baudrate", Input).value)
                timeout_val = float(self.query_one("#input_timeout", Input).value)
            except ValueError:
                baud = 115200
                timeout_val = 300.0

            comp_id = self.query_one("#comp_select", RadioSet).pressed_button.id
            compression = "lz4" if comp_id == "comp_lz4" else "none"

            result = {
                "command": command,
                "file": file_path,
                "output_dir": self.query_one("#input_output", Input).value.strip(),
                "peer": self.query_one("#input_peer", Input).value.strip(),
                "identify": self.query_one("#input_callsign", Input).value.strip(),
                "callsign": self.query_one("#input_callsign", Input).value.strip(),
                "port": self.query_one("#input_port", Input).value.strip() or "auto",
                "baudrate": baud,
                "loopback": self.query_one("#switch_loopback", Switch).value,
                "loopback_port": 17012,
                "timeout": timeout_val,
                "compression": compression,
                "hmac_key": self.query_one("#input_hmac", Input).value.strip(),
                "db": self.query_one("#input_db", Input).value.strip(),
                "metrics_dir": "metrics"
            }
            self.exit(result)

def run_tui() -> Optional[Dict[str, Any]]:
    if not TEXTUAL_AVAILABLE:
        print("Textual is not installed. Please install it with 'pip install textual'")
        return None
    # Disable animations
    os.environ["TEXTUAL_ANIMATIONS"] = "0"
    app = PTACLauncherApp()
    return app.run()
