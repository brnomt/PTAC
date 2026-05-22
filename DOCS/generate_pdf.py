#!/usr/bin/env python
"""
Genera el PDF del Capitulo III: Marco Metodologico del proyecto PTAC
usando ReportLab/Platypus.
"""

import os
import sys
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, inch
from reportlab.lib.colors import HexColor, white, black
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether, ListFlowable, ListItem, HRFlowable,
    Preformatted,
)
from reportlab.platypus.tableofcontents import TableOfContents

# Paths
DOCS_DIR = r"C:\Users\brnomt\Desktop\PTAC\DOCS"
PDF_FILE = os.path.join(DOCS_DIR, "Capitulo_III_Marco_Metodologico.pdf")

# Page setup
PAGE_WIDTH, PAGE_HEIGHT = letter
doc = SimpleDocTemplate(
    PDF_FILE,
    pagesize=letter,
    leftMargin=2.5*cm,
    rightMargin=2.5*cm,
    topMargin=2.5*cm,
    bottomMargin=2.5*cm,
    title="Capitulo III - Marco Metodologico - PTAC",
    author="Bruno Moraga Torres",
)

# Colors
DARK_BLUE = HexColor("#1a237e")
DARK_GRAY = HexColor("#333333")
LIGHT_GRAY = HexColor("#f5f5f5")
MEDIUM_GRAY = HexColor("#cccccc")
HEADER_BG = HexColor("#e8eaf6")

# Build styles
styles = getSampleStyleSheet()

styles.add(ParagraphStyle(
    name="ChapterTitle",
    parent=styles["Title"],
    fontSize=18,
    textColor=DARK_BLUE,
    alignment=TA_CENTER,
    spaceAfter=6,
    fontName="Helvetica-Bold",
))

styles.add(ParagraphStyle(
    name="ChapterSubtitle",
    parent=styles["Title"],
    fontSize=14,
    textColor=DARK_GRAY,
    alignment=TA_CENTER,
    spaceAfter=20,
    fontName="Helvetica",
))

styles.add(ParagraphStyle(
    name="SectionHeading",
    parent=styles["Heading1"],
    fontSize=14,
    textColor=DARK_BLUE,
    spaceBefore=24,
    spaceAfter=10,
    fontName="Helvetica-Bold",
    borderWidth=0,
    borderColor=DARK_BLUE,
    borderPadding=0,
))

styles.add(ParagraphStyle(
    name="SubSectionHeading",
    parent=styles["Heading2"],
    fontSize=12,
    textColor=DARK_GRAY,
    spaceBefore=16,
    spaceAfter=8,
    fontName="Helvetica-Bold",
))

styles.add(ParagraphStyle(
    name="BodyText2",
    parent=styles["Normal"],
    fontSize=11,
    leading=16,
    alignment=TA_JUSTIFY,
    fontName="Helvetica",
    spaceAfter=6,
    spaceBefore=4,
))

styles.add(ParagraphStyle(
    name="BodyIndent",
    parent=styles["Normal"],
    fontSize=11,
    leading=16,
    alignment=TA_JUSTIFY,
    fontName="Helvetica",
    spaceAfter=6,
    spaceBefore=4,
    firstLineIndent=0.8*cm,
))

styles.add(ParagraphStyle(
    name="CodeBlock",
    parent=styles["Normal"],
    fontSize=9,
    leading=12,
    fontName="Courier",
    textColor=DARK_GRAY,
    leftIndent=0.5*cm,
    rightIndent=0.5*cm,
    spaceBefore=8,
    spaceAfter=8,
    borderWidth=1,
    borderColor=MEDIUM_GRAY,
    borderPadding=8,
    backColor=HexColor("#f8f8f8"),
))

styles.add(ParagraphStyle(
    name="TableHeader",
    parent=styles["Normal"],
    fontSize=9,
    leading=12,
    fontName="Helvetica-Bold",
    textColor=white,
    alignment=TA_LEFT,
))

styles.add(ParagraphStyle(
    name="TableCell",
    parent=styles["Normal"],
    fontSize=9,
    leading=12,
    fontName="Helvetica",
    alignment=TA_LEFT,
))

styles.add(ParagraphStyle(
    name="BulletItem",
    parent=styles["Normal"],
    fontSize=11,
    leading=15,
    fontName="Helvetica",
    leftIndent=1.2*cm,
    firstLineIndent=0,
    bulletIndent=0.5*cm,
    bulletFontName="Helvetica",
    bulletFontSize=11,
    spaceBefore=2,
    spaceAfter=2,
))

styles.add(ParagraphStyle(
    name="BoldText",
    parent=styles["Normal"],
    fontSize=11,
    leading=15,
    fontName="Helvetica-Bold",
))

# Helper functions
def make_table(headers, rows, col_widths=None):
    """Create a formatted table."""
    data = [headers] + rows
    if col_widths is None:
        ncols = len(headers)
        avail_width = PAGE_WIDTH - 5*cm
        col_widths = [avail_width / ncols] * ncols

    t = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), DARK_BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("ALIGN", (0, 0), (-1, 0), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, MEDIUM_GRAY),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]

    for i in range(1, len(data)):
        bg = LIGHT_GRAY if i % 2 == 0 else white
        style_cmds.append(("BACKGROUND", (0, i), (-1, i), bg))
        style_cmds.append(("FONTNAME", (0, i), (-1, i), "Helvetica"))
        style_cmds.append(("FONTSIZE", (0, i), (-1, i), 9))

    t.setStyle(TableStyle(style_cmds))
    return t


def heading(text, style_name="SectionHeading"):
    return Paragraph(text, styles[style_name])


def body(text, indent=False):
    style = "BodyIndent" if indent else "BodyText2"
    return Paragraph(text, styles[style])


def bold(text):
    return f'<b>{text}</b>'


def mono(text):
    return f'<font face="Courier">{text}</font>'


def bullet(text):
    return Paragraph(f"• {text}", styles["BulletItem"])


def code_block(text):
    return Preformatted(text, styles["CodeBlock"])


# Build the document content
story = []

