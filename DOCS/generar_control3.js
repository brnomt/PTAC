const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  Header, Footer, AlignmentType, LevelFormat,
  TableOfContents, HeadingLevel, BorderStyle, WidthType, ShadingType,
  PageNumber, PageBreak
} = require('docx');

// ─── DIMENSIONES ───────────────────────────────────────
const MARGIN_TOP = 1417;       // 2.5 cm
const MARGIN_BOTTOM = 1417;
const MARGIN_LEFT = 1701;      // 3 cm
const MARGIN_RIGHT = 1701;
const PAGE_W = 12240;          // Letter
const PAGE_H = 15840;
const CONTENT_W = PAGE_W - MARGIN_LEFT - MARGIN_RIGHT; // 8838

// ─── HELPERS ───────────────────────────────────────────
const border = { style: BorderStyle.SINGLE, size: 1, color: "999999" };
const borders = { top: border, bottom: border, left: border, right: border };
const cellMargins = { top: 60, bottom: 60, left: 100, right: 100 };

function txt(text, opts = {}) {
  return new TextRun({ text, font: "Arial", size: 24, ...opts });
}

function para(children, opts = {}) {
  const runs = Array.isArray(children) ? children : [txt(children, opts)];
  return new Paragraph({
    alignment: AlignmentType.JUSTIFIED,
    spacing: { line: 360 },
    ...opts.paragraph,
    children: runs,
  });
}

function h1(text, newPage = true) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_1,
    pageBreakBefore: newPage,
    spacing: { line: 360 },
    children: [txt(text, { bold: true, size: 32 })],
  });
}

function h2(text) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_2,
    spacing: { line: 360 },
    children: [txt(text, { bold: true, size: 28 })],
  });
}

function h3(text) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_3,
    spacing: { line: 360 },
    children: [txt(text, { bold: true, size: 26 })],
  });
}

function boldPara(label, rest) {
  return para([txt(label, { bold: true }), txt(rest)]);
}

function cell(text, opts = {}) {
  const runs = typeof text === 'string' ? [txt(text)] : text;
  return new TableCell({
    borders,
    width: opts.width ? { size: opts.width, type: WidthType.DXA } : undefined,
    margins: cellMargins,
    shading: opts.shading ? { fill: opts.shading, type: ShadingType.CLEAR } : undefined,
    verticalAlign: opts.vAlign || "center",
    children: [new Paragraph({
      alignment: opts.align || AlignmentType.LEFT,
      spacing: { line: 280 },
      children: runs,
    })],
  });
}

function headerCell(text, width) {
  return cell(text, { width, shading: "1F4E79", bold: true, align: AlignmentType.CENTER });
}

function makeTable(headers, rows, colWidths) {
  const totalW = colWidths.reduce((a, b) => a + b, 0);
  const hdrRow = new TableRow({
    tableHeader: true,
    children: headers.map((h, i) => cell(h, {
      width: colWidths[i],
      shading: "1F4E79",
      align: AlignmentType.CENTER,
      bold: true,
    }).child),
  });
  // Rebuild header cells with white text
  const hdrCells = headers.map((h, i) =>
    new TableCell({
      borders,
      width: { size: colWidths[i], type: WidthType.DXA },
      margins: cellMargins,
      shading: { fill: "1F4E79", type: ShadingType.CLEAR },
      verticalAlign: "center",
      children: [new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { line: 280 },
        children: [txt(h, { bold: true, color: "FFFFFF" })],
      })],
    })
  );
  const dataRows = rows.map(row =>
    new TableRow({
      children: row.map((c, i) => cell(c, { width: colWidths[i] })),
    })
  );
  return new Table({
    width: { size: totalW, type: WidthType.DXA },
    columnWidths: colWidths,
    rows: [new TableRow({ tableHeader: true, children: hdrCells }), ...dataRows],
  });
}

function bullet(text, ref = "bullets", level = 0) {
  return new Paragraph({
    numbering: { reference: ref, level },
    spacing: { line: 360 },
    alignment: AlignmentType.JUSTIFIED,
    children: typeof text === 'string' ? [txt(text)] : text,
  });
}

function pageBreak() {
  return new Paragraph({ children: [new PageBreak()] });
}

// ─── CONTENIDO ─────────────────────────────────────────

const children = [];

// ═══════════ PORTADA ═══════════
children.push(
  new Paragraph({ spacing: { before: 4800 }, children: [] }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { line: 360 },
    children: [txt("INGENIERÍA DE SOFTWARE II", { bold: true, size: 36 })],
  }),
  new Paragraph({ spacing: { before: 400 }, children: [] }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { line: 360 },
    children: [txt("Control 3", { bold: true, size: 32 })],
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { line: 360 },
    children: [txt("Aplicación del Modelo ATAM al Proyecto de Ingeniería", { size: 26 })],
  }),
  new Paragraph({ spacing: { before: 600 }, children: [] }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { line: 360 },
    children: [txt("Protocolo de Transmisión de Archivos Críticos (PTAC)", { bold: true, size: 28 })],
  }),
  new Paragraph({ spacing: { before: 1200 }, children: [] }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { line: 360 },
    children: [txt("Autor: Bruno Moraga Torres", { size: 26 })],
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { line: 360 },
    children: [txt("Unidad II: Arquitectura de Sistemas — Semanas 9-10", { size: 24 })],
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { line: 360 },
    children: [txt("Mayo 2026", { size: 24 })],
  }),
  pageBreak()
);

// ═══════════ ÍNDICE DE CONTENIDOS ═══════════
children.push(
  new Paragraph({
    heading: HeadingLevel.HEADING_1,
    spacing: { line: 360 },
    children: [txt("Índice de Contenidos", { bold: true, size: 32 })],
  }),
  new TableOfContents("Índice de Contenidos", { hyperlink: true, headingStyleRange: "1-3" }),
  pageBreak()
);

// ═══════════ SECCIÓN I: INTRODUCCIÓN ═══════════
children.push(h1("1. Introducción y Método ATAM", false));

children.push(h2("1.1 Contexto del Control"));
children.push(para("El presente documento aplica el método ATAM (Architecture Tradeoff Analysis Method) al proyecto Protocolo de Transmisión de Archivos Críticos (PTAC), desarrollado como parte del portafolio de Ingeniería de Software II. El método ATAM, propuesto por el Software Engineering Institute (SEI) de Carnegie Mellon, permite evaluar sistemáticamente la calidad arquitectónica de un sistema, identificando los compromisos (tradeoffs) y riesgos que implica cada decisión de diseño."));
children.push(para("PTAC es un sistema embebido de radiofrecuencia diseñado para equipos de primera respuesta en Chile (Bomberos, Carabineros, SAR, SENAPRED), cuyo objetivo es permitir la transmisión descentralizada, íntegra y transparente de archivos binarios críticos en escenarios donde las infraestructuras de telecomunicaciones convencionales han colapsado, generando las denominadas " + '"zonas de silencio digital".'));

children.push(h2("1.2 Fases y Pasos del Método ATAM Aplicados"));
children.push(para("El método ATAM se estructura en 4 fases y 9 pasos. La tabla siguiente resume cómo cada fase y paso se aborda en las secciones del presente documento."));

children.push(makeTable(
  ["Fase", "Paso", "Descripción ATAM", "Sección del Documento"],
  [
    ["Fase 0: Preparación", "Paso 0", "Asociación y preparación de la evaluación", "Sección 1 — Introducción"],
    ["Fase 1: Evaluación", "Paso 1", "Presentar el método ATAM", "Sección 1.2 — Esta tabla"],
    ["Fase 1: Evaluación", "Paso 2", "Presentar los Objetivos del Negocio", "Sección 3 — Objetivos del Negocio"],
    ["Fase 1: Evaluación", "Paso 3", "Presentar la Arquitectura", "Sección 4 — Arquitectura Propuesta"],
    ["Fase 1: Evaluación", "Paso 4", "Identificar Enfoques Arquitectónicos", "Sección 4.3 — Patrones y Enfoques"],
    ["Fase 1: Evaluación", "Paso 5", "Generar Árbol de Utilidad", "Sección 6 — Árbol de Utilidad"],
    ["Fase 1: Evaluación", "Paso 6", "Analizar Enfoques Arquitectónicos", "Sección 5 — Atributos de Calidad"],
    ["Fase 2: Evaluación", "Paso 7", "Lluvia de Ideas y Priorización de Escenarios", "Sección 7 — Análisis de Escenarios"],
    ["Fase 2: Evaluación", "Paso 8", "Analizar Enfoques Arquitectónicos (profundización)", "Sección 7 — Tradeoffs y Riesgos"],
    ["Fase 3: Seguimiento", "Paso 9", "Presentar Resultados", "Sección 8 — Resultados y Conclusiones"],
  ],
  [1200, 1000, 3500, 3138]
));

