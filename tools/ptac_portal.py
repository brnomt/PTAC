#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PTAC portal — web wrapper of the Tkinter launcher for a phone on the Pi hotspot.

    python3 tools/ptac_portal.py              # serve on 0.0.0.0:8080
    python3 tools/ptac_portal.py --boot       # hotspot up, then serve (systemd)
    python3 tools/ptac_portal.py --hotspot    # only bring the AP up
    sudo python3 tools/ptac_portal.py --install    # Pi Zero 2 W only; asks repo path + Wi-Fi key
    sudo python3 tools/ptac_portal.py --uninstall

The form is validated by ``ptac.gui.normalize`` and the transfer runs as the
existing CLI (``python3 main.py ...``) in a child process, one job at a time.
"""

from __future__ import annotations

import argparse
import collections
import getpass
import html
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ptac.gui import default_form, load_form, normalize, save_settings  # noqa: E402

MAIN = ROOT / "main.py"
INBOX = ROOT / "inbox"
UNIT_TEMPLATE = Path(__file__).resolve().parent / "ptac-portal.service"
UNIT_PATH = Path("/etc/systemd/system/ptac-portal.service")
CONF_PATH = Path("/etc/ptac-portal.conf")
MODEL_PATH = Path("/proc/device-tree/model")
SSID = "RPIZero2w-PTAC"
CON_NAME = "ptac-hotspot"
AP_ADDR = "192.168.4.1/24"
MAX_UPLOAD = 16 * 1024 * 1024  # PTAC caps files at ~7.5 MB; leave headroom
FORM_KEYS = tuple(default_form())
WIFI_NORMAL_SECONDS = 300
PASSPHRASE: Optional[str] = None  # set by --boot/--hotspot from the conf; None = unmanaged


# ── argv: mirror main.py build_parser flag names ─────────────────────────────
def build_argv(p: Dict[str, Any]) -> List[str]:
    """CLI argv for a launch dict already passed through ``normalize``."""
    argv = [sys.executable, str(MAIN)]
    if p["config"]:
        argv += ["--config", p["config"]]
    argv += ["--log-level", p["log_level"]]
    if p["log_file"]:
        argv += ["--log-file", p["log_file"]]

    cmd = p["command"]
    argv.append(cmd)
    if cmd == "identify":
        argv.append(p["callsign"])
    elif cmd == "send":
        argv += [p["file"], "--peer", p["peer"] or "RF"]
        if p["identify"]:
            argv += ["--identify", p["identify"]]
        if p["station"]:
            argv += ["--station", p["station"]]
        argv += ["--db", p["db"], "--metrics-dir", p["metrics_dir"]]
        if p["no_size_limit"]:
            argv.append("--no-size-limit")
    elif cmd == "receive":
        argv += ["--output-dir", p["output_dir"], "--timeout", str(p["timeout"]),
                 "--db", p["db"]]
        if p["reply_guard_ms"] is not None:
            argv += ["--reply-guard-ms", str(p["reply_guard_ms"])]
    elif cmd == "test":
        argv += ["--size", str(p["size"]), "--error-rate", str(p["error_rate"]),
                 "--ber", str(p["ber"]), "--burst-errors", str(p["burst_errors"]),
                 "--latency", str(p["latency"])]
        if p["half_duplex"]:
            argv.append("--half-duplex")

    if cmd in ("send", "receive", "identify"):
        argv += ["--port", p["port"], "--baudrate", str(p["baudrate"])]
        if p["loopback"]:
            argv.append("--loopback")
    if cmd in ("send", "receive"):
        if p["loopback"]:
            argv += ["--loopback-port", str(p["loopback_port"])]
        if p["skip_syn"]:
            argv.append("--skip-syn")
    if cmd in ("send", "receive", "test"):
        argv += ["--compression", p["compression"]]
        if p["hmac_key"]:
            argv += ["--hmac-key", p["hmac_key"]]
        if p["no_telemetry"]:
            argv.append("--no-telemetry")
        else:
            argv += ["--telemetry-file", p["telemetry_file"],
                     "--telemetry-interval-ms", str(p["telemetry_interval_ms"])]
    return argv


def parse_multipart(ctype: str, body: bytes) -> Tuple[Dict[str, str], Dict[str, Tuple[str, bytes]]]:
    """Split a multipart/form-data body into (fields, files{name: (filename, data)})."""
    m = re.search(r'boundary="?([^";]+)"?', ctype)
    if not m:
        raise ValueError("multipart sin boundary")
    fields: Dict[str, str] = {}
    files: Dict[str, Tuple[str, bytes]] = {}
    for part in body.split(b"--" + m.group(1).encode())[1:]:
        if part.startswith(b"--"):
            break
        head, _, data = part.partition(b"\r\n\r\n")
        if data.endswith(b"\r\n"):
            data = data[:-2]
        disp = head.decode("utf-8", "replace")
        name = re.search(r'\bname="([^"]*)"', disp)
        if not name:
            continue
        fname = re.search(r'\bfilename="([^"]*)"', disp)
        if fname:
            if fname.group(1):
                files[name.group(1)] = (fname.group(1), data)
        else:
            fields[name.group(1)] = data.decode("utf-8", "replace")
    return fields, files


def form_from_fields(fields: Dict[str, str]) -> Dict[str, Any]:
    """Browser fields → raw form for ``normalize`` (unchecked boxes are absent)."""
    form = default_form()
    for key, default in form.items():
        if isinstance(default, bool):
            form[key] = key in fields
        elif key in fields:
            form[key] = fields[key]
    return form


# ── the single child job ─────────────────────────────────────────────────────
class Job:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.proc: Optional[subprocess.Popen] = None
        self.lines: collections.deque = collections.deque(maxlen=2000)
        self.seq = 0  # index of the next line ever produced
        self.argv: List[str] = []
        self.launch: Dict[str, Any] = {}
        self.started = 0.0

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _push(self, line: str) -> None:
        with self.lock:
            self.lines.append(line)
            self.seq += 1

    def start(self, launch: Dict[str, Any]) -> None:
        with self.lock:
            if self.running():
                raise RuntimeError("Ya hay una operación en curso. Deténgala primero.")
            self.argv, self.launch, self.started = build_argv(launch), launch, time.time()
            env = dict(os.environ, PYTHONUNBUFFERED="1", NO_COLOR="1", TERM="dumb")
            self.proc = subprocess.Popen(
                self.argv, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace", bufsize=1, start_new_session=True,
            )
        self._push("$ " + " ".join(self.argv[1:]))
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()

    def _pump(self, proc: subprocess.Popen) -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            self._push(line.rstrip("\n"))
        self._push(f"[fin, código {proc.wait()}]")

    def kill(self) -> bool:
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return False
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            return False
        self._push("[detenido por el operador]")

        def force() -> None:
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        threading.Thread(target=force, daemon=True).start()
        return True

    def since(self, n: int) -> Tuple[List[str], int]:
        with self.lock:
            first = self.seq - len(self.lines)
            return list(self.lines)[max(0, n - first):], self.seq


JOB = Job()


# ── status helpers ───────────────────────────────────────────────────────────
def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    return p if p.is_absolute() else ROOT / p


def last_telemetry(path: str) -> Optional[Dict[str, Any]]:
    """Last JSON line of the telemetry log the node already writes, if any."""
    f = _resolve(path)
    try:
        with f.open("rb") as fh:
            fh.seek(max(0, f.stat().st_size - 8192))
            tail = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    for line in reversed(tail):
        try:
            return json.loads(line)
        except ValueError:
            continue
    return None


def received_files(out_dir: str) -> List[Dict[str, Any]]:
    d = _resolve(out_dir)
    if not d.is_dir():
        return []
    files = sorted((f for f in d.iterdir() if f.is_file()),
                   key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"name": f.name, "size": f.stat().st_size,
             "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))}
            for f in files[:50]]


def current_form() -> Dict[str, Any]:
    return JOB.launch or load_form()


def state(since: int) -> Dict[str, Any]:
    form = current_form()
    lines, nxt = JOB.since(since)
    proc = JOB.proc
    disk = shutil.disk_usage(ROOT)
    return {
        "running": JOB.running(),
        "command": JOB.launch.get("command", ""),
        "returncode": None if proc is None else proc.poll(),
        "elapsed": int(time.time() - JOB.started) if JOB.started else 0,
        "lines": lines, "next": nxt,
        "telemetry": None if form.get("no_telemetry") else last_telemetry(form["telemetry_file"]),
        "files": received_files(form["output_dir"]),
        "output_dir": form["output_dir"],
        "wifi_normal_until": WIFI.active_until(), "now": int(time.time()),
        "host": socket.gethostname(),
        "disk_free_mb": disk.free // (1024 * 1024),
    }


# ── HTTP ─────────────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    server_version = "PTACPortal"

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet: polling every 1 s
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: Any, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path == "/":
            self._send(200, render_page(current_form()).encode(), "text/html; charset=utf-8")
        elif url.path == "/api/state":
            try:
                since = int(q.get("since", ["0"])[0])
            except ValueError:
                since = 0
            self._json(state(since))
        elif url.path == "/download":
            name = Path(q.get("name", [""])[0]).name
            f = _resolve(current_form()["output_dir"]) / name
            if not name or not f.is_file():
                self._json({"error": "No existe el archivo."}, 404)
                return
            self._send(200, f.read_bytes(), "application/octet-stream",
                       {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
        else:
            self._json({"error": "no encontrado"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/kill":
            self._json({"ok": JOB.kill()})
            return
        if path == "/api/wifi-normal":
            if PASSPHRASE is None or not shutil.which("nmcli"):
                self._json({"ok": False, "error": "Solo disponible con el hotspot (--boot)."}, 400)
                return
            self._json({"ok": True, "seconds": WIFI_NORMAL_SECONDS})  # reply before the AP drops
            WIFI.pause()
            return
        if path != "/api/start":
            self._json({"error": "no encontrado"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_UPLOAD:
                raise ValueError(f"Archivo demasiado grande (máx. {MAX_UPLOAD // 2**20} MB).")
            fields, files = parse_multipart(self.headers.get("Content-Type", ""),
                                            self.rfile.read(length))
            form = form_from_fields(fields)
            if form["command"] == "send" and "upload" in files:
                fname, data = files["upload"]
                INBOX.mkdir(parents=True, exist_ok=True)
                dest = INBOX / (Path(fname).name or "archivo.bin")
                dest.write_bytes(data)
                form["file"] = str(dest)
            launch = normalize(form)
            JOB.start(launch)
            save_settings(launch)
            self._json({"ok": True})
        except (ValueError, RuntimeError, OSError) as exc:
            self._json({"ok": False, "error": str(exc)}, 400)


# ── page ─────────────────────────────────────────────────────────────────────
def render_page(form: Dict[str, Any]) -> str:
    def val(k: str) -> str:
        v = form.get(k)
        return html.escape("" if v is None else str(v), quote=True)

    def chk(k: str) -> str:
        return " checked" if form.get(k) else ""

    def sel(k: str, opt: str) -> str:
        return " selected" if str(form.get(k)) == opt else ""

    modes = [("send", "Enviar"), ("receive", "Recibir"),
             ("identify", "Identificar (Morse)"), ("test", "Prueba (loopback)")]
    mode_opts = "".join(f'<option value="{m}"{sel("command", m)}>{t}</option>' for m, t in modes)
    log_opts = "".join(f'<option{sel("log_level", lv)}>{lv}</option>'
                       for lv in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"))
    return PAGE.format(
        mode_opts=mode_opts, log_opts=log_opts,
        lz4=sel("compression", "lz4"), none=sel("compression", "none"),
        **{f"v_{k}": val(k) for k in FORM_KEYS},
        **{f"c_{k}": chk(k) for k in FORM_KEYS},
    )


PAGE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PTAC</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;font:18px/1.4 system-ui,sans-serif;background:#000;color:#fff}}
main{{max-width:640px;margin:auto;padding:12px}}
h1{{font-size:26px;margin:4px 0 12px}}
h2{{font-size:20px;margin:18px 0 8px;color:#ffd400}}
label{{display:block;margin:10px 0 4px;font-weight:600}}
input,select,button{{width:100%;font-size:20px;min-height:52px;padding:8px;border-radius:8px;
 border:2px solid #fff;background:#111;color:#fff}}
input[type=checkbox]{{width:32px;min-height:32px;vertical-align:middle;margin-right:10px}}
.chk{{display:flex;align-items:center;font-weight:600;margin:12px 0}}
button{{font-weight:700;margin-top:12px;border:none}}
#wifi{{background:#6cf;color:#000}}
#go{{background:#ffd400;color:#000}} #stop{{background:#ff3030;color:#fff}}
#status{{font-size:22px;font-weight:700;padding:10px;border-radius:8px;background:#222}}
.ok{{color:#5f5}} .bad{{color:#f55}}
pre{{background:#111;border:1px solid #555;padding:8px;font-size:14px;white-space:pre-wrap;
 word-break:break-all;max-height:50vh;overflow:auto}}
details{{margin-top:12px;border:1px solid #555;border-radius:8px;padding:8px}}
summary{{font-size:20px;font-weight:700;min-height:44px}}
a{{color:#6cf;font-size:20px}} li{{margin:10px 0}}
#err{{color:#f55;font-weight:700}}
</style></head><body><main>
<h1>PTAC — <span id="host"></span></h1>
<div id="status">Cargando…</div>

<form id="f">
<label for="command">Modo</label>
<select name="command" id="command">{mode_opts}</select>

<div data-m="send">
<label for="upload">Archivo a enviar (desde el teléfono)</label>
<input type="file" name="upload" id="upload">
<label for="file">…o ruta en la Pi</label>
<input name="file" id="file" value="{v_file}">
</div>
<div data-m="receive">
<label for="output_dir">Carpeta de recepción</label>
<input name="output_dir" id="output_dir" value="{v_output_dir}">
<label for="timeout">Tiempo de espera (s)</label>
<input name="timeout" id="timeout" inputmode="decimal" value="{v_timeout}">
</div>
<div data-m="send identify">
<label for="callsign">Indicativo (callsign)</label>
<input name="callsign" id="callsign" value="{v_callsign}" autocapitalize="characters">
</div>
<div data-m="send receive">
<label class="chk"><input type="checkbox" name="skip_syn"{c_skip_syn}>Simplex (sin SYN)</label>
</div>
<div data-m="send receive identify">
<label class="chk"><input type="checkbox" name="loopback"{c_loopback}>Loopback (sin radio)</label>
</div>

<button id="go" type="submit">▶ INICIAR</button>
<button id="stop" type="button">■ DETENER</button>
<button id="wifi" type="button">Wi-Fi normal por 5 min</button>
<div id="err"></div>

<details><summary>Hardware y transporte</summary>
<label for="port">Puerto UART</label><input name="port" id="port" value="{v_port}">
<label for="baudrate">Baudios</label><input name="baudrate" id="baudrate" inputmode="numeric" value="{v_baudrate}">
<label for="compression">Compresión</label>
<select name="compression" id="compression"><option value="lz4"{lz4}>lz4</option><option value="none"{none}>none</option></select>
<label for="hmac_key">Clave HMAC (hex)</label><input name="hmac_key" id="hmac_key" value="{v_hmac_key}" autocomplete="off">
<label for="db">Base de datos</label><input name="db" id="db" value="{v_db}">
<label for="peer">Par (peer)</label><input name="peer" id="peer" value="{v_peer}">
<label class="chk"><input type="checkbox" name="no_size_limit"{c_no_size_limit}>Sin límite de tamaño</label>
</details>

<details><summary>Avanzado</summary>
<label for="station">Estación</label><input name="station" id="station" value="{v_station}">
<label for="loopback_port">Puerto loopback</label><input name="loopback_port" id="loopback_port" inputmode="numeric" value="{v_loopback_port}">
<label for="metrics_dir">Carpeta de métricas</label><input name="metrics_dir" id="metrics_dir" value="{v_metrics_dir}">
<label for="reply_guard_ms">Guarda de respuesta (ms, vacío = auto)</label><input name="reply_guard_ms" id="reply_guard_ms" inputmode="decimal" value="{v_reply_guard_ms}">
<label for="telemetry_file">Archivo de telemetría</label><input name="telemetry_file" id="telemetry_file" value="{v_telemetry_file}">
<label for="telemetry_interval_ms">Intervalo telemetría (ms)</label><input name="telemetry_interval_ms" id="telemetry_interval_ms" inputmode="numeric" value="{v_telemetry_interval_ms}">
<label class="chk"><input type="checkbox" name="no_telemetry"{c_no_telemetry}>Sin telemetría</label>
<label for="log_level">Nivel de log</label><select name="log_level" id="log_level">{log_opts}</select>
<label for="log_file">Archivo de log</label><input name="log_file" id="log_file" value="{v_log_file}">
<label for="config">Config YAML</label><input name="config" id="config" value="{v_config}">
<h2>Modo prueba</h2>
<label for="size">Tamaño (bytes)</label><input name="size" id="size" inputmode="numeric" value="{v_size}">
<label for="error_rate">Tasa de paquetes corruptos</label><input name="error_rate" id="error_rate" inputmode="decimal" value="{v_error_rate}">
<label for="ber">BER</label><input name="ber" id="ber" inputmode="decimal" value="{v_ber}">
<label for="burst_errors">Ráfaga de errores (bytes)</label><input name="burst_errors" id="burst_errors" inputmode="numeric" value="{v_burst_errors}">
<label for="latency">Latencia (ms)</label><input name="latency" id="latency" inputmode="decimal" value="{v_latency}">
<label class="chk"><input type="checkbox" name="half_duplex"{c_half_duplex}>Half-duplex</label>
</details>
</form>

<h2>Salida en vivo</h2>
<pre id="log"></pre>
<h2>Telemetría</h2>
<pre id="tel">—</pre>
<h2>Recibidos en <span id="odir"></span></h2>
<ul id="files"></ul>
</main>
<script>
var since=0, logEl=document.getElementById('log'), f=document.getElementById('f');
function $(i){{return document.getElementById(i)}}
function modeView(){{var m=$('command').value;
 document.querySelectorAll('[data-m]').forEach(function(d){{
  d.style.display=d.dataset.m.split(' ').indexOf(m)>=0?'':'none'}})}}
$('command').onchange=modeView; modeView();
f.onsubmit=function(e){{e.preventDefault(); $('err').textContent='Iniciando…';
 fetch('/api/start',{{method:'POST',body:new FormData(f)}}).then(function(r){{return r.json()}})
 .then(function(j){{$('err').textContent=j.ok?'':j.error}})
 .catch(function(){{$('err').textContent='Sin conexión con la Pi'}})}};
$('stop').onclick=function(){{fetch('/api/kill',{{method:'POST'}})}};
$('wifi').onclick=function(){{
 if(!confirm('El teléfono se desconectará del portal, la Pi se unirá a su Wi-Fi guardada y el hotspot RPIZero2w-PTAC volverá en 5 minutos. ¿Continuar?'))return;
 fetch('/api/wifi-normal',{{method:'POST'}}).then(function(r){{return r.json()}})
 .then(function(j){{$('err').textContent=j.ok?'Hotspot en pausa; vuelve en 5 min.':j.error}})
 .catch(function(){{}})}};
var NAMES={{send:'Enviando',receive:'Recibiendo',identify:'Identificando',test:'Prueba'}};
function poll(){{fetch('/api/state?since='+since).then(function(r){{return r.json()}}).then(function(s){{
 $('host').textContent=s.host+' · '+s.disk_free_mb+' MB libres';
 var st=$('status');
 if(s.running){{st.innerHTML='<span class="ok">● '+(NAMES[s.command]||s.command)+'</span> · '+s.elapsed+' s'}}
 else if(s.returncode===null){{st.textContent='Listo. Sin operación en curso.'}}
 else{{st.innerHTML='Terminado: <span class="'+(s.returncode===0?'ok">OK':'bad">código '+s.returncode)+'</span>'}}
 if(s.wifi_normal_until>s.now)st.innerHTML+=' · Hotspot vuelve en '+(s.wifi_normal_until-s.now)+' s';
 if(s.lines.length){{var stick=logEl.scrollTop+logEl.clientHeight>=logEl.scrollHeight-20;
  logEl.textContent+=s.lines.join('\\n')+'\\n';
  if(logEl.textContent.length>200000)logEl.textContent=logEl.textContent.slice(-150000);
  if(stick)logEl.scrollTop=logEl.scrollHeight}}
 since=s.next;
 $('tel').textContent=s.telemetry?JSON.stringify(s.telemetry,null,1):'—';
 $('odir').textContent=s.output_dir;
 var ul=$('files'); ul.innerHTML='';
 s.files.forEach(function(x){{var li=document.createElement('li'),a=document.createElement('a');
  a.href='/download?name='+encodeURIComponent(x.name); a.textContent=x.name;
  li.appendChild(a); li.appendChild(document.createTextNode(' · '+x.size+' B · '+x.mtime)); ul.appendChild(li)}});
 if(!s.files.length)ul.innerHTML='<li>(vacío)</li>';
}}).catch(function(){{$('status').textContent='Sin conexión con la Pi…'}})
 .finally(function(){{setTimeout(poll,1000)}})}}
poll();
</script></body></html>
"""


