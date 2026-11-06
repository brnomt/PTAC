#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PTAC docs-vs-code auditor.

Verifica MECÁNICAMENTE que la documentación (*.md) no derive del código.
El código es la fuente de verdad: las constantes se extraen por regex de

  * ptac/config.py            (PAYLOAD_MAX_SIZE, ARQ_WINDOW_SIZE, RS_*, ...)
  * firmware/main.py          (FIRMWARE_VERSION, CMD_*, ST_*)
  * ptac/radio/cc1101.py      (CMD_*/ST_* del lado host)

y luego se barren los Markdown del repo buscando afirmaciones que las
contradigan.  Cualquier infracción sale listada como `fichero:línea` y el
proceso termina con código de salida != 0 (nº de infracciones, o 1 si hay
alguna), de modo que la deriva no puede volver a entrar sin que un test o un
CI lo detecte.

Comprobaciones:
  1. Constantes del código vs cifras citadas en los docs (payloads prohibidos
     138/154/193 como tamaño de chunk, ventana "8", versiones de firmware que
     no sean la vigente, 4-GFSK, CRC-32, SPI 4 MHz / 4.0 Mbps, 115200 como
     UART vigente, nº de tests vía `pytest --collect-only`, y cualquier
     `CONSTANTE = valor` que contradiga al código).
  2. Símbolos fantasma que no deben aparecer en los docs (IPhysicalLayer,
     clases inexistentes, mecanismos nunca implementados).
  3. Tablas de comandos UART: toda tabla debe incluir CMD_RX = 0x13 (nunca
     0x03) y ningún doc puede afirmar un rango 0x01–0x0x como exhaustivo.
  4. Frecuencia: la fórmula 2^24 de la palabra FREQ es deriva (la real es 2^16).

Uso:
    python3 tools/docs_audit.py                # auditoría completa
    python3 tools/docs_audit.py --fix-hints    # además sugiere el valor correcto
    python3 tools/docs_audit.py --root DIR     # otro raíz de repo

Sin dependencias nuevas: sólo Python stdlib.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

# --------------------------------------------------------------------------
# Exclusiones: históricos y material fuera del alcance de la auditoría.
# (docs/BITACORA_* son registros fechados; DIFF_docx_vs_md_* es un diff
# histórico; Bugs-report/ y ptac_analysis_report.md son snapshots de bugs;
# premortem/ es una transcripción fechada 2026-05-30 — editarla falsearía un
# registro histórico, igual que las bitácoras.)
# --------------------------------------------------------------------------
EXCLUDE_DIR_PARTS = ("Bugs-report", "premortem", ".git", "node_modules", "__pycache__")
# AUDIT_DOCS_VS_CODE.md es este propio informe de contrastación: documenta los
# valores CORREGIDOS citando también los antiguos (columna «decía»), así que
# escanearlo sería circular.
EXCLUDE_FILE_NAMES = (
    "ptac_analysis_report.md",
    "repomix-output.xml",
    "AUDIT_DOCS_VS_CODE.md",
)
EXCLUDE_NAME_PREFIXES = ("BITACORA_", "DIFF_docx_vs_md_")

# --------------------------------------------------------------------------
# Símbolos fantasma: no existen en el código.  Cualquier aparición en un doc
# = deriva.  (Interfaces inventadas, clases que nunca se escribieron,
# mecanismos descritos pero no implementados.)
# --------------------------------------------------------------------------
PHANTOM_SYMBOLS = (
    "IPhysicalLayer",
    "ILinkLayer",
    "ITransportLayer",
    "IApplicationLayer",
    "IPTACService",
    "META_SENT",
    "META_ACKED",
    "WAIT_FILE_ACK",
    "smoke_test.py",
    "LZ4Compressor",
    "IntegrityVerifier",
    "NodeStatus",
    "ptac-node",
    "lib-application",
)

# Marcadores de contexto histórico: las líneas que los contienen describen el
# pasado (changelogs, migraciones, comparaciones con lo obsoleto) y por tanto
# pueden citar cifras viejas sin que sean deriva.
HISTORICAL_MARKERS = re.compile(
    r"superseded|obsolet|hist[oó]ric|retired|legacy|\bold\b|antigu|previa|previo|"
    r"reemplazad|ya no|\bwas\b|\bwere\b|\bera\b|\bfue\b|snapshot|instantánea|"
    r"registro|sprint\s*\d|movido|moved|texto/hex|text/hex|hex@|hex @|ascii-hex|"
    r"≤\s*0\.|\(\s*histórico\s*\)|estimaci[oó]n|descontinu",
    re.IGNORECASE,
)