// ═══════════ SECCIÓN II: DESCRIPCIÓN DEL SISTEMA ═══════════
children.push(h1("2. Descripción del Sistema"));

children.push(h2("2.1 Nombre y Propósito"));
children.push(para("El sistema se denomina PTAC: Protocolo de Transmisión de Archivos Críticos. Su propósito principal es proporcionar un medio de comunicación descentralizado, robusto e íntegro para la transferencia de archivos binarios críticos —tales como mapas tácticos, planos estructurales, nóminas de personal y reportes médicos— entre equipos de primera respuesta que operan en zonas de catástrofe natural donde las infraestructuras de telecomunicaciones convencionales (fibra óptica, torres celulares, redes eléctricas) han colapsado o se encuentran saturadas."));

children.push(h2("2.2 Dominio de Aplicación"));
children.push(para("PTAC pertenece al dominio de las telecomunicaciones de emergencia y la respuesta ante desastres naturales. Se sitúa en la intersección de tres campos: (1) sistemas embebidos de radiofrecuencia, (2) protocolos de comunicación tolerantes a fallos, y (3) tecnologías de código abierto aplicadas a la gestión de emergencias. El sistema opera bajo el marco normativo chileno, específicamente la Ley 18.168 (Ley General de Telecomunicaciones), el Decreto Supremo 523/2006 (Reglamento del Servicio de Radioaficionados) y la Resolución Exenta 1985/2017 (Equipos de Alcance Reducido)."));

children.push(h2("2.3 Actores Principales"));
children.push(para("El sistema PTAC involucra tres actores principales, derivados de las Historias de Usuario definidas durante la Solemne 1 del curso:"));

children.push(makeTable(
  ["Actor", "Rol", "Historia de Usuario", "Responsabilidad"],
  [
    ["Operador Emisor", "Usuario operativo en terreno", "HU001", "Seleccionar, comprimir y transmitir archivos críticos hacia uno o más nodos receptores en la zona de operaciones."],
    ["Operador Receptor", "Usuario operativo en terreno", "HU002", "Recibir, validar integridad (SHA-256 + CRC) y descomprimir archivos, asegurando que la información no fue adulterada durante el tránsito."],
    ["Administrador de Red", "Supervisor técnico", "HU003", "Gestionar el control de flujo mediante ARQ, detectar timeouts, supervisar retransmisiones y verificar la salud del enlace en entornos RF degradados."],
  ],
  [1800, 1800, 1200, 4038]
));

children.push(h2("2.4 Contexto de Uso"));
children.push(para("PTAC está diseñado para operar en escenarios post-desastre donde no existe infraestructura de telecomunicaciones funcional. El entorno tecnológico se compone de: (a) hardware embebido de bajo costo y amplia disponibilidad (Raspberry Pi Zero 2W + Raspberry Pi Pico RP2040 + transceptor CC1101 de Texas Instruments); (b) operación en la banda ISM de 433.95 MHz bajo licencia de radioaficionado; (c) topología Peer-to-Peer descentralizada en modo semi-dúplex TDD (Time Division Duplex); y (d) comunicación exclusivamente punto a punto, sin dependencia de gateways, torres, satélites ni infraestructura de terceros."));
children.push(para("Las restricciones más relevantes incluyen: (a) la prohibición legal de cifrar datos en bandas libres según el Artículo 36 de la Ley 18.168, lo que fuerza el paradigma de Autenticidad sin Ocultamiento; (b) el límite de tamaño de archivo de aproximadamente 7.5 MB impuesto por el espacio de secuenciación de 2 bytes en la capa de transporte; y (c) la necesidad de operar con batería en condiciones de campo, lo que impone restricciones de consumo energético."));

// ═══════════ SECCIÓN III: OBJETIVOS DEL NEGOCIO ═══════════
children.push(h1("3. Objetivos del Negocio"));

children.push(para("Los objetivos del negocio (Business Drivers) constituyen la piedra angular del análisis ATAM, pues todas las decisiones arquitectónicas deben trazarse hasta el cumplimiento de estas metas. Para PTAC, se identifican cuatro objetivos de negocio fundamentales:"));

children.push(h2("3.1 OB1: Garantizar la Integridad de Archivos Críticos en Zonas Sin Infraestructura"));
children.push(para("El objetivo primordial de PTAC es asegurar que cualquier archivo transmitido llegue al receptor sin alteración alguna, en escenarios donde no existe infraestructura de telecomunicaciones. La integridad se entiende en dos dimensiones: (a) integridad por trama, verificada mediante CRC-16 en la capa de enlace, y (b) integridad end-to-end, garantizada mediante el hash SHA-256 del archivo completo en la capa de aplicación."));
children.push(para("Relación con la arquitectura: Este objetivo justifica la elección de una arquitectura de 4 capas con corrección de errores hacia adelante (FEC) mediante Reed-Solomon RS(255,193), que permite corregir hasta 31 bytes erróneos por bloque de 255 bytes. La redundancia del 32.1% introducida por el código RS se asume como un costo aceptable frente al beneficio de garantizar la integridad de los datos en canales RF altamente ruidosos."));

children.push(h2("3.2 OB2: Operar Dentro del Marco Legal Chileno sin Comprometer la Autenticidad"));
children.push(para("PTAC debe cumplir estrictamente la Ley 18.168 de Chile, cuyo Artículo 36 prohíbe la codificación o encriptación de datos en bandas libres. Esto significa que cualquier dato transmitido debe ser legible por cualquier receptor sintonizado en la frecuencia. Sin embargo, el sistema no puede permitir que un actor malicioso inyecte archivos falsos en la red."));
children.push(para("Relación con la arquitectura: Este objetivo impulsa el diseño del paradigma de Autenticidad sin Ocultamiento, materializado en la capa de aplicación mediante: (a) payload en texto plano (cumple la normativa SUBTEL), (b) SHA-256 end-to-end para verificar la integridad del archivo completo sin ocultar su contenido, (c) CRC-16 por trama para detectar corrupción en tránsito, y (d) HMAC-SHA256/64 opcional para autenticar al emisor sin cifrar el contenido."));

children.push(h2("3.3 OB3: Proveer un Sistema de Bajo Costo y Alta Disponibilidad para Equipos de Primera Respuesta"));
children.push(para("Los organismos de primera respuesta en Chile —especialmente cuerpos de bomberos voluntarios y unidades SAR— operan con presupuestos limitados. PTAC debe ser accesible, reproducible y mantenible sin depender de hardware propietario o licencias costosas."));
children.push(para("Relación con la arquitectura: Este objetivo motiva la selección de componentes de hardware de código abierto y amplia disponibilidad (Raspberry Pi Zero 2W, RP2040, CC1101), con un costo total estimado por nodo inferior a USD 50. En software, el uso de Python 3.x como lenguaje principal y la estructura modular en librerías independientes (lib-physical, lib-link, lib-transport, lib-application) facilitan la mantenibilidad y la extensibilidad del sistema por parte de terceros."));

children.push(h2("3.4 OB4: Asegurar la Robustez Operativa en Canales RF Degradados"));
children.push(para("En escenarios de desastre, el espectro radioeléctrico puede presentar condiciones adversas: interferencia electromagnética de equipos cercanos, desvanecimiento multitrayecto por obstáculos físicos (escombros, edificios colapsados) y ruido térmico inherente. PTAC debe entregar archivos íntegros incluso cuando más del 12% de los símbolos en una trama presenten errores."));
children.push(para("Relación con la arquitectura: Este objetivo justifica la cascada de mecanismos de resiliencia a lo largo de las 4 capas: (a) en la capa física, modulación 4-GFSK con sync word robusta (0xD391) y CRC-16 por hardware; (b) en la capa de enlace, Reed-Solomon RS(255,193) con capacidad de corrección de 31 símbolos erróneos por bloque, interleaving con profundidad 16 para dispersar errores en ráfaga, y CRC-16 por software; (c) en la capa de transporte, Selective-Repeat ARQ con ventana deslizante de 8 tramas y timeout adaptativo calculado mediante EWMA (α = 0.125) con margen de 4 desviaciones estándar; y (d) en la capa de aplicación, verificación SHA-256 y registro de métricas (FER, PDR, throughput) en SQLite para trazabilidad post-transmisión."));