# ===== TITLE PAGE =====
story.append(Spacer(1, 4*cm))
story.append(Paragraph("CAPÍTULO III", styles["ChapterTitle"]))
story.append(Paragraph("MARCO METODOLÓGICO", styles["ChapterTitle"]))
story.append(Spacer(1, 2*cm))
story.append(HRFlowable(width="60%", thickness=2, color=DARK_BLUE, spaceAfter=20))
story.append(Spacer(1, 1*cm))
story.append(Paragraph("Protocolo de Transmisión de Archivos Críticos (PTAC)", styles["ChapterSubtitle"]))
story.append(Spacer(1, 1*cm))
story.append(Paragraph("Bruno Moraga Torres", ParagraphStyle("author", parent=styles["Normal"], fontSize=13, alignment=TA_CENTER, fontName="Helvetica", textColor=DARK_GRAY)))
story.append(Paragraph("Ingeniería de Software II", ParagraphStyle("course", parent=styles["Normal"], fontSize=12, alignment=TA_CENTER, fontName="Helvetica", textColor=DARK_GRAY)))
story.append(Paragraph("Portafolio de Proyecto — Tesis de Grado", ParagraphStyle("thesis", parent=styles["Normal"], fontSize=11, alignment=TA_CENTER, fontName="Helvetica-Oblique", textColor=DARK_GRAY)))
story.append(Spacer(1, 2*cm))
story.append(Paragraph("Mayo 2026", ParagraphStyle("date", parent=styles["Normal"], fontSize=12, alignment=TA_CENTER, fontName="Helvetica")))
story.append(PageBreak())

# ===== TABLE OF CONTENTS =====
toc = TableOfContents()
toc.levelStyles = [
    ParagraphStyle(name="TOCHeading1", fontSize=13, leading=18, leftIndent=0, firstLineIndent=0, spaceBefore=0, fontName="Helvetica-Bold", textColor=DARK_BLUE),
    ParagraphStyle(name="TOCHeading2", fontSize=11, leading=15, leftIndent=1.5*cm, firstLineIndent=0, spaceBefore=0, fontName="Helvetica"),
    ParagraphStyle(name="TOCHeading3", fontSize=10, leading=14, leftIndent=3*cm, firstLineIndent=0, spaceBefore=0, fontName="Helvetica-Oblique", textColor=DARK_GRAY),
]
story.append(heading("TABLA DE CONTENIDOS"))
story.append(toc)
story.append(PageBreak())

# ===== METHODOLOGY SELECTION =====
story.append(heading("METODOLOGÍA DE DESARROLLO"))

story.append(heading("Selección de la Metodología", "SubSectionHeading"))
story.append(body("Para el desarrollo del Protocolo de Transmisión de Archivos Críticos (PTAC), se evaluaron diversas metodologías y marcos de trabajo con el objetivo de seleccionar aquella que mejor se ajustara a las características inherentes del proyecto: un sistema embebido de radiofrecuencia con requisitos de integridad críticos, desarrollado en un contexto académico con plazos definidos.", True))

# Comparison table
story.append(make_table(
    ["Metodología", "Tipo", "Ventajas", "Desventajas para PTAC"],
    [
        ["Cascada (Waterfall)", "Lineal", "Documentación exhaustiva, fases bien definidas", "Inflexible ante cambios, retroalimentación tardía"],
        ["Scrum", "Marco ágil", "Iterativo, adaptativo, entregas incrementales", "Diseñado para software web, no hardware embebido"],
        ["Kanban", "Marco visual", "Flujo continuo, limitación WIP", "Sin iteraciones definidas, difícil con plazos académicos"],
        ["Espiral", "Iterativa", "Gestión de riesgos integrada, prototipado", "Costoso en tiempo, ciclos largos"],
        ["V-Model", "Verificación", "Trazabilidad requisitos-pruebas", "Rígido, poco adaptativo"],
    ],
    col_widths=[3.2*cm, 2.2*cm, 5*cm, 5.5*cm]
))

story.append(body("Selección: Metodología Híbrida (Scrum adaptado + V-Model para validación de capas)", False))
story.append(Paragraph('<b>Selección: Metodología Híbrida</b> — Se optó por una combinación de <b>Scrum</b> como marco de gestión de sprints y el <b>modelo V</b> para la validación y verificación de cada capa del protocolo. Esta decisión se fundamenta en:', styles["BodyText2"]))

story.append(bullet("<b>Scrum</b> proporciona la estructura iterativa necesaria para avanzar por sprints de 2-3 semanas, con entregables concretos en cada iteración."))
story.append(bullet("<b>El modelo V</b> asegura que cada capa del protocolo (Física → Enlace → Transporte → Aplicación) se verifique contra sus requisitos antes de integrarse."))
story.append(bullet("La naturaleza del proyecto (hardware + software + protocolo) requiere validación en cada nivel antes de la integración."))

# Definition
story.append(heading("¿Metodología o Marco de Trabajo?", "SubSectionHeading"))
story.append(body("Se define a <b>Scrum como un marco de trabajo (framework)</b>, no como una metodología prescriptiva. Scrum proporciona una estructura de roles, eventos y artefactos que el equipo adapta según las necesidades del proyecto. En cambio, el <b>modelo V se utiliza como metodología de verificación</b> dentro del marco de Scrum, aplicándose a la validación de cada capa del protocolo.", True))

# Organization
story.append(heading("Descripción de la Organización", "SubSectionHeading"))
story.append(body("El proyecto PTAC se desarrolla en el contexto académico de la asignatura <b>Ingeniería de Software II</b>, como parte del portafolio de proyecto para la obtención del título profesional. No se enmarca dentro de una empresa, sino que es un proyecto de investigación y desarrollo independiente, con potencial aplicación futura en organismos de primera respuesta como Bomberos, Carabineros, SAR y SENAPRED en Chile.", True))

