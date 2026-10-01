#!/usr/bin/env python3
"""
PTAC Presentation v3 — Trío armónico: Mostaza · Cyan · Magenta
Fondo oscuro · jerarquía visual · sin overlaps
"""

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE
import os

# ═══════════════════════════════
# TRÍO ARMÓNICO
# ═══════════════════════════════
BG      = RGBColor(0x12, 0x12, 0x12)
BG2     = RGBColor(0x1C, 0x1C, 0x1C)
BG3     = RGBColor(0x24, 0x24, 0x24)
MUSTARD = RGBColor(0xD4, 0xA0, 0x17)   # primario
CYAN    = RGBColor(0x0E, 0xA5, 0xE9)   # secundario frío
MAGENTA = RGBColor(0xD9, 0x46, 0xEF)   # terciario cálido
WHITE   = RGBColor(0xF0, 0xF0, 0xF0)
SOFT    = RGBColor(0xC8, 0xC8, 0xC8)
MUTED   = RGBColor(0x80, 0x80, 0x80)
DARK    = RGBColor(0x12, 0x12, 0x12)
ORANGE  = RGBColor(0xE8, 0x8D, 0x2A)   # complemento (poco uso)

W = Inches(13.333)
H = Inches(7.5)

# ═══════════════════════════════
# HELPERS
# ═══════════════════════════════

def setbg(sl):
    sl.background.fill.solid()
    sl.background.fill.fore_color.rgb = BG

def rct(sl, l, t, w, h, fill=BG2, border=None):
    s = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, l, t, w, h)
    s.fill.solid(); s.fill.fore_color.rgb = fill
    if border: s.line.color.rgb = border; s.line.width = Pt(1.2)
    else: s.line.fill.background()
    return s

def rrct(sl, l, t, w, h, fill=BG2, border=MUSTARD, radius=0.05):
    s = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, l, t, w, h)
    s.fill.solid(); s.fill.fore_color.rgb = fill
    s.line.color.rgb = border; s.line.width = Pt(1.2)
    s.adjustments[0] = radius
    return s

def hln(sl, l, t, w, color=MUSTARD):
    s = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, l, t, w, Pt(2))
    s.fill.solid(); s.fill.fore_color.rgb = color; s.line.fill.background()

def vln(sl, l, t, h, color=MUTED):
    s = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, l, t, Pt(1), h)
    s.fill.solid(); s.fill.fore_color.rgb = color; s.line.fill.background()

def dot(sl, l, t, d, color):
    s = sl.shapes.add_shape(MSO_SHAPE.OVAL, l, t, Inches(d), Inches(d))
    s.fill.solid(); s.fill.fore_color.rgb = color; s.line.fill.background()

def tx(sl, text, l, t, w, h, size=13, bold=False, color=WHITE, align=PP_ALIGN.LEFT):
    tb = sl.shapes.add_textbox(l, t, w, h)
    tf = tb.text_frame; tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text; p.font.size = Pt(size); p.font.bold = bold
    p.font.color.rgb = color; p.alignment = align
    return tb

def bul(sl, items, l, t, w, h, size=11, color=SOFT):
    tb = sl.shapes.add_textbox(l, t, w, h)
    tf = tb.text_frame; tf.word_wrap = True
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if item == "": p.text = ""; p.space_after = Pt(1)
        else: p.text = f"▸ {item}"; p.font.size = Pt(size); p.font.color.rgb = color; p.space_after = Pt(2)
    return tb

def title_bar(sl, text, accent=MUSTARD):
    rct(sl, Inches(0), Inches(0), W, Inches(0.95), fill=accent)
    tx(sl, text, Inches(0.7), Inches(0.15), Inches(11.5), Inches(0.65), size=28, bold=True, color=DARK)
    hln(sl, Inches(0), Inches(0.95), W, color=CYAN)

def ft(sl, num):
    hln(sl, Inches(0.4), Inches(7.1), Inches(12.5), color=MUTED)
    tx(sl, f"PTAC  ·  Bruno Moraga Torres  ·  Portafolio de Proyecto 2026  ·  {num}/11",
       Inches(0.5), Inches(7.17), Inches(12), Inches(0.2), size=7, color=MUTED)

def card(sl, title, items, l, t, w, h, accent=MUSTARD, tsize=13, bsize=10):
    rrct(sl, l, t, w, h, border=accent)
    tx(sl, title, l+Inches(0.2), t+Inches(0.1), w-Inches(0.4), Inches(0.3), size=tsize, bold=True, color=accent)
    if items:
        bul(sl, items, l+Inches(0.2), t+Inches(0.45), w-Inches(0.4), h-Inches(0.6), size=bsize, color=SOFT)

def big(sl, num, label, l, t, color=MUSTARD):
    tx(sl, str(num), l, t, Inches(1.4), Inches(0.5), size=30, bold=True, color=color, align=PP_ALIGN.CENTER)
    tx(sl, label, l, t+Inches(0.5), Inches(1.4), Inches(0.25), size=8, color=MUTED, align=PP_ALIGN.CENTER)

