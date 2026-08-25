# -*- coding: utf-8 -*-
import os
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

BASE = r"C:\Users\brnomt\Desktop\PTAC"
DOCS = os.path.join(BASE, "docs")
os.makedirs(DOCS, exist_ok=True)
OUT = os.path.join(DOCS, "proyecto_de_titulo.docx")

doc = Document()

# --- Estilo base ---
normal = doc.styles["Normal"]
normal.font.name = "Calibri"
normal.font.size = Pt(11)

for section in doc.sections:
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.8)
    section.left_margin = Inches(0.9)
    section.right_margin = Inches(0.9)

AZUL = RGBColor(0x1E, 0x3A, 0x5F)

def para(text, bold=False, italic=False, size=None, align=None,
         after=6, before=0, color=None):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.bold = bold
    r.italic = italic
    if size:
        r.font.size = Pt(size)
    if color:
        r.font.color.rgb = color
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    return p

def heading(text, size=12, before=10):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(size)
    r.font.color.rgb = AZUL
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(4)
    return p

# ============ PORTADA ============
para("PROYECTO DE TÍTULO", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER,
     after=2, color=AZUL)
para("Protocolo de Transmisión de Archivos Críticos (PTAC)", bold=True,
     size=17, align=WD_ALIGN_PARAGRAPH.CENTER, after=4)
para("Sistema embebido de comunicación P2P descentralizada para transmisión "
     "íntegra de datos en escenarios de emergencia",
     italic=True, size=11, align=WD_ALIGN_PARAGRAPH.CENTER, after=10)

para("Autor: Bruno Moraga Torres", align=WD_ALIGN_PARAGRAPH.CENTER, after=1)
para("Institución: Universidad Andrés Bello (UNAB) — Ingeniería en Computación "
     "e Informática", align=WD_ALIGN_PARAGRAPH.CENTER, after=1)
para("Contexto: Portafolio de Proyecto · Ingeniería de Software II",
     align=WD_ALIGN_PARAGRAPH.CENTER, after=12)

# ============ 1. DESCRIPCIÓN ============
heading("1. Descripción del proyecto")
para("Chile es uno de los países con mayor actividad sísmica del planeta y un "
     "auténtico “laboratorio natural de catástrofes” (terremotos, incendios "
     "forestales, aluviones y tsunamis). Tras una catástrofe, las "
     "infraestructuras de telecomunicaciones convencionales —torres celulares, "
     "fibra óptica y red eléctrica— colapsan o se saturan, generando las "
     "denominadas “zonas de silencio digital”, donde los equipos de primera "
     "respuesta (Bomberos, Carabineros, SAR, SAMU y SENAPRED) quedan "
     "incomunicados.", align=WD_ALIGN_PARAGRAPH.JUSTIFY)
para("Esta situación produce una “brecha táctica”: los rescatistas disponen de "
     "información digital vital —planos estructurales, mapas tácticos, reportes "
     "médicos, nóminas de personal— que no pueden compartir, pues dependen "
     "exclusivamente de radio de voz analógica, incapaz de transmitir archivos "
     "binarios.", align=WD_ALIGN_PARAGRAPH.JUSTIFY)
para("PTAC (Protocolo de Transmisión de Archivos Críticos) es un sistema "
     "embebido de radiofrecuencia que implementa un protocolo de comunicación "
     "Peer-to-Peer (P2P) de cuatro capas —Física, Enlace, Transporte y "
     "Aplicación—, diseñado específicamente para la transmisión íntegra de "
     "archivos binarios críticos entre equipos de primera respuesta cuando la "
     "infraestructura de telecomunicaciones ha colapsado.",
     align=WD_ALIGN_PARAGRAPH.JUSTIFY)
para("La solución se construye con hardware de código abierto y de bajo costo "
     "(Raspberry Pi Zero 2W, RP2040 y transceptor CC1101 operando en 433,95 MHz "
     "con modulación 2-GFSK), con un costo inferior a USD 50 por nodo. El "
     "protocolo prioriza la integridad (Reed-Solomon RS(255,193) + CRC-16 + "
     "SHA-256), la robustez (corrección de errores + interleaving + ARQ "
     "selectivo + timeout adaptativo) y la transparencia por sobre la velocidad, "
     "alcanzando ~150–250 kbps efectivos y archivos de hasta ~7,5 MB. Frente a "
     "la restricción de la Ley 18.168, que prohíbe el cifrado en bandas libres, "
     "PTAC adopta el paradigma de “Autenticidad sin Ocultamiento”: verifica la "
     "integridad y autentica al emisor mediante hashing (SHA-256 / HMAC) sin "
     "cifrar el contenido.", align=WD_ALIGN_PARAGRAPH.JUSTIFY)

