# -*- coding: utf-8 -*-
"""
PTAC — Interactive Terminal User Interface (TUI) Launcher
Uses 'textual' to provide a mouse-and-keyboard friendly configuration screen.
"""

import os
from typing import Any, Dict, Optional

try:
    from textual.app import App, ComposeResult
    from textual.containers import Container, Horizontal, Vertical
    from textual.widgets import Header, Footer, Button, Input, RadioSet, RadioButton, Label, Switch
    from textual.validation import Function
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
            width: 70;
            height: auto;
            border: thick $primary;
            padding: 1 2;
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
        }
        Label {
            width: 18;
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
            height: auto;
        }
        Button {
            margin-left: 2;
        }
        """

        BINDINGS = [
            ("q", "quit", "Quit"),
            ("enter", "submit", "Start"),
        ]

        def compose(self) -> ComposeResult:
            yield Header()
            with Container(id="dialog"):
                yield Label("PTAC - Interactive Launcher", classes="title")

                # Mode Selection
                with Horizontal(classes="row"):
                    yield Label("Mode:")
                    with RadioSet(id="mode_select"):
                        yield RadioButton("Send File", id="mode_send", value=True)
                        yield RadioButton("Receive File", id="mode_receive")
                        yield RadioButton("Identify Only (Morse)", id="mode_identify")

                # File Path (Only for Send)
                with Horizontal(classes="row", id="row_file"):
                    yield Label("File Path:")
                    yield Input(placeholder="/path/to/file.ext", id="input_file")

                # Output Directory (Only for Receive)
                with Horizontal(classes="row", id="row_output"):
                    yield Label("Output Dir:")
                    yield Input(value="./rx", placeholder="./rx", id="input_output")

                # Callsign / Identify
                with Horizontal(classes="row"):
                    yield Label("Callsign (Morse):")
                    yield Input(placeholder="e.g. CD3ILE (Optional for send/rx)", id="input_callsign")

                # Port
                with Horizontal(classes="row"):
                    yield Label("UART Port:")
                    yield Input(value="auto", placeholder="auto, /dev/ttyACM0, COM3...", id="input_port")

                # Loopback
                with Horizontal(classes="row"):
                    yield Label("Loopback (Test):")
                    yield Switch(value=False, id="switch_loopback")

                # Buttons
                with Horizontal(id="buttons"):
                    yield Button("Cancel", variant="error", id="btn_cancel")
                    yield Button("Launch PTAC", variant="success", id="btn_launch")
            
            yield Footer()

        def on_mount(self) -> None:
            """Initialize UI state based on default selection."""
            self.title = "PTAC Launcher"
            self._update_visibility()

        def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
            """Handle mode selection changes."""
            self._update_visibility()

        def _update_visibility(self) -> None:
            """Show/hide fields based on selected mode."""
            mode = self.query_one("#mode_select", RadioSet).pressed_button.id
            row_file = self.query_one("#row_file")
            row_output = self.query_one("#row_output")
            
            if mode == "mode_send":
                row_file.display = True
                row_output.display = False
            elif mode == "mode_receive":
                row_file.display = False
                row_output.display = True
            elif mode == "mode_identify":
                row_file.display = False
                row_output.display = False

        def on_button_pressed(self, event: Button.Pressed) -> None:
            if event.button.id == "btn_cancel":
                self.exit(None)
            elif event.button.id == "btn_launch":
                self.action_submit()

        def action_submit(self) -> None:
            """Gather data and exit returning the configuration."""
            mode_id = self.query_one("#mode_select", RadioSet).pressed_button.id
            mode_map = {
                "mode_send": "send",
                "mode_receive": "receive",
                "mode_identify": "identify",
            }
            command = mode_map.get(mode_id, "send")

            file_path = self.query_one("#input_file", Input).value.strip()
            output_dir = self.query_one("#input_output", Input).value.strip()
            callsign = self.query_one("#input_callsign", Input).value.strip()
            port = self.query_one("#input_port", Input).value.strip()
            loopback = self.query_one("#switch_loopback", Switch).value

            # Validation
            if command == "send" and not file_path:
                # Need to input a file
                self.query_one("#input_file", Input).focus()
                return
            if command == "identify" and not callsign:
                self.query_one("#input_callsign", Input).focus()
                return

            result = {
                "command": command,
                "file": file_path,
                "output_dir": output_dir,
                "identify": callsign,
                "callsign": callsign,  # For identify command
                "port": port or "auto",
                "loopback": loopback,
                "baudrate": 115200,  # Default
                "compression": "lz4",
                "hmac_key": "",
                "db": "ptac_sessions.db",
                "metrics_dir": "metrics",
                "peer": "RF",
                "timeout": 300.0,
            }
            self.exit(result)

def run_tui() -> Optional[Dict[str, Any]]:
    """Run the TUI and return the configured arguments dictionary."""
    if not TEXTUAL_AVAILABLE:
        print("Textual is not installed. Please install it with 'pip install textual'")
        return None
    app = PTACLauncherApp()
    return app.run()