def lbl(sl, text, l, t, w=Inches(4), color=MUSTARD):
    tx(sl, text.upper(), l, t, w, Inches(0.25), size=8, bold=True, color=color)


# ══════════════════════════════════════════
# BUILD
# ══════════════════════════════════════════
prs = Presentation()
prs.slide_width = W; prs.slide_height = H
pn = 0

# ── SLIDE 1 · PORTADA ────────────────────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)

rct(sl, Inches(0), Inches(0), Inches(0.1), H, fill=MUSTARD)
rct(sl, Inches(10), Inches(0), Inches(3.333), Inches(0.06), fill=MAGENTA)
rct(sl, Inches(11.5), Inches(0.06), Inches(1.833), Inches(0.04), fill=CYAN)

tx(sl, "PTAC", Inches(1.0), Inches(1.2), Inches(8), Inches(1.2), size=76, bold=True, color=MUSTARD)
hln(sl, Inches(1.0), Inches(2.4), Inches(6.5), color=CYAN)
tx(sl, "Protocolo de Transmisión de Archivos Críticos", Inches(1.0), Inches(2.7), Inches(8), Inches(0.5), size=24, color=WHITE)
tx(sl, "Sistema Embebido P2P Descentralizado · Comunicación Íntegra en Emergencias",
   Inches(1.0), Inches(3.3), Inches(8), Inches(0.4), size=14, color=MUTED)

# Key specs column
specs = [("433.95 MHz", "Frecuencia operativa", MUSTARD),
         ("4-GFSK", "Modulación", CYAN),
         ("250 kbps", "Raw bitrate", CYAN),
         ("4 Capas", "Arquitectura propia", MAGENTA)]
for i, (v, l, c) in enumerate(specs):
    y = Inches(4.4 + i*0.65)
    tx(sl, v, Inches(9.2), y, Inches(3), Inches(0.3), size=18, bold=True, color=c, align=PP_ALIGN.RIGHT)
    tx(sl, l, Inches(9.2), y+Inches(0.3), Inches(3), Inches(0.2), size=9, color=MUTED, align=PP_ALIGN.RIGHT)

rct(sl, Inches(0), Inches(6.5), W, Inches(1.0), fill=RGBColor(0x18,0x18,0x18))
tx(sl, "BRUNO MORAGA TORRES", Inches(1.0), Inches(6.62), Inches(5), Inches(0.3), size=15, bold=True, color=CYAN)
tx(sl, "Ingeniería de Software II  ·  Portafolio de Proyecto  ·  2026", Inches(1.0), Inches(6.95), Inches(5), Inches(0.2), size=9, color=MUTED)

# ── SLIDE 2 · CONTEXTUALIZACIÓN ──────────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Contextualización"); ft(sl, pn)

card(sl, "El Problema: Zonas de Silencio Digital", [
    "Catástrofes naturales colapsan infraestructura de telecomunicaciones",
    "Equipos de primera respuesta (Bomberos, SAR, SENAPRED) quedan aislados",
    "Imposibilidad de compartir mapas tácticos, planos, reportes médicos",
    "Tecnologías actuales insuficientes: LoRa (~300 bps), Starlink (costoso)",
], Inches(0.4), Inches(1.2), Inches(6.1), Inches(2.2), accent=MAGENTA, tsize=14)

card(sl, "La Solución: PTAC", [
    "Sistema embebido de radiofrecuencia P2P descentralizado",
    "Opera en 433.95 MHz — sin depender de infraestructura externa",
    "Hardware accesible: Pi Zero 2W · RP2040 · CC1101",
    "4 capas propias: Física → Enlace → Transporte → Aplicación",
    "Prioriza Integridad · Robustez · Transparencia sobre velocidad",
], Inches(6.9), Inches(1.2), Inches(6.1), Inches(2.2), accent=CYAN, tsize=14)

hln(sl, Inches(0.4), Inches(3.65), Inches(12.5), color=MUSTARD)

card(sl, "Objetivo General", [
    "Diseñar e implementar un sistema embebido de RF y un protocolo P2P",
    "que permita la transmisión descentralizada, íntegra y transparente",
    "de archivos críticos entre equipos de primera respuesta en Chile.",
], Inches(0.4), Inches(3.95), Inches(6.1), Inches(1.6), accent=MUSTARD, tsize=13, bsize=10)

card(sl, "Marco Normativo Chileno", [
    "Ley 18.168 — Ley General de Telecomunicaciones",
    "Decreto 523/2006 — Reglamento de Radioaficionados",
    "Res. Exenta 1985/2017 — Equipos Alcance Reducido",
    "Art. 36: Prohibición de cifrado → Autenticidad sin Ocultamiento",
], Inches(6.9), Inches(3.95), Inches(6.1), Inches(1.6), accent=CYAN, tsize=13, bsize=10)

