# -*- coding: utf-8 -*-
"""
PTAC — Interactive Terminal User Interface (TUI) Launcher
Uses 'textual' to provide a mouse-and-keyboard friendly configuration screen.
"""

import os
from typing import Any, Dict, Optional

import os
from typing import Any, Dict, Optional

try:
    from textual.app import App, ComposeResult
    from textual.containers import Container, Horizontal, VerticalScroll
    from textual.widgets import Header, Footer, Button, Input, RadioSet, RadioButton, Label, Switch, TabbedContent, TabPane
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
        }
        .row {
            height: auto;
            margin-bottom: 1;
            align: left middle;
        }
        .title {
            text-align: center;
            text-style: bold;
            color: $secondary;
            margin-bottom: 1;
            padding-top: 1;
        }
        Label {
            width: 22;
            content-align: left middle;
            color: $text;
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
            align: right middle;
            margin-top: 1;
            padding: 1;
            height: auto;
            background: $surface-darken-1;
        }
        Button {
            margin-left: 2;
        }
        .dim-label {
            color: $text-muted;
            width: 22;
        }
        """

        BINDINGS = [
            ("q", "quit", "Quit"),
            ("enter", "submit", "Start"),
        ]

        def compose(self) -> ComposeResult:
            yield Header()
            with Container(id="dialog"):
                yield Label("PTAC - Configuration & Launcher", classes="title")
                
                with TabbedContent():
                    # --- TAB 1: General ---
                    with TabPane("General", id="tab_general"):
                        with VerticalScroll():
                            with Horizontal(classes="row"):
                                yield Label("Mode:")
                                with RadioSet(id="mode_select"):
                                    yield RadioButton("Send File", id="mode_send", value=True)
                                    yield RadioButton("Receive File", id="mode_receive")
                                    yield RadioButton("Identify (Morse)", id="mode_identify")

                            with Horizontal(classes="row", id="row_file"):
                                yield Label("File Path:")
                                yield Input(placeholder="/path/to/file", id="input_file")

                            with Horizontal(classes="row", id="row_output"):
                                yield Label("Output Dir:")
                                yield Input(value="./rx", id="input_output")

                            with Horizontal(classes="row", id="row_peer"):
                                yield Label("Peer Address:")
                                yield Input(value="RF", id="input_peer")

                            with Horizontal(classes="row"):
                                yield Label("Callsign (Morse):")
                                yield Input(placeholder="e.g. CD3ILE", id="input_callsign")

                    # --- TAB 2: Hardware & RF ---
                    with TabPane("Hardware/RF", id="tab_hw"):
                        with VerticalScroll():
                            with Horizontal(classes="row"):
                                yield Label("UART Port:")
                                yield Input(value="auto", id="input_port")

                            with Horizontal(classes="row"):
                                yield Label("Baudrate:")
                                yield Input(value="115200", id="input_baudrate")

                            with Horizontal(classes="row"):
                                yield Label("Frequency (Hz):")
                                yield Input(value="433950000", id="input_freq", disabled=True)
                                yield Label("(Req. Firmware Mod)", classes="dim-label")

                            with Horizontal(classes="row"):
                                yield Label("Modulation:")
                                yield Input(value="4-GFSK", id="input_mod", disabled=True)
                                yield Label("(Req. Firmware Mod)", classes="dim-label")

                            with Horizontal(classes="row"):
                                yield Label("Loopback Mode:")
                                yield Switch(value=False, id="switch_loopback")

                    # --- TAB 3: Transport & App ---
                    with TabPane("Transport/App", id="tab_app"):
                        with VerticalScroll():
                            with Horizontal(classes="row"):
                                yield Label("Timeout (s):")
                                yield Input(value="300", id="input_timeout")

                            with Horizontal(classes="row"):
                                yield Label("Compression:")
                                with RadioSet(id="comp_select"):
                                    yield RadioButton("LZ4", id="comp_lz4", value=True)
                                    yield RadioButton("None", id="comp_none")

                            with Horizontal(classes="row"):
                                yield Label("HMAC Key (Hex):")
                                yield Input(placeholder="Optional security key", id="input_hmac")

                            with Horizontal(classes="row"):
                                yield Label("SQLite DB Path:")
                                yield Input(value="ptac_sessions.db", id="input_db")

                # Buttons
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
    app = PTACLauncherApp()
    return app.run()