# ── board / conf / prompts ───────────────────────────────────────────────────
def is_pi_zero_2w(model_path: Any = MODEL_PATH) -> bool:
    try:
        model = Path(model_path).read_bytes().replace(b"\0", b"").decode("utf-8", "replace")
    except OSError:
        return False
    return "Raspberry Pi Zero 2" in model


def require_pi() -> bool:
    if is_pi_zero_2w():
        return True
    print("Este portal solo funciona en una Raspberry Pi Zero 2 W.", file=sys.stderr)
    return False


def parse_passphrase(s: str) -> str:
    """"" = red abierta; otra cosa debe ser WPA-PSK válida (8-63). Raises ValueError."""
    if s and not 8 <= len(s) <= 63:
        raise ValueError("La clave debe tener entre 8 y 63 caracteres (o vacía para red abierta).")
    return s


def is_ptac_repo(path: Path) -> bool:
    return (path / "main.py").is_file() and (path / "ptac" / "gui.py").is_file()


def ask_root() -> Path:
    here = Path(__file__).resolve().parent.parent
    default = str(here) if (here / "main.py").is_file() else ""
    while True:
        raw = input(f"Ruta del repositorio PTAC [{default}]: " if default
                    else "Ruta del repositorio PTAC: ").strip() or default
        path = Path(raw).expanduser().resolve() if raw else None
        if path and is_ptac_repo(path) and (path / "tools" / "ptac_portal.py").is_file():
            return path
        print("Ruta inválida: debe contener main.py, ptac/gui.py y tools/ptac_portal.py.")