// ═══════════ SECCIÓN IV: ARQUITECTURA PROPUESTA ═══════════
children.push(h1("4. Arquitectura Propuesta"));

children.push(h2("4.1 Visión General"));
children.push(para("La arquitectura de PTAC se organiza en un stack de 4 capas inspirado en el modelo OSI pero simplificado y optimizado para comunicación P2P sobre radiofrecuencia en banda ISM. Cada capa provee servicios a la capa superior y consume servicios de la capa inferior, siguiendo el principio de separación de preocupaciones (Separation of Concerns)."));

children.push(h2("4.2 Tecnologías Utilizadas"));
children.push(makeTable(
  ["Componente", "Tecnología", "Versión / Especificación", "Rol"],
  [
    ["Lenguaje principal", "Python", "3.x", "Implementación de las 4 capas del stack PTAC en el nodo computacional."],
    ["Computador embebido", "Raspberry Pi Zero 2W", "Quad-core ARM A53, 512 MB RAM", "Ejecuta PTAC-Node-App y gestiona la persistencia en SQLite."],
    ["Microcontrolador", "Raspberry Pi Pico (RP2040)", "Cortex-M0+ @ 133 MHz, 264 KB SRAM", "Firmware de bajo nivel para control del transceptor CC1101 vía SPI."],
    ["Transceptor RF", "CC1101 (Texas Instruments)", "Sub-1 GHz, 4-GFSK, 250 kbps", "Modulación, demodulación y transmisión física de paquetes en 433.95 MHz."],
    ["Base de datos", "SQLite", "WAL mode, thread-local", "Persistencia de sesiones, transfer logs y métricas de rendimiento."],
  ],
  [2200, 2200, 2200, 2238]
));

children.push(h2("4.3 Módulos Principales y sus Responsabilidades"));
children.push(para("El sistema se descompone en 5 módulos de software y 3 componentes de hardware. La asignación de responsabilidades sigue una correspondencia directa con las capas del protocolo."));

children.push(makeTable(
  ["Módulo / Componente", "Tipo", "Capa", "Responsabilidad"],
  [
    ["PTAC-Node-App", "Software — Orquestador", "Todas", "Coordina el pipeline completo de transmisión/recepción mediante composición de las 4 capas. Implementa la interfaz IPTACService."],
    ["lib-physical", "Software — Librería", "Física", "Configuración del CC1101 (frecuencia, modulación, potencia), transmisión y recepción de paquetes crudos vía SPI hacia el RP2040. Depende de pigpio y spidev."],
    ["lib-link", "Software — Librería", "Enlace", "Codificación/decodificación Reed-Solomon RS(255,193) con padding virtual de 66 bytes, interleaving/deinterleaving (depth=16), cálculo y verificación de CRC-16-CCITT. Depende de lib-reedsolomon."],
    ["lib-transport", "Software — Librería", "Transporte", "Fragmentación y reensamblaje de datos comprimidos, control de flujo mediante Selective-Repeat ARQ con ventana deslizante de 8 tramas, gestión de sesiones (SYN/SYN-ACK/DATA/END) y timeout adaptativo EWMA."],
    ["lib-application", "Software — Librería", "Aplicación", "Compresión/descompresión LZ4, cálculo y verificación de SHA-256, serialización de metadatos de archivo en JSON, autenticación opcional HMAC-SHA256/64."],
    ["Pi Zero 2W", "Hardware", "N/A", "Computador embebido principal. Ejecuta el stack PTAC en Python 3.x, gestiona SQLite y la comunicación UART con el RP2040."],
    ["RP2040 (Pi Pico)", "Hardware", "N/A", "Microcontrolador que ejecuta firmware de bajo nivel para control del CC1101 vía SPI. Maneja timing de radio en tiempo real."],
    ["CC1101 + Antena", "Hardware", "N/A", "Transceptor RF sub-GHz. Modula/demodula en 4-GFSK a 250 kbps en 433.95 MHz. Incluye antena omnidireccional sintonizada a la banda de 430-440 MHz."],
  ],
  [2000, 1400, 1000, 4438]
));

children.push(h2("4.4 Patrones y Enfoques Arquitectónicos Identificados"));
children.push(para("El análisis de la arquitectura de PTAC revela la presencia de los siguientes patrones arquitectónicos, los cuales constituyen los enfoques arquitectónicos (Architectural Approaches) que el método ATAM requiere identificar en el Paso 4:"));

children.push(boldPara("Patrón de Capas (Layered Architecture): ", "La organización en 4 capas (Física, Enlace, Transporte y Aplicación) es la decisión arquitectónica estructural más significativa de PTAC. Cada capa se comunica exclusivamente con sus capas adyacentes mediante interfaces bien definidas (IPhysicalLayer, ILinkLayer, ITransportLayer, IApplicationLayer), lo que permite la verificación independiente de cada módulo siguiendo el modelo V de desarrollo. Esta decisión está documentada en los requisitos R005, R006, R007, R008 y R020."));
children.push(boldPara("Patrón Peer-to-Peer (P2P): ", "La topología descentralizada elimina cualquier punto único de fallo y permite la comunicación directa entre dos nodos sin necesidad de infraestructura intermedia. Este enfoque responde directamente al requisito R001 y es la base de la resiliencia del sistema ante el colapso de infraestructura."));
children.push(boldPara("Patrón Observer (Publicador-Suscriptor): ", "Dentro de la capa de transporte, el mecanismo Selective-Repeat ARQ implementa un patrón Observer donde el ACK Listener se suscribe a los eventos de recepción de tramas. Cuando se recibe un ACK, se notifica al gestor de ventana deslizante para liberar el buffer de frames pendientes. Este desacoplamiento entre el envío y la confirmación mejora la mantenibilidad del código de control de flujo."));
children.push(boldPara("Patrón Pipeline (Tubería y Filtro): ", "El flujo de transmisión PTAC constituye un pipeline de procesamiento: Selección de archivo → Validación de tamaño → Compresión LZ4 → Cálculo SHA-256 → Fragmentación → Codificación RS → Interleaving → CRC-16 → Transmisión RF. Cada etapa es un filtro que transforma los datos y los entrega a la siguiente etapa, lo que facilita el testing unitario de cada transformación."));
children.push(boldPara("Patrón Repositorio (Repository): ", "La persistencia mediante SQLite con el módulo SessionManager implementa el patrón Repositorio, encapsulando el acceso a datos detrás de una interfaz que gestiona sesiones, transfer logs y métricas. Esto aísla al resto del sistema de los detalles de almacenamiento y permite cambiar el motor de persistencia sin afectar las capas superiores."));

children.push(h2("4.5 Diagrama Arquitectónico"));
children.push(para("El siguiente diagrama representa la arquitectura de despliegue de PTAC, mostrando dos nodos completos (Emisor y Receptor) comunicándose a través del enlace RF en 433.95 MHz. La figura se ha elaborado siguiendo la notación UML para diagramas de despliegue, tal como se documentó en el Control 2 (Vistas 4+1 del Software)."));