# Unit under study
story.append(heading("Descripción de la Unidad Bajo Estudio", "SubSectionHeading"))
story.append(body("El proyecto se origina en la necesidad de resolver la <b>\"brecha táctica\"</b> que enfrentan los equipos de primera respuesta en Chile durante catástrofes naturales: la imposibilidad de transmitir archivos críticos (mapas tácticos, planos estructurales, reportes médicos) cuando la infraestructura de telecomunicaciones convencional ha colapsado. Esta problemática se enmarca en la vulnerabilidad sísmica y geográfica de Chile, donde terremotos, tsunamis e incendios forestales generan <b>\"zonas de silencio digital\"</b> que aislan operativamente a los equipos de rescate.", True))

story.append(PageBreak())

# ===== 3.1 MATERIALS =====
story.append(heading("3.1 MATERIALES"))
story.append(heading("3.1.1 Herramientas de Software", "SubSectionHeading"))

# Backend
story.append(heading("1) Backend (Lógica del Protocolo — Pi Zero 2W)", "SubSectionHeading"))
story.append(body("<b>Lenguaje:</b> Python 3.x", False))
story.append(body("Python ofrece un ecosistema maduro para prototipado rápido de protocolos de comunicación, con bibliotecas nativas para criptografía (<mono>hashlib</mono>), compresión (<mono>lz4</mono>), serialización (<mono>struct</mono>, <mono>json</mono>) y persistencia (<mono>sqlite3</mono>). Su legibilidad facilita la documentación académica del código y la colaboración entre múltiples desarrolladores. Además, la Raspberry Pi Zero 2W soporta Python 3.x de forma nativa en su sistema operativo Raspberry Pi OS.", True))

story.append(body("<b>Bibliotecas principales:</b>", False))
story.append(bullet("<mono>reedsolo</mono> — Implementación de Reed-Solomon FEC en Python (wrapper C). Corrige hasta 31 bytes por bloque de 255 bytes mediante RS(255,193)."))
story.append(bullet("<mono>lz4</mono> — Bindings Python para compresión LZ4. Seleccionado por su velocidad extrema de compresión/descompresión."))
story.append(bullet("<mono>hashlib</mono> (stdlib) — Cálculo de SHA-256 para verificación de integridad end-to-end."))
story.append(bullet("<mono>sqlite3</mono> (stdlib) — Persistencia de sesiones, logs de transferencia y métricas."))
story.append(bullet("<mono>pigpio / spidev</mono> — Interfaces para comunicación con hardware GPIO y SPI."))

# Firmware
story.append(heading("2) Firmware (Microcontrolador — Pi Pico/RP2040)", "SubSectionHeading"))
story.append(body("<b>Lenguaje:</b> MicroPython / C++ (Pico SDK)", False))
story.append(body("El RP2040 requiere un firmware de bajo nivel para controlar el transceptor CC1101 mediante SPI. MicroPython permite prototipado rápido durante la fase de desarrollo, mientras que C++ con Pico SDK se reserva para la versión optimizada de producción.", True))

# IDE
story.append(heading("3) Entorno de Desarrollo", "SubSectionHeading"))
story.append(body("<b>Editor:</b> Visual Studio Code (VS Code)", False))
story.append(body("Editor ligero y extensible con soporte nativo para Python, C/C++, Markdown y Git. Extensiones clave: Python (Microsoft), C/C++ (Microsoft), Pylance, GitLens, Markdown All in One.", True))
story.append(body("<b>Simulación:</b> <mono>LoopbackRadio</mono> (simulador interno) — Emula el CC1101 con pérdida, latencia y errores configurables para validar todas las capas sin hardware RF.", False))
story.append(body("<b>Inspección de espectro:</b> RTL-SDR (futuro) — Para validar la señal transmitida en 433.95 MHz.", False))

# DB
story.append(heading("4) Gestor de Base de Datos", "SubSectionHeading"))
story.append(body("<b>Motor:</b> SQLite 3", False))
story.append(body("SQLite es una base de datos relacional embebida, sin servidor, ideal para sistemas con recursos limitados como la Raspberry Pi Zero 2W (512 MB RAM). Almacena tres tablas principales: <mono>sessions</mono>, <mono>transfer_logs</mono> y <mono>metrics</mono>. Su modo WAL permite concurrencia segura.", True))

# Version control
story.append(heading("5) Sistema de Control de Versiones", "SubSectionHeading"))
story.append(body("<b>Repositorio:</b> GitHub | <b>Cliente:</b> Git", False))
story.append(body("Permite el almacenamiento y control del código fuente en un entorno colaborativo, con integración de GitHub Actions para automatización de pruebas. La capacidad de trabajar offline es coherente con la filosofía PTAC.", True))

# Testing
story.append(heading("6) Herramientas para Pruebas", "SubSectionHeading"))
story.append(body("<b>Pytest</b> — Framework de pruebas unitarias e integración para verificar cada módulo de forma aislada y en conjunto.", False))
story.append(body("<b>Smoke tests:</b> <mono>smoke_test.py</mono> y <mono>test_smoke_RM.py</mono> — Health check de 10 puntos que valida la integridad del stack completo.", False))
story.append(body("<b>End-to-end:</b> <mono>test_e2e.py</mono> — Simula transmisión completa de archivo con verificación SHA-256.", False))

# Hardware
story.append(heading("3.1.2 Herramientas de Hardware", "SubSectionHeading"))
story.append(make_table(
    ["Componente", "Rol", "Especificación"],
    [
        ["Raspberry Pi Zero 2W", "Computador embebido principal", "Quad-core Cortex-A53, 512 MB RAM"],
        ["Raspberry Pi Pico (RP2040)", "Firmware control CC1101 vía SPI", "Cortex-M0+ @ 133 MHz, 264 KB SRAM"],
        ["CC1101 (Texas Instruments)", "Transceptor RF sub-GHz", "433.95 MHz, 4-GFSK, 250 kbps"],
        ["Antena 433 MHz", "Radiación/recepción RF", "Omnidireccional, banda ISM"],
        ["RTL-SDR (futuro)", "Inspección de espectro", "Receptor SDR de amplio espectro"],
    ],
    col_widths=[4.5*cm, 5.5*cm, 6*cm]
))

story.append(PageBreak())