big(sl, "≥98%", "Integridad\nLaboratorio", Inches(0.6), Inches(5.85), color=CYAN)
big(sl, "≥90%", "Integridad\nCampo", Inches(2.8), Inches(5.85), color=MAGENTA)

# ── SLIDE 3 · MODELO DE DESARROLLO ───────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Modelo de Desarrollo: Kanban + Modelo V"); ft(sl, pn)

cols = [
    ("El Desafío", MAGENTA, ["Hardware embebido + Firmware", "Protocolo de comunicación RF",
                             "Software de aplicación", "Plazos académicos estrictos", "Validación obligatoria por capa"]),
    ("Scrum + Kanban", MUSTARD, ["Sprints de 2-3 semanas", "Product Backlog → Sprint Backlog",
                                  "Tablero: To Do → In Progress → Testing → Done",
                                  "Planning · Daily · Review · Retro", "Burndown charts por iteración"]),
    ("Modelo V", CYAN, ["Verificación capa por capa", "Trazabilidad: reqs → diseño → pruebas",
                         "4 niveles: Unitarias → Integración → E2E → Campo",
                         "Criterio: Integridad ≥ 98% (lab)", "Smoke tests de 10 puntos"]),
]
for i, (t, c, items) in enumerate(cols):
    x = Inches(0.35 + i*4.35)
    card(sl, t, items, x, Inches(1.3), Inches(3.95), Inches(3.0), accent=c, tsize=14, bsize=10)
    if i < 2:
        a = sl.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, x+Inches(4.0), Inches(2.55), Inches(0.28), Inches(0.22))
        a.fill.solid(); a.fill.fore_color.rgb = c; a.line.fill.background()

hln(sl, Inches(0.35), Inches(4.55), Inches(12.6), color=CYAN)
rrct(sl, Inches(0.35), Inches(4.8), Inches(12.6), Inches(2.3), fill=BG2, border=MUTED)
tx(sl, "La combinación es necesaria:", Inches(0.6), Inches(4.95), Inches(12), Inches(0.3), size=13, bold=True, color=MUSTARD)
tx(sl, "El proyecto atraviesa hardware, firmware, protocolo y aplicación. Cada capa debe validarse de forma aislada (Modelo V) mientras se avanza de forma iterativa con entregables concretos (Scrum + Kanban). La naturaleza del proyecto —sistema embebido de RF con requisitos de integridad críticos— exige trazabilidad en cada nivel antes de la integración final.",
   Inches(0.6), Inches(5.3), Inches(12), Inches(1.4), size=11, color=SOFT)

# ── SLIDE 4 · PRODUCT BACKLOG ────────────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Product Backlog"); ft(sl, pn)

backlog = [
    ("R001", "Topología P2P descentralizada", "HU001", MUSTARD),
    ("R002", "Datos en texto plano (sin cifrado, Ley 18.168)", "HU001", MUSTARD),
    ("R003", "Fragmentación y reensamblaje de archivos", "HU001", MUSTARD),
    ("R004", "ARQ Selective-Repeat (control de flujo)", "HU003", MUSTARD),
    ("R005", "FEC Reed-Solomon RS(255,193)", "HU002", CYAN),
    ("R006", "CRC-16 por frame de enlace", "HU002", CYAN),
    ("R007", "SHA-256 end-to-end", "HU002", CYAN),
    ("R008", "Compresión LZ4 antes de transmitir", "HU001", CYAN),
    ("R009", "Frecuencia de operación 433.95 MHz", "HU001", CYAN),
    ("R010", "Modulación 4-GFSK a 250 kbps raw", "HU001", CYAN),
    ("R011", "Sesiones SYN / DATA / END", "HU001", MAGENTA),
    ("R012", "HMAC-SHA256/64 opcional", "HU002", MAGENTA),
    ("R013", "Comunicación SPI CC1101 ↔ RP2040", "HU001", MAGENTA),
    ("R014", "Host principal: Raspberry Pi Zero 2W", "HU001", MAGENTA),
    ("R015", "Archivos de hasta ~7.5 MB", "HU001", MAGENTA),
    ("R016", "Error 0x01 — timeout SYN-ACK", "HU003", MAGENTA),
    ("R017", "Error 0x05 — hash SHA-256 no coincide", "HU002", MAGENTA),
    ("R018", "Error 0x04 — frame irreparable por RS", "HU002", MUTED),
    ("R019", "Padding virtual de 66 bytes en Capa Enlace", "—", MUTED),
    ("R020", "Arquitectura estructurada en 4 capas", "—", MUTED),
]