children.push(para("┌─────────────────────────────────────────────────┐         ┌─────────────────────────────────────────────────┐"));
children.push(para("│           NODO EMISOR                           │         │           NODO RECEPTOR                         │"));
children.push(para("│  ┌───────────────────────────────────────────┐  │         │  ┌───────────────────────────────────────────┐  │"));
children.push(para("│  │       Raspberry Pi Zero 2W                │  │         │  │       Raspberry Pi Zero 2W                │  │"));
children.push(para("│  │  ┌─────────────────────────────────────┐  │  │         │  │  ┌─────────────────────────────────────┐  │  │"));
children.push(para('│  │  │  PTAC-Node-App (Python 3.x)         │  │  │         │  │  │  PTAC-Node-App (Python 3.x)         │  │  │'));
children.push(para("│  │  │  ┌─────────┬────────┬────────────┐  │  │  │         │  │  │  ┌─────────┬────────┬────────────┐  │  │  │"));
children.push(para("│  │  │  │ App     │ Trans  │ Link       │  │  │  │         │  │  │  │ App     │ Trans  │ Link       │  │  │  │"));
children.push(para("│  │  │  │ LZ4 +   │ ARQ +  │ RS(255,193)│  │  │  │         │  │  │  │ LZ4 +   │ ARQ +  │ RS(255,193)│  │  │  │"));
children.push(para("│  │  │  │ SHA-256 │ Sesión │ + CRC-16   │  │  │  │         │  │  │  │ SHA-256 │ Sesión │ + CRC-16   │  │  │  │"));
children.push(para("│  │  │  └─────────┴────────┴────────────┘  │  │  │         │  │  │  └─────────┴────────┴────────────┘  │  │  │"));
children.push(para("│  │  │  SQLite ◄── Persistencia            │  │  │         │  │  │  SQLite ◄── Persistencia            │  │  │"));
children.push(para("│  │  └─────────────────┬───────────────────┘  │  │         │  │  └─────────────────┬───────────────────┘  │  │"));
children.push(para("│  └────────────────────┼──────────────────────┘  │         │  └────────────────────┼──────────────────────┘  │"));
children.push(para("│                       │ UART (115200 bps)       │         │                       │ UART (115200 bps)       │"));
children.push(para("│  ┌────────────────────▼──────────────────────┐  │         │  ┌────────────────────▼──────────────────────┐  │"));
children.push(para("│  │       Raspberry Pi Pico (RP2040)          │  │         │  │       Raspberry Pi Pico (RP2040)          │  │"));
children.push(para("│  │  Firmware MicroPython / C++ (Pico SDK)    │  │         │  │  Firmware MicroPython / C++ (Pico SDK)    │  │"));
children.push(para("│  │  SPI Master ──────► CC1101                │  │         │  │  SPI Master ──────► CC1101                │  │"));
children.push(para("│  └────────────────────┬──────────────────────┘  │         │  └────────────────────┬──────────────────────┘  │"));
children.push(para("│                       │ SPI (≤4 MHz)            │         │                       │ SPI (≤4 MHz)            │"));
children.push(para("│  ┌────────────────────▼──────────────────────┐  │         │  ┌────────────────────▼──────────────────────┐  │"));
children.push(para("│  │         CC1101 Transceiver                │  │         │  │         CC1101 Transceiver                │  │"));
children.push(para("│  │  433.95 MHz | 4-GFSK | 250 kbps | 0 dBm  │  │         │  │  433.95 MHz | 4-GFSK | 250 kbps | 0 dBm  │  │"));
children.push(para("│  └────────────────────┬──────────────────────┘  │         │  └────────────────────┬──────────────────────┘  │"));
children.push(para("│                       │ Antena 433 MHz          │         │                       │ Antena 433 MHz          │"));
children.push(para("└───────────────────────┼─────────────────────────┘         └───────────────────────┼─────────────────────────┘"));
children.push(para("                        └───────────────────────────────────────────────────────────┘"));
children.push(para("                                        RF 433.95 MHz — 4-GFSK 250 kbps TDD"));

children.push(h2("4.6 Flujos Principales de Interacción"));

children.push(h3("4.6.1 Flujo de Transmisión (Pipeline TX)"));
children.push(para("El flujo de transmisión sigue una secuencia lineal de 14 pasos, donde cada etapa transforma los datos y los entrega a la siguiente: (1) Selección del archivo por el Operador Emisor → (2) Validación de tamaño (≤7.5 MB) → (3) Compresión con LZ4 → (4) Cálculo del hash SHA-256 del archivo original → (5) Construcción de FileMetadata en JSON → (6) Fragmentación de datos comprimidos en chunks de ≤193 bytes → (7) Apertura de sesión (SYN → SYN-ACK) → (8) Para cada fragmento: codificación RS(255,193) → interleaving (depth=16) → cálculo CRC-16 → transmisión vía CC1101 → (9) Espera de ACK/NACK con timeout adaptativo → (10) Retransmisión selectiva si NACK o timeout → (11) Finalización de sesión (END → ACK) → (12) Registro en SQLite."));

children.push(h3("4.6.2 Flujo de Recepción (Pipeline RX)"));
children.push(para("El flujo de recepción invierte las transformaciones: (1) Recepción de paquete físico vía CC1101 → (2) Verificación CRC-16 → (3) Deinterleaving (depth=16) → (4) Decodificación Reed-Solomon (cálculo de síndromes → Berlekamp-Massey → búsqueda de Chien + Forney) → (5) Envío de ACK/NACK → (6) Almacenamiento en buffer de recepción → (7) Reensamblaje de fragmentos → (8) Descompresión LZ4 → (9) Cálculo y verificación de SHA-256 del archivo descomprimido → (10) Si hay mismatch, emisión del error 0x05; si es exitoso, FILE_ACK → (11) Registro en SQLite."));

// ═══════════ SECCIÓN V: COMPONENTES Y ATRIBUTOS DE CALIDAD ═══════════
children.push(h1("5. Componentes y Atributos de Calidad"));

children.push(h2("5.1 Descripción de Componentes Arquitectónicos"));
children.push(para("La siguiente tabla detalla los componentes arquitectónicos del sistema PTAC, incluyendo su tipo (software o hardware), las interfaces que exponen o consumen, y sus dependencias:"));

const componentRows = [
  ["PTAC-Node-App", "Software\n(Orquestador)", "IPTACService\n(expone)", "Todas las librerías\nSQLite", "Coordina el pipeline completo. Es el punto de entrada del sistema y el único componente visible para el operador."],
  ["lib-physical", "Software\n(Librería)", "IPhysicalLayer\n(expone)", "pigpio, spidev\nRP2040 (HW)", "Abstrae el control del transceptor CC1101. Define CC1101Config, CC1101RadioBase (abstracta) y LoopbackRadio (simulador)."],
  ["lib-link", "Software\n(Librería)", "ILinkLayer\n(expone)", "lib-reedsolomon\n(pip: reedsolo)", "Implementa CRC-16-CCITT, ReedSolomonCodec, Interleaver (depth=16) y LinkFrame con pipeline TX/RX completo."],
  ["lib-transport", "Software\n(Librería)", "ITransportLayer\n(expone)", "Ninguna directa", "Implementa ARQFrame, SelectiveRepeatARQ (sliding window), FlowController (fragmentación + EWMA timeout) y SessionManager."],
  ["lib-application", "Software\n(Librería)", "IApplicationLayer\n(expone)", "lz4, hashlib\n(pip: lz4)", "Implementa compresión/descompresión LZ4, verificación SHA-256, serialización JSON de FileMetadata y HMAC-SHA256/64 opcional."],
  ["SessionManager\n(SQLite)", "Software\n(Persistencia)", "CRUD interno\n(privado)", "sqlite3 (stdlib)", "Gestiona 3 tablas: sessions, transfer_logs y metrics. Usa WAL mode y conexiones thread-local."],
  ["RP2040\n(Pi Pico)", "Hardware", "SPI Master\nUART Slave", "CC1101\nPi Zero 2W", "Ejecuta firmware de bajo nivel para control del CC1101. Maneja temporización de radio en tiempo real."],
  ["CC1101", "Hardware", "SPI Slave\nRF Antenna", "RP2040\nAntena 433 MHz", "Modulador/demodulador 4-GFSK. Sync word 0xD391. CRC-16 por hardware. Potencia 0 dBm (laboratorio)."],
];

children.push(makeTable(
  ["Componente", "Tipo", "Interfaces", "Dependencias", "Descripción"],
  [
    ...componentRows
  ],
  [1500, 1000, 1300, 1400, 3638]
));

children.push(h2("5.2 Atributos de Calidad Seleccionados"));
children.push(para("De acuerdo con el marco ATAM, se han seleccionado tres atributos de calidad que son críticos para el éxito del sistema PTAC y que están directamente alineados con los objetivos del negocio definidos en la Sección 3: Integridad, Robustez y Desempeño. A continuación se define cada atributo, se justifica su relevancia y se analiza cómo la arquitectura actual lo soporta o lo compromete."));