# ============ 2. ALCANCE ============
heading("2. Alcance")
para("El alcance de la versión 1.0 del proyecto (entrega de tesis) comprende:",
     align=WD_ALIGN_PARAGRAPH.JUSTIFY, after=3)
for item in [
    "Protocolo de 4 capas funcional (Física, Enlace, Transporte y Aplicación) "
    "con topología P2P entre 2 nodos.",
    "Mecanismos de integridad: Reed-Solomon RS(255,193), CRC-16-CCITT, "
    "interleaving (profundidad 16), SHA-256 end-to-end y HMAC-SHA256/64 opcional.",
    "Compresión LZ4 y fragmentación de archivos de hasta ~7,5 MB.",
    "Control de flujo ARQ Selective-Repeat con timeout adaptativo (EWMA).",
    "Trazabilidad mediante registro en base de datos SQLite (sesiones, "
    "transferencias y métricas).",
    "Validación en laboratorio mediante pruebas unitarias, de integración y "
    "end-to-end (≥98% de integridad SHA-256), incluyendo un simulador de radio "
    "(LoopbackRadio) para validar las capas superiores sin hardware físico.",
]:
    para("•  " + item, align=WD_ALIGN_PARAGRAPH.JUSTIFY, after=3)

para("Fuera de alcance (trabajo futuro): interfaz gráfica de usuario, topología "
     "mesh multi-salto, migración a banda 868 MHz, frequency hopping y pruebas "
     "de campo con organismos piloto.", align=WD_ALIGN_PARAGRAPH.JUSTIFY, before=4)
para("Restricciones: desarrollo en un semestre académico (abril–octubre 2026); "
     "cumplimiento normativo chileno (Ley 18.168 y D.S. 523/2006); canal único "
     "de 433,95 MHz en semi-dúplex; requerimiento de licencia de radioaficionado "
     "para operar; contexto académico sin financiamiento externo.",
     align=WD_ALIGN_PARAGRAPH.JUSTIFY)

# ============ 3. OBJETIVOS ============
heading("3. Objetivos")
heading("3.1 Objetivo general", size=11, before=6)
para("Desarrollar y validar el protocolo PTAC como sistema embebido de "
     "comunicación P2P descentralizada, garantizando la transmisión íntegra de "
     "archivos binarios críticos (hasta ~7,5 MB) entre equipos de primera "
     "respuesta en escenarios de emergencia sin infraestructura de "
     "telecomunicaciones.", align=WD_ALIGN_PARAGRAPH.JUSTIFY)

heading("3.2 Objetivos específicos", size=11, before=6)
objetivos = [
    "Analizar los requerimientos funcionales, no funcionales y normativos "
    "aplicables a la transmisión inalámbrica de datos en bandas libres para "
    "escenarios de emergencia en Chile, definiendo las especificaciones de las "
    "4 capas del protocolo.",
    "Diseñar la arquitectura del sistema, integrando el hardware embebido "
    "(Pi Zero 2W, RP2040, CC1101) con la estructura de 4 capas del protocolo "
    "PTAC (Física, Enlace, Transporte y Aplicación).",
    "Implementar los algoritmos núcleo del protocolo: compresión LZ4, "
    "corrección de errores Reed-Solomon RS(255,193), validación de integridad "
    "(CRC-16, SHA-256), control de flujo ARQ selectivo y registro en SQLite.",
    "Validar el sistema mediante pruebas de laboratorio y de transmisión "
    "controlada que simulen zonas de silencio digital, evaluando rendimiento, "
    "integridad y robustez (métricas FER, PDR y throughput).",
]
for i, obj in enumerate(objetivos, 1):
    para(f"{i}.  {obj}", align=WD_ALIGN_PARAGRAPH.JUSTIFY, after=4)

doc.save(OUT)
print("Guardado:", OUT)
print("Tamaño:", os.path.getsize(OUT), "bytes")