# Three visible columns
col_data = [
    ("ALTA", Inches(0.3), backlog[:10], MUSTARD),
    ("MEDIA", Inches(4.55), backlog[10:17], CYAN),
    ("BAJA", Inches(8.8), backlog[17:], MAGENTA),
]
for label, x, items, accent in col_data:
    lbl(sl, f"PRIORIDAD {label}", x, Inches(1.1), color=accent)
    hln(sl, x, Inches(1.35), Inches(4.1), color=accent)
    for ri, (rid, desc, hu, _) in enumerate(items):
        y = Inches(1.5 + ri*0.53)
        tx(sl, rid, x, y, Inches(0.6), Inches(0.2), size=7, bold=True, color=accent)
        tx(sl, desc, x+Inches(0.6), y, Inches(2.9), Inches(0.2), size=7, color=SOFT)
        tx(sl, hu, x+Inches(3.5), y, Inches(0.55), Inches(0.2), size=7, color=MUTED, align=PP_ALIGN.RIGHT)


# ── SLIDE 5 · HISTORIAS DE USUARIO ───────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Historias de Usuario"); ft(sl, pn)
tx(sl, "Planning Poker  ·  Escala Fibonacci  ·  Priorización por consenso técnico",
   Inches(0.5), Inches(1.15), Inches(8), Inches(0.25), size=11, color=MUTED)

hus = [
    ("HU001", "Operador Emisor", "13 pts", MUSTARD, [
        "Transmitir un archivo crítico (mapa táctico, plano estructural)",
        "de forma fragmentada y comprimida con LZ4",
        "", "Criterios de Aceptación:",
        "▸ Archivo ≤ 7.5 MB   ▸ Compresión LZ4 exitosa",
        "▸ Inicio de sesión con SYN   ▸ Fragmentación en Capa Transporte",
        "", "Núcleo del PTAC. Integra hardware RF + software de transporte.",
    ]),
    ("HU002", "Operador Receptor", "8 pts", CYAN, [
        "Validar la integridad del archivo recibido",
        "mediante SHA-256 y CRC-16",
        "", "Criterios de Aceptación:",
        "▸ Validación CRC-32 por trama   ▸ SHA-256 sobre archivo ensamblado",
        "▸ Error 0x05 si hash no coincide   ▸ Notificación al emisor",
        "", "Carga de hashing criptográfico. Asume recepción ya lograda por HU001.",
    ]),
    ("HU003", "Administrador de Red", "5 pts", MAGENTA, [
        "Manejar control de flujo con ARQ Selective-Repeat",
        "y detectar timeouts en canal degradado",
        "", "Criterios de Aceptación:",
        "▸ Control de ACK/NACK en ventana de 8 frames",
        "▸ Error 0x01 en timeout   ▸ Error 0x03 al tope de reintentos",
        "", "FSM sobre arquitectura validada. Lógica condicional estructurada.",
    ]),
]
for i, (hid, role, pts, accent, items) in enumerate(hus):
    x = Inches(0.3 + i*4.35)
    rrct(sl, x, Inches(1.6), Inches(4.05), Inches(5.5), fill=BG2, border=accent)
    rct(sl, x, Inches(1.6), Inches(4.05), Inches(0.6), fill=accent)
    tx(sl, f"{hid}  —  {role}", x+Inches(0.18), Inches(1.68), Inches(3.0), Inches(0.28), size=11, bold=True, color=DARK)
    tx(sl, pts, x+Inches(2.9), Inches(1.68), Inches(1.0), Inches(0.28), size=18, bold=True, color=DARK, align=PP_ALIGN.RIGHT)
    # Body items
    y_base = Inches(2.35)
    for li, line in enumerate(items):
        if line == "":
            continue
        c = CYAN if line.startswith("▸") else SOFT
        sz = 9 if line.startswith("▸") else 10
        tx(sl, line, x+Inches(0.18), y_base + Inches(li*0.3), Inches(3.7), Inches(0.28), size=sz, color=c)


# ── SLIDE 6 · HERRAMIENTAS DE GESTIÓN ────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Herramientas de Gestión: Fizzy + Gitea"); ft(sl, pn)

card(sl, "Fizzy — Gestión Visual de Proyecto", [
    "Tablero Kanban con columnas personalizadas",
    "Flujo: To Do → In Progress → Testing → Done",
    "Seguimiento de Sprints con burndown charts",
    "Asignación de tareas por iteración",
    "Vinculación con issues del repositorio Gitea",
], Inches(0.4), Inches(1.3), Inches(6.1), Inches(2.5), accent=MAGENTA, tsize=14)

card(sl, "Gitea — Control de Versiones", [
    "Repositorio Git auto-alojado (on-premise)",
    "Trabajo 100% offline — filosofía PTAC",
    "Pull Requests, revisión de código, documentación",
    "Estructura: firmware/  ·  protocol/  ·  tests/  ·  docs/",
], Inches(6.9), Inches(1.3), Inches(6.1), Inches(2.5), accent=CYAN, tsize=14)

hln(sl, Inches(0.4), Inches(4.05), Inches(12.5), color=MUSTARD)