// ─── ATRIBUTO 1: INTEGRIDAD ───
children.push(h3("5.2.1 Integridad (Reliability / Integrity)"));
children.push(boldPara("Definición en el contexto de PTAC: ", "La Integridad es la capacidad del sistema para garantizar que cada archivo recibido sea idéntico, bit a bit, al archivo transmitido originalmente, incluso cuando el canal de comunicación introduce errores. Este atributo abarca dos niveles: (a) integridad por trama —cada frame de 255 bytes es verificable individualmente—, y (b) integridad end-to-end —el archivo completo es verificable mediante hash criptográfico al finalizar la transferencia."));
children.push(boldPara("Justificación (OB1, OB2): ", "En un contexto de emergencia, un plano estructural corrupto puede llevar a decisiones tácticas erróneas con consecuencias fatales. La integridad es el pilar central de la propuesta de valor de PTAC y está directamente ligada a los objetivos de negocio OB1 (garantizar integridad en zonas sin infraestructura) y OB2 (operar dentro del marco legal)."));
children.push(boldPara("Soporte arquitectónico: ", "La arquitectura soporta este atributo mediante una cascada de mecanismos de verificación en tres capas distintas: (a) Capa Física — CRC-16 por hardware en el CC1101; (b) Capa de Enlace — Reed-Solomon RS(255,193) que corrige hasta 31 bytes erróneos por bloque, más CRC-16-CCITT por software para detección adicional; (c) Capa de Aplicación — SHA-256 del archivo completo, verificado end-to-end tras la descompresión. La combinación de FEC + CRC + hash criptográfico proporciona una defensa en profundidad contra la corrupción de datos."));
children.push(boldPara("Compromisos (Tradeoffs): ", "El código Reed-Solomon RS(255,193) introduce un overhead del 32.1% (62 bytes de paridad por cada 255 bytes transmitidos). Esto reduce el throughput efectivo de aproximadamente 250 kbps (raw) a 150-190 kbps (efectivo). La arquitectura asume este costo como un tradeoff aceptable: se prioriza la integridad sobre la velocidad, en consonancia con la filosofía central del proyecto."));

// ─── ATRIBUTO 2: ROBUSTEZ ───
children.push(h3("5.2.2 Robustez (Robustness / Fault Tolerance)"));
children.push(boldPara("Definición en el contexto de PTAC: ", "La Robustez es la capacidad del sistema para mantener su operación y completar transferencias exitosas frente a condiciones adversas del canal de comunicación, incluyendo interferencia electromagnética, desvanecimiento multitrayecto, ruido térmico y pérdida parcial o total de paquetes. Se mide a través de métricas como la Tasa de Entrega de Paquetes (PDR) y la Tasa de Error de Tramas (FER)."));
children.push(boldPara("Justificación (OB4): ", "Las zonas de catástrofe presentan entornos radioeléctricos altamente degradados. La robustez operativa es el objetivo de negocio OB4 y constituye la razón de ser del diseño de las capas de enlace y transporte. Sin robustez, la integridad (OB1) sería inalcanzable en condiciones reales de campo."));
children.push(boldPara("Soporte arquitectónico: ", "La arquitectura implementa múltiples mecanismos de tolerancia a fallos: (a) Interleaving con profundidad 16 en la capa de enlace, que dispersa errores en ráfaga a través de múltiples codewords RS, convirtiendo errores correlacionados en errores independientes que el decodificador puede manejar; (b) Selective-Repeat ARQ en la capa de transporte, que solo retransmite las tramas específicas que fallaron (no toda la ventana), optimizando el uso del canal; (c) timeout adaptativo calculado mediante EWMA (α = 0.125) con margen de 4 desviaciones estándar, que se ajusta dinámicamente a la latencia observada del canal en lugar de usar un valor fijo; (d) hasta 5 reintentos por trama antes de declarar la sesión como fallida."));
children.push(boldPara("Compromisos (Tradeoffs): ", "El interleaving con depth=16 introduce latencia adicional, ya que el receptor debe acumular 16 bloques antes de poder iniciar el deinterleaving. Esto agrega aproximadamente 16 × (tiempo de transmisión de un bloque de 255 bytes a 250 kbps) ≈ 130 ms de latencia de procesamiento. Además, el ARQ con timeout adaptativo requiere mantener buffers de retransmisión en memoria (window size=8 tramas × 255 bytes = 2040 bytes), lo que incrementa el consumo de RAM en el RP2040."));

// ─── ATRIBUTO 3: DESEMPEÑO ───
children.push(h3("5.2.3 Desempeño (Performance)"));
children.push(boldPara("Definición en el contexto de PTAC: ", "El Desempeño se refiere a la velocidad efectiva de transferencia de archivos (throughput en kbps) y a la latencia total de transmisión (tiempo desde que el operador emisor inicia la transferencia hasta que el receptor obtiene el archivo verificado). En el contexto de PTAC, el desempeño se mide en bits de payload útil por segundo, descontando el overhead de FEC, CRC, headers de protocolo y retransmisiones."));
children.push(boldPara("Justificación (OB1, OB3): ", "En escenarios de emergencia, cada minuto cuenta. Un mapa táctico de 2 MB debe llegar en un tiempo razonable para ser operativamente útil. El desempeño está vinculado al OB1 (entregar archivos íntegros en tiempo útil) y al OB3 (sistema de bajo costo que no sacrifique velocidad innecesariamente). Sin embargo, el desempeño está subordinado a la integridad y la robustez en la jerarquía de prioridades del proyecto."));
children.push(boldPara("Soporte arquitectónico: ", "La arquitectura soporta el desempeño mediante: (a) compresión LZ4 en la capa de aplicación, que reduce el volumen de datos a transmitir con una velocidad de compresión de cientos de MB/s y una ratio típica de 30-50% para archivos PDF y de texto; (b) modulación 4-GFSK a 250 kbps raw, que ofrece 2 bits por símbolo duplicando la velocidad respecto a 2-GFSK; (c) pipeline de transmisión que procesa en streaming sin requerir que el archivo completo esté en memoria antes de iniciar el envío; (d) fragmentación en chunks de 193 bytes que permite paralelismo implícito entre codificación RS y transmisión RF."));
children.push(boldPara("Compromisos (Tradeoffs): ", "La priorización de integridad y robustez impone limitaciones al desempeño. El overhead combinado de RS (32.1%) + CRC (2 bytes por trama) + headers de protocolo (6 bytes por trama ARQ) + interleaving latency (~130 ms) reduce el throughput efectivo a aproximadamente 150-190 kbps. Para un archivo de 2 MB, esto significa un tiempo de transmisión estimado de 85-110 segundos. Si bien este throughput es modesto comparado con Wi-Fi o 4G, es más de 500 veces superior al de LoRa (~300 bps), lo que posiciona a PTAC en un nicho de desempeño sin competencia directa para su dominio de aplicación."));

// ─── TABLA RESUMEN ───
children.push(h2("5.3 Resumen de Atributos de Calidad"));
children.push(makeTable(
  ["Atributo", "Objetivo de Negocio Vinculado", "Mecanismo Arquitectónico Principal", "Métrica Clave", "Prioridad Relativa"],
  [
    ["Integridad", "OB1, OB2", "RS(255,193) + CRC-16 + SHA-256", "Hash match rate ≥ 98% lab / ≥ 90% campo", "Crítica (1)"],
    ["Robustez", "OB4", "Interleaving + ARQ Selectivo + Timeout EWMA", "PDR ≥ 95% en canal con 40% pérdida", "Alta (2)"],
    ["Desempeño", "OB1, OB3", "4-GFSK 250 kbps + LZ4 + Pipeline Streaming", "Throughput ≥ 150 kbps efectivo", "Media (3)"],
  ],
  [1400, 1800, 2800, 2400, 1038]
));

// ═══════════ SECCIÓN VI: ÁRBOL DE UTILIDAD ═══════════
children.push(h1("6. Árbol de Utilidad (Utility Tree)"));

children.push(para("El Árbol de Utilidad es la herramienta central del método ATAM para refinar los atributos de calidad en escenarios concretos, priorizables y evaluables. Su raíz representa la utilidad general del sistema y sus ramas se corresponden con los atributos de calidad seleccionados. Las hojas son escenarios específicos que especifican un estímulo, un entorno, una respuesta esperada y una medida de éxito cuantificable."));
children.push(para("La estructura del árbol para PTAC es la siguiente:"));

