// Solemne 3 — Generador .docx
// PTAC — Bruno Moraga Torres — Ingeniería de Software II
const fs = require("fs");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  Header, Footer, AlignmentType, HeadingLevel, BorderStyle, WidthType,
  ShadingType, PageBreak, PageNumber, TableOfContents, LevelFormat,
} = require("docx");

const OUT = "/home/brnomt/Desktop/PTAC/DOCS/solemne3/Solemne3_PTAC_BrunoMoraga.docx";

// ── Page setup ──────────────────────────────────────────────────────
const CM_TO_DXA = (cm) => Math.round(cm / 2.54 * 1440);
const PAGE_W = 12240, PAGE_H = 15840; // US Letter DXA
const MARGIN_LR = CM_TO_DXA(3), MARGIN_TB = CM_TO_DXA(2.5);
const CONTENT_W = PAGE_W - MARGIN_LR * 2; // 8838

const pageProps = {
  page: {
    size: { width: PAGE_W, height: PAGE_H },
    margin: { top: MARGIN_TB, bottom: MARGIN_TB, left: MARGIN_LR, right: MARGIN_LR },
  },
};

const ARIAL = "Arial";
const LINE_SPACING_15 = { line: 360, lineRule: "auto" };

const border = { style: BorderStyle.SINGLE, size: 1, color: "888888" };
const borders = { top: border, bottom: border, left: border, right: border };
const cellMargins = { top: 60, bottom: 60, left: 100, right: 100 };

// ── Helpers ──────────────────────────────────────────────────────────
const p = (text, opts = {}) => new Paragraph({
  alignment: AlignmentType.JUSTIFIED,
  spacing: LINE_SPACING_15,
  ...opts,
  children: [new TextRun({ text, font: ARIAL, size: 24, ...opts.run })]
});

const pr = (runs, opts = {}) => new Paragraph({
  alignment: AlignmentType.JUSTIFIED,
  spacing: LINE_SPACING_15,
  ...opts,
  children: runs.map(r => new TextRun({ font: ARIAL, size: 24, ...r }))
});

const h1 = (text) => new Paragraph({
  heading: HeadingLevel.HEADING_1,
  pageBreakBefore: true,
  spacing: { before: 240, after: 240 },
  children: [new TextRun({ text, font: ARIAL, size: 32, bold: true })],
});

const h2 = (text) => new Paragraph({
  heading: HeadingLevel.HEADING_2,
  spacing: { before: 200, after: 160 },
  children: [new TextRun({ text, font: ARIAL, size: 28, bold: true })],
});

const h3 = (text) => new Paragraph({
  heading: HeadingLevel.HEADING_3,
  spacing: { before: 160, after: 120 },
  children: [new TextRun({ text, font: ARIAL, size: 24, bold: true })],
});

const emptyP = () => new Paragraph({ spacing: LINE_SPACING_15, children: [] });
const pageBreak = () => new Paragraph({ children: [new PageBreak()] });

// Table helpers
function makeTable(colWidths, rows) {
  return new Table({
    width: { size: CONTENT_W, type: WidthType.DXA },
    columnWidths: colWidths,
    rows: rows.map(cells =>
      new TableRow({
        children: cells.map((cell, i) =>
          new TableCell({
            borders,
            margins: cellMargins,
            width: { size: colWidths[i], type: WidthType.DXA },
            shading: cell.shading ? { fill: cell.shading, type: ShadingType.CLEAR } : undefined,
            children: [new Paragraph({
              alignment: cell.align || AlignmentType.LEFT,
              spacing: { line: 276 },
              children: [new TextRun({
                text: cell.text || "",
                font: ARIAL,
                size: cell.size || 20,
                bold: cell.bold || false,
                italics: cell.italics || false,
              })],
            })],
          })
        ),
      })
    )
  });
}

// ── Sections builder ─────────────────────────────────────────────────
const sections = [];

// ══════════════════════════════════════════════════════════════════════
//  PORTADA (no page break — first page)
// ══════════════════════════════════════════════════════════════════════
const portada = [
  emptyP(), emptyP(), emptyP(), emptyP(), emptyP(), emptyP(), emptyP(),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 600, after: 200 },
    children: [new TextRun({ text: "FACULTAD DE INGENIERÍA", font: ARIAL, size: 24, bold: true })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 200 },
    children: [new TextRun({ text: "INGENIERÍA EN COMPUTACIÓN E INFORMÁTICA", font: ARIAL, size: 24 })] }),
  emptyP(), emptyP(), emptyP(),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 400, after: 200 },
    children: [new TextRun({ text: "INGENIERÍA DEL SOFTWARE II", font: ARIAL, size: 32, bold: true })] }),
  emptyP(), emptyP(),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "Solemne 3 — Pruebas, Validación y Calidad del Software", font: ARIAL, size: 26, bold: true })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "Protocolo de Transmisión de Archivos Críticos (PTAC)", font: ARIAL, size: 24, italics: true })] }),
  emptyP(), emptyP(),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "Autor:", font: ARIAL, size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "Bruno Moraga Torres", font: ARIAL, size: 24, bold: true })] }),
  emptyP(),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "Grupo: N° 1", font: ARIAL, size: 24 })] }),
  emptyP(), emptyP(), emptyP(),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "PROFESOR", font: ARIAL, size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "MIGUEL ANGEL COCHEA TOMALA", font: ARIAL, size: 24, bold: true })] }),
  emptyP(), emptyP(), emptyP(), emptyP(),
  new Paragraph({ alignment: AlignmentType.CENTER,
    children: [new TextRun({ text: "SANTIAGO, CHILE — JUNIO 2026", font: ARIAL, size: 24 })] }),
];

sections.push({ properties: pageProps, children: portada });

// ══════════════════════════════════════════════════════════════════════
//  TABLA DE CONTENIDOS
// ══════════════════════════════════════════════════════════════════════
const tocSection = [
  h1("TABLA DE CONTENIDOS"),
  new TableOfContents("Table of Contents", { hyperlink: true, headingStyleRange: "1-3" }),
];

sections.push({ properties: pageProps, children: tocSection });

// ══════════════════════════════════════════════════════════════════════
//  3.1 APLICACIÓN DEL MODELO ATAM
// ══════════════════════════════════════════════════════════════════════