def ask_passphrase() -> str:
    while True:
        try:
            return parse_passphrase(getpass.getpass(
                "Clave Wi-Fi del hotspot (Enter = red abierta, mínimo 8 caracteres): "))
        except ValueError as exc:
            print(exc)


def write_conf(root: Path, passphrase: str) -> None:
    tmp = CONF_PATH.with_name(CONF_PATH.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"root": str(root), "passphrase": passphrase}, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF_PATH)


def load_conf() -> Optional[Dict[str, str]]:
    """Read the install conf and point ROOT/MAIN/INBOX at the saved repo."""
    global ROOT, MAIN, INBOX, PASSPHRASE
    try:
        conf = json.loads(CONF_PATH.read_text())
        root, psk = Path(conf["root"]), str(conf.get("passphrase", ""))
        parse_passphrase(psk)
    except (OSError, ValueError, KeyError, TypeError):
        print(f"Falta o está dañado {CONF_PATH}. Ejecute: "
              "sudo python3 tools/ptac_portal.py --install", file=sys.stderr)
        return None
    if not is_ptac_repo(root):
        print(f"La ruta guardada {root} ya no es un repositorio PTAC. Ejecute --install de nuevo.",
              file=sys.stderr)
        return None
    ROOT, MAIN, INBOX, PASSPHRASE = root, root / "main.py", root / "inbox", psk
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    return {"root": str(root), "passphrase": psk}