# Entradas de changelog fechadas ("- 2026-08-28: ..."): registros históricos.
DATED_LOG_LINE = re.compile(r"^\s*(?:[-*]\s+|>\s*)?(?:20\d\d-\d\d-\d\d|20\d\d/\d\d/\d\d)")

# Contexto "versión del firmware PTAC" (para no confundir con la versión de
# MicroPython u otras librerías citadas).
FW_CTX_FWD = re.compile(r"(?:firmware|fw\b|FIRMWARE_VERSION)[^\n]{0,60}?v?(\d+\.\d+\.\d+)")
FW_CTX_BACK = re.compile(r"v?(\d+\.\d+\.\d+)[^\n]{0,25}?(?:firmware|fw\b)")
FW_NOT_FW_TOKEN = re.compile(
    r"micropython|rpi_pico|pico-|python|sdk", re.IGNORECASE
)


# ==========================================================================
# 1. FUENTE DE VERDAD: extracción de constantes del código (regex)
# ==========================================================================

def _strip_comment(rhs: str) -> str:
    return rhs.split("#", 1)[0].strip()


def extract_config_constants(config_py: Path) -> dict:
    """Extrae las constantes numéricas de ptac/config.py con regex.

    Las asignaciones triviales (`NAME = 240`) se leen directamente; las
    derivadas (`RS_PARITY = RS_NSymbols - RS_NDATA`, `... // 2`) se evalúan
    aritméticamente sobre las ya conocidas.  `PAYLOAD_MAX_SIZE` se calcula con
    la misma fórmula que el código (RS_NDATA - CRC_BYTES - ARQ_HEADER_BYTES -
    SESSION_ID_BYTES), tomando el resultado del comentario del código si
    existe.
    """
    src = config_py.read_text(encoding="utf-8")
    consts: dict[str, int] = {}

    # Resultado ya escrito en el comentario de PAYLOAD_MAX_SIZE: "# 178 - 2 - 6 - 8 = 162"
    m = re.search(
        r"PAYLOAD_MAX_SIZE\s*=\s*_derive_payload_max_size\(\)\s*#\s*[\d\s\-+*/]+\s*=\s*(\d+)",
        src,
    )
    if m:
        consts["PAYLOAD_MAX_SIZE"] = int(m.group(1))

    assign_re = re.compile(r"^\s*([A-Z][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$", re.MULTILINE)
    for m in assign_re.finditer(src):
        name, rhs = m.group(1), _strip_comment(m.group(2))
        if name in consts:
            continue
        if re.fullmatch(r"\d[\d_]*", rhs):
            consts[name] = int(rhs.replace("_", ""))
            continue
        # Expresión aritmética simple sobre constantes ya conocidas.
        if re.fullmatch(r"[\w\s+\-*/%()]+", rhs):
            expr = rhs
            for key, val in sorted(consts.items(), key=lambda kv: -len(kv[0])):
                expr = re.sub(rf"\b{key}\b", str(val), expr)
            if re.fullmatch(r"[\d\s+\-*/%()]+", expr):
                try:
                    consts[name] = int(eval(expr, {"__builtins__": {}}, {}))  # noqa: S307 — expr saneada
                except Exception:
                    pass

    if "PAYLOAD_MAX_SIZE" not in consts:
        # Fallback: misma fórmula que _derive_payload_max_size().
        try:
            consts["PAYLOAD_MAX_SIZE"] = (
                consts["RS_NDATA"]
                - consts["CRC_BYTES"]
                - consts["ARQ_HEADER_BYTES"]
                - consts["SESSION_ID_BYTES"]
            )
        except KeyError:
            pass
    return consts


def extract_firmware_version(main_py: Path) -> str:
    src = main_py.read_text(encoding="utf-8")
    m = re.search(r'^\s*FIRMWARE_VERSION\s*=\s*["\']([^"\']+)["\']', src, re.MULTILINE)
    if not m:
        raise SystemExit(f"No se encontró FIRMWARE_VERSION en {main_py}")
    return m.group(1)