# ===== 3.2 PROJECT MANAGEMENT =====
story.append(heading("3.2 GESTIÓN DE PROYECTOS (GUÍA PMBOK)"))
story.append(heading("3.2.1 Ciclo de Vida del Proyecto", "SubSectionHeading"))
story.append(body("El proyecto PTAC sigue un <b>ciclo de vida predictivo-adaptativo híbrido</b>, alineado con la guía PMBOK del PMI:", True))

story.append(body("<b>Fase 1 — Inicio (Abril 2026, Semanas 1-2):</b> Definición del alcance, planteamiento del problema, especificación técnica v1.0, preparación del entorno. Se establecen los requisitos funcionales (RF-001 a RF-018) y las historias de usuario (HU001-HU003).", False))
story.append(body("<b>Fase 2 — Planificación (Abril 2026, Semanas 1-2):</b> Diseño detallado de la arquitectura de 4 capas, especificación del código Reed-Solomon RS(255,193), definición del protocolo ARQ Selective-Repeat, cronograma de 5 meses.", False))
story.append(body("<b>Fase 3 — Ejecución (Abril-Junio 2026, Semanas 3-14):</b> Desarrollo iterativo en sprints de 2-3 semanas. Cada sprint produce un entregable verificable:", False))
story.append(bullet("<b>Sprint 0:</b> Documentación, diseño detallado, preparación del entorno"))
story.append(bullet("<b>Sprint 1:</b> Simulación Python del protocolo (Reed-Solomon, CRC-16, fragmentación, LoopbackRadio)"))
story.append(bullet("<b>Sprint 2:</b> Firmware Pi Pico para CC1101, driver SPI, frames físicos"))
story.append(bullet("<b>Sprint 3:</b> Integración end-to-end Pi Zero 2W ↔ Pi Pico, primeras transferencias"))
story.append(bullet("<b>Sprint 4:</b> Validación formal y pruebas (FER, PDR, throughput, latencia)"))
story.append(body("<b>Fase 4 — Monitoreo y Control (Transversal):</b> Seguimiento continuo mediante smoke tests (<mono>smoke_test.py</mono> — health check de 10 puntos), pruebas end-to-end (<mono>test_e2e.py</mono>), y métricas de rendimiento (FER, PDR, throughput, latencia) registradas en SQLite. Cada capa se valida contra sus requisitos antes de integrarse.", False))
story.append(body("<b>Fase 5 — Cierre (Junio-Julio 2026, Semanas 15-18):</b> Redacción final de la tesis, revisión de coherencia entre especificación e implementación, y entrega del portafolio completo.", False))

story.append(heading("3.3 PLANES DE GESTIÓN", "SubSectionHeading"))
story.append(heading("3.3.1 Gestión del Riesgo", "SubSectionHeading"))
story.append(make_table(
    ["Riesgo", "Prob.", "Impacto", "Mitigación"],
    [
        ["Interferencia en banda 433 MHz", "Media", "Alto", "FEC Reed-Solomon + interleaving; selección de canal limpio"],
        ["Fallo en integración hardware", "Media", "Alto", "Simulación previa con LoopbackRadio; validación capa por capa"],
        ["Incumplimiento de plazos académicos", "Baja", "Alto", "Sprints con entregables definidos; buffer de 2 semanas"],
        ["Restricción legal (Ley 18.168)", "Baja", "Crítico", "Diseño \"Autenticidad sin Ocultamiento\"; consulta normativa"],
        ["Limitaciones de memoria Pi Zero 2W", "Media", "Medio", "Optimización de buffers; uso de streaming"],
        ["Errores en implementación RS", "Media", "Alto", "Validación contra vectores conocidos; uso de reedsolo verificada"],
    ],
    col_widths=[4*cm, 1.8*cm, 1.8*cm, 8.5*cm]
))

story.append(heading("3.3.2 Gestión de la Calidad", "SubSectionHeading"))
story.append(body("<b>Criterios de integridad:</b>", False))
story.append(bullet("Integridad ≥ 98% en entorno de laboratorio (canal controlado)"))
story.append(bullet("Integridad ≥ 90% en entorno de campo (canal RF real)"))
story.append(bullet("Verificación SHA-256 end-to-end obligatoria en cada transferencia"))
story.append(bullet("CRC-16 en cada frame de enlace para detección de corrupción"))

story.append(body("<b>Criterios de código:</b>", False))
story.append(bullet("Todos los módulos deben superar los smoke tests (10 puntos de validación)"))
story.append(bullet("El test end-to-end debe completarse exitosamente antes de cada integración"))
story.append(bullet("Documentación inline en cada función pública"))
story.append(bullet("Excepciones tipificadas (jerarquía PTACError)"))

story.append(heading("3.3.3 Gestión de Pruebas", "SubSectionHeading"))
story.append(body("El plan de pruebas se estructura en cuatro niveles, siguiendo el modelo V:", True))
story.append(body("<b>Nivel 1 — Pruebas Unitarias:</b> CRC-16-CCITT, Reed-Solomon RS(255,193), Interleaving (depth=16), LZ4 compresión/descompresión, SHA-256.", False))
story.append(body("<b>Nivel 2 — Pruebas de Integración:</b> Pipeline completo de enlace, ARQ Selective-Repeat, FileTransfer pipeline.", False))
story.append(body("<b>Nivel 3 — Pruebas End-to-End:</b> Transmisión completa con LoopbackRadio, inyección de errores configurables, verificación SHA-256, registro de métricas en SQLite.", False))
story.append(body("<b>Nivel 4 — Pruebas de Campo (futuro):</b> Transmisión con hardware real, medición de alcance, inspección RTL-SDR, validación con interferencia ISM.", False))

story.append(PageBreak())

# ===== 3.4 SCRUM =====
story.append(heading("3.4 DESARROLLO DEL PRODUCTO (METODOLOGÍA SCRUM)"))
story.append(heading("Framework Scrum Adaptado para PTAC", "SubSectionHeading"))
story.append(body("El desarrollo del producto se organiza mediante <b>Scrum</b>, adaptado a las particularidades de un proyecto de sistema embebido:", True))
story.append(body("<b>Sprint duration:</b> 2-3 semanas", False))