// --- 3.1.1 Fase 1 — Presentación ---
const atamFase1 = [
  h1("3.1 Aplicación del Modelo ATAM"),
  p("El Architecture Tradeoff Analysis Method (ATAM), propuesto por el Software Engineering Institute (SEI) de Carnegie Mellon, es un método estructurado para evaluar la calidad arquitectónica de un sistema de software. ATAM permite identificar los compromisos (tradeoffs) y riesgos que implica cada decisión de diseño, evaluando la arquitectura frente a los atributos de calidad priorizados por los stakeholders."),
  p("El presente análisis aplica las 4 fases y 9 pasos del método ATAM al sistema PTAC (Protocolo de Transmisión de Archivos Críticos), un sistema embebido de radiofrecuencia diseñado para equipos de primera respuesta en Chile durante catástrofes naturales. El análisis se basa en los documentos generados durante las asignaturas Ingeniería de Software II y Portafolio de Proyecto, incluyendo el Control 3 de ATAM, la Solemne 2 y los capítulos de tesis correspondientes."),

  h2("3.1.1 Fase 1 — Presentación"),

  h3("Descripción del Sistema y Contexto de Uso"),
  p("PTAC es un sistema embebido de radiofrecuencia que permite la transmisión íntegra, descentralizada y transparente de archivos binarios críticos entre equipos de primera respuesta durante catástrofes naturales, cuando las infraestructuras de telecomunicaciones convencionales (fibra óptica, torres celulares, redes eléctricas) han colapsado, generando las denominadas \"zonas de silencio digital\"."),
  p("El sistema opera en la banda ISM de 433.95 MHz bajo licencia de radioaficionado (Aspirante a CD3ILE), utilizando modulación 2-GFSK a 250 kbps con un stack de 4 capas propietarias que priorizan integridad y robustez sobre velocidad. Cada nodo cuesta menos de USD 50 en componentes y emplea hardware de código abierto ampliamente disponible: Raspberry Pi Zero 2W como computador embebido principal, Raspberry Pi Pico (RP2040) como microcontrolador para control del transceptor, y CC1101 de Texas Instruments como transceptor RF."),
  p("El contexto de uso es el escenario post-desastre: terremotos, tsunamis, incendios forestales y aluviones donde las infraestructuras de telecomunicaciones han fallado. Los actores principales son el Operador Emisor (HU001), el Operador Receptor (HU002) y el Administrador de Red (HU003), complementados por la trazabilidad de sesiones (HU004)."),

  h3("Objetivos del Negocio"),
  p("Los objetivos del negocio (Business Drivers) constituyen la piedra angular del análisis ATAM, pues todas las decisiones arquitectónicas deben trazarse hasta el cumplimiento de estas metas:"),
  pr([
    { text: "OB1 — Garantizar la Integridad de Archivos Críticos en Zonas Sin Infraestructura:", bold: true },
    { text: " Asegurar que cualquier archivo transmitido llegue al receptor sin alteración alguna. La integridad se verifica en dos dimensiones: por trama mediante CRC-16 en capa de enlace, y end-to-end mediante SHA-256 en capa de aplicación." },
  ]),
  pr([
    { text: "OB2 — Operar Dentro del Marco Legal Chileno sin Comprometer la Autenticidad:", bold: true },
    { text: " Cumplir estrictamente la Ley 18.168 (Artículo 36), que prohíbe la codificación o encriptación de datos en bandas libres. PTAC implementa el paradigma de \"Autenticidad sin Ocultamiento\": payload en texto plano + SHA-256 + HMAC-SHA256/64 opcional." },
  ]),
  pr([
    { text: "OB3 — Proveer un Sistema de Bajo Costo y Alta Disponibilidad:", bold: true },
    { text: " Cada nodo PTAC cuesta menos de USD 50, utilizando hardware open-source (Pi Zero 2W + RP2040 + CC1101) y Python 3.x como lenguaje principal, facilitando la reproducibilidad y mantenibilidad." },
  ]),
  pr([
    { text: "OB4 — Asegurar la Robustez Operativa en Canales RF Degradados:", bold: true },
    { text: " PTAC debe entregar archivos íntegros incluso cuando más del 12% de los símbolos en una trama presenten errores. Esto se logra mediante una cascada de mecanismos de resiliencia en las 4 capas: FEC Reed-Solomon RS(255,193), interleaving (depth=16), ARQ Selective-Repeat y timeout adaptativo EWMA." },
  ]),

  h3("Vista General de la Arquitectura"),
  p("La arquitectura de PTAC se organiza en un stack de 4 capas inspirado en el modelo OSI pero simplificado y optimizado para comunicación P2P sobre radiofrecuencia:"),
  pr([
    { text: "Capa Física:", bold: true },
    { text: " CC1101 @ 433.95 MHz, modulación 2-GFSK, 250 kbps. Firmware en MicroPython/C++ sobre RP2040 (Cortex-M0+ @ 133 MHz). Comunicación SPI ≤4 MHz con el transceptor. Sync word 0xD391 + CRC-16 por hardware." },
  ]),
  pr([
    { text: "Capa de Enlace:", bold: true },
    { text: " Codificación/decodificación Reed-Solomon RS(255,193) con capacidad de corrección de 31 bytes erróneos por bloque. Interleaving de profundidad 16 para dispersar errores en ráfaga. CRC-16-CCITT por software para detección adicional de corrupción." },
  ]),
  pr([
    { text: "Capa de Transporte:", bold: true },
    { text: " Fragmentación y reensamblaje de datos comprimidos (chunks ≤193 bytes). Control de flujo mediante Selective-Repeat ARQ con ventana deslizante de 8 tramas. Timeout adaptativo calculado mediante EWMA (α=0.125) con margen de 4σ. Gestión de sesiones SYN/SYN-ACK/DATA/END." },
  ]),
  pr([
    { text: "Capa de Aplicación:", bold: true },
    { text: " Compresión/descompresión LZ4 (bloques 64 KB). Cálculo y verificación de SHA-256 end-to-end. Serialización de metadatos de archivo en JSON. Autenticación opcional HMAC-SHA256/64." },
  ]),
  p("Adicionalmente, el sistema cuenta con persistencia en SQLite (modo WAL, conexiones thread-local) con 3 tablas: sessions, transfer_logs y metrics, gestionadas por el módulo SessionManager."),
  p("El siguiente diagrama de despliegue ilustra la arquitectura completa del sistema, mostrando dos nodos PTAC (Emisor y Receptor) comunicándose a través del enlace RF en 433.95 MHz."),
  p("[INSERTAR CAPTURA: Diagrama de Despliegue — Arquitectura PTAC con 2 nodos, stack de 4 capas, componentes hardware (Pi Zero 2W, RP2040, CC1101) e interconexiones (UART, SPI, RF)]", { run: { italics: true, color: "2563EB" } }),
];

sections.push({ properties: pageProps, children: atamFase1 });