tools = [
    ("VS Code", "Editor principal · Python, Pico SDK, GitLens"),
    ("PlantUML / Mermaid", "Diagramas UML como código versionable"),
    ("LoopbackRadio", "Simulador RF interno — emula CC1101 con pérdida configurable"),
    ("RTL-SDR", "Inspección de espectro real en 433.95 MHz"),
    ("Pytest", "Framework de pruebas · smoke_test.py (10 pts) + test_e2e.py"),
    ("LibreOffice", "Generación de entregables DOCX / PDF"),
]
for i, (name, desc) in enumerate(tools):
    y = Inches(4.35 + i*0.44)
    tx(sl, name, Inches(0.6), y, Inches(2.8), Inches(0.22), size=10, bold=True, color=MUSTARD)
    tx(sl, desc, Inches(3.6), y, Inches(9.0), Inches(0.22), size=10, color=SOFT)


# ── SLIDE 7 · SPRINTS ────────────────────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Planificación de Sprints"); ft(sl, pn)
tx(sl, "5 meses  ·  Abril – Julio 2026  ·  6 Sprints  ·  Ciclo PMBOK",
   Inches(0.5), Inches(1.15), Inches(8), Inches(0.25), size=11, color=MUTED)

sprints = [
    ("SPRINT 0", "Abril S1-2", "2 sem", "Documentación, diseño detallado, preparación del entorno", MUSTARD),
    ("SPRINT 1", "Abril S3-5", "3 sem", "Simulación Python: RS, CRC, fragmentación, LoopbackRadio", CYAN),
    ("SPRINT 2", "Mayo S6-8", "3 sem", "Firmware Pi Pico para CC1101, driver SPI, frames físicos", CYAN),
    ("SPRINT 3", "May-Jun S9-11", "3 sem", "Integración end-to-end Pi Zero 2W ↔ Pi Pico, primeras transferencias", MAGENTA),
    ("SPRINT 4", "Junio S12-14", "3 sem", "Validación formal: FER, PDR, throughput, latencia", CYAN),
    ("SPRINT 5", "Jun-Jul S15-18", "4 sem", "Escritura final de tesis, revisión y entrega de portafolio", MUSTARD),
]
for i, (name, period, dur, desc, accent) in enumerate(sprints):
    y = Inches(1.55 + i*0.85)
    dot(sl, Inches(0.9), y+Inches(0.04), 0.18, accent)
    if i < len(sprints)-1:
        vln(sl, Inches(0.97), y+Inches(0.24), Inches(0.61), color=accent)
    tx(sl, name, Inches(1.4), y-Inches(0.02), Inches(1.5), Inches(0.25), size=10, bold=True, color=accent)
    tx(sl, period, Inches(2.9), y-Inches(0.02), Inches(2.2), Inches(0.25), size=8, color=MUTED)
    tx(sl, desc, Inches(5.1), y-Inches(0.02), Inches(7.0), Inches(0.6), size=9, color=SOFT)
    # status icon on right
    status = "●" if i < 3 else ("◐" if i == 3 else "○")
    sc = accent if i < 3 else (MAGENTA if i == 3 else MUTED)
    tx(sl, status, Inches(11.8), y+Inches(0.0), Inches(0.8), Inches(0.3), size=12, color=sc, align=PP_ALIGN.CENTER)

hln(sl, Inches(0.5), Inches(6.7), Inches(12.3), color=MUTED)
phases = [("Inicio", MUSTARD), ("Planificación", CYAN), ("Ejecución", CYAN), ("Monitoreo", MAGENTA), ("Cierre", MUTED)]
for i, (ph, c) in enumerate(phases):
    x = Inches(0.7 + i*2.5)
    dot(sl, x, Inches(6.85), 0.08, c)
    tx(sl, ph, x+Inches(0.15), Inches(6.82), Inches(2.0), Inches(0.2), size=8, color=c)


# ── SLIDE 8 · LENGUAJES Y STACK ──────────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Lenguajes y Stack Tecnológico"); ft(sl, pn)