# ── hotspot (NetworkManager) ─────────────────────────────────────────────────
def _nmcli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["nmcli", *args], capture_output=True, text=True)


def hotspot_up(passphrase: str = "", tries: int = 3) -> bool:
    """Create/refresh the AP profile (open or WPA-PSK) and activate it. Idempotent."""
    if not shutil.which("nmcli"):
        print("nmcli no encontrado: se omite el hotspot.", file=sys.stderr)
        return False
    _nmcli("radio", "wifi", "on")
    if _nmcli("connection", "show", CON_NAME).returncode != 0:
        r = _nmcli("connection", "add", "type", "wifi", "ifname", "wlan0",
                   "con-name", CON_NAME, "ssid", SSID)
        if r.returncode != 0:
            print(f"nmcli add falló: {r.stderr.strip()}", file=sys.stderr)
            return False
    # Empty passphrase = open AP: in NetworkManager that means no wifi-sec setting
    # (key-mgmt none would be WEP). Otherwise WPA-PSK; secret goes as an argv element.
    if passphrase:
        _nmcli("connection", "modify", CON_NAME,
               "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", passphrase)
    else:
        _nmcli("connection", "modify", CON_NAME, "remove", "802-11-wireless-security")
    _nmcli("connection", "modify", CON_NAME,
           "connection.autoconnect", "yes", "connection.autoconnect-priority", "100",
           "802-11-wireless.ssid", SSID, "802-11-wireless.mode", "ap",
           "802-11-wireless.band", "bg", "ipv4.method", "shared",
           "ipv4.addresses", AP_ADDR, "ipv6.method", "disabled")
    for i in range(tries):
        r = _nmcli("connection", "up", CON_NAME)
        if r.returncode == 0:
            print(f"Hotspot «{SSID}» activo en {AP_ADDR.split('/')[0]}")
            return True
        print(f"nmcli up falló ({i + 1}/{tries}): {r.stderr.strip()}", file=sys.stderr)
        time.sleep(3)
    return False