// --- 3.1.2 Fase 2 — Investigación y Análisis ---
const atamFase2 = [
  h2("3.1.2 Fase 2 — Investigación y Análisis"),

  h3("Descripción de Componentes Arquitectónicos"),
  p("El sistema PTAC se descompone en 5 módulos de software y 3 componentes de hardware, siguiendo una correspondencia directa con las capas del protocolo:"),
  p("En software: PTAC-Node-App (orquestador que coordina el pipeline completo), lib-physical (configuración del CC1101, TX/RX de paquetes crudos vía SPI), lib-link (RS(255,193), interleaving, CRC-16), lib-transport (fragmentación, ARQ Selective-Repeat, gestión de sesiones), y lib-application (LZ4, SHA-256, HMAC opcional, serialización JSON)."),
  p("En hardware: Raspberry Pi Zero 2W (Quad-core ARM A53, 512 MB RAM, ejecuta Python 3.x y SQLite), Raspberry Pi Pico RP2040 (Cortex-M0+ @ 133 MHz, 264 KB SRAM, firmware de control del CC1101), y CC1101 + antena omnidireccional 433 MHz (transceptor RF sub-GHz, modulación 2-GFSK, 250 kbps)."),

  h3("Selección y Justificación de Atributos de Calidad"),
  p("Se han seleccionado tres atributos de calidad para el análisis ATAM, alineados con los objetivos del negocio y los requisitos no funcionales críticos del sistema:"),
  pr([
    { text: "Integridad (Reliability/Integrity):", bold: true },
    { text: " Es el atributo prioritario de PTAC. En emergencias, un plano estructural corrupto puede costar vidas. La integridad se garantiza mediante una arquitectura de defensa en profundidad con 4 capas de verificación: CRC-16 (hardware) → RS(255,193) → CRC-16 (software) → SHA-256 end-to-end. Este atributo responde a OB1 y está alineado con la necesidad operativa de confianza absoluta en los datos transmitidos." },
  ]),
  pr([
    { text: "Robustez (Robustness/Fault Tolerance):", bold: true },
    { text: " En canales RF post-desastre, el espectro radioeléctrico puede presentar condiciones adversas: interferencia electromagnética, desvanecimiento multitrayecto y ruido térmico. La robustez se materializa en la cascada de mecanismos de resiliencia: FEC Reed-Solomon, interleaving anti-ráfaga, ARQ Selective-Repeat con timeout adaptativo EWMA, y retransmisión selectiva (solo frames fallidos, no la ventana completa). Este atributo responde a OB4." },
  ]),
  pr([
    { text: "Desempeño (Performance):", bold: true },
    { text: " Si bien PTAC prioriza integridad y robustez sobre velocidad, el desempeño sigue siendo relevante: un archivo de 1 MB debe transmitirse en un tiempo operativamente aceptable (~2-4 minutos). El desempeño se optimiza mediante compresión LZ4 (~30-50% de reducción), fragmentación eficiente, y ventana deslizante de 8 tramas que permite pipeline de transmisión. Este atributo responde a OB3 (sistema práctico y utilizable en terreno)." },
  ]),

  h3("Árbol de Utilidad (Utility Tree)"),
  p("El Árbol de Utilidad organiza los atributos de calidad como ramas desde la raíz \"Utilidad\", desglosándose en escenarios específicos con estímulo, entorno, respuesta esperada y medida de éxito. A cada escenario se le asigna una prioridad (Alta/Media/Baja) y una estimación de implementabilidad (Alta/Media/Baja)."),

  p("[INSERTAR CAPTURA: Árbol de Utilidad completo con raíz 'Utilidad', 3 ramas (Integridad, Robustez, Desempeño) y 8 hojas (escenarios)]", { run: { italics: true, color: "2563EB" } }),

  h3("Escenarios del Atributo Integridad"),
  p("Se definen 3 escenarios para el atributo Integridad:"),
  pr([
    { text: "INT-01 — Verificación SHA-256 End-to-End:", bold: true },
    { text: " Estímulo: Un archivo de 500 KB ha sido transmitido completo. Entorno: Canal RF con 0% de errores (condiciones ideales de laboratorio). Respuesta esperada: El hash SHA-256 calculado por el receptor coincide exactamente con el hash calculado por el emisor antes de la transmisión. Medida de éxito: Coincidencia bit a bit del hash (100% de archivos en pruebas de laboratorio). Prioridad: Alta. Implementabilidad: Alta." },
  ]),
  pr([
    { text: "INT-02 — Detección de Corrupción por CRC-16:", bold: true },
    { text: " Estímulo: Una trama de enlace sufre corrupción de 1 byte durante la transmisión. Entorno: Canal RF con ruido simulado (error rate 0.1%). Respuesta esperada: El CRC-16 de la trama no coincide; la trama se marca como corrupta y se descarta a nivel de enlace. Medida de éxito: 100% de detección de tramas corruptas (probabilidad de no detección < 1/65536). Prioridad: Alta. Implementabilidad: Alta." },
  ]),
  pr([
    { text: "INT-03 — Corrección de Errores por Reed-Solomon:", bold: true },
    { text: " Estímulo: Un bloque RS(255,193) sufre 31 bytes erróneos (máximo corregible). Entorno: Canal RF con errores aleatorios uniformemente distribuidos. Respuesta esperada: El decodificador RS corrige los 31 bytes y entrega el bloque original sin errores. Medida de éxito: 100% de bloques corregidos cuando errores ≤ 31 bytes por bloque. Prioridad: Alta. Implementabilidad: Alta." },
  ]),

  h3("Escenarios del Atributo Robustez"),
  p("Se definen 3 escenarios para el atributo Robustez:"),
  pr([
    { text: "ROB-01 — Recuperación ante Pérdida de Paquetes vía ARQ:", bold: true },
    { text: " Estímulo: Durante la transmisión de un archivo de 1000 fragmentos, 50 frames (5%) no reciben ACK. Entorno: Canal RF con pérdida de paquetes simulada del 5%. Respuesta esperada: El ARQ Selective-Repeat retransmite selectivamente solo los 50 frames perdidos (no la ventana completa). Medida de éxito: 100% de frames recuperados tras retransmisión; máximo 5 reintentos por frame antes de abortar. Prioridad: Alta. Implementabilidad: Alta." },
  ]),
  pr([
    { text: "ROB-02 — Resistencia a Errores en Ráfaga por Interleaving:", bold: true },
    { text: " Estímulo: Una ráfaga de 100 bits consecutivos erróneos afecta la transmisión. Entorno: Canal RF con errores en ráfaga simulados. Respuesta esperada: El interleaving (depth=16) dispersa la ráfaga entre 16 bloques RS, cada uno recibiendo ≤6-7 bytes erróneos (bien dentro de t=31). Medida de éxito: 100% de recuperación de ráfagas de hasta ~100 símbolos consecutivos. Prioridad: Alta. Implementabilidad: Media." },
  ]),
  pr([
    { text: "ROB-03 — Establecimiento de Sesión con Timeout Adaptativo:", bold: true },
    { text: " Estímulo: El canal RF presenta latencia variable debido a condiciones ambientales cambiantes. Entorno: Operación en campo con interferencia intermitente. Respuesta esperada: El timeout adaptativo EWMA (α=0.125, margen 4σ) recalibra dinámicamente el valor de timeout, reduciendo falsos timeouts y retransmisiones innecesarias. Medida de éxito: Timeout converge a μ+4σ en ≤10 observaciones; tasa de falsos timeouts < 1%. Prioridad: Media. Implementabilidad: Media." },
  ]),

  h3("Escenarios del Atributo Desempeño"),
  p("Se definen 2 escenarios para el atributo Desempeño:"),
  pr([
    { text: "PERF-01 — Throughput en Transferencia de Archivo Típico:", bold: true },
    { text: " Estímulo: Transmisión de un archivo de 1 MB comprimido con LZ4. Entorno: Canal RF limpio (0% errores), Pi Zero 2W + RP2040 + CC1101 en loopback. Respuesta esperada: El throughput efectivo (payload útil / tiempo total) alcanza ≥150 kbps considerando overhead de RS (32.1%), CRC-16, headers ARQ e interleaving. Medida de éxito: Throughput efectivo ≥150 kbps en condiciones ideales; archivo de 1 MB transmitido en ≤4 minutos. Prioridad: Media. Implementabilidad: Alta." },
  ]),
  pr([
    { text: "PERF-02 — Reducción de Volumen por Compresión LZ4:", bold: true },
    { text: " Estímulo: Un archivo de texto/JSON de 2 MB es seleccionado para transmisión. Entorno: Capa de aplicación en Pi Zero 2W. Respuesta esperada: LZ4 comprime el archivo a ≤1.2 MB (ratio ≥40%) en menos de 500 ms. Medida de éxito: Ratio de compresión ≥30% para archivos de texto; tiempo de compresión < 500 ms para archivos ≤2 MB. Prioridad: Media. Implementabilidad: Alta." },
  ]),

  p("La siguiente tabla resume el Árbol de Utilidad con las prioridades e implementabilidades asignadas:"),
  makeTable([1600, 1200, 1800, 1800, 1200, 1238], [
    [{ text: "Escenario", bold: true, shading: "1E3A5F", size: 20 }, { text: "Atributo", bold: true, shading: "1E3A5F", size: 20 }, { text: "Estímulo", bold: true, shading: "1E3A5F", size: 20 }, { text: "Medida de Éxito", bold: true, shading: "1E3A5F", size: 20 }, { text: "Prioridad", bold: true, shading: "1E3A5F", size: 20 }, { text: "Implementabilidad", bold: true, shading: "1E3A5F", size: 20 }],
    [{ text: "INT-01" }, { text: "Integridad" }, { text: "Archivo 500 KB transmitido" }, { text: "SHA-256 coincide 100%" }, { text: "Alta" }, { text: "Alta" }],
    [{ text: "INT-02" }, { text: "Integridad" }, { text: "1 byte corrupto en trama" }, { text: "100% detección CRC-16" }, { text: "Alta" }, { text: "Alta" }],
    [{ text: "INT-03" }, { text: "Integridad" }, { text: "31 bytes erróneos en RS" }, { text: "100% corrección" }, { text: "Alta" }, { text: "Alta" }],
    [{ text: "ROB-01" }, { text: "Robustez" }, { text: "5% pérdida de paquetes" }, { text: "100% recuperación ARQ" }, { text: "Alta" }, { text: "Alta" }],
    [{ text: "ROB-02" }, { text: "Robustez" }, { text: "Ráfaga 100 bits erróneos" }, { text: "100% dispersión interleaving" }, { text: "Alta" }, { text: "Media" }],
    [{ text: "ROB-03" }, { text: "Robustez" }, { text: "Latencia variable" }, { text: "Timeout converge en ≤10 obs." }, { text: "Media" }, { text: "Media" }],
    [{ text: "PERF-01" }, { text: "Desempeño" }, { text: "Archivo 1 MB en canal limpio" }, { text: "Throughput ≥150 kbps" }, { text: "Media" }, { text: "Alta" }],
    [{ text: "PERF-02" }, { text: "Desempeño" }, { text: "Archivo 2 MB comprimir" }, { text: "Ratio ≥30%, <500 ms" }, { text: "Media" }, { text: "Alta" }],
  ]),
];

sections.push({ properties: pageProps, children: atamFase2 });

