# -*- coding: utf-8 -*-
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

# --- Paleta ---
NAVY   = RGBColor(0x1E, 0x3A, 0x5F)
NAVY_D = RGBColor(0x15, 0x2A, 0x44)
CYAN   = RGBColor(0x00, 0xB4, 0xD8)
CYAN_L = RGBColor(0xE0, 0xF4, 0xF9)
MAGENTA= RGBColor(0xE6, 0x39, 0x46)
MUSTARD= RGBColor(0xF4, 0xA3, 0x00)
LIGHT  = RGBColor(0xF2, 0xF5, 0xFA)
GRAY   = RGBColor(0x5A, 0x66, 0x79)
SOFT   = RGBColor(0xB8, 0xC6, 0xD8)
WHITE  = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "Calibri"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]

def slide():
    return prs.slides.add_slide(BLANK)

def bg(s, color):
    f = s.background.fill
    f.solid()
    f.fore_color.rgb = color

def rect(s, x, y, w, h, color, shape=MSO_SHAPE.RECTANGLE, line=None):
    sp = s.shapes.add_shape(shape, x, y, w, h)
    sp.fill.solid(); sp.fill.fore_color.rgb = color
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line; sp.line.width = Pt(1.25)
    sp.shadow.inherit = False
    return sp

def txt(s, x, y, w, h, paras, anchor=MSO_ANCHOR.TOP):
    tb = s.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    first = True
    for para in paras:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = para.get("align", PP_ALIGN.LEFT)
        if "after" in para: p.space_after = Pt(para["after"])
        if "before" in para: p.space_before = Pt(para["before"])
        if "ls" in para: p.line_spacing = para["ls"]
        for (t, size, bold, color, ital) in para["runs"]:
            r = p.add_run(); r.text = t
            r.font.size = Pt(size); r.font.bold = bold
            r.font.italic = ital; r.font.color.rgb = color
            r.font.name = FONT
    return tb

def chip(s, x, y, w, h, fill, emoji, title, sub, title_color=NAVY, sub_color=GRAY):
    rect(s, x, y, w, h, fill, MSO_SHAPE.ROUNDED_RECTANGLE)
    txt(s, x+0.25, y+0.14, w-0.5, h-0.28, [
        {"runs": [(emoji + "  ", 22, False, title_color, False)]},
        {"runs": [(title, 15, True, title_color, False)], "after": 2},
        {"runs": [(sub, 11.5, False, sub_color, False)]},
    ])

# ============================================================ SLIDE 1 — PORTADA
s = slide()
bg(s, NAVY)
rect(s, 0, 0, Inches(0.18), Inches(7.5), CYAN)
# emoji
txt(s, Inches(0.7), Inches(0.85), Inches(11.9), Inches(1.0), [
    {"align": PP_ALIGN.CENTER, "runs": [("📡", 48, False, WHITE, False)]},
])
txt(s, Inches(0.7), Inches(1.9), Inches(11.9), Inches(1.7), [
    {"align": PP_ALIGN.CENTER, "runs": [("PTAC", 64, True, WHITE, False)]},
])
txt(s, Inches(0.7), Inches(3.55), Inches(11.9), Inches(0.7), [
    {"align": PP_ALIGN.CENTER, "runs": [("Protocolo de Transmisión de Archivos Críticos", 22, True, CYAN, False)]},
])
txt(s, Inches(0.7), Inches(4.25), Inches(11.9), Inches(0.6), [
    {"align": PP_ALIGN.CENTER, "runs": [("Comunicación propia para cuando todo lo demás falla.", 15, False, SOFT, True)]},
])
rect(s, Inches(6.17), Inches(5.05), Inches(1.0), Inches(0.07), CYAN)
txt(s, Inches(0.7), Inches(6.55), Inches(11.9), Inches(0.6), [
    {"align": PP_ALIGN.CENTER, "runs": [("Bruno Moraga Torres  ·  Universidad Andrés Bello  ·  Portafolio de Proyecto 2026", 12.5, False, SOFT, False)]},
])

# ============================================================ SLIDE 2 — EL PROBLEMA
s = slide()
bg(s, WHITE)
rect(s, Inches(0.7), Inches(0.55), Inches(0.5), Inches(0.08), CYAN)
txt(s, Inches(0.7), Inches(0.78), Inches(11.9), Inches(0.8), [
    {"runs": [("El problema: ", 32, True, NAVY, False), ("zonas de silencio digital", 32, True, CYAN, False)]},
    {"runs": [("cuando la catástrofe apaga las comunicaciones", 15, False, GRAY, False)], "before": 2},
])
cards = [
    ("🔥", "Catástrofe", "Terremotos, incendios y tsunamis golpean a Chile con frecuencia."),
    ("📵", "Las redes caen", "Torres, fibra y electricidad colapsan. Celular, internet y WiFi dejan de funcionar."),
    ("📄", "Información atrapada", "Los rescatistas tienen planos, mapas y reportes médicos… pero no pueden compartirlos."),
]
x = 0.7
for em, t, d in cards:
    chip(s, Inches(x), Inches(1.75), Inches(3.75), Inches(3.0), LIGHT, em, t, d)
    x += 3.75 + 0.33
bar = rect(s, Inches(0.7), Inches(5.15), Inches(11.9), Inches(1.0), NAVY, MSO_SHAPE.ROUNDED_RECTANGLE)
txt(s, Inches(1.0), Inches(5.15), Inches(11.3), Inches(1.0), [
    {"align": PP_ALIGN.CENTER, "runs": [("⚠️  Se trabaja a ciegas, justo cuando más se necesita compartir información.", 18, True, WHITE, False)]},
], anchor=MSO_ANCHOR.MIDDLE)