class WifiPause:
    """Drop the hotspot for a while so wlan0 can act as a client, then restore it."""

    def __init__(self, restore: Any, run: Any = None, timer: Any = threading.Timer,
                 clock: Any = time.monotonic, seconds: int = WIFI_NORMAL_SECONDS) -> None:
        self._restore_fn, self._timer_cls, self._clock, self.seconds = restore, timer, clock, seconds
        self._run = run or (lambda *a: _nmcli(*a))
        self._lock = threading.Lock()
        self._timer: Any = None
        self.deadline = 0.0  # monotonic
        self.until = 0       # unix time, for the page

    def pause(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()  # second press: reset, never stack
            self._run("connection", "modify", CON_NAME, "connection.autoconnect", "no")
            self._run("connection", "down", CON_NAME)
            out = self._run("-t", "-f", "NAME,TYPE", "connection", "show").stdout or ""
            if not any(ln.rsplit(":", 1)[-1] == "802-11-wireless" and ln.rsplit(":", 1)[0] != CON_NAME
                       for ln in out.splitlines()):
                print("Aviso: no hay red Wi-Fi guardada; wlan0 queda inactiva "
                      f"{self.seconds // 60} min y luego vuelve el hotspot.", file=sys.stderr)
            self.deadline, self.until = self._clock() + self.seconds, int(time.time()) + self.seconds
            self._timer = t = self._timer_cls(self.seconds, lambda: self._fire(t))
            t.daemon = True
            t.start()

    def _fire(self, t: Any) -> None:
        with self._lock:
            if self._timer is not t:
                return
            self._timer, self.deadline, self.until = None, 0.0, 0
        self._restore_fn()  # outside the lock: hotspot_up can take ~10 s

    def active_until(self) -> int:
        return self.until if self._timer is not None else 0


WIFI = WifiPause(lambda: hotspot_up(PASSPHRASE or ""))


# ── install / uninstall ──────────────────────────────────────────────────────
def install(port: int) -> int:
    if os.geteuid() != 0:
        print("--install requiere root: sudo python3 tools/ptac_portal.py --install", file=sys.stderr)
        return 1
    try:
        root = ask_root()
        passphrase = ask_passphrase()
    except (EOFError, KeyboardInterrupt):
        print("\nInstalación cancelada.", file=sys.stderr)
        return 1
    unit = (UNIT_TEMPLATE.read_text()
            .replace("@ROOT@", str(root))
            .replace("@PYTHON@", sys.executable)
            .replace("@PORT@", str(port)))
    UNIT_PATH.write_text(unit)
    write_conf(root, passphrase)
    subprocess.run(["hostnamectl", "set-hostname", "ptac"], check=False)
    hosts = Path("/etc/hosts")
    text = hosts.read_text()
    kept = [ln for ln in text.splitlines() if not re.match(r"127\.0\.1\.1\s", ln)]
    hosts.write_text("\n".join(kept + ["127.0.1.1\tptac"]) + "\n")  # exactly one line
    if subprocess.run(["systemctl", "is-enabled", "avahi-daemon"],
                      capture_output=True).returncode != 0:
        print("Aviso: avahi-daemon no está habilitado; ptac.local no resolverá (usar la IP).")
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", "ptac-portal.service"], check=True)
    subprocess.run(["systemctl", "restart", "ptac-portal.service"], check=True)  # re-read conf
    print(f"Instalado {UNIT_PATH} y {CONF_PATH}.\n"
          f"Repo:  {root}\n"
          f"Wi-Fi: {SSID} ({'WPA-PSK' if passphrase else 'abierta'})\n"
          f"URL:   http://{AP_ADDR.split('/')[0]}:{port}  ·  http://ptac.local:{port}")
    return 0


def uninstall() -> int:
    if os.geteuid() != 0:
        print("--uninstall requiere root: sudo python3 tools/ptac_portal.py --uninstall",
              file=sys.stderr)
        return 1
    removed: List[str] = []
    subprocess.run(["systemctl", "disable", "--now", "ptac-portal.service"],
                   capture_output=True)  # rc != 0 when already absent: fine
    if UNIT_PATH.exists():
        UNIT_PATH.unlink()
        removed.append(str(UNIT_PATH))
    subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
    if shutil.which("nmcli") and _nmcli("connection", "show", CON_NAME).returncode == 0:
        if _nmcli("connection", "delete", CON_NAME).returncode == 0:
            removed.append(f"conexión NetworkManager {CON_NAME}")
    if CONF_PATH.exists():
        CONF_PATH.unlink()
        removed.append(str(CONF_PATH))
    if removed:
        print("Eliminado:\n  " + "\n  ".join(removed))
    else:
        print("Nada que eliminar: ya estaba desinstalado.")
    print("No se tocó el repositorio PTAC ni el nombre de host.")
    return 0


def serve(host: str, port: int) -> int:
    try:
        srv = ThreadingHTTPServer((host, port), Handler)
    except OSError as exc:
        print(f"No se pudo abrir {host}:{port}: {exc}", file=sys.stderr)
        return 1
    print(f"Portal PTAC en http://{host}:{port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        JOB.kill()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Portal web PTAC (hotspot + launcher)")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--boot", action="store_true", help="levantar hotspot y servir (systemd)")
    g.add_argument("--hotspot", action="store_true", help="solo levantar el hotspot")
    g.add_argument("--install", action="store_true", help="instalar y habilitar el servicio (sudo)")
    g.add_argument("--uninstall", action="store_true", help="quitar servicio, hotspot y conf (sudo)")
    a = ap.parse_args()
    if not require_pi():
        return 1
    if a.install:
        return install(a.port)
    if a.uninstall:
        return uninstall()
    if a.hotspot or a.boot:
        conf = load_conf()  # never prompts: systemd has no TTY
        if conf is None:
            return 1
        if a.hotspot:
            return 0 if hotspot_up(conf["passphrase"]) else 1
        hotspot_up(conf["passphrase"])  # portal still useful over Ethernet/USB if the AP fails
    return serve(a.host, a.port)


if __name__ == "__main__":
    sys.exit(main())