// --- 3.1.3 Fase 3 — Prueba ---
const atamFase3 = [
  h2("3.1.3 Fase 3 — Prueba"),

  h3("Enfoques Arquitectónicos Clave"),
  p("El análisis ATAM requiere identificar y describir al menos dos enfoques arquitectónicos (Architectural Approaches) y analizar su impacto sobre los atributos de calidad priorizados. Para PTAC se han identificado los siguientes:"),

  h3("Enfoque 1: Arquitectura de 4 Capas con Separación Estricta de Responsabilidades"),
  p("La organización en 4 capas (Física, Enlace, Transporte y Aplicación) constituye la decisión arquitectónica estructural más significativa de PTAC. Cada capa se comunica exclusivamente con sus capas adyacentes mediante interfaces bien definidas (IPhysicalLayer, ILinkLayer, ITransportLayer, IApplicationLayer), siguiendo el principio de Separación de Responsabilidades (Separation of Concerns)."),
  p("Impacto sobre atributos de calidad:"),
  pr([
    { text: "Integridad (positivo):", bold: true },
    { text: " La defensa en profundidad con verificaciones en múltiples capas (CRC hardware → RS FEC → CRC software → SHA-256) elimina puntos únicos de fallo en la detección de corrupción. Cada capa puede fallar independientemente sin comprometer la integridad end-to-end." },
  ]),
  pr([
    { text: "Robustez (positivo):", bold: true },
    { text: " La separación permite que cada capa implemente su propio mecanismo de tolerancia a fallos (FEC en enlace, ARQ en transporte, verificación en aplicación) sin acoplamiento. Si una capa no puede recuperar datos, la capa superior puede solicitar retransmisión." },
  ]),
  pr([
    { text: "Desempeño (negativo):", bold: true },
    { text: " Cada capa introduce overhead de procesamiento y aumenta la latencia total. El paso de datos entre capas requiere copias de memoria y serialización/deserialización. El overhead total estimado (RS + CRC + headers ARQ) es aproximadamente 35-40% del ancho de banda bruto." },
  ]),

  h3("Enfoque 2: Selective-Repeat ARQ con Timeout Adaptativo EWMA"),
  p("El control de flujo mediante Selective-Repeat ARQ con ventana deslizante de 8 tramas y timeout adaptativo basado en EWMA (Exponentially Weighted Moving Average, α=0.125) constituye el segundo enfoque arquitectónico clave. A diferencia de Go-Back-N (que retransmite toda la ventana ante una pérdida) o Stop-and-Wait (que transmite un frame a la vez), Selective-Repeat solo retransmite los frames específicos que no recibieron ACK."),
  p("El timeout adaptativo EWMA calcula dinámicamente el valor de timeout como μ_RTT + 4σ_RTT, donde μ_RTT es la media exponencialmente ponderada del round-trip time y σ_RTT es la desviación estándar. Esto permite que el sistema se adapte a condiciones de canal variables sin requerir configuración manual."),
  p("Impacto sobre atributos de calidad:"),
  pr([
    { text: "Desempeño (positivo):", bold: true },
    { text: " Selective-Repeat maximiza la utilización del canal al permitir transmisión en pipeline (hasta 8 frames en vuelo simultáneamente). La retransmisión selectiva evita el desperdicio de ancho de banda de Go-Back-N." },
  ]),
  pr([
    { text: "Robustez (positivo):", bold: true },
    { text: " El timeout adaptativo elimina la fragilidad de un timeout fijo: en canales limpios, el timeout se reduce (respuesta más rápida); en canales ruidosos, se amplía (evita falsos timeouts). Esto es crítico en escenarios post-desastre donde las condiciones RF son impredecibles." },
  ]),
  pr([
    { text: "Integridad (neutro):", bold: true },
    { text: " El ARQ no afecta directamente la integridad de los datos, pero la retransmisión garantiza que los datos eventualmente lleguen completos, complementando la verificación de integridad." },
  ]),

  h3("Identificación de Riesgos, Puntos Sensibles y Trade-offs"),
  p("El análisis de los enfoques arquitectónicos revela los siguientes elementos críticos:"),
  pr([
    { text: "Riesgo R1 — Dependencia del RP2040 como punto único de fallo RF:", bold: true },
    { text: " Si el firmware del RP2040 falla o el SPI con el CC1101 se interrumpe, el nodo completo pierde capacidad de comunicación. Mitigación: Watchdog timer en firmware y smoke test de 10 puntos que verifica la salud del stack completo antes de cada uso." },
  ]),
  pr([
    { text: "Riesgo R2 — Limitación de tamaño de archivo (~7.5 MB):", bold: true },
    { text: " El espacio de secuenciación de 2 bytes en la capa de transporte limita el número máximo de fragmentos. Para archivos mayores, se requiere transmisión en múltiples sesiones. Mitigación: Documentado como restricción conocida; trabajo futuro: extensión a 4 bytes de secuenciación." },
  ]),
  pr([
    { text: "Riesgo R3 — Interferencia en banda ISM 433.95 MHz:", bold: true },
    { text: " Al ser una banda de uso compartido, pueden existir interferencias de otros dispositivos (controles remotos, sensores). Mitigación: Sync word robusta (0xD391), CRC-16 por hardware + software, y FEC Reed-Solomon que corrige hasta 31 bytes por bloque." },
  ]),
  pr([
    { text: "Punto Sensible PS1 — Parámetros RS (nsym=62, n=255):", bold: true },
    { text: " La capacidad de corrección (t=31) y el overhead (32.1%) son directamente proporcionales a nsym. Aumentar nsym mejora la robustez pero reduce el throughput efectivo. El valor actual (62) es un compromiso calibrado para canales RF sub-GHz con condiciones moderadas." },
  ]),
  pr([
    { text: "Punto Sensible PS2 — Tamaño de ventana ARQ (W=8):", bold: true },
    { text: " Una ventana mayor aumenta el throughput (más frames en vuelo) pero consume más memoria en el RP2040 (264 KB SRAM limitada) y complica el manejo de buffers de retransmisión. El valor 8 equilibra desempeño y consumo de recursos." },
  ]),
  pr([
    { text: "Tradeoff T1 — Integridad vs. Desempeño:", bold: true },
    { text: " El overhead de RS(255,193) es 32.1%: por cada 193 bytes de datos, se transmiten 255 bytes. Esto reduce el throughput efectivo de 250 kbps brutos a aproximadamente 145-155 kbps netos. La decisión arquitectónica prioriza la integridad sobre la velocidad, aceptando este costo." },
  ]),
  pr([
    { text: "Tradeoff T2 — Autenticidad vs. Privacidad:", bold: true },
    { text: " La Ley 18.168 prohíbe el cifrado en bandas libres. PTAC sacrifica privacidad (payload en texto plano) para cumplir la normativa, compensando con autenticidad (HMAC-SHA256/64 opcional) e integridad (SHA-256). Cualquier receptor puede leer el contenido, pero solo puede verificar que proviene de una fuente legítima." },
  ]),
];

sections.push({ properties: pageProps, children: atamFase3 });

// --- 3.1.4 Fase 4 — Informe de Resultados ---
const atamFase4 = [
  h2("3.1.4 Fase 4 — Informe de Resultados"),

  h3("Síntesis de Hallazgos del Análisis ATAM"),
  p("El análisis ATAM aplicado a la arquitectura PTAC revela un diseño sólido y coherente con los objetivos del negocio. Los tres atributos de calidad priorizados (Integridad, Robustez y Desempeño) están adecuadamente cubiertos por decisiones arquitectónicas concretas y trazables:"),
  pr([
    { text: "Integridad:", bold: true },
    { text: " La arquitectura de 4 capas con defensa en profundidad proporciona verificación redundante en cada nivel del stack. Los 3 escenarios de integridad (INT-01, INT-02, INT-03) son todos de prioridad Alta e implementabilidad Alta, lo que indica que el atributo más crítico del sistema está bien soportado." },
  ]),
  pr([
    { text: "Robustez:", bold: true },
    { text: " La combinación de FEC Reed-Solomon, interleaving, ARQ Selective-Repeat y timeout adaptativo EWMA proporciona múltiples capas de resiliencia. Los escenarios ROB-01 y ROB-02 son de prioridad Alta; ROB-03 (timeout adaptativo) es de prioridad Media, reflejando su rol como optimización más que como requisito fundamental." },
  ]),
  pr([
    { text: "Desempeño:", bold: true },
    { text: " El throughput efectivo estimado de ~150 kbps y la compresión LZ4 ofrecen un desempeño operativamente aceptable para archivos de hasta ~7.5 MB. Los escenarios PERF-01 y PERF-02 son de prioridad Media, consistente con la filosofía de diseño que prioriza integridad sobre velocidad." },
  ]),
  p("Los riesgos identificados (R1-R3) son mitigables con las estrategias documentadas. Los puntos sensibles (PS1-PS2) representan parámetros de diseño calibrados que pueden ajustarse en iteraciones futuras. Los trade-offs (T1-T2) son inherentes al dominio del problema y han sido aceptados conscientemente."),

  h3("Conclusiones sobre la Viabilidad de la Arquitectura"),
  p("La arquitectura PTAC es viable para satisfacer los atributos de calidad priorizados. Las decisiones arquitectónicas están fundamentadas en algoritmos y patrones probados (Reed-Solomon validado en misiones Voyager y NASA-CCSDS, LZ4 estándar industrial, SHA-256 como el hash criptográfico más auditado del mundo). La modularidad de las 4 capas permite verificación independiente y facilita la evolución futura del sistema."),
  p("La principal limitación arquitectónica es el overhead de integridad (~35-40% del ancho de banda bruto), que es un costo aceptable dado el dominio de aplicación. En emergencias, la integridad de la información es más valiosa que la velocidad de transmisión."),

  h3("Recomendaciones de Mejora para Iteraciones Futuras"),
  p("Basándose en los hallazgos del análisis ATAM, se proponen las siguientes recomendaciones:"),
  pr([
    { text: "1. Extensión del espacio de secuenciación a 4 bytes:", bold: true },
    { text: " Permitiría transmitir archivos de hasta ~500 MB, eliminando la restricción actual de ~7.5 MB." },
  ]),
  pr([
    { text: "2. Migración a 868 MHz (banda ISM sin licencia en Chile):", bold: true },
    { text: " Eliminaría la dependencia de licencia de radioaficionado, facilitando la adopción por organismos de emergencia." },
  ]),
  pr([
    { text: "3. Implementación de handshake SYN/SYN-ACK completo:", bold: true },
    { text: " El gestor de sesiones actual tiene estados reservados (SYN_SENT, SYNCED, WAIT_ACK) para un protocolo de establecimiento de sesión más robusto que permita negociación de parámetros." },
  ]),
  pr([
    { text: "4. Soporte para topología mesh simple:", bold: true },
    { text: " Permitiría retransmisión multi-salto, extendiendo el alcance efectivo más allá del enlace punto a punto actual." },
  ]),
];