def extract_cmd_tables(*py_files: Path) -> dict:
    """Extrae CMD_* / ST_* (nombre -> opcode) de firmware/main.py y
    ptac/radio/cc1101.py.  Un desacuerdo entre ambos ficheros es, en sí mismo,
    una infracción de coherencia (se devuelve en `conflicts`)."""
    values: dict[str, int] = {}
    origin: dict[str, Path] = {}
    conflicts: list[str] = []
    for path in py_files:
        src = path.read_text(encoding="utf-8")
        for m in re.finditer(
            r"^\s*((?:CMD|ST)_[A-Z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+|\d+)", src, re.MULTILINE
        ):
            name, val = m.group(1), int(m.group(2), 0)
            if name in values and values[name] != val:
                conflicts.append(
                    f"{path.name}: {name} = {val:#04x} contradice {values[name]:#04x} en {origin[name].name}"
                )
                continue
            values[name] = val
            origin[name] = path
    return {"values": values, "conflicts": conflicts}


def collect_test_count(root: Path) -> tuple[int, str]:
    """Nº de tests reales: `pytest --collect-only` sobre tests/, con fallback
    a contar `def test_*` bajo tests/ si pytest no está disponible."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/", "-q", "--collect-only"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=120,
        )
        m = re.search(r"(\d+)\s+tests?\s+collected", proc.stdout)
        if m:
            return int(m.group(1)), "pytest --collect-only"
    except Exception:
        pass
    n = 0
    for path in (root / "tests").rglob("*.py"):
        n += len(re.findall(r"^\s*def\s+test_", path.read_text(encoding="utf-8"), re.MULTILINE))
    return n, "conteo de def test_* en tests/"


# ==========================================================================
# 2. BARRIDO DE DOCUMENTOS
# ==========================================================================

def iter_doc_files(root: Path):
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if any(part in EXCLUDE_DIR_PARTS for part in rel.parts):
            continue
        if path.name in EXCLUDE_FILE_NAMES:
            continue
        if path.name.startswith(EXCLUDE_NAME_PREFIXES):
            continue
        yield rel, path


class Violations:
    def __init__(self, fix_hints: bool):
        self.items: list[tuple[str, int, str, str]] = []  # (fichero, línea, categoría, msg)
        self.fix_hints = fix_hints

    def add(self, rel: str, lineno: int, category: str, msg: str, hint: str = ""):
        self.items.append((rel, lineno, category, msg if not hint or not self.fix_hints else f"{msg} → sugerencia: {hint}"))

    def __len__(self):
        return len(self.items)


def mask_legit_rs(line: str) -> str:
    """Enmascara referencias legítimas al código madre RS(255,193) para que el
    chequeo de tamaños de chunk no las confunda con un payload de 193 B."""
    line = re.sub(r"RS\(\s*255\s*,\s*193\s*\)", "RS(255,XXX)", line)
    line = re.sub(r"\b62\s*/\s*193\b", "62/XXX", line)
    return line


def check_docs(root: Path, truth: dict, v: Violations):
    consts = truth["consts"]
    fw_version = truth["fw_version"]
    cmd = truth["cmd"]
    test_count = truth["test_count"]

    payload, window = consts["PAYLOAD_MAX_SIZE"], consts["ARQ_WINDOW_SIZE"]
    rs_n, rs_k = consts["RS_NSymbols"], consts["RS_NDATA"]

    # Tablas de comandos UART por fichero: [(línea, nombre, opcode)]
    cmd_rows: dict[str, list[tuple[int, str, int]]] = {}

    for rel, path in iter_doc_files(root):
        rels = str(rel)
        for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = raw

            # ---- 2.1 Símbolos fantasma -----------------------------------
            for sym in PHANTOM_SYMBOLS:
                if sym in line:
                    v.add(rels, lineno, "fantasma",
                          f"símbolo fantasma `{sym}` (no existe en el código)",
                          f"describir la realidad: única ABC real `CC1101RadioBase` (ptac/radio/cc1101.py); "
                          f"el desacoplamiento es por convención de imports, no por interfaces/clases inventadas")

            historical = bool(HISTORICAL_MARKERS.search(line) or DATED_LOG_LINE.match(line))

            # ---- 2.2 Payloads prohibidos como tamaño de chunk -------------
            masked = mask_legit_rs(line)
            for m in re.finditer(r"\b(138|154|193)\s*(?:B\b|bytes?\b)", masked):
                v.add(rels, lineno, "payload",
                      f"tamaño de chunk/payload prohibido {m.group(1)} B (vigente PAYLOAD_MAX_SIZE = {payload} B)",
                      f"chunk ≤{payload} B")
            for m in re.finditer(
                r"(?:chunks?|payloads?|fragments?|fragmentaci[oó]n|tramas?|paquetes?)[^\n]{0,30}?\b(138|154|193)\b",
                masked, re.IGNORECASE,
            ):
                v.add(rels, lineno, "payload",
                      f"tamaño de chunk/payload prohibido {m.group(1)} (vigente PAYLOAD_MAX_SIZE = {payload} B)",
                      f"chunk ≤{payload} B")
            for m in re.finditer(r"(?:≤|<|&lt;)\s*\**\s*(138|154|193)\b", masked):
                v.add(rels, lineno, "payload",
                      f"cota de tamaño prohibida ≤{m.group(1)} (vigente PAYLOAD_MAX_SIZE = {payload} B)",
                      f"≤{payload}")

            # ---- 2.3 Ventana ARQ ------------------------------------------
            for pat, label in (
                (r"\bventana\s+(?:de\s+)?\**\s*8\b", "ventana 8"),
                (r"\bwindow\s*(?:size)?\s*[:=]?\s*\(?\s*\**\s*8\b", "window 8"),
                (r"\bwindow of 8\b", "window of 8"),
            ):
                if re.search(pat, line, re.IGNORECASE):
                    v.add(rels, lineno, "ventana",
                          f"ventana ARQ {label} (vigente ARQ_WINDOW_SIZE = {window})",
                          f"ventana {window}, block ACK cada {consts.get('ARQ_ACK_EVERY', window)}")

            # ---- 2.4 Versión de firmware ----------------------------------
            for regex in (FW_CTX_FWD, FW_CTX_BACK):
                for m in regex.finditer(line):
                    ver = m.group(1)
                    prefix = line[max(0, m.start() - 30):m.start()]
                    if FW_NOT_FW_TOKEN.search(prefix):
                        continue  # versión de MicroPython/SDK, no del firmware PTAC
                    # Referencias a secciones/tablas («§4.5.3», «sección 4.5.3»)
                    # no son versiones de firmware.
                    window = line[max(0, m.start() - 40):m.end() + 25]
                    if re.search(r"§|secci[oó]n|cap[ií]tulo|tabla|figura|apartado",
                                 window, re.IGNORECASE):
                        continue
                    if ver == fw_version or historical:
                        continue
                    v.add(rels, lineno, "firmware",
                          f"versión de firmware `{ver}` no vigente (FIRMWARE_VERSION = {fw_version})",
                          f"v{fw_version}")

            # ---- 2.5 Modulación / CRC / SPI / UART ------------------------
            if re.search(r"\b4[-\s]?GFSK\b", line, re.IGNORECASE):
                v.add(rels, lineno, "modulación",
                      "4-GFSK (vigente 2-GFSK)", "2-GFSK")
            if re.search(r"\bCRC-?32\b", line, re.IGNORECASE):
                v.add(rels, lineno, "crc",
                      "CRC-32 (vigente CRC-16-CCITT poly 0x1021)", "CRC-16-CCITT")
            if re.search(r"SPI[^\n]{0,12}(?:4(?:\.0)?\s*MHz|4\s*Mbps)", line, re.IGNORECASE):
                v.add(rels, lineno, "spi",
                      "SPI a 4 MHz/4 Mbps (vigente SPI 8 MHz)", "SPI 8 MHz")
            if re.search(r"\b115200\b", line) and not historical:
                v.add(rels, lineno, "uart",
                      "115200 como UART vigente (vigente UART binaria 921600 8N1)",
                      "921600 8N1; citar 115200 sólo como histórico hex@115200")

            # ---- 2.6 Nº de tests ------------------------------------------
            for m in re.finditer(
                r"(\d+)\s*\**\s*(?:unit(?:/integration)?\s+)?(?:tests?|pruebas)\b", line
            ):
                claimed = int(m.group(1))
                if claimed >= 100 and claimed != test_count:
                    v.add(rels, lineno, "tests",
                          f"nº de tests {claimed} != {test_count} real (pytest)",
                          f"{test_count} tests")
            for m in re.finditer(r"(\d+)\s*\+\s*E2E\b", line):
                claimed = int(m.group(1))
                if claimed >= 100 and claimed != test_count:
                    v.add(rels, lineno, "tests",
                          f"nº de tests {claimed} + E2E != {test_count} real (pytest)",
                          f"{test_count} + E2E 9")

            # ---- 2.7 `CONSTANTE = valor` en contradicción con el código ----
            for name in (
                "PAYLOAD_MAX_SIZE", "ARQ_WINDOW_SIZE", "ARQ_MAX_RETRIES",
                "RS_NSymbols", "RS_NDATA", "RS_MAX_CORRECT", "INTERLEAVE_DEPTH",
                "SESSION_ID_BYTES", "ARQ_HEADER_BYTES", "MAX_FILE_SIZE",
            ):
                if name not in consts:
                    continue
                for m in re.finditer(
                    rf"\b{name}\s*[=≈]\s*\**\s*([\d][\d_,\.]*)", line
                ):
                    claimed = int(re.sub(r"[_,\.]", "", m.group(1)))
                    if claimed != consts[name]:
                        v.add(rels, lineno, "constante",
                              f"`{name} = {m.group(1)}` contradice el código ({name} = {consts[name]})",
                              f"{name} = {consts[name]}")

            # ---- 2.8 RS(255,193) como código de cable ---------------------
            if re.search(r"RS\(\s*255\s*,\s*193\s*\)", line) and not re.search(
                r"acortamiento|shortened|derivad|hipot[eé]tic|hypothetic|cl[aá]sic|classic|"
                r"\bvs\b|\by no\b|ser[ií]a|would|mother|madre|padre|parent",
                line, re.IGNORECASE,
            ):
                v.add(rels, lineno, "rs",
                      f"RS(255,193) presentado sin matizar como código de cable (el vigente es RS({rs_n},{rs_k}))",
                      f"RS({rs_n},{rs_k}) acortado de RS(255,193)")

            # ---- 2.9 Frecuencia: fórmula 2^24 de la palabra FREQ ----------
            if re.search(r"2\^24|2²⁴|2\*\*24", line) and re.search(
                r"FREQ|frecuencia|frequency|palabra|word", line, re.IGNORECASE
            ):
                v.add(rels, lineno, "frecuencia",
                      "fórmula 2^24 para la palabra FREQ (la real es 2^16)",
                      "FREQ = f · 2^16 / f_XOSC; 0x10B14D sintetiza 434,007 MHz")

            # ---- 2.10 Tablas de comandos UART -----------------------------
            if line.lstrip().startswith("|"):
                cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
                names = [c for c in cells if re.fullmatch(r"(?:CMD|ST)_[A-Z0-9_]+", c)]
                shorts = [c for c in cells if re.fullmatch(
                    r"INIT|TX|RX|RSSI|STATUS|RESET|SLEEP|WAKE|VER|MORSE|REPL|RXINFO|FREQOFF|ECHO|"
                    r"OK|ERR|TIMEOUT|CRCFAIL|QUALITY", c)]
                ops = [int(c, 16) for c in cells if re.fullmatch(r"0x[0-9A-Fa-f]{1,2}", c)]
                if len(names) + len(shorts) == 1 and len(ops) == 1:
                    name = (names + shorts)[0]
                    cmd_rows.setdefault(rels, []).append((lineno, name, ops[0]))

            # ---- 2.11 CMD_RX = 0x03 como afirmación vigente ---------------
            if re.search(r"CMD_RX\s*(?:=|:|→|->)\s*`?0x03\b", line) and not historical:
                v.add(rels, lineno, "uart-cmd",
                      "CMD_RX = 0x03 afirmado como vigente (el opcode real es 0x13)",
                      "CMD_RX = 0x13")

            # ---- 2.12 Rangos de comandos "exhaustivos" --------------------
            # (Se salta si la propia línea ya sitúa CMD_RX = 0x13 fuera del
            # rango: "comandos 0x01–0x0E más CMD_RX = 0x13" es correcto.)
            if (
                re.search(r"0x01\s*(?:[–—-]|a\b|to\b|through\b)\s*0x(?:0[AaDd]|[0-9A-Fa-f])", line)
                and re.search(r"CMD|comand|command|opcode|UART", line, re.IGNORECASE)
                and not re.search(r"0x13|CMD_RX", line)
            ):
                v.add(rels, lineno, "uart-cmd",
                      "rango 0x01–0x0x afirmado como exhaustivo (CMD_RX = 0x13 y opcode 0x0E están fuera)",
                      "listar la tabla completa, incl. RX 0x13")

    # ---- Validación de tablas de comandos por fichero --------------------
    for rels, rows in cmd_rows.items():
        cmd_like = [(ln, n, op) for ln, n, op in rows if not n.startswith("ST_") and n not in
                    ("OK", "ERR", "TIMEOUT", "CRCFAIL", "QUALITY")]
        if len(cmd_like) < 3:
            continue  # no es una tabla de comandos UART
        names_present = {n.removeprefix("CMD_") for _, n, _ in cmd_like}
        rx_rows = [(ln, n, op) for ln, n, op in cmd_like if n.removeprefix("CMD_") == "RX"]
        if not rx_rows:
            v.add(rels, cmd_like[0][0], "uart-cmd",
                  "tabla de comandos UART sin fila RX = 0x13 (CMD_RX)",
                  f"añadir RX | 0x{cmd.get('CMD_RX', 0x13):02X}")
        for ln, n, op in cmd_like:
            key = n if n.startswith("CMD_") else "CMD_" + n
            if key in cmd and op != cmd[key]:
                v.add(rels, ln, "uart-cmd",
                      f"{n} = {op:#04x} contradice el código ({key} = {cmd[key]:#04x})",
                      f"{n} = {cmd[key]:#04x}")
        # Filas ST_* en ficheros con tabla de comandos
        for ln, n, op in rows:
            key = n if n.startswith("ST_") else "ST_" + n
            if key in cmd and op != cmd[key]:
                v.add(rels, ln, "uart-st",
                      f"{n} = {op:#04x} contradice el código ({key} = {cmd[key]:#04x})",
                      f"{n} = {cmd[key]:#04x}")


# ==========================================================================
# 3. MAIN
# ==========================================================================

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auditoría docs-vs-código de PTAC")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="raíz del repo (por defecto: padre de tools/)")
    parser.add_argument("--fix-hints", action="store_true",
                        help="sugerir el valor correcto para cada infracción")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    consts = extract_config_constants(root / "ptac" / "config.py")
    fw_version = extract_firmware_version(root / "firmware" / "main.py")
    cmd_data = extract_cmd_tables(root / "firmware" / "main.py",
                                  root / "ptac" / "radio" / "cc1101.py")
    test_count, test_src = collect_test_count(root)

    truth = {
        "consts": consts,
        "fw_version": fw_version,
        "cmd": cmd_data["values"],
        "test_count": test_count,
    }

    print("PTAC · auditoría docs-vs-código")
    print(f"  raíz: {root}")
    print(f"  PAYLOAD_MAX_SIZE={consts.get('PAYLOAD_MAX_SIZE')}  "
          f"ARQ_WINDOW_SIZE={consts.get('ARQ_WINDOW_SIZE')}  "
          f"ARQ_ACK_EVERY={consts.get('ARQ_ACK_EVERY')}  "
          f"ARQ_MAX_RETRIES={consts.get('ARQ_MAX_RETRIES')}")
    print(f"  RS({consts.get('RS_NSymbols')},{consts.get('RS_NDATA')})  "
          f"parity={consts.get('RS_PARITY')}  t={consts.get('RS_MAX_CORRECT')}  "
          f"INTERLEAVE_DEPTH={consts.get('INTERLEAVE_DEPTH')}")
    print(f"  SESSION_ID_BYTES={consts.get('SESSION_ID_BYTES')}  "
          f"ARQ_HEADER_BYTES={consts.get('ARQ_HEADER_BYTES')}  "
          f"MAX_FILE_SIZE={consts.get('MAX_FILE_SIZE')}")
    print(f"  FIRMWARE_VERSION={fw_version}  CMD_RX={cmd_data['values'].get('CMD_RX', 0):#04x}")
    print(f"  tests: {test_count} ({test_src})")
    print()

    v = Violations(fix_hints=args.fix_hints)
    for conflict in cmd_data["conflicts"]:
        v.add("firmware/main.py + ptac/radio/cc1101.py", 0, "código", conflict)
    check_docs(root, truth, v)

    if v.items:
        print("INFRACCIONES:")
        for rels, lineno, category, msg in sorted(v.items):
            loc = f"{rels}:{lineno}" if lineno else rels
            print(f"  {loc}: [{category}] {msg}")
        print()
        print(f"TOTAL: {len(v)} infracción(es)")
        return len(v) if len(v) < 256 else 1

    print("TOTAL: 0 infracciones — la documentación es coherente con el código ✔")
    return 0


if __name__ == "__main__":
    sys.exit(main())