story.append(body("<b>Artefactos de Scrum:</b>", False))
story.append(make_table(
    ["Artefacto", "Descripción en PTAC"],
    [
        ["Product Backlog", "Lista priorizada de requisitos (R001-R020), historias de usuario (HU001-HU003) y tareas técnicas"],
        ["Sprint Backlog", "Subset del Product Backlog seleccionado para cada sprint, con tareas desglosadas"],
        ["Incremento", "Código funcional verificable al final de cada sprint (simulación, firmware, integración)"],
    ],
    col_widths=[4*cm, 12*cm]
))

story.append(body("<b>Eventos de Scrum:</b>", False))
story.append(make_table(
    ["Evento", "Frecuencia", "Descripción"],
    [
        ["Sprint Planning", "Inicio de cada sprint", "Selección de requisitos y planificación de tareas"],
        ["Daily Standup", "Diario (auto-gestionado)", "Revisión de progreso, identificación de bloqueos"],
        ["Sprint Review", "Final de cada sprint", "Demostración del incremento funcional"],
        ["Sprint Retrospective", "Final de cada sprint", "Reflexión sobre procesos y mejoras"],
    ],
    col_widths=[3.5*cm, 4*cm, 8.5*cm]
))

story.append(heading("Cronograma de Sprints (5 meses: Abril-Julio 2026)", "SubSectionHeading"))
story.append(make_table(
    ["Sprint", "Período", "Duración", "Entregable"],
    [
        ["Sprint 0", "Abril (Sem 1-2)", "2 sem", "Documentación, diseño detallado, preparación entorno"],
        ["Sprint 1", "Abril (Sem 3-5)", "3 sem", "Simulación Python del protocolo (RS, CRC, fragmentación)"],
        ["Sprint 2", "Mayo (Sem 6-8)", "3 sem", "Firmware Pi Pico para CC1101, driver SPI, frames físicos"],
        ["Sprint 3", "Mayo-Jun (Sem 9-11)", "3 sem", "Integración end-to-end, primeras transferencias"],
        ["Sprint 4", "Junio (Sem 12-14)", "3 sem", "Validación formal y pruebas (FER, PDR, throughput, latencia)"],
        ["Sprint 5", "Jun-Jul (Sem 15-18)", "4 sem", "Escritura final de tesis, revisión y entrega"],
    ],
    col_widths=[2*cm, 3.5*cm, 2*cm, 8.5*cm]
))

story.append(PageBreak())

# ===== 3.5 REQUIREMENTS ENGINEERING =====
story.append(heading("3.5 INGENIERÍA DE REQUERIMIENTOS"))
story.append(heading("3.5.1 Requerimientos Funcionales", "SubSectionHeading"))
story.append(body("Los requerimientos funcionales definen las capacidades que el sistema PTAC debe ofrecer:", True))

story.append(make_table(
    ["ID", "Descripción", "Prioridad", "HU"],
    [
        ["RF-001", "Topología Peer-to-Peer descentralizada", "Alto", "HU001"],
        ["RF-002", "Datos en texto plano, sin cifrado (Ley 18.168)", "Alto", "HU001"],
        ["RF-003", "Fragmentación y reensamblaje en Capa de Transporte", "Alto", "HU001"],
        ["RF-004", "Control de flujo mediante ARQ Selective-Repeat", "Alto", "HU003"],
        ["RF-005", "Corrección de errores FEC con Reed-Solomon RS(255,193)", "Alto", "HU002"],
        ["RF-006", "Validación de integridad de cada frame con CRC-16", "Alto", "HU002"],
        ["RF-007", "Verificación end-to-end del archivo con SHA-256", "Alto", "HU002"],
        ["RF-008", "Compresión de archivos con LZ4 antes de transmisión", "Alto", "HU001"],
        ["RF-009", "Operar en la frecuencia 433.95 MHz", "Alto", "HU001"],
        ["RF-010", "Modulación 4-GFSK a 250 kbps raw", "Alto", "HU001"],
        ["RF-011", "Gestión de sesiones con paquetes SYN, DATA y END", "Medio", "HU001"],
        ["RF-012", "Autenticación opcional con HMAC-SHA256/64", "Medio", "HU002"],
        ["RF-013", "Comunicación CC1101 ↔ RP2040 mediante SPI", "Medio", "HU001"],
        ["RF-014", "Stack principal en Raspberry Pi Zero 2W", "Medio", "HU001"],
        ["RF-015", "Soporte de archivos de hasta ~7.5 MB", "Medio", "HU001"],
        ["RF-016", "Error 0x01 en caso de timeout SYN-ACK", "Medio", "HU003"],
        ["RF-017", "Error 0x05 si hash SHA-256 no coincide", "Medio", "HU002"],
        ["RF-018", "Error 0x04 si frame irreparable por RS", "Bajo", "HU002"],
    ],
    col_widths=[2*cm, 7*cm, 2*cm, 1.5*cm]
))

story.append(heading("3.5.2 Requerimientos No Funcionales", "SubSectionHeading"))
story.append(make_table(
    ["ID", "Descripción", "Métrica"],
    [
        ["RNF-001", "Integridad del archivo en laboratorio", "≥ 98%"],
        ["RNF-002", "Integridad del archivo en campo", "≥ 90%"],
        ["RNF-003", "Throughput efectivo del protocolo", "150-250 kbps"],
        ["RNF-004", "Capacidad de corrección de errores FEC", "≤ 31 bytes/bloque RS"],
        ["RNF-005", "Tamaño máximo de archivo soportado", "~7.5 MB"],
        ["RNF-006", "Potencia de transmisión en laboratorio", "0 dBm"],
        ["RNF-007", "Ventana deslizante del ARQ", "8 frames"],
        ["RNF-008", "Máximo de retransmisiones por frame", "5"],
        ["RNF-009", "Profundidad del interleaving", "16 filas"],
        ["RNF-010", "Overhead del código Reed-Solomon", "32.1%"],
    ],
    col_widths=[2*cm, 6.5*cm, 4*cm]
))