children.push(para("Raíz: Utilidad (PTAC)", { bold: true }));
children.push(para("├── Rama 1: Integridad"));
children.push(para("│   ├── Escenario INT-01: Verificación SHA-256 end-to-end en canal ruidoso"));
children.push(para("│   ├── Escenario INT-02: Detección de corrupción por CRC en cada trama"));
children.push(para("│   └── Escenario INT-03: Corrección de errores mediante Reed-Solomon"));
children.push(para("├── Rama 2: Robustez"));
children.push(para("│   ├── Escenario ROB-01: Recuperación ante pérdida de paquetes vía ARQ"));
children.push(para("│   ├── Escenario ROB-02: Resistencia a errores en ráfaga por interleaving"));
children.push(para("│   └── Escenario ROB-03: Establecimiento de sesión con timeout adaptativo"));
children.push(para("└── Rama 3: Desempeño"));
children.push(para("    ├── Escenario PERF-01: Throughput en transferencia de archivo típico"));
children.push(para("    └── Escenario PERF-02: Reducción de volumen de datos por compresión LZ4"));

children.push(h2("6.1 Escenarios del Atributo Integridad"));

children.push(h3("Escenario INT-01: Verificación SHA-256 End-to-End"));
children.push(makeTable(
  ["Campo", "Descripción"],
  [
    ["Estímulo", "Un archivo crítico de 2 MB (mapa táctico en PDF) es transmitido a través de un canal RF con una tasa de error de bit (BER) de 10\u207B\u2074."],
    ["Entorno", "Ambos nodos operativos en 433.95 MHz. Canal con ruido térmico e interferencia ISM moderada. Sin obstrucciones físicas mayores entre antenas."],
    ["Respuesta", "El sistema transmite el archivo completo usando el pipeline TX (LZ4 \u2192 fragmentaci\u00F3n \u2192 RS \u2192 interleaving \u2192 RF). El receptor descomprime y recalcula SHA-256, compar\u00E1ndolo con el hash original."],
    ["Medida de \u00E9xito", "El hash SHA-256 del archivo recibido coincide con el hash original en \u226598% de las transmisiones de prueba en laboratorio y \u226590% en pruebas de campo."],
    ["Prioridad", "Alta"],
    ["Implementabilidad", "Alta"],
  ],
  [2500, 6338]
));

children.push(h3("Escenario INT-02: Detección de Corrupción por CRC-16"));
children.push(makeTable(
  ["Campo", "Descripción"],
  [
    ["Estímulo", "Una trama de 255 bytes sufre la alteración de 2 bits durante la transmisión RF debido a una ráfaga de interferencia de corta duración (200 \u00B5s)."],
    ["Entorno", "Capa de Enlace en el nodo receptor. El CC1101 ha entregado el paquete físico. La trama contiene datos + paridad RS + CRC-16."],
    ["Respuesta", "El receptor verifica el CRC-16-CCITT de la trama reconstruida. Al detectar discrepancia, descarta la trama y envía un NACK al emisor solicitando retransmisión."],
    ["Medida de \u00E9xito", "El CRC-16 detecta el 99.99% de las tramas corruptas (probabilidad de falsa aceptación < 0.001%). El NACK se envía en menos de 5 ms tras la detección."],
    ["Prioridad", "Alta"],
    ["Implementabilidad", "Alta"],
  ],
  [2500, 6338]
));

children.push(h3("Escenario INT-03: Corrección de Errores por Reed-Solomon"));
children.push(makeTable(
  ["Campo", "Descripción"],
  [
    ["Estímulo", "Un bloque de 255 bytes sufre la corrupción de 25 bytes (símbolos de 8 bits) debido a desvanecimiento multitrayecto durante la propagación RF en un entorno urbano con escombros."],
    ["Entorno", "Capa de Enlace en el nodo receptor. El bloque ha sido deinterleaved y contiene 193 bytes de datos + 62 bytes de paridad RS."],
    ["Respuesta", "El decodificador Reed-Solomon ejecuta el algoritmo de Berlekamp-Massey para encontrar el polinomio localizador de errores, luego aplica la búsqueda de Chien y el algoritmo de Forney para corregir los 25 bytes erróneos."],
    ["Medida de \u00E9xito", "Los 25 bytes corruptos son corregidos exitosamente. El bloque se entrega a la capa de transporte sin errores residuales. Tiempo de decodificación \u2264675 \u00B5s en RP2040 @ 133 MHz."],
    ["Prioridad", "Alta"],
    ["Implementabilidad", "Media"],
  ],
  [2500, 6338]
));

children.push(h2("6.2 Escenarios del Atributo Robustez"));

children.push(h3("Escenario ROB-01: Recuperación ante Pérdida de Paquetes vía ARQ"));
children.push(makeTable(
  ["Campo", "Descripción"],
  [
    ["Estímulo", "De una ventana de 8 tramas consecutivas, las tramas 2, 4 y 7 no reciben confirmación ACK debido a colisiones con otros dispositivos ISM en la banda de 433 MHz."],
    ["Entorno", "Capa de Transporte en el nodo emisor. La ventana deslizante contiene 8 tramas pendientes. El timer de ACK para las tramas 2, 4 y 7 ha expirado (timeout adaptativo EWMA)."],
    ["Respuesta", "El Selective-Repeat ARQ retransmite exclusivamente las tramas 2, 4 y 7, sin reenviar las tramas 1, 3, 5, 6 y 8 que ya fueron confirmadas. El receptor las inserta en las posiciones correctas del buffer de reensamblaje."],
    ["Medida de \u00E9xito", "Las 3 tramas perdidas son retransmitidas y confirmadas exitosamente. Las 8 tramas son entregadas completas al reensamblador. Tiempo adicional por retransmisión \u22642000 ms. No se supera el límite de 5 reintentos por trama."],
    ["Prioridad", "Alta"],
    ["Implementabilidad", "Alta"],
  ],
  [2500, 6338]
));

children.push(h3("Escenario ROB-02: Resistencia a Errores en Ráfaga por Interleaving"));
children.push(makeTable(
  ["Campo", "Descripción"],
  [
    ["Estímulo", "Una ráfaga de interferencia de 3 ms corrompe 60 bytes consecutivos en el flujo de transmisión RF, afectando parcialmente a 4 bloques RS consecutivos."],
    ["Entorno", "Capa de Enlace. Los datos han sido interleaved con depth=16 antes de la transmisión. La ráfaga afecta al flujo de bits ya interleaved."],
    ["Respuesta", "El receptor aplica deinterleaving, dispersando los 60 bytes corruptos entre 16 codewords RS diferentes. Cada codeword individual recibe aproximadamente 4 bytes corruptos, muy por debajo de la capacidad de corrección de 31 bytes del código RS(255,193)."],
    ["Medida de \u00E9xito", "Los 4 codewords RS afectados son decodificados exitosamente. Cero errores residuales en los datos entregados a la capa de transporte. PDR = 100% para los bloques afectados por la ráfaga."],
    ["Prioridad", "Media"],
    ["Implementabilidad", "Media"],
  ],
  [2500, 6338]
));

children.push(h3("Escenario ROB-03: Establecimiento de Sesión con Timeout Adaptativo"));
children.push(makeTable(
  ["Campo", "Descripción"],
  [
    ["Estímulo", "El nodo emisor envía un paquete SYN para iniciar una sesión de transferencia, pero el SYN-ACK del receptor se retrasa 2800 ms debido a congestión momentánea del canal RF."],
    ["Entorno", "Capa de Transporte. El timeout SYN-ACK inicial estaba configurado en 2000 ms (valor por defecto). La latencia real del canal en ese momento es de 2800 ms."],
    ["Respuesta", "El primer SYN-ACK timeout ocurre a los 2000 ms. El sistema recalcula el timeout mediante EWMA (\u03B1=0.125), incorporando la latencia observada. El segundo intento SYN utiliza un timeout ajustado de aproximadamente 3200 ms y recibe SYN-ACK exitosamente."],
    ["Medida de \u00E9xito", "La sesión se establece en el segundo intento. El timeout adaptativo converge al valor correcto en menos de 3 ciclos. La sesión no se aborta prematuramente (error 0x01 evitado)."],
    ["Prioridad", "Media"],
    ["Implementabilidad", "Alta"],
  ],
  [2500, 6338]
));

children.push(h2("6.3 Escenarios del Atributo Desempeño"));