sections.push({ properties: pageProps, children: atamFase4 });

// ══════════════════════════════════════════════════════════════════════
//  3.2 CUADRO DE ATRIBUTOS DE CALIDAD — ISO/IEC 25010
// ══════════════════════════════════════════════════════════════════════
const isoSection = [
  h1("3.2 Cuadro de Atributos de Calidad — ISO/IEC 25010"),
  p("La norma ISO/IEC 25010 define un modelo de calidad del producto software estructurado en 8 características principales. A continuación, se presenta el cuadro de atributos de calidad aplicado al sistema PTAC, seleccionando las 6 características más relevantes para el dominio del proyecto. Para cada característica se define al menos un indicador medible y se describe un escenario concreto de verificación."),

  makeTable([1600, 2000, 1800, 3438], [
    [{ text: "Característica", bold: true, shading: "1E3A5F", size: 20 }, { text: "Descripción del Atributo", bold: true, shading: "1E3A5F", size: 20 }, { text: "Indicador Medible", bold: true, shading: "1E3A5F", size: 20 }, { text: "Escenario de Verificación", bold: true, shading: "1E3A5F", size: 20 }],

    [{ text: "Funcionalidad" },
     { text: "Capacidad del sistema para proporcionar las funciones que satisfacen las necesidades operativas explícitas e implícitas. En PTAC: transmisión y recepción de archivos binarios con verificación de integridad." },
     { text: "Tasa de éxito en transferencias: N° de transferencias completadas exitosamente / N° total de transferencias intentadas × 100%. Objetivo: ≥98% en condiciones de laboratorio." },
     { text: "Se ejecuta el test end-to-end (tests/test_e2e.py) con 100 archivos de entre 10 KB y 1 MB generados aleatoriamente. Se verifica que el SHA-256 del archivo recibido coincida con el original en ≥98/100 casos. El test cubre el pipeline TX completo: compresión LZ4 → SHA-256 → fragmentación → RS → interleaving → CRC → transmisión → recepción → verificación inversa." }],

    [{ text: "Confiabilidad" },
     { text: "Capacidad del sistema para mantener un nivel especificado de rendimiento bajo condiciones definidas durante un período de tiempo. En PTAC: capacidad de mantener la integridad de los datos incluso en canales RF ruidosos." },
     { text: "Frame Error Rate (FER) post-corrección RS: N° de frames con errores no corregibles / N° total de frames transmitidos. Objetivo: FER < 0.1% con BER de entrada ≤10⁻³." },
     { text: "Se configura el test_e2e.py con error_rate=0.01 y burst_error_len=0. Se transmiten 500 frames RS(255,193). Se verifica que la FER post-corrección sea <0.1%. Si la FER es mayor, se investiga si la causa es RS saturation (>31 errores/bloque) o fallo en el interleaving." }],

    [{ text: "Usabilidad" },
     { text: "Capacidad del producto para ser entendido, aprendido, usado y resultar atractivo para el usuario. En PTAC: interfaz de línea de comandos (CLI) y TUI para operadores de emergencia sin formación técnica en RF." },
     { text: "Tiempo para completar una transmisión desde CLI: Tiempo transcurrido desde que el usuario ejecuta 'python main.py send <archivo>' hasta que el sistema confirma el inicio de la transmisión. Objetivo: <5 segundos (sin contar compresión de archivos grandes)." },
     { text: "Se mide el tiempo de interacción del usuario con 5 archivos de diferentes tamaños (10 KB, 100 KB, 500 KB, 1 MB, 5 MB). Un operador sin experiencia técnica ejecuta los comandos de envío siguiendo la documentación. Se verifica que el feedback del sistema (barra de progreso, estado de la sesión) sea comprensible y que el tiempo de setup sea <5 segundos." }],

    [{ text: "Eficiencia" },
     { text: "Capacidad del sistema para proporcionar un rendimiento apropiado en relación con la cantidad de recursos utilizados. En PTAC: throughput efectivo y uso de CPU/memoria en el Pi Zero 2W." },
     { text: "Throughput efectivo (kbps): (tamaño del archivo original en bits) / (tiempo total de transmisión en segundos) / 1000. Objetivo: ≥150 kbps en canal limpio; ≥100 kbps con BER ≤10⁻³. Uso de CPU durante TX: <80% en Pi Zero 2W." },
     { text: "Se ejecuta una transferencia de archivo de 500 KB en modo loopback con error_rate=0. Se mide el tiempo desde el inicio de la compresión hasta la verificación SHA-256 final. Se calcula el throughput dividiendo el tamaño del archivo original por el tiempo total. Se verifica que el uso de CPU (medido con htop/psutil) no exceda el 80% en ningún core del Pi Zero 2W." }],

    [{ text: "Mantenibilidad" },
     { text: "Capacidad del producto para ser modificado de manera efectiva y eficiente. En PTAC: modularidad de las 4 capas, interfaces bien definidas, código documentado y estructura de paquetes Python estándar." },
     { text: "Cobertura de pruebas unitarias: N° de líneas cubiertas por tests / N° total de líneas de código × 100%. Objetivo: ≥70% de cobertura para módulos críticos (lib-link, lib-transport, lib-application)." },
     { text: "Se ejecuta el comando 'python -m pytest tests/ --cov=ptac --cov-report=term'. Cada capa (link, transport, app) tiene pruebas unitarias independientes que verifican sus interfaces. Se verifica que la cobertura global sea ≥70%. Un desarrollador externo debe poder entender la arquitectura de 4 capas leyendo únicamente el archivo PTAC.md y los docstrings de cada módulo." }],

    [{ text: "Portabilidad" },
     { text: "Capacidad del sistema para ser transferido de un entorno a otro. En PTAC: capacidad de ejecutar el stack en diferentes modelos de Raspberry Pi y la independencia del firmware respecto del hardware RF." },
     { text: "N° de plataformas soportadas verificadas: Cantidad de entornos donde el smoke test de 10 puntos se ejecuta exitosamente. Objetivo: ≥2 plataformas (Pi Zero 2W + al menos una adicional: Pi 3B+, Pi 4, o entorno de desarrollo x86_64)." },
     { text: "Se ejecuta el smoke test (smoke_test.py) en: (1) Raspberry Pi Zero 2W con RP2040 + CC1101, y (2) entorno de desarrollo x86_64 con LoopbackRadio. Se verifica que los 10 checkpoints pasen exitosamente en ambas plataformas. El modo loopback permite desarrollo y testing sin hardware RF físico." }],
  ]),
];

sections.push({ properties: pageProps, children: isoSection });