story.append(heading("3.5.3 Historias de Usuario", "SubSectionHeading"))
story.append(make_table(
    ["ID", "Rol", "Enunciado", "Esfuerzo"],
    [
        ["HU001", "Operador emisor", "Transmitir archivo crítico fragmentado y comprimido con LZ4 para compartir información en zonas de catástrofe", "13 pts"],
        ["HU002", "Operador receptor", "Validar integridad mediante SHA-256 y CRC-16 para asegurar que la información no fue adulterada", "8 pts"],
        ["HU003", "Administrador de red", "Manejar control de flujo con ARQ Selective-Repeat y detectar timeouts para garantizar retransmisiones", "5 pts"],
    ],
    col_widths=[1.5*cm, 3*cm, 8.5*cm, 2*cm]
))

story.append(PageBreak())

# ===== 3.6 DESIGN AND ARCHITECTURE =====
story.append(heading("3.6 DISEÑO Y ARQUITECTURA DE ALTO NIVEL"))
story.append(heading("3.6.1 Arquitectura de 4 Capas", "SubSectionHeading"))
story.append(body("El sistema PTAC se organiza en una arquitectura de 4 capas, donde cada capa provee servicios a la capa superior y utiliza los servicios de la capa inferior:", True))

story.append(code_block(
"┌────────────────────────────────────────────┐\n"
"│  CAPA DE APLICACIÓN                        │\n"
"│  LZ4, SHA-256, FileMetadata, HMAC          │\n"
"├────────────────────────────────────────────┤\n"
"│  CAPA DE TRANSPORTE                        │\n"
"│  Selective-Repeat ARQ, sliding window      │\n"
"│  Fragmentación y reensamblaje              │\n"
"├────────────────────────────────────────────┤\n"
"│  CAPA DE ENLACE                            │\n"
"│  Reed-Solomon (255,193), interleaving,     │\n"
"│  CRC-16                                    │\n"
"├────────────────────────────────────────────┤\n"
"│  CAPA FÍSICA                               │\n"
"│  CC1101 driver, 4-GFSK, 250 kbps           │\n"
"└────────────────────────────────────────────┘"
))

story.append(body("<b>Principio de diseño:</b> Cada capa es independiente y verificable de forma aislada, siguiendo el modelo V. La comunicación entre capas se realiza mediante interfaces bien definidas.", False))

story.append(heading("3.6.2 Diagrama de Clases", "SubSectionHeading"))
story.append(body("<b>Capa Física:</b>", False))
story.append(bullet("<mono>CC1101Config</mono> — Parámetros de configuración del transceptor (frecuencia, modulación, potencia, ancho de canal, sync word)"))
story.append(bullet("<mono>CC1101RadioBase</mono> — Clase abstracta con interfaz del radio (send, receive, configure)"))
story.append(bullet("<mono>LoopbackRadio</mono> — Implementación simulada con pérdida, latencia y errores configurables"))
story.append(bullet("<mono>RadioManager</mono> — Orquestador que coordina las capas para transmisión y recepción"))

story.append(body("<b>Capa de Enlace:</b>", False))
story.append(bullet("<mono>ReedSolomonCodec</mono> — Codificador/decodificador RS(255,193) con padding virtual de 66 bytes"))
story.append(bullet("<mono>Interleaver</mono> — Block interleaver con profundidad configurable (default: 16)"))
story.append(bullet("<mono>CRC16</mono> — Implementación de CRC-16-CCITT (polinomio 0x1021)"))
story.append(bullet("<mono>LinkFrame</mono> — Serialización y deserialización de frames con pipeline TX/RX"))

story.append(body("<b>Capa de Transporte:</b>", False))
story.append(bullet("<mono>ARQFrame</mono> — Estructura de frame ARQ con tipo, secuencia, session ID y payload"))
story.append(bullet("<mono>SelectiveRepeatARQ</mono> — Protocolo ARQ con ventana deslizante (size 8), ACK listener, timeout EWMA"))
story.append(bullet("<mono>FlowController</mono> — Fragmentación en chunks ≤ 193 bytes y cálculo adaptativo de timeout"))

story.append(body("<b>Capa de Aplicación:</b>", False))
story.append(bullet("<mono>FileMetadata</mono> — Metadatos del archivo (nombre, tamaño, MIME, timestamp, SHA-256) en JSON"))
story.append(bullet("<mono>LZ4Compressor</mono> — Compresión/descompresión LZ4 con bloques de 64 KB"))
story.append(bullet("<mono>IntegrityVerifier</mono> — Cálculo y verificación de SHA-256 y HMAC-SHA256/64"))
story.append(bullet("<mono>FileTransfer</mono> — Pipeline completo: compress → fragment → transmit → receive → decompress → verify"))

story.append(body("<b>Persistencia:</b> <mono>SessionManager</mono> — Gestor de sesiones con SQLite (WAL mode), CRUD de sesiones, logs y métricas.", False))

story.append(body("<b>Enumeraciones:</b>", False))
story.append(bullet("<mono>FrameType</mono>: DATA=0x01, ACK=0x02, NACK=0x03, SESSION_OPEN=0x10, FILE_META=0x20, FILE_DATA=0x21, FILE_END=0x22, ABORT=0xFF"))
story.append(bullet("<mono>SessionState</mono>: IDLE, SYN_SENT, SYNCED, TX_DATA, TX_END, WAIT_ACK, COMPLETED, FAILED"))
story.append(bullet("<mono>NodeStatus</mono>: READY, TRANSMITTING, RECEIVING, ERROR, OFFLINE"))

story.append(heading("3.6.3 Diagrama de Casos de Uso y Descripción", "SubSectionHeading"))
story.append(body("<b>Caso de Uso Principal: CU-01 — Transmitir Archivo Crítico</b>", False))
story.append(body("<b>Actor Primario:</b> Operador Emisor, Operador Receptor", False))
story.append(body("<b>Actor Secundario:</b> Sistema RF CC1101", False))
story.append(body("<b>Precondiciones:</b> Ambos nodos encendidos en 433.95 MHz, archivo ≤ 7.5 MB, licencia vigente", False))