children.push(h3("Escenario PERF-01: Throughput en Transferencia de Archivo Típico"));
children.push(makeTable(
  ["Campo", "Descripción"],
  [
    ["Estímulo", "El Operador Emisor selecciona un archivo PDF de 1.5 MB (mapa táctico con simbología de emergencia) para transmitir al nodo receptor ubicado a 500 metros en línea de vista."],
    ["Entorno", "Laboratorio. Ambos nodos operativos. Canal RF limpio (BER < 10\u207B\u2075). Sin interferencia externa. Modo LoopbackRadio para simulación controlada."],
    ["Respuesta", "El sistema comprime el archivo con LZ4 (~30% de reducción, resultando en ~1.05 MB), fragmenta en ~5700 chunks de 193 bytes, aplica RS+CRC+interleaving, y transmite. El receptor descomprime y verifica SHA-256."],
    ["Medida de \u00E9xito", "Throughput efectivo \u2265150 kbps. El archivo de 1.5 MB se transmite y verifica en menos de 60 segundos. La reducción por compresión LZ4 es \u226525%."],
    ["Prioridad", "Media"],
    ["Implementabilidad", "Alta"],
  ],
  [2500, 6338]
));

children.push(h3("Escenario PERF-02: Reducción de Volumen por Compresión LZ4"));
children.push(makeTable(
  ["Campo", "Descripción"],
  [
    ["Estímulo", "El Operador Emisor necesita transmitir un archivo de texto (nómina de personal en formato CSV, 3 MB) que contiene datos repetitivos y altamente comprimibles."],
    ["Entorno", "Capa de Aplicación en el nodo emisor. Preprocesamiento previo a la fragmentación."],
    ["Respuesta", "El compresor LZ4 procesa el archivo en bloques de 64 KB (block linked mode con content checksum). La compresión se ejecuta en streaming, entregando bloques comprimidos al fragmentador sin esperar a procesar el archivo completo."],
    ["Medida de \u00E9xito", "Ratio de compresión \u226550% para archivos de texto/CSV (reducción de 3 MB a \u22641.5 MB). Tiempo de compresión \u22641 segundo para todo el archivo de 3 MB. La compresión nunca incrementa el tamaño del archivo original en más del 0.5%."],
    ["Prioridad", "Baja"],
    ["Implementabilidad", "Alta"],
  ],
  [2500, 6338]
));

// ═══════════ SECCIÓN VII: ANÁLISIS DE ESCENARIOS Y TRADEOFFS ═══════════
children.push(h1("7. Análisis de Escenarios, Sensibilidad y Tradeoffs"));

children.push(h2("7.1 Puntos de Sensibilidad (Sensitivity Points)"));
children.push(para("El análisis ATAM (Pasos 6 y 8) revela los siguientes puntos de sensibilidad en la arquitectura de PTAC, definidos como decisiones de diseño ante las cuales uno o más atributos de calidad responden de manera significativa:"));

children.push(boldPara("SP1 — Elección de RS(255,193): ", "La configuración del código Reed-Solomon (n=255, k=193) es el punto de sensibilidad más crítico del sistema. Una reducción en la redundancia (ej. RS(255,223), overhead 14.3%) mejoraría el throughput en aproximadamente 18 puntos porcentuales pero reduciría la capacidad de corrección de 31 a 16 símbolos, comprometiendo gravemente la robustez en canales degradados. Inversamente, un aumento de redundancia (ej. RS(255,127), overhead 100.8%) duplicaría la protección pero reduciría el throughput efectivo a menos de 100 kbps."));
children.push(boldPara("SP2 — Tamaño de ventana ARQ (W=8): ", "El tamaño de la ventana deslizante afecta simultáneamente al throughput y al consumo de memoria. Una ventana mayor (ej. W=16) permitiría mayor paralelismo y potencialmente mayor throughput, pero consumiría 4080 bytes de RAM en buffers de retransmisión. Una ventana menor (ej. W=4) ahorraría memoria pero reduciría la eficiencia del canal al requerir pausas más frecuentes para esperar ACKs."));
children.push(boldPara("SP3 — Profundidad de interleaving (depth=16): ", "La profundidad de interleaving determina el tradeoff entre protección contra errores en ráfaga y latencia de procesamiento. Depth=16 protege contra ráfagas de hasta 16×255 = 4080 bytes, pero introduce ~130 ms de latencia. Depth=8 reduciría la latencia a la mitad pero limitaría la protección a ráfagas de 2040 bytes."));

children.push(h2("7.2 Puntos de Tradeoff (Tradeoff Points)"));
children.push(para("Los puntos de tradeoff son decisiones arquitectónicas que afectan positivamente a un atributo de calidad pero negativamente a otro:"));

children.push(boldPara("TP1 — Overhead FEC vs. Throughput: ", "La decisión de usar RS(255,193) con 32.1% de overhead mejora la Integridad y la Robustez (atributos de prioridad crítica y alta) a costa del Desempeño (atributo de prioridad media). Este tradeoff es intencional y está documentado en la filosofía del proyecto: Integridad > Robustez > Velocidad."));
children.push(boldPara("TP2 — Interleaving depth vs. Latencia: ", "El interleaving con depth=16 dispersa efectivamente errores en ráfaga (mejora la Robustez), pero agrega ~130 ms de latencia de procesamiento en el receptor (degrada el Desempeño). La profundidad de 16 se eligió como punto de equilibrio: suficiente para proteger contra ráfagas típicas de interferencia ISM (100-500 µs, 3-15 símbolos) y desvanecimiento multitrayecto (1-5 ms, 10-60 símbolos)."));
children.push(boldPara("TP3 — Timeout adaptativo vs. Complejidad: ", "El timeout basado en EWMA mejora la Robustez en canales con latencia variable, pero incrementa la complejidad del código de transporte y requiere almacenar series temporales de RTT. Un timeout fijo sería más simple (mejoraría la Mantenibilidad) pero fallaría en canales con alta variabilidad de latencia."));

children.push(h2("7.3 Riesgos Arquitectónicos Identificados"));
children.push(para("El análisis ATAM ha identificado los siguientes riesgos arquitectónicos, clasificados según su probabilidad e impacto:"));

children.push(makeTable(
  ["ID", "Riesgo", "Atributo Afectado", "Probabilidad", "Impacto", "Estrategia de Mitigación"],
  [
    ["R1", "El límite de 7.5 MB por archivo puede resultar insuficiente para planos estructurales de alta resolución o conjuntos de múltiples mapas.", "Desempeño\nFuncionalidad", "Media", "Alto", "Extender el campo de secuencia a 4 bytes en una versión futura del protocolo, elevando el límite a ~490 GB (teórico). Para la v1.0, dividir archivos grandes en múltiples transferencias."],
    ["R2", "La ausencia de cifrado (por restricción legal) expone datos sensibles —como nóminas de personal o reportes médicos— a cualquier receptor en la frecuencia.", "Seguridad", "Alta", "Medio", "Implementar HMAC-SHA256/64 como autenticación obligatoria (no solo opcional) para todos los modos de operación en campo. Documentar la restricción legal en el manual de operador."],
    ["R3", "El modo semi-dúplex TDD podría generar colisiones si múltiples nodos intentan transmitir simultáneamente en la misma frecuencia sin coordinación.", "Robustez", "Media", "Alto", "Implementar carrier sense (LBT — Listen Before Talk) utilizando el registro RSSI del CC1101 antes de iniciar cada transmisión. Evaluar CSMA/CA para versiones futuras con más de 2 nodos."],
    ["R4", "La dependencia del firmware RP2040 para el control del CC1101 crea un punto único de fallo: si el firmware se bloquea, todo el nodo pierde capacidad de comunicación.", "Robustez\nDisponibilidad", "Baja", "Alto", "Implementar un watchdog timer en el RP2040 que reinicie el firmware automáticamente ante bloqueos. Agregar un heartbeat UART entre Pi Zero 2W y RP2040 para detectar fallos del microcontrolador."],
    ["R5", "La licencia de radioaficionado (Aspirant CD3ILE) es un requisito legal para operar en 433.95 MHz. Sin licencia, el sistema no puede usarse legalmente en Chile.", "Disponibilidad\nLegal", "Media", "Crítico", "Documentar explícitamente el requisito de licencia en la guía de despliegue. Explorar la viabilidad de migrar a banda ISM 868 MHz (sin requisito de licencia en Chile) para versiones futuras."],
  ],
  [500, 2800, 1200, 1000, 1000, 3338]
));

