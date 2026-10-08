"""Portal argv/multipart check — no NetworkManager, no Pi, no radio."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import ptac_portal as portal  # noqa: E402
from main import build_parser  # noqa: E402
from ptac.gui import normalize  # noqa: E402


def _parse(argv):
    assert argv[1].endswith("main.py")
    return build_parser().parse_args(argv[2:])


def test_send_argv():
    with tempfile.NamedTemporaryFile(suffix=".bin") as f:
        form = portal.form_from_fields({
            "command": "send", "file": f.name, "callsign": "CA3XYZ", "skip_syn": "on",
            "loopback": "on", "hmac_key": "a1b2", "compression": "none", "baudrate": "115200",
        })
        argv = portal.build_argv(normalize(form))
        a = _parse(argv)
    assert a.command == "send" and a.file == f.name
    assert a.skip_syn and a.loopback and a.loopback_port == 17012
    assert a.identify == "CA3XYZ" and a.hmac_key == "a1b2"
    assert a.compression == "none" and a.baudrate == 115200
    assert not a.no_size_limit and not a.no_telemetry


def test_receive_argv():
    form = portal.form_from_fields({"command": "receive", "output_dir": "rx",
                                    "timeout": "60", "reply_guard_ms": "12"})
    a = _parse(portal.build_argv(normalize(form)))
    assert a.command == "receive" and a.output_dir == "rx" and a.timeout == 60.0
    assert a.reply_guard_ms == 12.0 and not a.skip_syn and not a.loopback
    assert a.port == "auto" and a.telemetry_file == "ptac_telemetry.jsonl"


def test_identify_and_test_argv():
    a = _parse(portal.build_argv(normalize(portal.form_from_fields(
        {"command": "identify", "callsign": "CA3XYZ"}))))
    assert a.command == "identify" and a.callsign == "CA3XYZ"
    a = _parse(portal.build_argv(normalize(portal.form_from_fields(
        {"command": "test", "size": "1234", "half_duplex": "on", "no_telemetry": "on"}))))
    assert a.command == "test" and a.size == 1234 and a.half_duplex and a.no_telemetry


def test_multipart_binary():
    data = bytes(range(256)) + b"\r\n--x\r\n" + b"\x00" * 10
    body = (b"--BND\r\nContent-Disposition: form-data; name=\"command\"\r\n\r\nsend\r\n"
            b"--BND\r\nContent-Disposition: form-data; name=\"upload\"; filename=\"m.pdf\"\r\n"
            b"Content-Type: application/pdf\r\n\r\n" + data + b"\r\n"
            b"--BND\r\nContent-Disposition: form-data; name=\"empty\"; filename=\"\"\r\n\r\n\r\n"
            b"--BND--\r\n")
    fields, files = portal.parse_multipart("multipart/form-data; boundary=BND", body)
    assert fields == {"command": "send"}
    assert files == {"upload": ("m.pdf", data)}


def test_is_pi_zero_2w():
    def model(data):
        with tempfile.NamedTemporaryFile() as f:
            f.write(data)
            f.flush()
            return portal.is_pi_zero_2w(f.name)
    assert model(b"Raspberry Pi Zero 2 W Rev 1.1\0")
    assert not model(b"Raspberry Pi 4 Model B Rev 1.4\0")
    assert not portal.is_pi_zero_2w("/nonexistent/model")


def test_passphrase_rule():
    import pytest
    assert portal.parse_passphrase("") == ""
    assert portal.parse_passphrase("ochochars") == "ochochars"
    with pytest.raises(ValueError):
        portal.parse_passphrase("short")