story.append(body("<b>Flujo Principal:</b>", False))
story.append(bullet("1. El operador emisor selecciona un archivo"))
story.append(bullet("2. El sistema valida el tamaño (≤ 7.5 MB)"))
story.append(bullet("3. Se comprime el archivo con LZ4"))
story.append(bullet("4. Se calcula el hash SHA-256 del archivo original"))
story.append(bullet("5. Se construyen los metadatos (FileMetadata JSON)"))
story.append(bullet("6. Se fragmentan los datos comprimidos en chunks ≤ 193 bytes"))
story.append(bullet("7. Se envía FILE_META al receptor"))
story.append(bullet("8. Se inicia sesión con SYN → SYN-ACK"))
story.append(bullet("9. Se transmiten frames DATA con ARQ Selective-Repeat (ventana 8)"))
story.append(bullet("10. Se envía FILE_END al completar"))
story.append(bullet("11. El receptor reensambla, descomprime y verifica SHA-256"))
story.append(bullet("12. Se envía FILE_ACK si la verificación es exitosa"))
story.append(bullet("13. Se registra la sesión en SQLite"))

story.append(body("<b>Flujos Alternativos:</b>", False))
story.append(bullet("2a. Archivo > 7.5 MB → Error de tamaño, abortar"))
story.append(bullet("8a. Timeout SYN-ACK → Error 0x01, reintentar o abortar"))
story.append(bullet("9a. Frame recibe NACK → Retransmitir (máx 5 reintentos)"))
story.append(bullet("9b. RS no puede corregir → Error 0x04, retransmitir"))
story.append(bullet("11a. SHA-256 no coincide → Error 0x05, notificar al emisor"))

story.append(PageBreak())

story.append(heading("3.6.4 Diagrama de Componentes", "SubSectionHeading"))
story.append(code_block(
"┌──────────────────────────────────────────────┐\n"
"│            PTAC-Node-App                     │\n"
"│  ┌──────────┐ ┌──────────┐ ┌──────────┐     │\n"
"│  │ lib-app  │ │ lib-trans│ │ lib-link │     │\n"
"│  │ IAppLayer│ │ITransLayer││ILinkLayer│     │\n"
"│  └────┬─────┘ └────┬─────┘ └────┬─────┘     │\n"
"│       └──────┬──────┬───────────┘            │\n"
"│       ┌──────▼──────▼───────────────────┐    │\n"
"│       │        RadioManager              │    │\n"
"│       │    (Orquestador del stack)       │    │\n"
"│       └──────────────┬──────────────────┘    │\n"
"│                      │                       │\n"
"│       ┌──────────────▼──────────────────┐    │\n"
"│       │   lib-physical (IPhysicalLayer) │    │\n"
"│       │   CC1101Config, LoopbackRadio   │    │\n"
"│       └──────────────┬──────────────────┘    │\n"
"└──────────────────────┼───────────────────────┘\n"
"                       │ UART / SPI\n"
"┌──────────────────────▼───────────────────────┐\n"
"│  Pi Zero 2W → RP2040 → CC1101 → Antena 433  │\n"
"└──────────────────────────────────────────────┘"
))

story.append(make_table(
    ["Componente", "Interfaces", "Dependencias"],
    [
        ["PTAC-Node-App", "IPTACService", "Todas las librerías, SQLite"],
        ["lib-application", "IApplicationLayer", "lz4-native, hashlib"],
        ["lib-transport", "ITransportLayer", "Ninguna directa"],
        ["lib-link", "ILinkLayer", "reedsolo (biblioteca C)"],
        ["lib-physical", "IPhysicalLayer", "pigpio, spidev"],
        ["CC1101-Module", "SPI", "RP2040, Antena"],
        ["RP2040-MCU", "SPI Master, UART", "CC1101, Pi Zero 2W"],
        ["PiZero2W", "UART, USB, SD", "RP2040, SQLite"],
    ],
    col_widths=[3.5*cm, 4.5*cm, 8*cm]
))

story.append(heading("3.6.5 Diagrama de Despliegue", "SubSectionHeading"))
story.append(body("El sistema se despliega en dos nodos idénticos (Emisor y Receptor), cada uno compuesto por:", True))

story.append(code_block(
"┌──────────────────────────────────────────┐\n"
"│  NODO PTAC (Emisor o Receptor)           │\n"
"│                                          │\n"
"│  ┌────────────────────────────────────┐  │\n"
"│  │  Raspberry Pi Zero 2W              │  │\n"
"│  │  ┌──────────────────────────────┐  │  │\n"
"│  │  │  PTAC-Node-App (Python 3.x)  │  │  │\n"
"│  │  │  App | Trans | Link | Phys   │  │  │\n"
"│  │  │  SessionManager (SQLite WAL) │  │  │\n"
"│  │  └──────────┬───────────────────┘  │  │\n"
"│  │             │ UART 115200 bps      │  │\n"
"│  └─────────────┼──────────────────────┘  │\n"
"│                │                         │\n"
"│  ┌─────────────▼──────────────────────┐  │\n"
"│  │  Raspberry Pi Pico (RP2040)        │  │\n"
"│  │  Firmware: MicroPython / C++       │  │\n"
"│  │  SPI Master → CC1101 control       │  │\n"
"│  └─────────────┬──────────────────────┘  │\n"
"│                │ SPI ≤4 MHz              │\n"
"│  ┌─────────────▼──────────────────────┐  │\n"
"│  │  CC1101 Transceiver                │  │\n"
"│  │  433.95 MHz | 4-GFSK | 250 kbps   │  │\n"
"│  └─────────────┬──────────────────────┘  │\n"
"│                │ RF                      │\n"
"│  ┌─────────────▼──────────────────────┐  │\n"
"│  │  Antena 433 MHz Omnidireccional    │  │\n"
"│  └────────────────────────────────────┘  │\n"
"└──────────────────────────────────────────┘\n"
"\n"
"    ↔ RF 433.95 MHz (Semi-dúplex TDD) ↔\n"
"\n"
"┌──────────────────────────────────────────┐\n"
"│  NODO PTAC (Receptor o Emisor)           │\n"
"│  [Idéntico al nodo anterior]             │\n"
"└──────────────────────────────────────────┘"
))