// ══════════════════════════════════════════════════════════════════════
//  3.3 CASOS DE PRUEBA
// ══════════════════════════════════════════════════════════════════════
const casosPrueba = [
  h1("3.3 Casos de Prueba"),
  p("A continuación se documentan los casos de prueba correspondientes a las Historias de Usuario desarrolladas durante el proyecto PTAC. Cada HU cuenta con al menos 2 casos de prueba: uno para el flujo exitoso (happy path) y al menos uno para flujo alternativo o de error. Todos los casos son verificables con el código entregado en el repositorio del proyecto."),
  p("El proyecto PTAC está compuesto por 4 Historias de Usuario, todas implementadas por Bruno Moraga Torres, quien ejerce los roles de Product Owner, Scrum Master y Developer. Las HU son:"),
  pr([{ text: "HU001:", bold: true }, { text: " Transmisión de Archivo Crítico Fragmentado y Comprimido." }]),
  pr([{ text: "HU002:", bold: true }, { text: " Validación de Integridad End-to-End." }]),
  pr([{ text: "HU003:", bold: true }, { text: " Control de Flujo con ARQ y Detección de Timeouts." }]),
  pr([{ text: "HU004:", bold: true }, { text: " Trazabilidad y Persistencia de Sesiones." }]),

  h2("3.3.1 Casos de Prueba — HU001"),
  p("HU001: Como Operador Emisor, necesito seleccionar, comprimir y transmitir archivos críticos hacia nodos receptores en la zona de operaciones, para compartir información táctica sin depender de infraestructura de telecomunicaciones."),

  makeTable([900, 1600, 2800, 2300, 1238], [
    [{ text: "ID", bold: true, shading: "1E3A5F", size: 20 }, { text: "HU", bold: true, shading: "1E3A5F", size: 20 }, { text: "Condición / Escenario", bold: true, shading: "1E3A5F", size: 20 }, { text: "Resultado Esperado", bold: true, shading: "1E3A5F", size: 20 }, { text: "Responsable", bold: true, shading: "1E3A5F", size: 20 }],

    [{ text: "CP-001" }, { text: "HU001" },
     { text: "Happy Path: Transmisión exitosa de un archivo de 100 KB en canal limpio. El operador ejecuta 'python main.py send archivo_test.bin'. El archivo es comprimido con LZ4, fragmentado, codificado con RS, transmitido vía LoopbackRadio y recibido íntegramente." },
     { text: "El sistema comprime el archivo (ratio ~30-50%), transmite todos los fragmentos, confirma recepción de ACKs, cierra la sesión con END y muestra 'Transfer complete'. SHA-256 del archivo recibido coincide con el original. La sesión queda registrada en SQLite con status='complete'." },
     { text: "Bruno Moraga Torres (Developer)" }],

    [{ text: "CP-002" }, { text: "HU001" },
     { text: "Flujo alternativo: Intento de transmisión de archivo que excede el tamaño máximo permitido (~7.5 MB). El operador ejecuta 'python main.py send archivo_grande.bin' donde el archivo supera MAX_FILE_SIZE." },
     { text: "El sistema valida el tamaño del archivo en la capa de aplicación antes de iniciar la compresión. Detecta que el archivo excede el límite (~7.5 MB), rechaza la operación y muestra un mensaje de error descriptivo: 'Error: archivo excede el tamaño máximo de X bytes'. No se inicia la sesión. No se consume ancho de banda." },
     { text: "Bruno Moraga Torres (Developer)" }],

    [{ text: "CP-003" }, { text: "HU001" },
     { text: "Flujo alternativo: Archivo vacío (0 bytes). El operador intenta transmitir un archivo de tamaño 0." },
     { text: "El sistema detecta que el archivo tiene tamaño 0 bytes y rechaza la transmisión con un mensaje de error. No se crea sesión ni se transmite ningún frame por el enlace RF." },
     { text: "Bruno Moraga Torres (Developer)" }],
  ]),

  h2("3.3.2 Casos de Prueba — HU002"),
  p("HU002: Como Operador Receptor, necesito recibir, validar la integridad (SHA-256 + CRC) y descomprimir archivos, para asegurar que la información táctica no fue adulterada durante el tránsito por el canal RF."),

  makeTable([900, 1600, 2800, 2300, 1238], [
    [{ text: "ID", bold: true, shading: "1E3A5F", size: 20 }, { text: "HU", bold: true, shading: "1E3A5F", size: 20 }, { text: "Condición / Escenario", bold: true, shading: "1E3A5F", size: 20 }, { text: "Resultado Esperado", bold: true, shading: "1E3A5F", size: 20 }, { text: "Responsable", bold: true, shading: "1E3A5F", size: 20 }],

    [{ text: "CP-004" }, { text: "HU002" },
     { text: "Happy Path: Recepción y verificación exitosa de un archivo transmitido íntegramente. Se ejecuta el test_e2e.py con error_rate=0. El receptor recibe todos los frames, verifica CRC-16 por trama, decodifica RS, reensambla, descomprime y verifica SHA-256." },
     { text: "Todas las verificaciones de CRC-16 pasan. La decodificación RS no encuentra errores (0 correcciones). El archivo reensamblado y descomprimido tiene el mismo tamaño que el original. SHA-256 coincide exactamente. El sistema registra la sesión como 'complete' con FER=0.0 y PDR=1.0." },
     { text: "Bruno Moraga Torres (Developer)" }],

    [{ text: "CP-005" }, { text: "HU002" },
     { text: "Flujo de error: Detección de corrupción deliberada en SHA-256. Se ejecuta el test_e2e.py pero se modifica manualmente 1 byte del archivo antes de la verificación final de hash. Simula un ataque de inyección de datos o corrupción no detectada por capas inferiores." },
     { text: "La verificación SHA-256 falla (hash mismatch). El sistema lanza IntegrityError con el mensaje 'SHA-256 mismatch: expected X… got Y…'. El archivo recibido NO se guarda en el directorio de recepción. La sesión se marca como 'failed' en SQLite. El operador es notificado del fallo de integridad." },
     { text: "Bruno Moraga Torres (Developer)" }],

    [{ text: "CP-006" }, { text: "HU002" },
     { text: "Condición de borde: Recepción con errores corregibles (10 bytes erróneos por bloque RS). Se ejecuta test_e2e.py con error_rate=0.02 y burst_error_len=0. El canal introduce ~10 bytes erróneos por bloque RS de 255 bytes." },
     { text: "El CRC-16 por trama puede detectar algunos errores (dependiendo de su ubicación). La capa RS corrige exitosamente los errores (10 ≤ t=31). El archivo final pasa la verificación SHA-256. El sistema registra métricas de corrección: número de bytes corregidos por RS." },
     { text: "Bruno Moraga Torres (Developer)" }],
  ]),

  h2("3.3.3 Casos de Prueba — HU003"),
  p("HU003: Como Administrador de Red, necesito gestionar el control de flujo mediante ARQ Selective-Repeat, detectar timeouts y supervisar retransmisiones, para asegurar la confiabilidad de la transmisión en entornos RF degradados."),

  makeTable([900, 1600, 2800, 2300, 1238], [
    [{ text: "ID", bold: true, shading: "1E3A5F", size: 20 }, { text: "HU", bold: true, shading: "1E3A5F", size: 20 }, { text: "Condición / Escenario", bold: true, shading: "1E3A5F", size: 20 }, { text: "Resultado Esperado", bold: true, shading: "1E3A5F", size: 20 }, { text: "Responsable", bold: true, shading: "1E3A5F", size: 20 }],

    [{ text: "CP-007" }, { text: "HU003" },
     { text: "Happy Path: Control de flujo sin pérdidas. Se transmiten 100 fragmentos en canal limpio. El ARQ mantiene la ventana deslizante de 8 frames, todos los ACKs se reciben a tiempo, no hay retransmisiones." },
     { text: "Los 100 frames se transmiten secuencialmente. La ventana deslizante avanza sin bloqueos. Se reciben 100 ACKs. Estadísticas ARQ: frames_sent=100, frames_acked=100, frames_retransmitted=0. El throughput es máximo para las condiciones del canal (~150-155 kbps netos). La sesión completa en el tiempo estimado." },
     { text: "Bruno Moraga Torres (Developer)" }],

    [{ text: "CP-008" }, { text: "HU003" },
     { text: "Flujo de error: Timeout por pérdida del 30% de paquetes. Se configura el LoopbackRadio con packet_loss=0.3. De 100 frames, ~30 no reciben ACK dentro del timeout." },
     { text: "El ARQ Selective-Repeat detecta los timeouts (timeout_ms vencido sin ACK). Retransmite selectivamente solo los ~30 frames perdidos (no toda la ventana). frames_sent ~130, frames_acked=100, frames_retransmitted ~30. La sesión completa exitosamente (aunque más lenta). SHA-256 coincide." },
     { text: "Bruno Moraga Torres (Developer)" }],

    [{ text: "CP-009" }, { text: "HU003" },
     { text: "Condición de borde: Timeout adaptativo EWMA converge. Se simula un canal con latencia variable: primeros 10 frames con RTT=50ms, luego RTT sube a 200ms. El timeout adaptativo debe recalibrarse." },
     { text: "El timeout inicial (basado en RTT=50ms) causa falsos timeouts cuando la latencia sube a 200ms. El EWMA (α=0.125) detecta el cambio y en ≤10 observaciones recalibra el timeout a ~μ+4σ del nuevo RTT. Los falsos timeouts cesan. La sesión completa exitosamente. Métricas de timeout registradas en SQLite." },
     { text: "Bruno Moraga Torres (Developer)" }],
  ]),

  h2("3.3.4 Casos de Prueba — HU004"),
  p("HU004: Como Administrador de Red, necesito que el sistema mantenga trazabilidad de todas las sesiones de transferencia, registrando sesiones, logs de tramas y métricas de rendimiento en una base de datos SQLite, para permitir auditoría post-evento y análisis de rendimiento."),

  makeTable([900, 1600, 2800, 2300, 1238], [
    [{ text: "ID", bold: true, shading: "1E3A5F", size: 20 }, { text: "HU", bold: true, shading: "1E3A5F", size: 20 }, { text: "Condición / Escenario", bold: true, shading: "1E3A5F", size: 20 }, { text: "Resultado Esperado", bold: true, shading: "1E3A5F", size: 20 }, { text: "Responsable", bold: true, shading: "1E3A5F", size: 20 }],

    [{ text: "CP-010" }, { text: "HU004" },
     { text: "Happy Path: Registro completo de sesión de transferencia. Se ejecuta una transmisión exitosa de un archivo de 500 KB. El módulo SessionManager registra la sesión, los logs de transferencia y las métricas en SQLite." },
     { text: "Tabla 'sessions': 1 registro con session_id único, peer_address, file_name, file_size, file_hash, status='complete', started_at y timestamp. Tabla 'transfer_logs': N registros (uno por frame) con frame_seq, frame_type (DATA/ACK/END), direction (TX/RX), timestamp. Tabla 'metrics': 1 registro con frames_sent, frames_acked, frames_retransmitted, bytes_sent, fer, pdr, throughput_bps, latency_ms calculados. La suma de frames_acked + retransmitted = frames_sent." },
     { text: "Bruno Moraga Torres (Developer)" }],

    [{ text: "CP-011" }, { text: "HU004" },
     { text: "Flujo alternativo: Sesión fallida por errores irrecuperables. Se configura el canal con error_rate=0.15 (excede capacidad RS con interleaving). El ARQ agota sus 5 reintentos máximos y aborta la sesión." },
     { text: "La sesión se registra con status='failed'. Las métricas reflejan el fallo: FER alta, PDR <1.0. La tabla transfer_logs contiene los frames que sí se transmitieron/recibieron antes del fallo. El error ARQMaxRetriesError queda registrado en los logs del sistema. La sesión fallida es trazable: se puede determinar cuántos frames llegaron y cuáles fallaron." },
     { text: "Bruno Moraga Torres (Developer)" }],

    [{ text: "CP-012" }, { text: "HU004" },
     { text: "Condición de borde: SQLite en modo WAL con acceso concurrente. Durante una transferencia activa, se abre una segunda conexión SQLite (simulando consulta concurrente de métricas) desde otro thread." },
     { text: "SQLite en modo WAL permite lecturas concurrentes sin bloquear la escritura. La segunda conexión puede consultar sessions y metrics sin interferir con la escritura de transfer_logs de la sesión activa. El PRAGMA journal_mode=WAL está activo y verificado. Las conexiones thread-local aseguran que cada hilo tiene su propia conexión." },
     { text: "Bruno Moraga Torres (Developer)" }],
  ]),
  p("Nota: Los IDs CP-001 a CP-012 cubren las 4 HU con 3 casos cada una, totalizando 12 casos de prueba que abarcan flujos exitosos, flujos alternativos/de error y condiciones de borde. Todos los casos son verificables ejecutando el script tests/test_e2e.py con los parámetros indicados o consultando directamente la base de datos SQLite generada (ptac_sessions.db)."),
];