layers = [
    ("CAPA FÍSICA", "C++ / Pico SDK  ·  MicroPython", [
        "CC1101: 4-GFSK @ 250 kbps, 433.95 MHz, sync 0xD391",
        "SPI ≤ 4 MHz con RP2040 · Cortex-M0+ @ 133 MHz",
    ], MAGENTA),
    ("CAPA DE ENLACE", "Python + C (reedsolo)", [
        "RS(255,193) — 31 bytes corregibles · código acortado",
        "CRC-16-CCITT (0x1021) + interleaving depth 16",
    ], CYAN),
    ("CAPA DE TRANSPORTE", "Python 3.x", [
        "ARQ Selective-Repeat con ventana deslizante (size 8)",
        "Timeouts EWMA · máx 5 reintentos · sesiones SYN→DATA→END",
    ], MUSTARD),
    ("CAPA DE APLICACIÓN", "Python 3.x", [
        "Compresión LZ4 (bloques 64 KB) + SHA-256 end-to-end",
        "HMAC-SHA256/64 opcional · FileMetadata JSON",
    ], MAGENTA),
    ("PERSISTENCIA", "SQLite 3 (WAL mode)", [
        "Tablas: sessions · transfer_logs · metrics",
        "Conexiones thread-local · CRUD completo",
    ], CYAN),
]
for i, (name, lang, details, accent) in enumerate(layers):
    y = Inches(1.15 + i*1.1)
    rct(sl, Inches(0.35), y, Inches(0.07), Inches(0.8), fill=accent)
    tx(sl, name, Inches(0.65), y-Inches(0.02), Inches(2.8), Inches(0.25), size=11, bold=True, color=accent)
    tx(sl, lang, Inches(0.65), y+Inches(0.22), Inches(3.0), Inches(0.2), size=8, color=MUTED)
    for di, det in enumerate(details):
        tx(sl, f"▸ {det}", Inches(5.0), y+Inches(0.08+di*0.3), Inches(7.0), Inches(0.25), size=9, color=SOFT)

# Right sidebar metrics
rrct(sl, Inches(10.8), Inches(1.3), Inches(2.2), Inches(5.5), fill=BG3, border=CYAN)
metrics = [("4", "Capas propias", MUSTARD), ("250", "kbps brutos", CYAN),
           ("150-250", "kbps efectivos", CYAN), ("~7.5", "MB máx.", MAGENTA),
           ("32.1%", "Overhead RS", MUTED)]
for i, (v, l, c) in enumerate(metrics):
    y = Inches(1.5 + i*1.0)
    tx(sl, v, Inches(10.8), y, Inches(2.2), Inches(0.4), size=22, bold=True, color=c, align=PP_ALIGN.CENTER)
    tx(sl, l, Inches(10.8), y+Inches(0.4), Inches(2.2), Inches(0.2), size=8, color=MUTED, align=PP_ALIGN.CENTER)


# ── SLIDE 9 · DIAGRAMA DE ACTIVIDAD ──────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Diagrama de Actividad: CU-01 Transmitir Archivo Crítico"); ft(sl, pn)
tx(sl, "Actor Primario: Operador Emisor     ·     Actor Secundario: Operador Receptor, CC1101",
   Inches(0.4), Inches(1.15), Inches(10), Inches(0.22), size=10, color=MUTED)

steps = [
    ("1", "Seleccionar\narchivo", MAGENTA),
    ("2", "Validar tamaño\n≤ 7.5 MB", CYAN),
    ("3", "Comprimir\ncon LZ4", CYAN),
    ("4", "Calcular\nSHA-256", MUSTARD),
    ("5", "Fragmentar\n≤ 193 B", CYAN),
    ("6", "SYN →\nSYN-ACK", MAGENTA),
    ("7", "DATA frames\nARQ (w=8)", CYAN),
    ("8", "FILE_END\nReensamblar", MUSTARD),
    ("9", "Verificar\nSHA-256", MAGENTA),
    ("10", "FILE_ACK\n→ SQLite", CYAN),
]
for i, (num, label, accent) in enumerate(steps):
    x = Inches(0.15 + i*1.3)
    rrct(sl, x, Inches(1.55), Inches(1.15), Inches(1.1), fill=BG2, border=accent, radius=0.08)
    tx(sl, num, x+Inches(0.3), Inches(1.6), Inches(0.55), Inches(0.3), size=16, bold=True, color=accent, align=PP_ALIGN.CENTER)
    tx(sl, label, x+Inches(0.05), Inches(1.95), Inches(1.05), Inches(0.55), size=8, color=SOFT, align=PP_ALIGN.CENTER)
    if i < len(steps)-1:
        a = sl.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, x+Inches(1.17), Inches(2.0), Inches(0.1), Inches(0.12))
        a.fill.solid(); a.fill.fore_color.rgb = accent; a.line.fill.background()

hln(sl, Inches(0.3), Inches(3.0), Inches(12.6), color=MUSTARD)

tx(sl, "FLUJOS ALTERNATIVOS", Inches(0.4), Inches(3.15), Inches(4), Inches(0.25), size=11, bold=True, color=MAGENTA)
errors = [
    ("2a", "Archivo > 7.5 MB → Error, abortar", MAGENTA),
    ("6a", "Timeout SYN-ACK → Error 0x01, reintentar", CYAN),
    ("7a", "Frame NACK → Retransmitir (máx 5)", CYAN),
    ("7b", "RS no corrige → Error 0x04", MUSTARD),
    ("9a", "SHA-256 mismatch → Error 0x05", MAGENTA),
]
for i, (ref, desc, accent) in enumerate(errors):
    y = Inches(3.5 + i*0.42)
    tx(sl, ref, Inches(0.6), y, Inches(0.5), Inches(0.22), size=9, bold=True, color=accent)
    tx(sl, desc, Inches(1.3), y, Inches(5.0), Inches(0.22), size=9, color=SOFT)