children.push(h2("7.4 Escenarios No-Riesgo (Non-Risks)"));
children.push(para("El análisis también identifica áreas donde la arquitectura demuestra ser adecuada y no presenta riesgos significativos:"));
children.push(boldPara("NR1 — Modularidad del stack de 4 capas: ", "La separación en librerías independientes con interfaces bien definidas permite el testing aislado de cada capa. Los smoke tests existentes (smoke_test.py, test_e2e.py) validan esta modularidad. La arquitectura en capas no presenta riesgos de acoplamiento indebido."));
children.push(boldPara("NR2 — Uso de componentes COTS de código abierto: ", "Raspberry Pi, RP2040 y CC1101 son componentes con documentación extensa, comunidades activas y cadenas de suministro estables. El riesgo de obsolescencia o desabastecimiento es bajo. El costo total por nodo (<USD 50) no presenta riesgo presupuestario para los organismos objetivo."));
children.push(boldPara("NR3 — Pipeline de integridad: ", "La cascada CRC-16 (hardware) → CRC-16 (software) → RS(255,193) → SHA-256 proporciona defensa en profundidad. Incluso si un mecanismo falla, los mecanismos restantes ofrecen protección. No se identifica ningún escenario donde una falla de integridad pase desapercibida."));

// ═══════════ SECCIÓN VIII: RESULTADOS Y CONCLUSIONES ═══════════
children.push(h1("8. Resultados y Conclusiones"));

children.push(h2("8.1 Resultados del Análisis ATAM"));
children.push(para("La aplicación del método ATAM al proyecto PTAC ha producido los siguientes resultados:"));

children.push(boldPara("1. Trazabilidad completa Objetivos → Atributos → Escenarios: ", "Se ha establecido una línea de trazabilidad que conecta los 4 objetivos del negocio (OB1-OB4) con los 3 atributos de calidad (Integridad, Robustez, Desempeño) y con 8 escenarios concretos del árbol de utilidad. Cada escenario es evaluable mediante una medida de éxito cuantificable, lo que permitirá la validación empírica durante las fases de prueba del proyecto."));
children.push(boldPara("2. Identificación de 5 patrones arquitectónicos: ", "La arquitectura de PTAC implementa los patrones de Capas, Peer-to-Peer, Observer, Pipeline y Repositorio. Estos patrones no son accidentales: cada uno responde a una necesidad concreta de los objetivos del negocio y ha sido seleccionado por su adecuación al dominio de sistemas embebidos de comunicación."));
children.push(boldPara("3. Documentación de 3 puntos de sensibilidad y 3 puntos de tradeoff: ", "Se han identificado y documentado las decisiones arquitectónicas que tienen mayor impacto en los atributos de calidad. El tradeoff central —overhead FEC (32.1%) a cambio de integridad y robustez— está alineado con la filosofía del proyecto y constituye una decisión consciente, no un defecto de diseño."));
children.push(boldPara("4. Identificación de 5 riesgos con estrategias de mitigación: ", "Cada riesgo arquitectónico identificado cuenta con una estrategia de mitigación concreta. Los riesgos R2 (exposición de datos) y R5 (requisito legal de licencia) requieren atención prioritaria por su impacto crítico en la viabilidad operativa del sistema."));
children.push(boldPara("5. Confirmación de 3 áreas sin riesgo: ", "La modularidad, el uso de componentes COTS y la defensa en profundidad de la integridad son fortalezas arquitectónicas validadas por el análisis ATAM."));

children.push(h2("8.2 Conclusiones"));
children.push(para("El análisis ATAM del sistema PTAC permite concluir que la arquitectura propuesta es sólida y adecuada para los objetivos del negocio planteados. Las decisiones de diseño más controvertidas —particularmente el overhead del 32.1% introducido por Reed-Solomon RS(255,193) y la latencia del interleaving— se justifican plenamente cuando se consideran en el contexto de los escenarios operativos para los que PTAC fue concebido: entornos post-desastre donde la integridad de los datos es una cuestión de vida o muerte y donde las alternativas de comunicación simplemente no existen."));
children.push(para("La arquitectura en 4 capas con patrones bien definidos proporciona una base sólida para el desarrollo iterativo planificado en el cronograma de 5 meses. Los módulos ya implementados y verificados mediante smoke tests demuestran la viabilidad técnica del enfoque. Los riesgos identificados, si bien requieren atención, no comprometen la viabilidad del proyecto y cuentan con estrategias de mitigación documentadas."));
children.push(para("Finalmente, el árbol de utilidad construido proporciona una hoja de ruta clara para las pruebas de validación: cada escenario define exactamente qué medir, bajo qué condiciones y con qué criterio de éxito. Esto permitirá que las fases de prueba (semanas 12-14 del plan de trabajo) se ejecuten con objetivos concretos y verificables, cerrando el ciclo de trazabilidad desde los objetivos del negocio hasta los resultados empíricos."));

children.push(h2("8.3 Recomendaciones para el Desarrollo Futuro"));
children.push(para("Con base en el análisis realizado, se formulan las siguientes recomendaciones para el desarrollo continuo del proyecto:"));

children.push(boldPara("Corto plazo (Semanas 9-14): ", "Priorizar la implementación del firmware RP2040 para el control real del CC1101 vía SPI, ya que la simulación en LoopbackRadio, aunque funcional, no expone el sistema a las condiciones reales del canal RF. Integrar el carrier sense (LBT) como mitigación del riesgo R3."));
children.push(boldPara("Mediano plazo (post-entrega): ", "Evaluar la migración del límite de tamaño de archivo de 2 bytes a 4 bytes en la capa de transporte, eliminando la restricción de ~7.5 MB. Implementar HMAC-SHA256/64 como funcionalidad obligatoria para todos los modos de operación en campo."));
children.push(boldPara("Largo plazo (versión 2.0): ", "Explorar topología mesh de 2-3 saltos para extender el alcance efectivo más allá del enlace punto a punto. Investigar frequency hopping como mecanismo adicional de robustez ante interferencia. Desarrollar una GUI para operación en campo que oculte la complejidad del stack de 4 capas al operador de primera respuesta."));

// ─── BUILD ─────────────────────────────────────────────
const doc = new Document({
  styles: {
    default: {
      document: {
        run: { font: "Arial", size: 24 }, // 12pt
      },
    },
    paragraphStyles: [
      {
        id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 32, bold: true, font: "Arial", color: "1F4E79" },
        paragraph: { spacing: { before: 360, after: 240, line: 360 }, outlineLevel: 0 },
      },
      {
        id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 28, bold: true, font: "Arial", color: "2E75B6" },
        paragraph: { spacing: { before: 240, after: 180, line: 360 }, outlineLevel: 1 },
      },
      {
        id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 26, bold: true, font: "Arial", color: "404040" },
        paragraph: { spacing: { before: 180, after: 120, line: 360 }, outlineLevel: 2 },
      },
    ],
  },
  numbering: {
    config: [
      {
        reference: "bullets",
        levels: [{
          level: 0, format: LevelFormat.BULLET, text: "\u2022", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } },
        }],
      },
    ],
  },
  sections: [{
    properties: {
      page: {
        size: { width: PAGE_W, height: PAGE_H },
        margin: { top: MARGIN_TOP, bottom: MARGIN_BOTTOM, left: MARGIN_LEFT, right: MARGIN_RIGHT },
      },
    },
    headers: {
      default: new Header({
        children: [new Paragraph({
          alignment: AlignmentType.RIGHT,
          children: [txt("Control 3 \u2014 Aplicaci\u00F3n del Modelo ATAM \u2014 PTAC", { size: 18, color: "888888", italics: true })],
        })],
      }),
    },
    footers: {
      default: new Footer({
        children: [new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [
            txt("Bruno Moraga Torres \u2014 Ingenier\u00EDa de Software II \u2014 P\u00E1gina ", { size: 18, color: "888888" }),
            new TextRun({ children: [PageNumber.CURRENT], size: 18, color: "888888" }),
          ],
        })],
      }),
    },
    children,
  }],
});

const outPath = "C:\\Users\\brnomt\\Desktop\\PTAC\\DOCS\\Control3_ATAM_PTAC.docx";
Packer.toBuffer(doc).then(buf => {
  fs.writeFileSync(outPath, buf);
  console.log("Documento creado: " + outPath);
  console.log("Tamaño: " + (buf.length / 1024).toFixed(1) + " KB");
});