sections.push({ properties: pageProps, children: casosPrueba });

// ══════════════════════════════════════════════════════════════════════
//  3.4 EVIDENCIAS DEL DESARROLLO DEL PRODUCTO
// ══════════════════════════════════════════════════════════════════════
const evidencias = [
  h1("3.4 Evidencias del Desarrollo del Producto"),
  p("Esta sección presenta las evidencias del avance del producto a la fecha de la Solemne 3 (junio 2026), organizadas por Historia de Usuario. Se incluyen fragmentos de código representativos, capturas de pantalla del sistema en funcionamiento y trazabilidad con el Sprint Backlog definido en la Solemne 2."),

  h2("3.4.1 Trazabilidad con el Sprint Backlog"),
  p("El desarrollo del producto PTAC ha seguido la planificación de 5 sprints definida en la Solemne 2. La siguiente tabla muestra la trazabilidad entre las HU, los sprints y los módulos implementados:"),

  makeTable([1400, 1600, 1200, 2200, 2438], [
    [{ text: "Sprint", bold: true, shading: "1E3A5F", size: 20 }, { text: "Período", bold: true, shading: "1E3A5F", size: 20 }, { text: "Estado", bold: true, shading: "1E3A5F", size: 20 }, { text: "HU Cubiertas", bold: true, shading: "1E3A5F", size: 20 }, { text: "Entregable Principal", bold: true, shading: "1E3A5F", size: 20 }],
    [{ text: "Sprint 0" }, { text: "Abril S1-2" }, { text: "✅ Completado" }, { text: "Todas" }, { text: "Documentación, diseño detallado, PTAC.md, BRAIN.md, estructura del repositorio" }],
    [{ text: "Sprint 1" }, { text: "Abril S3-5" }, { text: "✅ Completado" }, { text: "HU001, HU002" }, { text: "Simulación Python: Reed-Solomon RS(255,193), CRC-16, fragmentación, LoopbackRadio, smoke tests" }],
    [{ text: "Sprint 2" }, { text: "Mayo S6-8" }, { text: "✅ Completado" }, { text: "HU001" }, { text: "Firmware Pi Pico (RP2040) para CC1101: driver SPI, frames físicos, cc1101_spi.py, main.py firmware" }],
    [{ text: "Sprint 3" }, { text: "May-Jun S9-11" }, { text: "✅ Completado" }, { text: "HU001-HU004" }, { text: "Integración end-to-end Pi Zero 2W ↔ Pi Pico. PTAC-Node-App, 4 librerías, SessionManager SQLite, ARQ, tests e2e" }],
    [{ text: "Sprint 4" }, { text: "Jun S12-14" }, { text: "🔄 En progreso" }, { text: "HU002, HU003" }, { text: "Validación formal: FER, PDR, throughput, latencia. Métricas en SQLite. Casos de prueba documentados (esta Solemne 3)" }],
    [{ text: "Sprint 5" }, { text: "Jun-Jul S15-18" }, { text: "⏳ Planificado" }, { text: "Todas" }, { text: "Escritura final de tesis, revisión, y entrega de portafolio" }],
  ]),

  h2("3.4.2 Evidencias por Historia de Usuario"),

  h3("HU001 — Transmisión de Archivo Crítico Fragmentado y Comprimido"),
  p("Estado: Completada. El pipeline de transmisión está completamente implementado en main.py y en las 4 librerías del stack PTAC. El siguiente fragmento muestra el flujo principal de transmisión con compresión LZ4 y cálculo de SHA-256:"),
  p("[INSERTAR CAPTURA: Ejecución de 'python main.py send test.txt' mostrando la salida completa: estado de compresión, fragmentación, progreso de transmisión y confirmación final]", { run: { italics: true, color: "2563EB" } }),
  p("Fragmento de código representativo — Pipeline de transmisión (main.py: función send_file):"),
  p("El siguiente fragmento muestra la secuencia principal del pipeline TX: compresión LZ4 → cálculo SHA-256 → fragmentación → transmisión con ARQ. El código está extraído de main.py, líneas 200-280, y se ha simplificado para claridad.", { run: { italics: true, size: 20 } }),
  p("def send_file(args):\n    # 1. Leer y validar archivo\n    file_data = open(args.file, 'rb').read()\n    if len(file_data) > MAX_FILE_SIZE:\n        print(f'Error: archivo excede {MAX_FILE_SIZE} bytes')\n        return\n    # 2. Comprimir con LZ4\n    compressed = compress_data(file_data, COMPRESSION_ALGO)\n    # 3. Calcular SHA-256 del original\n    file_hash = compute_hash(file_data)\n    # 4. Fragmentar\n    chunks = FlowController().fragment(compressed, PAYLOAD_MAX_SIZE)\n    # 5. Transmitir con ARQ\n    await arq.send(chunks, session_id=session_id)\n    # 6. Verificar y registrar en SQLite", { run: { font: "Courier New", size: 18 } }),

  h3("HU002 — Validación de Integridad End-to-End"),
  p("Estado: Completada. La verificación de integridad abarca 4 niveles: CRC-16 hardware (CC1101), CRC-16 software (capa de enlace), Reed-Solomon FEC (capa de enlace) y SHA-256 (capa de aplicación)."),
  p("[INSERTAR CAPTURA: Resultado de 'python -m pytest tests/test_ptac.py -v' mostrando tests de CRC-16, Reed-Solomon y verificación SHA-256 pasando exitosamente]", { run: { italics: true, color: "2563EB" } }),
  p("Fragmento de código representativo — Verificación CRC-16 en capa de enlace (ptac/link/codec.py):"),
  p("def crc16_check(data_with_crc: bytes) -> bool:\n    if len(data_with_crc) < 2:\n        return False\n    payload = data_with_crc[:-2]\n    expected = struct.unpack('>H', data_with_crc[-2:])[0]\n    return crc16(payload) == expected\n\ndef verify_hash(data: bytes, expected_hash: str) -> bool:\n    actual = hashlib.sha256(data).hexdigest()\n    if actual != expected_hash:\n        raise IntegrityError(\n            f'SHA-256 mismatch: expected {expected_hash[:16]}…'\n        )\n    return True", { run: { font: "Courier New", size: 18 } }),
  p("[INSERTAR CAPTURA: Fragmento de código del test_e2e.py mostrando la verificación SHA-256 final]", { run: { italics: true, color: "2563EB" } }),

  h3("HU003 — Control de Flujo con ARQ y Detección de Timeouts"),
  p("Estado: Completada. El ARQ Selective-Repeat está implementado en ptac/transport/arq.py con ventana deslizante de 8 tramas, timeout adaptativo EWMA (α=0.125) y máximo 5 reintentos por frame."),
  p("[INSERTAR CAPTURA: Salida de test_e2e.py con packet_loss=0.3 mostrando estadísticas de retransmisión ARQ]", { run: { italics: true, color: "2563EB" } }),
  p("Fragmento de código representativo — Timeout adaptativo EWMA (ptac/transport/arq.py):"),
  p("class SelectiveRepeatARQ:\n    def __init__(self, window_size=8, max_retries=5, ack_timeout=0.5):\n        self.window_size = window_size\n        self.max_retries = max_retries\n        self._ewma_alpha = 0.125  # EWMA smoothing factor\n        self._rtt_ewma = ack_timeout  # Initial RTT estimate\n        self._rtt_var = 0.0  # RTT variance\n    def _update_timeout(self, measured_rtt: float):\n        # EWMA update: μ = α×sample + (1−α)×μ\n        self._rtt_ewma = (self._ewma_alpha * measured_rtt\n                          + (1 - self._ewma_alpha) * self._rtt_ewma)\n        diff = abs(measured_rtt - self._rtt_ewma)\n        self._rtt_var = (self._ewma_alpha * diff\n                         + (1 - self._ewma_alpha) * self._rtt_var)\n        # Timeout = μ + 4σ\n        return self._rtt_ewma + 4 * (self._rtt_var ** 0.5)", { run: { font: "Courier New", size: 18 } }),

  h3("HU004 — Trazabilidad y Persistencia de Sesiones"),
  p("Estado: Completada. El módulo SessionManager (ptac/sessions/manager.py) implementa persistencia en SQLite con 3 tablas, modo WAL y conexiones thread-local."),
  p("[INSERTAR CAPTURA: Consulta SQLite mostrando las tablas sessions, transfer_logs y metrics con datos de una transferencia real]", { run: { italics: true, color: "2563EB" } }),
  p("Fragmento de código representativo — Schema SQLite y modo WAL (ptac/sessions/manager.py):"),
  p("class SessionManager:\n    def __init__(self, db_path='ptac_sessions.db'):\n        self._local = threading.local()\n        self.initialize()\n    def _get_conn(self):\n        conn = sqlite3.connect(self.db_path)\n        conn.row_factory = sqlite3.Row\n        conn.execute('PRAGMA journal_mode=WAL')  # Write-Ahead Logging\n        conn.execute('PRAGMA foreign_keys=ON')\n        return conn\n    # 3 tablas: sessions, transfer_logs, metrics\n    # sessions: session_id, peer_address, started_at, file_name,\n    #           file_size, file_hash, status\n    # transfer_logs: frame_seq, frame_type, direction (TX/RX),\n    #                timestamp\n    # metrics: frames_sent, frames_acked, frames_retransmitted,\n    #          bytes_sent, fer, pdr, throughput_bps, latency_ms", { run: { font: "Courier New", size: 18 } }),

  h2("3.4.3 Smoke Tests y Pruebas Automatizadas"),
  p("El proyecto incluye una suite de pruebas automatizadas que validan el stack completo:"),
  pr([{ text: "tests/test_ptac.py:", bold: true }, { text: " Suite de pruebas unitarias con clases para CRC-16, Reed-Solomon, Interleaver, LinkFrame, ARQ Frame y SessionManager. Cubre los 4 niveles del Modelo V." }]),
  pr([{ text: "tests/test_e2e.py:", bold: true }, { text: " Prueba end-to-end del pipeline completo con LoopbackRadio, permitiendo simular condiciones de canal (error_rate, burst_error_len) sin hardware físico." }]),
  pr([{ text: "Smoke test de 10 puntos:", bold: true }, { text: " Verificación rápida de salud del stack: (1) Python imports, (2) CRC-16, (3) RS encode/decode, (4) Interleaving, (5) Link Framing, (6) ARQ Frames, (7) Flow Control, (8) Session Management, (9) LZ4+SHA-256, (10) LoopbackRadio." }]),
  p("[INSERTAR CAPTURA: Ejecución del smoke test de 10 puntos con todos los checks pasando]", { run: { italics: true, color: "2563EB" } }),

  h2("3.4.4 Estructura del Repositorio"),
  p("La siguiente estructura de directorios muestra la organización modular del código fuente, reflejando la arquitectura de 4 capas y la separación de responsabilidades:"),
  p("PTAC/\n├── main.py                  # CLI principal (send, receive, status, test)\n├── PTAC.md                  # Documento de referencia completo\n├── ptac/                     # Paquete principal\n│   ├── __init__.py\n│   ├── config.py             # Constantes, enumeraciones, tipos\n│   ├── exceptions.py         # Jerarquía de excepciones\n│   ├── app/                  # Capa de Aplicación\n│   │   └── file_transfer.py  # LZ4, SHA-256, FileMetadata\n│   ├── transport/            # Capa de Transporte\n│   │   └── arq.py            # ARQ Selective-Repeat, FlowController\n│   ├── link/                 # Capa de Enlace\n│   │   └── codec.py          # RS(255,193), Interleaving, CRC-16\n│   ├── radio/                # Capa Física\n│   │   ├── cc1101.py         # Driver CC1101 (producción)\n│   │   └── loopback.py       # LoopbackRadio (testing)\n│   └── sessions/             # Persistencia\n│       └── manager.py        # SessionManager SQLite WAL\n├── firmware/                 # Firmware RP2040\n│   ├── cc1101_spi.py         # Driver SPI del CC1101\n│   └── main.py               # Firmware principal\n├── tests/\n│   ├── test_ptac.py          # Suite de pruebas unitarias\n│   └── test_e2e.py           # Prueba end-to-end\n└── requirements.txt", { run: { font: "Courier New", size: 18 } }),
];

sections.push({ properties: pageProps, children: evidencias });

// ══════════════════════════════════════════════════════════════════════
//  BUILD
// ══════════════════════════════════════════════════════════════════════
const doc = new Document({
  styles: {
    default: { document: { run: { font: ARIAL, size: 24 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 32, bold: true, font: ARIAL },
        paragraph: { spacing: { before: 240, after: 240 }, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 28, bold: true, font: ARIAL },
        paragraph: { spacing: { before: 180, after: 180 }, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 24, bold: true, font: ARIAL },
        paragraph: { spacing: { before: 120, after: 120 }, outlineLevel: 2 } },
    ]
  },
  sections,
});

Packer.toBuffer(doc).then(buf => {
  fs.writeFileSync(OUT, buf);
  console.log("✅ DOCX generated: " + OUT);
  console.log("   Size: " + (buf.length / 1024).toFixed(1) + " KB");
}).catch(err => {
  console.error("❌ Error:", err.message);
  process.exit(1);
});