# FSM states
hln(sl, Inches(0.3), Inches(5.8), Inches(12.6), color=MUTED)
tx(sl, "Máquina de Estados (FSM):", Inches(0.4), Inches(5.9), Inches(2.2), Inches(0.2), size=8, bold=True, color=MUTED)
fsm = ["IDLE", "SYN_SENT", "SYNCED", "TX_DATA", "TX_END", "WAIT_ACK", "COMPLETED"]
for i, st in enumerate(fsm):
    x = Inches(2.8 + i*1.4)
    c = CYAN if st == "COMPLETED" else (MAGENTA if st == "FAILED" else MUTED)
    tx(sl, st, x, Inches(5.9), Inches(1.3), Inches(0.2), size=7, color=c)
    if i < len(fsm)-1:
        tx(sl, "→", x+Inches(1.05), Inches(5.9), Inches(0.3), Inches(0.2), size=7, color=MUTED)

# Interfaces
hln(sl, Inches(0.3), Inches(6.35), Inches(12.6), color=MUTED)
tx(sl, "INTERFACES:", Inches(0.4), Inches(6.45), Inches(1.2), Inches(0.18), size=8, bold=True, color=MUTED)
tx(sl, "Pi Zero 2W ↔ RP2040: UART 115200 bps     ·     RP2040 ↔ CC1101: SPI ≤ 4 MHz     ·     CC1101 ↔ Aire: 4-GFSK 250 kbps TDD",
   Inches(1.7), Inches(6.45), Inches(11), Inches(0.18), size=8, color=MUTED)

# Component diagram
tx(sl, "COMPONENTES:", Inches(0.4), Inches(6.75), Inches(1.6), Inches(0.18), size=8, bold=True, color=MUTED)
comps = ["PTAC-Node-App", "lib-application", "lib-transport", "lib-link", "lib-physical", "CC1101-Module", "RP2040-MCU", "PiZero2W"]
for i, c in enumerate(comps):
    x = Inches(2.2 + i*(12.0/len(comps)))
    c_accent = CYAN if i < 5 else MAGENTA
    tx(sl, c, x, Inches(6.75), Inches(1.5), Inches(0.18), size=7, color=c_accent)
    if i < len(comps)-1:
        tx(sl, "·", x+Inches(1.2), Inches(6.75), Inches(0.2), Inches(0.18), size=7, color=MUTED)


# ── SLIDE 10 · FLUJO TX/RX ───────────────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Flujo de Trabajo: Pipeline TX / RX"); ft(sl, pn)

vln(sl, Inches(6.55), Inches(1.3), Inches(5.8), color=MUSTARD)

for side, steps, x0, flip in [
    ("📤  TRANSMISIÓN (TX)", [
        ("APLICACIÓN", MAGENTA, ["1. Seleccionar archivo ≤ 7.5 MB", "2. Comprimir con LZ4 (64 KB)", "3. SHA-256 del original", "4. FileMetadata JSON"]),
        ("TRANSPORTE", CYAN, ["5. Fragmentar chunks ≤ 193 B", "6. SYN → esperar SYN-ACK", "7. ARQ Selective-Repeat (w=8)", "8. Timeout EWMA adaptativo"]),
        ("ENLACE", MUSTARD, ["9. CRC-16-CCITT por frame", "10. RS(255,193) encode", "11. Padding 66 B + interleaving"]),
        ("FÍSICA", MAGENTA, ["12. SPI → RP2040 → CC1101", "13. 4-GFSK @ 250 kbps", "14. Antena 433 MHz → RF"]),
    ], Inches(0.3), False),
    ("📥  RECEPCIÓN (RX)", [
        ("FÍSICA", MAGENTA, ["1. Antena → CC1101 → SPI", "2. Demodulación 4-GFSK", "3. CRC-16 por hardware"]),
        ("ENLACE", MUSTARD, ["4. Deinterleaving → RS decode", "5. Corrección hasta 31 B", "6. Irreparable → se descarta (pérdida)", "7. CRC-16: verificar frame"]),
        ("TRANSPORTE", CYAN, ["8. ACK + NACK de huecos (lista seqs)", "9. Reensamblar chunks en orden", "10. Sesión SYN→DATA→END"]),
        ("APLICACIÓN", MAGENTA, ["11. Descompresión LZ4", "12. SHA-256 vs hash original", "13. Coincide → FILE_ACK + SQLite", "14. No coincide → Error 0x05"]),
    ], Inches(6.9), False),
]:
    tx(sl, side, x0, Inches(1.2), Inches(2.5), Inches(0.28), size=13, bold=True, color=WHITE)
    for li, (layer, accent, items) in enumerate(steps):
        y = Inches(1.6 + li*1.35)
        rct(sl, x0, y, Inches(0.05), Inches(1.1), fill=accent)
        tx(sl, layer, x0+Inches(0.15), y-Inches(0.02), Inches(2.0), Inches(0.2), size=7, bold=True, color=accent)
        for bi, item in enumerate(items):
            tx(sl, item, x0+Inches(0.15), y+Inches(0.2+bi*0.2), Inches(5.8), Inches(0.18), size=7, color=SOFT)