# ============================================================ SLIDE 3 — LA SOLUCIÓN
s = slide()
bg(s, WHITE)
rect(s, Inches(0.7), Inches(0.55), Inches(0.5), Inches(0.08), MAGENTA)
txt(s, Inches(0.7), Inches(0.78), Inches(11.9), Inches(0.8), [
    {"runs": [("La solución: ", 32, True, NAVY, False), ("PTAC", 32, True, MAGENTA, False)]},
    {"runs": [("comunicación propia, barata y a prueba de caídas", 15, False, GRAY, False)], "before": 2},
])
rect(s, Inches(0.7), Inches(1.75), Inches(11.9), Inches(1.05), CYAN_L, MSO_SHAPE.ROUNDED_RECTANGLE)
txt(s, Inches(1.0), Inches(1.75), Inches(11.3), Inches(1.05), [
    {"align": PP_ALIGN.CENTER, "runs": [("📻  Una red de radio autónoma para compartir archivos entre rescatistas: ", 18, True, NAVY, False), ("sin torres, sin internet, sin satélites.", 18, True, MAGENTA, False)]},
], anchor=MSO_ANCHOR.MIDDLE)

txt(s, Inches(0.7), Inches(3.05), Inches(11.9), Inches(0.4), [
    {"runs": [("HARDWARE ACCESIBLE", 12, True, GRAY, False)]},
])
hw = [
    ("🍓", "Pi Zero 2W", "el cerebro del nodo", LIGHT),
    ("🔌", "RP2040", "controla la radio", LIGHT),
    ("📡", "CC1101", "transmisor a 433 MHz", LIGHT),
    ("💰", "< USD 50", "por nodo completo", MUSTARD),
]
x = 0.7
for em, t, d, f in hw:
    chip(s, Inches(x), Inches(3.42), Inches(2.78), Inches(1.28), f, em, t, d, title_color=(NAVY if f is not MUSTARD else NAVY))
    x += 2.78 + 0.26

txt(s, Inches(0.7), Inches(5.0), Inches(11.9), Inches(0.4), [
    {"runs": [("TRES PRINCIPIOS", 12, True, GRAY, False)]},
])
pr = [
    ("✅", "Integridad", "el archivo llega exacto, bit a bit"),
    ("🛡️", "Robustez", "funciona con interferencia y ruido"),
    ("👁️", "Transparencia", "formato abierto y auditable"),
]
x = 0.7
for em, t, d in pr:
    chip(s, Inches(x), Inches(5.37), Inches(3.75), Inches(1.25), LIGHT, em, t, d)
    x += 3.75 + 0.33

# ============================================================ SLIDE 4 — ESTADO + FEEDBACK
s = slide()
bg(s, WHITE)
rect(s, Inches(0.7), Inches(0.55), Inches(0.5), Inches(0.08), MUSTARD)
txt(s, Inches(0.7), Inches(0.78), Inches(11.9), Inches(0.8), [
    {"runs": [("¿Dónde estoy y qué pido de ustedes?", 32, True, NAVY, False)]},
])
rect(s, Inches(0.7), Inches(1.7), Inches(11.9), Inches(1.0), NAVY, MSO_SHAPE.ROUNDED_RECTANGLE)
txt(s, Inches(1.0), Inches(1.7), Inches(11.3), Inches(1.0), [
    {"align": PP_ALIGN.CENTER, "runs": [("✔  Protocolo simulado y validado (10/10 pruebas) · ahora integrando el hardware real  (Pi Zero 2W ↔ CC1101)", 17, True, WHITE, False)]},
], anchor=MSO_ANCHOR.MIDDLE)

txt(s, Inches(0.7), Inches(3.0), Inches(11.9), Inches(0.4), [
    {"runs": [("LO QUE ME GUSTARÍA SABER DE USTEDES", 12, True, GRAY, False)]},
])
preguntas = [
    ("1", CYAN,    "¿El problema les hace sentido en el contexto chileno?"),
    ("2", MAGENTA, "¿Qué riesgos o puntos ciegos ven en la solución?"),
    ("3", MUSTARD, "¿Sugerencias para validar en condiciones reales?"),
]
y = 3.42
for num, col, q in preguntas:
    c = rect(s, Inches(0.7), Inches(y), Inches(0.62), Inches(0.62), col, MSO_SHAPE.OVAL)
    tf = c.text_frame; tf.word_wrap = False
    tf.margin_left = 0; tf.margin_right = 0; tf.margin_top = 0; tf.margin_bottom = 0
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = num
    r.font.size = Pt(22); r.font.bold = True; r.font.color.rgb = WHITE; r.font.name = FONT
    txt(s, Inches(1.55), Inches(y+0.02), Inches(11.0), Inches(0.62), [
        {"runs": [(q, 19, False, NAVY, False)]},
    ], anchor=MSO_ANCHOR.MIDDLE)
    y += 0.92

txt(s, Inches(0.7), Inches(6.35), Inches(11.9), Inches(0.9), [
    {"align": PP_ALIGN.CENTER, "runs": [("¡Gracias!  🙌", 28, True, NAVY, False)]},
    {"align": PP_ALIGN.CENTER, "runs": [("Preguntas y retroalimentación bienvenidas", 14, False, GRAY, False)], "before": 2},
])

OUT = r"C:\Users\brnomt\Desktop\PTAC\docs\PTAC_presentacion.pptx"
prs.save(OUT)
print("Guardado:", OUT)