story.append(make_table(
    ["Conexión", "Protocolo", "Velocidad", "Dirección"],
    [
        ["Pi Zero 2W ↔ RP2040", "UART", "115200 bps", "Bidireccional"],
        ["RP2040 ↔ CC1101", "SPI", "≤4 MHz", "Bidireccional"],
        ["CC1101 ↔ Aire", "RF 4-GFSK", "250 kbps", "Semi-dúplex TDD"],
        ["PC Diagnóstico ↔ Nodo", "UART via USB", "115200 bps", "Bidireccional"],
    ],
    col_widths=[4.5*cm, 3.5*cm, 3*cm, 3.5*cm]
))

story.append(heading("3.6.6 Modelo de la Base de Datos", "SubSectionHeading"))
story.append(body("El sistema utiliza <b>SQLite</b> en modo WAL para persistencia local. El modelo de datos consta de tres tablas:", True))

# sessions table
story.append(body("<b>Tabla: sessions</b>", False))
story.append(make_table(
    ["Columna", "Tipo", "Restricción", "Descripción"],
    [
        ["session_id", "TEXT", "PRIMARY KEY", "Identificador único (UUID)"],
        ["peer_address", "TEXT", "NOT NULL", "Dirección del nodo par"],
        ["started_at", "REAL", "NOT NULL", "Timestamp de inicio"],
        ["file_name", "TEXT", "NOT NULL", "Nombre del archivo"],
        ["file_size", "INTEGER", "NOT NULL", "Tamaño en bytes"],
        ["file_hash", "TEXT", "NOT NULL", "Hash SHA-256 del original"],
        ["status", "TEXT", "NOT NULL", "Estado: completed/failed/aborted"],
    ],
    col_widths=[3*cm, 2.5*cm, 3*cm, 7.5*cm]
))

# transfer_logs
story.append(body("<b>Tabla: transfer_logs</b>", False))
story.append(make_table(
    ["Columna", "Tipo", "Restricción", "Descripción"],
    [
        ["log_id", "INTEGER", "PK AUTOINCREMENT", "ID único del log"],
        ["session_id", "TEXT", "FK → sessions", "Sesión asociada"],
        ["frame_seq", "INTEGER", "NOT NULL", "Nº secuencia del frame"],
        ["frame_type", "INTEGER", "NOT NULL", "Tipo de frame"],
        ["direction", "TEXT", "NOT NULL", "TX o RX"],
        ["timestamp", "REAL", "NOT NULL", "Timestamp del evento"],
        ["notes", "TEXT", "NULL", "Notas adicionales"],
    ],
    col_widths=[3*cm, 2.5*cm, 3*cm, 7.5*cm]
))

# metrics
story.append(body("<b>Tabla: metrics</b>", False))
story.append(make_table(
    ["Columna", "Tipo", "Restricción", "Descripción"],
    [
        ["session_id", "TEXT", "PRIMARY KEY", "ID de sesión"],
        ["frames_sent", "INTEGER", "NOT NULL", "Total frames enviados"],
        ["frames_acked", "INTEGER", "NOT NULL", "Frames confirmados"],
        ["frames_retransmitted", "INTEGER", "NOT NULL", "Frames retransmitidos"],
        ["bytes_sent", "INTEGER", "NOT NULL", "Total bytes enviados"],
        ["bytes_payload", "INTEGER", "NOT NULL", "Bytes útiles de payload"],
        ["start_time", "REAL", "NOT NULL", "Timestamp de inicio"],
        ["end_time", "REAL", "NOT NULL", "Timestamp de fin"],
        ["fer", "REAL", "NOT NULL", "Frame Error Rate"],
        ["pdr", "REAL", "NOT NULL", "Packet Delivery Ratio"],
        ["throughput_bps", "REAL", "NOT NULL", "Throughput en bps"],
        ["latency_ms", "REAL", "NOT NULL", "Latencia total en ms"],
    ],
    col_widths=[3*cm, 2.5*cm, 3*cm, 7.5*cm]
))

story.append(body("<b>Índices:</b> <mono>idx_sessions_status</mono>, <mono>idx_sessions_started</mono>, <mono>idx_logs_session</mono>, <mono>idx_logs_timestamp</mono>.", False))

story.append(PageBreak())

# ===== 3.7 PROJECT SCHEDULE =====
story.append(heading("3.7 CRONOGRAMA DEL PROYECTO"))
story.append(body("El cronograma integra la metodología de gestión (Scrum) y la de desarrollo (modelo V), distribuido en 5 meses:", True))

story.append(make_table(
    ["Semanas", "Período", "Sprint", "Actividad Principal", "Entregable"],
    [
        ["1-2", "Abril 2026", "Sprint 0", "Documentación y Diseño Detallado", "Especificación técnica v1.0"],
        ["3-5", "Abril 2026", "Sprint 1", "Simulación Python del Protocolo", "RS, CRC, fragmentación, loopback"],
        ["6-8", "Mayo 2026", "Sprint 2", "Firmware Pi Pico para CC1101", "Driver SPI, frames físicos"],
        ["9-11", "Mayo-Jun 2026", "Sprint 3", "Integración End-to-End", "Transferencias, link budget"],
        ["12-14", "Junio 2026", "Sprint 4", "Validación Formal y Pruebas", "FER, PDR, throughput, latencia"],
        ["15-18", "Jun-Jul 2026", "Sprint 5", "Escritura Final y Entrega", "Tesis completa, portafolio"],
    ],
    col_widths=[1.8*cm, 2.5*cm, 2*cm, 4.5*cm, 5.2*cm]
))

story.append(body("El cronograma incluye un buffer de 2 semanas distribuido entre los sprints para absorber imprevistos técnicos propios del desarrollo de sistemas embebidos.", True))

# Build PDF
doc.build(story)
print(f"PDF generado exitosamente: {PDF_FILE}")