# ── SLIDE 11 · DIAGRAMA DE CLASES ────────
pn += 1; sl = prs.slides.add_slide(prs.slide_layouts[6]); setbg(sl)
title_bar(sl, "Diagrama de Clases — Arquitectura de 4 Capas"); ft(sl, pn)
tx(sl, "Cada capa es independiente y verificable de forma aislada — Modelo V",
   Inches(0.4), Inches(1.15), Inches(8), Inches(0.25), size=11, color=MUTED)

class_data = [
    ("CAPA FÍSICA", MAGENTA, [
        ("CC1101Config", "freq, mod, power, channel, sync_word"),
        ("CC1101RadioBase", "send() · receive() · configure() [abstract]"),
        ("LoopbackRadio", "loss_rate, latency, errors configurables"),
        ("RadioManager", "tx_pipeline() · rx_pipeline()"),
    ]),
    ("CAPA DE ENLACE", CYAN, [
        ("ReedSolomonCodec", "RS(255,193) · pad 66 B · encode() · decode()"),
        ("Interleaver", "depth=16 · block interleave"),
        ("CRC16", "CCITT 0x1021 · compute() · verify()"),
        ("LinkFrame", "serialize() · deserialize()"),
    ]),
    ("CAPA DE TRANSPORTE", MUSTARD, [
        ("ARQFrame", "type, seq, session_id, payload"),
        ("SelectiveRepeatARQ", "window=8 · ACK listener · timeout EWMA"),
        ("FlowController", "chunk_size ≤ 193 B · retry_count ≤ 5"),
    ]),
    ("CAPA DE APLICACIÓN", MAGENTA, [
        ("FileMetadata", "name, size, MIME, timestamp, SHA-256 [JSON]"),
        ("LZ4Compressor", "block_size=64 KB · compress() · decompress()"),
        ("IntegrityVerifier", "SHA-256 · HMAC-SHA256/64 · verify()"),
        ("FileTransfer", "compress → fragment → tx / rx → decompress → verify"),
    ]),
]
for ci, (title, accent, classes) in enumerate(class_data):
    x = Inches(0.2 + ci*3.28)
    rct(sl, x, Inches(1.55), Inches(3.08), Inches(0.38), fill=accent)
    tx(sl, title, x+Inches(0.1), Inches(1.58), Inches(2.9), Inches(0.3), size=9, bold=True, color=DARK)
    for ri, (cname, cbody) in enumerate(classes):
        y = Inches(2.1 + ri*1.25)
        rrct(sl, x+Inches(0.03), y, Inches(3.0), Inches(1.1), fill=BG2, border=accent, radius=0.06)
        tx(sl, cname, x+Inches(0.15), y+Inches(0.06), Inches(2.7), Inches(0.2), size=8, bold=True, color=accent)
        tx(sl, cbody, x+Inches(0.15), y+Inches(0.3), Inches(2.7), Inches(0.65), size=7, color=MUTED)

# Bottom bar
hln(sl, Inches(0.2), Inches(6.95), Inches(12.9), color=MUTED)
# Persistence
rct(sl, Inches(0.2), Inches(7.02), Inches(0.06), Inches(0.35), fill=CYAN)
tx(sl, "SessionManager (SQLite WAL)", Inches(0.4), Inches(7.02), Inches(2.5), Inches(0.18), size=8, bold=True, color=CYAN)
tx(sl, "sessions · transfer_logs · metrics  |  CRUD completo", Inches(0.4), Inches(7.19), Inches(4.0), Inches(0.15), size=7, color=SOFT)
# Enums
tx(sl, "FrameType: DATA=0x01, ACK=0x02, NACK=0x03, ABORT=0xFF  |  SessionState: IDLE→SYN_SENT→...→COMPLETED/FAILED",
   Inches(5.5), Inches(7.02), Inches(7.5), Inches(0.15), size=7, color=MUTED)
tx(sl, "NodeStatus: READY, TRANSMITTING, RECEIVING, ERROR, OFFLINE",
   Inches(5.5), Inches(7.19), Inches(7.5), Inches(0.15), size=7, color=MUTED)


# ══════════════════════════════════════════
out = os.path.expanduser("/home/brnomt/Desktop/PTAC/DOCS/Presentacion/PTAC_Presentacion.pptx")
prs.save(out)
print(f"✅ {out}")
print(f"📄 {len(prs.slides)} slides")
