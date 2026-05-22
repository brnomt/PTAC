# CAPÍTULO III
# MARCO METODOLÓGICO

## METODOLOGÍA DE DESARROLLO

### Selección de la Metodología

Para el desarrollo del Protocolo de Transmisión de Archivos Críticos (PTAC), se evaluaron diversas metodologías y marcos de trabajo con el objetivo de seleccionar aquella que mejor se ajustara a las características inherentes del proyecto: un sistema embebido de radiofrecuencia con requisitos de integridad críticos, desarrollado en un contexto académico con plazos definidos.

**Metodologías evaluadas:**

| Metodología | Tipo | Ventajas | Desventajas para PTAC |
|---|---|---|---|
| **Cascada (Waterfall)** | Metodología lineal | Documentación exhaustiva, fases bien definidas | Inflexible ante cambios, retroalimentación tardía |
| **Scrum** | Marco de trabajo ágil | Iterativo, adaptativo, entregas incrementales | Diseñado para equipos de software web, no hardware embebido |
| **Kanban** | Marco de trabajo visual | Flujo continuo, limitación de trabajo en progreso | Sin iteraciones definidas, difícil de gestionar con plazos académicos |
| **Espiral** | Metodología iterativa | Gestión de riesgos integrada, prototipado progresivo | Costoso en tiempo, ciclos largos |
| **V-Model** | Metodología de verificación | Trazabilidad requisitos-pruebas, validación temprana | Rígido, poco adaptativo |

**Selección: Metodología Híbrida (Scrum adaptado + V-Model para validación de capas)**

Se optó por una combinación de **Scrum** como marco de gestión de sprints y el **modelo V** para la validación y verificación de cada capa del protocolo. Esta decisión se fundamenta en:

1. **Scrum** proporciona la estructura iterativa necesaria para avanzar por sprints de 2-3 semanas, con entregables concretos en cada iteración (simulación, firmware, integración).
2. **El modelo V** asegura que cada capa del protocolo (Física → Enlace → Transporte → Aplicación) se verifique contra sus requisitos antes de integrarse con la siguiente, lo cual es crítico en un sistema donde la integridad del dato es el objetivo principal.
3. La naturaleza del proyecto (hardware + software + protocolo) requiere validación en cada nivel antes de la integración, algo que Scrum puro no cubre explícitamente.

### Definición: ¿Metodología o Marco de Trabajo?

Se define a **Scrum como un marco de trabajo (framework)**, no como una metodología prescriptiva. Scrum proporciona una estructura de roles, eventos y artefactos que el equipo adapta según las necesidades del proyecto. En cambio, el **modelo V se utiliza como metodología de verificación** dentro del marco de Scrum, aplicándose a la validación de cada capa del protocolo.

### Descripción de la Organización

El proyecto PTAC se desarrolla en el contexto académico de la asignatura **Ingeniería de Software II**, como parte del portafolio de proyecto para la obtención del título profesional. No se enmarca dentro de una empresa, sino que es un proyecto de investigación y desarrollo independiente, con potencial aplicación futura en organismos de primera respuesta como Bomberos, Carabineros, SAR y SENAPRED en Chile.

### Descripción de la Unidad Bajo Estudio

El proyecto se origina en la necesidad de resolver la **"brecha táctica"** que enfrentan los equipos de primera respuesta en Chile durante catástrofes naturales: la imposibilidad de transmitir archivos críticos (mapas tácticos, planos estructurales, reportes médicos) cuando la infraestructura de telecomunicaciones convencional ha colapsado. Esta problemática se enmarca en la vulnerabilidad sísmica y geográfica de Chile, donde terremotos, tsunamis e incendios forestales generan "zonas de silencio digital" que aislan operativamente a los equipos de rescate.

---

## 3.1 MATERIALES

### 3.1.1 Herramientas de Software

#### 1) Backend (Lógica del Protocolo — Pi Zero 2W)

**Lenguaje:** Python 3.x

**Justificación:** Python ofrece un ecosistema maduro para prototipado rápido de protocolos de comunicación, con bibliotecas nativas para criptografía (hashlib), compresión (lz4), serialización (struct, json) y persistencia (sqlite3). Su legibilidad facilita la documentación académica del código y la colaboración entre múltiples desarrolladores. Además, la Raspberry Pi Zero 2W soporta Python 3.x de forma nativa en su sistema operativo Raspberry Pi OS.

**Bibliotecas principales:**
- **reedsolo:** Implementación de Reed-Solomon FEC en Python (wrapper C). Corrige hasta 31 bytes por bloque de 255 bytes mediante el algoritmo RS(255,193).
- **lz4:** Bindings Python para compresión LZ4. Seleccionado por su velocidad extrema de compresión/descompresión, ideal para contextos de emergencia.
- **hashlib (stdlib):** Cálculo de SHA-256 para verificación de integridad end-to-end.
- **sqlite3 (stdlib):** Persistencia de sesiones, logs de transferencia y métricas de rendimiento.
- **pigpio / spidev:** Interfaces para comunicación con hardware GPIO y SPI (para despliegue físico futuro).

#### 2) Firmware (Microcontrolador — Pi Pico/RP2040)

**Lenguaje:** MicroPython / C++ (Pico SDK)

**Justificación:** El RP2040 requiere un firmware de bajo nivel para controlar el transceptor CC1101 mediante SPI. MicroPython permite prototipado rápido durante la fase de desarrollo, mientras que C++ con Pico SDK se reserva para la versión optimizada de producción. La dualidad permite validar la lógica de comunicación antes de la optimización final.

**Bibliotecas principales:**
- **Pico SDK:** Framework oficial de Raspberry Pi para desarrollo en C/C++ del RP2040.
- **machine (MicroPython):** Acceso a periféricos SPI, UART y GPIO.
- **cc1101-driver:** Driver personalizado para configuración del transceptor CC1101 (frecuencia, modulación 4-GFSK, potencia TX).

#### 3) Entorno de Desarrollo

**Editor de código:** Visual Studio Code (VS Code)

**Justificación:** Editor ligero y altamente extensible con soporte nativo para Python, C/C++, Markdown y control de versiones Git. Extensiones clave utilizadas: Python (Microsoft), C/C++ (Microsoft), Pylance, GitLens, Markdown All in One. Su depurador integrado facilita la inspección de variables durante la simulación del protocolo.

**Simulación:** `LoopbackRadio` (simulador interno del proyecto)

**Justificación:** Antes del despliegue físico, el protocolo se valida completamente en simulación mediante la clase `LoopbackRadio`, que emula el comportamiento del CC1101 introduciendo pérdida de paquetes, latencia y errores aleatorios configurables. Esto permite probar todas las capas del protocolo sin necesidad de hardware RF.

**Inspección de espectro:** RTL-SDR + software SDR (futuro)

**Justificación:** Para la fase de validación con hardware real, se utilizará un receptor RTL-SDR para inspeccionar la señal transmitida en 433.95 MHz, verificar la modulación 4-GFSK y medir la potencia de transmisión.

#### 4) Gestor de Base de Datos

**Motor:** SQLite 3

**Justificación:** SQLite es una base de datos relacional embebida, sin servidor, ideal para sistemas con recursos limitados como la Raspberry Pi Zero 2W (512 MB RAM). Almacena tres tablas principales: `sessions` (sesiones de transferencia), `transfer_logs` (log de cada frame transmitido/recibido) y `metrics` (métricas de rendimiento por sesión). Su modo WAL (Write-Ahead Logging) permite concurrencia segura. No requiere administración externa y es autocontenido en un único archivo.

**Herramientas de administración:** DB Browser for SQLite / línea de comandos `sqlite3`

**Justificación:** Para inspección manual de datos durante el desarrollo y la generación de reportes de métricas para la tesis.

#### 5) Sistema de Control de Versiones

**Repositorio:** GitHub

**Justificación:** Permite el almacenamiento y control del código fuente en un entorno colaborativo. Su integración con GitHub Actions facilita la automatización de pruebas (smoke tests, tests end-to-end) en cada commit. Además, sirve como portafolio público del proyecto para evaluación académica.

**Cliente:** Git

**Justificación:** Sistema de control de versiones distribuido esencial para el manejo de ramas, fusiones y reversión de cambios. La capacidad de trabajar offline (repositorio local completo) es coherente con la filosofía del proyecto PTAC: operar sin dependencia de infraestructura centralizada.

**Estrategia de ramas:** Main (código estable) + feature branches por capa del protocolo.

#### 6) Herramientas para Pruebas

**Pruebas unitarias e integración:** Pytest

**Justificación:** Framework de pruebas de Python que permite verificar cada módulo del protocolo de forma aislada (CRC-16, Reed-Solomon, Interleaving, ARQ, LZ4, SHA-256) y en conjunto (test end-to-end con `LoopbackRadio`). Su sistema de fixtures y parametrización facilita la prueba con múltiples configuraciones de canal.

**Smoke tests:** `smoke_test.py` y `test_smoke_RM.py` (scripts personalizados)

**Justificación:** Health check de 10 puntos que valida la integridad del stack completo: configuración, CRC-16, Reed-Solomon, interleaving, LinkFrame, ARQFrame, FlowController, SessionManager, LZ4+SHA-256 y LoopbackRadio. Se ejecutan antes de cada integración.

**Pruebas end-to-end:** `test_e2e.py`

**Justificación:** Simula una transmisión completa de archivo (compresión → fragmentación → stack completo → recepción → descompresión → verificación SHA-256), validando que todas las capas funcionen coordinadamente.

---

### 3.1.2 Herramientas de Hardware

| Componente | Rol | Especificación |
|---|---|---|
| **Raspberry Pi Zero 2W** | Computador embebido principal. Corre el stack PTAC en Python 3.x | Quad-core ARM Cortex-A53, 512 MB RAM |
| **Raspberry Pi Pico (RP2040)** | Firmware para control del CC1101 vía SPI | Cortex-M0+ @ 133 MHz, 264 KB SRAM |
| **CC1101 (Texas Instruments)** | Transceptor RF sub-GHz | 433.95 MHz, 4-GFSK, 250 kbps, hasta +12 dBm |
| **Antena 433 MHz** | Radiación/recepción de señal RF | Omnidireccional, banda ISM 433 MHz |
| **RTL-SDR** (futuro) | Inspección de espectro y debugging RF | Receptor SDR de amplio espectro |

---

## 3.2 GESTIÓN DE PROYECTOS (GUÍA PMBOK)

### 3.2.1 Ciclo de Vida del Proyecto

El proyecto PTAC sigue un **ciclo de vida predictivo-adaptativo híbrido**, alineado con la guía PMBOK (Project Management Body of Knowledge) del PMI:

**Fase 1 — Inicio (Abril 2026, Semanas 1-2):** Definición del alcance, planteamiento del problema, especificación técnica v1.0, y preparación del entorno de desarrollo. Se establecen los requisitos funcionales (RF-001 a RF-018) y las historias de usuario (HU001-HU003).

**Fase 2 — Planificación (Abril 2026, Semanas 1-2):** Diseño detallado de la arquitectura de 4 capas, especificación del código Reed-Solomon RS(255,193), definición del protocolo ARQ Selective-Repeat, y elaboración del cronograma de 5 meses.

**Fase 3 — Ejecución (Abril-Junio 2026, Semanas 3-14):** Desarrollo iterativo en sprints de 2-3 semanas. Cada sprint produce un entregable verificable:
- **Sprint 0:** Documentación, diseño detallado, preparación del entorno
- **Sprint 1:** Simulación Python del protocolo (Reed-Solomon, CRC-16, fragmentación, LoopbackRadio)
- **Sprint 2:** Firmware Pi Pico para CC1101, driver SPI, frames físicos
- **Sprint 3:** Integración end-to-end Pi Zero 2W ↔ Pi Pico, primeras transferencias
- **Sprint 4:** Validación formal y pruebas (FER, PDR, throughput, latencia)

**Fase 4 — Monitoreo y Control (Transversal):** Seguimiento continuo mediante smoke tests (`smoke_test.py` — health check de 10 puntos), pruebas end-to-end (`test_e2e.py`), y métricas de rendimiento (FER, PDR, throughput, latencia) registradas en SQLite. Cada capa se valida contra sus requisitos antes de integrarse.

**Fase 5 — Cierre (Junio-Julio 2026, Semanas 15-18):** Redacción final de la tesis, revisión de coherencia entre especificación e implementación, y entrega del portafolio completo.

### 3.3 PLANES DE GESTIÓN

#### 3.3.1 Gestión del Riesgo

Se identificaron los siguientes riesgos principales con su probabilidad, impacto y plan de mitigación:

| Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|
| Interferencia en banda 433 MHz | Media | Alto | Uso de FEC Reed-Solomon + interleaving; selección de canal limpio |
| Fallo en integración hardware | Media | Alto | Simulación completa previa con `LoopbackRadio`; validación capa por capa |
| Incumplimiento de plazos académicos | Baja | Alto | Sprints con entregables definidos; buffer de 2 semanas en cronograma |
| Restricción legal (Ley 18.168) | Baja | Crítico | Diseño "Autenticidad sin Ocultamiento"; consulta normativa desde inicio |
| Limitaciones de memoria en Pi Zero 2W | Media | Medio | Optimización de buffers; uso de streaming en lugar de carga completa |
| Errores en implementación RS(255,193) | Media | Alto | Validación contra vectores de prueba conocidos; uso de biblioteca `reedsolo` verificada |

#### 3.3.2 Gestión de la Calidad

Los criterios de calidad del proyecto PTAC se definen en dos niveles:

**Criterios de integridad:**
- Integridad ≥ 98% en entorno de laboratorio (canal controlado)
- Integridad ≥ 90% en entorno de campo (canal RF real con interferencia)
- Verificación SHA-256 end-to-end obligatoria en cada transferencia
- CRC-16 en cada frame de enlace para detección de corrupción

**Criterios de código:**
- Todos los módulos deben superar los smoke tests (10 puntos de validación)
- El test end-to-end debe completarse exitosamente antes de cada integración
- Documentación inline en cada función pública
- Excepciones tipificadas (jerarquía `PTACError` → `RadioError`, `LinkError`, `TransportError`, `AppError`, `SessionError`)

**Proceso de aseguramiento de calidad:**
1. Desarrollo de módulo → pruebas unitarias con Pytest
2. Integración con capa adyacente → test de integración
3. Validación contra especificación técnica → verificación de requisitos
4. Smoke test completo → validación del stack

#### 3.3.3 Gestión de Pruebas

El plan de pruebas se estructura en tres niveles, siguiendo el modelo V:

**Nivel 1 — Pruebas Unitarias (Verificación de componentes):**
- CRC-16-CCITT: validación contra polinomio 0x1021 con vectores conocidos
- Reed-Solomon RS(255,193): codificación y decodificación con errores inyectados
- Interleaving (depth=16): verificación de dispersión de ráfagas de errores
- LZ4 compresión/descompresión: round-trip con archivos de prueba
- SHA-256: verificación de hash contra herramientas externas

**Nivel 2 — Pruebas de Integración (Verificación de capas):**
- Pipeline completo de enlace: RS encode → interleave → CRC-16 → TX → RX → CRC check → deinterleave → RS decode
- ARQ Selective-Repeat: ventana deslizante, ACK/NACK, retransmisiones, timeout EWMA
- FileTransfer pipeline: compress → fragment → transmit → receive → decompress → verify

**Nivel 3 — Pruebas End-to-End (Validación del sistema):**
- Transmisión completa de archivo (≤ 7.5 MB) mediante `LoopbackRadio`
- Inyección de errores configurables (loss rate, delay, error rate)
- Verificación de integridad SHA-256 del archivo recibido
- Registro de métricas (FER, PDR, throughput, latencia) en SQLite

**Nivel 4 — Pruebas de Campo (Validación futura con hardware real):**
- Transmisión Pi Zero 2W ↔ Pi Pico ↔ CC1101 → CC1101 ↔ Pi Pico ↔ Pi Zero 2W
- Medición de alcance en línea de vista
- Inspección de espectro con RTL-SDR
- Validación en presencia de interferencia ISM

---

## 3.4 DESARROLLO DEL PRODUCTO (METODOLOGÍA SCRUM)

### Framework Scrum Adaptado para PTAC

El desarrollo del producto se organiza mediante **Scrum**, adaptado a las particularidades de un proyecto de sistema embebido:

**Sprint duration:** 2-3 semanas

**Artefactos de Scrum:**

| Artefacto | Descripción en PTAC |
|---|---|
| **Product Backlog** | Lista priorizada de requisitos (R001-R020), historias de usuario (HU001-HU003) y tareas técnicas |
| **Sprint Backlog** | Subset del Product Backlog seleccionado para cada sprint, con tareas desglosadas |
| **Incremento** | Código funcional verificable al final de cada sprint (simulación, firmware, integración) |

**Eventos de Scrum:**

| Evento | Frecuencia | Descripción |
|---|---|---|
| **Sprint Planning** | Inicio de cada sprint | Selección de requisitos y planificación de tareas |
| **Daily Standup** | Diario (auto-gestionado) | Revisión de progreso, identificación de bloqueos |
| **Sprint Review** | Final de cada sprint | Demostración del incremento funcional |
| **Sprint Retrospective** | Final de cada sprint | Reflexión sobre procesos y mejoras |

### Cronograma de Sprints (5 meses: Abril-Julio 2026)

| Sprint | Período | Duración | Entregable |
|---|---|---|---|
| **Sprint 0** | Abril (Sem 1-2) | 2 sem | Documentación, diseño detallado, preparación entorno |
| **Sprint 1** | Abril (Sem 3-5) | 3 sem | Simulación Python del protocolo (RS, CRC, fragmentación) |
| **Sprint 2** | Mayo (Sem 6-8) | 3 sem | Firmware Pi Pico para CC1101, driver SPI, frames físicos |
| **Sprint 3** | Mayo-Jun (Sem 9-11) | 3 sem | Integración end-to-end Pi Zero 2W ↔ Pi Pico, primeras transferencias |
| **Sprint 4** | Junio (Sem 12-14) | 3 sem | Validación formal y pruebas (FER, PDR, throughput, latencia) |
| **Sprint 5** | Jun-Jul (Sem 15-18) | 4 sem | Escritura final de tesis, revisión y entrega |

---

## 3.5 INGENIERÍA DE REQUERIMIENTOS

### 3.5.1 Requerimientos Funcionales

Los requerimientos funcionales definen las capacidades que el sistema PTAC debe ofrecer. Se identificaron mediante análisis de la problemática, consulta de normativa vigente y definición de historias de usuario.

| ID | Descripción | Prioridad | HU Asociada |
|---|---|---|---|
| **RF-001** | El sistema debe operar en topología Peer-to-Peer descentralizada | Alto | HU001 |
| **RF-002** | Los datos deben transmitirse en texto plano, sin cifrado (cumplimiento Ley 18.168) | Alto | HU001 |
| **RF-003** | El sistema debe fragmentar y reensamblar datos en la Capa de Transporte | Alto | HU001 |
| **RF-004** | El sistema debe implementar control de flujo mediante ARQ Selective-Repeat | Alto | HU003 |
| **RF-005** | El sistema debe aplicar corrección de errores FEC con Reed-Solomon RS(255,193) | Alto | HU002 |
| **RF-006** | El sistema debe validar integridad de cada frame con CRC-16 | Alto | HU002 |
| **RF-007** | El sistema debe verificar integridad end-to-end del archivo con SHA-256 | Alto | HU002 |
| **RF-008** | El sistema debe comprimir archivos con LZ4 antes de la transmisión | Alto | HU001 |
| **RF-009** | El sistema debe operar en la frecuencia 433.95 MHz | Alto | HU001 |
| **RF-010** | El sistema debe utilizar modulación 4-GFSK a 250 kbps raw | Alto | HU001 |
| **RF-011** | El sistema debe gestionar sesiones con paquetes SYN, DATA y END | Medio | HU001 |
| **RF-012** | El sistema debe soportar autenticación opcional con HMAC-SHA256/64 | Medio | HU002 |
| **RF-013** | El sistema debe comunicar CC1101 ↔ RP2040 mediante protocolo SPI | Medio | HU001 |
| **RF-014** | El sistema debe ejecutar el stack principal en Raspberry Pi Zero 2W | Medio | HU001 |
| **RF-015** | El sistema debe soportar archivos de hasta aproximadamente 7.5 MB | Medio | HU001 |
| **RF-016** | El sistema debe reportar error 0x01 en caso de timeout SYN-ACK | Medio | HU003 |
| **RF-017** | El sistema debe reportar error 0x05 si el hash SHA-256 no coincide | Medio | HU002 |
| **RF-018** | El sistema debe reportar error 0x04 si un frame es irreparable por RS | Bajo | HU002 |

### 3.5.2 Requerimientos No Funcionales

| ID | Descripción | Métrica |
|---|---|---|
| **RNF-001** | Integridad del archivo transmitido en laboratorio | ≥ 98% |
| **RNF-002** | Integridad del archivo transmitido en campo | ≥ 90% |
| **RNF-003** | Throughput efectivo del protocolo | 150-250 kbps |
| **RNF-004** | Capacidad de corrección de errores del FEC | ≤ 31 bytes por bloque RS |
| **RNF-005** | Tamaño máximo de archivo soportado | ~7.5 MB |
| **RNF-006** | Potencia de transmisión en modo laboratorio | 0 dBm |
| **RNF-007** | Ventana deslizante del ARQ | 8 frames |
| **RNF-008** | Máximo de retransmisiones por frame | 5 |
| **RNF-009** | Profundidad del interleaving contra ráfagas | 16 filas |
| **RNF-010** | Overhead del código Reed-Solomon | 32.1% (62 bytes de paridad por 255) |

### 3.5.3 Historias de Usuario

| ID | Rol | Enunciado | Esfuerzo (Planning Poker) |
|---|---|---|---|
| **HU001** | Operador emisor | Como operador de primera respuesta, necesito transmitir un archivo crítico (mapa táctico, plano estructural) de forma fragmentada y comprimida con LZ4, para compartir información en zonas de catástrofe sin infraestructura de telecomunicaciones | 13 puntos |
| **HU002** | Operador receptor | Como operador receptor, necesito validar la integridad del archivo recibido mediante SHA-256 y CRC-16, para asegurar que la información no fue adulterada ni corrupta durante la transmisión | 8 puntos |
| **HU003** | Administrador de red | Como administrador del sistema, necesito manejar el control de flujo con ARQ Selective-Repeat y detectar timeouts, para garantizar retransmisiones en entornos de canal degradado | 5 puntos |

---

## 3.6 DISEÑO Y ARQUITECTURA DE ALTO NIVEL

### 3.6.1 Arquitectura de 4 Capas

El sistema PTAC se organiza en una arquitectura de 4 capas, donde cada capa provee servicios a la capa superior y utiliza los servicios de la capa inferior:

```
┌──────────────────────────────────────────────────────┐
│  CAPA DE APLICACIÓN                                  │
│  LZ4 compression, SHA-256 integrity, file metadata   │
│  + HMAC-SHA256/64 (opcional)                         │
├──────────────────────────────────────────────────────┤
│  CAPA DE TRANSPORTE                                  │
│  Selective-Repeat ARQ, sliding window, flow control  │
│  Fragmentación y reensamblaje                        │
├──────────────────────────────────────────────────────┤
│  CAPA DE ENLACE                                      │
│  Reed-Solomon (255,193) FEC, interleaving, CRC-16    │
├──────────────────────────────────────────────────────┤
│  CAPA FÍSICA                                         │
│  CC1101 driver, async TX/RX, 4-GFSK, 250 kbps        │
└──────────────────────────────────────────────────────┘
```

**Principio de diseño:** Cada capa es independiente y verificable de forma aislada, siguiendo el modelo V. La comunicación entre capas se realiza mediante interfaces bien definidas.

### 3.6.2 Diagrama de Clases

Las clases principales del sistema se organizan por capa:

**Capa Física:**
- `CC1101Config`: Dataclass con parámetros de configuración del transceptor (frecuencia, modulación, potencia, ancho de canal, sync word)
- `CC1101RadioBase`: Clase abstracta que define la interfaz del radio (send, receive, configure)
- `LoopbackRadio`: Implementación simulada que emula el CC1101 con pérdida, latencia y errores configurables
- `RadioManager`: Orquestador que coordina las capas para transmisión y recepción completa

**Capa de Enlace:**
- `ReedSolomonCodec`: Codificador/decodificador RS(255,193) con padding virtual de 66 bytes
- `Interleaver`: Block interleaver con profundidad configurable (default: 16)
- `CRC16`: Implementación de CRC-16-CCITT (polinomio 0x1021, valor inicial 0xFFFF)
- `LinkFrame`: Serialización y deserialización de frames de enlace con pipeline TX/RX completo

**Capa de Transporte:**
- `ARQFrame`: Estructura de frame ARQ con tipo, secuencia, session ID y payload
- `SelectiveRepeatARQ`: Implementación del protocolo ARQ Selective-Repeat con ventana deslizante (size 8), ACK listener, y retransmisión con timeout EWMA
- `FlowController`: Gestiona fragmentación de datos comprimidos en chunks ≤ 193 bytes y cálculo adaptativo de timeout

**Capa de Aplicación:**
- `FileMetadata`: Metadatos del archivo (nombre, tamaño, MIME type, timestamp, SHA-256) serializado como JSON
- `LZ4Compressor`: Compresión y descompresión LZ4 con bloques de 64 KB
- `IntegrityVerifier`: Cálculo y verificación de SHA-256 y HMAC-SHA256/64
- `FileTransfer`: Pipeline completo de transferencia: compress → fragment → transmit → receive → decompress → verify

**Persistencia:**
- `SessionManager`: Gestor de sesiones con SQLite (WAL mode), CRUD de sesiones, logs de transferencia y métricas

**Enumeraciones:**
- `FrameType`: DATA=0x01, ACK=0x02, NACK=0x03, SESSION_OPEN=0x10, SESSION_CLOSE=0x11, FILE_META=0x20, FILE_DATA=0x21, FILE_END=0x22, FILE_ACK=0x23, HEARTBEAT=0x30, ABORT=0xFF
- `SessionState`: IDLE, SYN_SENT, SYNCED, TX_DATA, TX_END, WAIT_ACK, COMPLETED, FAILED
- `NodeStatus`: READY, TRANSMITTING, RECEIVING, ERROR, OFFLINE

**Excepciones:**
- `PTACError` (base) → `RadioError`, `LinkError`, `TransportError`, `AppError`, `SessionError`

### 3.6.3 Diagrama de Casos de Uso y Descripción

**Caso de Uso Principal: CU-01 — Transmitir Archivo Crítico**

- **Actor Primario:** Operador Emisor, Operador Receptor
- **Actor Secundario:** Sistema RF CC1101
- **Precondiciones:** Ambos nodos encendidos en 433.95 MHz, archivo ≤ 7.5 MB, licencia de radioaficionado vigente
- **Flujo Principal:**
  1. El operador emisor selecciona un archivo
  2. El sistema valida el tamaño (≤ 7.5 MB)
  3. Se comprime el archivo con LZ4
  4. Se calcula el hash SHA-256 del archivo original
  5. Se construyen los metadatos (FileMetadata JSON)
  6. Se fragmentan los datos comprimidos en chunks ≤ 193 bytes
  7. Se envía FILE_META al receptor
  8. Se inicia sesión con SYN
  9. El receptor responde SYN-ACK
  10. Se transmiten los frames DATA con ARQ Selective-Repeat (ventana de 8)
  11. Se envía FILE_END al completar
  12. El receptor reensambla, descomprime y verifica SHA-256
  13. Se envía FILE_ACK si la verificación es exitosa
  14. Se registra la sesión en SQLite

- **Flujos Alternativos:**
  - 2a. Si el archivo excede 7.5 MB → Error de tamaño, abortar
  - 8a. Si no se recibe SYN-ACK en timeout → Error 0x01, reintentar o abortar
  - 10a. Si un frame recibe NACK → Retransmitir (máx 5 reintentos)
  - 10b. Si RS no puede corregir un frame → Error 0x04, retransmitir
  - 12a. Si SHA-256 no coincide → Error 0x05, notificar al emisor

**Casos de Uso Secundarios:**
- CU-02: Validar tamaño de archivo
- CU-03: Comprimir archivo con LZ4
- CU-04: Fragmentar datos comprimidos
- CU-05: Calcular hash SHA-256
- CU-06: Iniciar sesión (SYN/SYN-ACK)
- CU-07: Enviar frame DATA
- CU-08: Retransmitir frame (NACK)
- CU-09: Finalizar transmisión (END)
- CU-10: Registrar sesión en SQLite
- CU-11: Validar integridad CRC-16
- CU-12: Verificar hash SHA-256
- CU-13: Control ARQ (ACK/NACK)
- CU-14: Gestionar timeout EWMA
- CU-15: Corregir errores con Reed-Solomon
- CU-16: Aplicar interleaving contra ráfagas
- CU-17: Abortar transmisión (ABORT)

### 3.6.4 Diagrama de Componentes

```
┌─────────────────────────────────────────────────────────┐
│                   PTAC-Node-App                         │
│  ┌─────────────┐  ┌─────────────┐  ┌───────────────┐   │
│  │ lib-        │  │ lib-        │  │ lib-          │   │
│  │ application │  │ transport   │  │ link          │   │
│  │             │  │             │  │               │   │
│  │ IAppLayer   │  │ ITransLayer │  │ ILinkLayer    │   │
│  └──────┬──────┘  └──────┬──────┘  └──────┬────────┘   │
│         │                │                │            │
│  ┌──────▼────────────────▼────────────────▼────────┐   │
│  │              RadioManager                        │   │
│  │         (Orquestador del stack)                  │   │
│  └──────────────────────┬──────────────────────────┘   │
│                         │                              │
│  ┌──────────────────────▼──────────────────────────┐   │
│  │         lib-physical (IPhysicalLayer)            │   │
│  │         CC1101Config, LoopbackRadio              │   │
│  └──────────────────────┬──────────────────────────┘   │
└─────────────────────────┼──────────────────────────────┘
                          │ UART / SPI
┌─────────────────────────▼──────────────────────────────┐
│                  Hardware Layer                         │
│  ┌──────────────┐   ┌──────────────┐   ┌────────────┐  │
│  │ Pi Zero 2W   │──▶│ RP2040       │──▶│ CC1101     │  │
│  │ (Python)     │   │ (Firmware)   │   │ (RF 433MHz)│  │
│  └──────────────┘   └──────────────┘   └─────┬──────┘  │
│                                               │ RF      │
│                                         ┌─────▼──────┐  │
│                                         │  Antena    │  │
│                                         │  433 MHz   │  │
│                                         └────────────┘  │
└─────────────────────────────────────────────────────────┘
```

**Dependencias entre componentes:**

| Componente | Interfaces | Dependencias |
|---|---|---|---|
| PTAC-Node-App | IPTACService | Todas las librerías, SQLite |
| lib-application | IApplicationLayer | lz4-native, hashlib (crypto) |
| lib-transport | ITransportLayer | Ninguna directa |
| lib-link | ILinkLayer | reedsolo (biblioteca C) |
| lib-physical | IPhysicalLayer | pigpio, spidev |
| CC1101-Module | SPI | RP2040, Antena |
| RP2040-MCU | SPI Master, UART | CC1101, Pi Zero 2W |
| PiZero2W | UART, USB, SD | RP2040, SQLite |

### 3.6.5 Diagrama de Despliegue

El sistema se despliega en dos nodos idénticos (Emisor y Receptor), cada uno compuesto por:

```
┌──────────────────────────────────────────┐
│  NODO PTAC (Emisor o Receptor)           │
│                                          │
│  ┌────────────────────────────────────┐  │
│  │  Raspberry Pi Zero 2W              │  │
│  │  ┌──────────────────────────────┐  │  │
│  │  │  PTAC-Node-App (Python 3.x)  │  │  │
│  │  │  ┌────┬────┬────┬────┐       │  │  │
│  │  │  │App │Tran│Link│Phys│       │  │  │
│  │  │  └────┴────┴────┴────┘       │  │  │
│  │  │  ┌────────────────────┐      │  │  │
│  │  │  │  SessionManager    │      │  │  │
│  │  │  │  (SQLite - WAL)    │      │  │  │
│  │  │  └────────────────────┘      │  │  │
│  │  └──────────┬───────────────────┘  │  │
│  │             │ UART 115200 bps      │  │
│  └─────────────┼──────────────────────┘  │
│                │                         │
│  ┌─────────────▼──────────────────────┐  │
│  │  Raspberry Pi Pico (RP2040)        │  │
│  │  Firmware: MicroPython / C++       │  │
│  │  SPI Master → CC1101 control       │  │
│  └─────────────┬──────────────────────┘  │
│                │ SPI ≤4 MHz              │
│  ┌─────────────▼──────────────────────┐  │
│  │  CC1101 Transceiver                │  │
│  │  433.95 MHz | 4-GFSK | 250 kbps   │  │
│  └─────────────┬──────────────────────┘  │
│                │ RF                      │
│  ┌─────────────▼──────────────────────┐  │
│  │  Antena 433 MHz Omnidireccional    │  │
│  └────────────────────────────────────┘  │
└──────────────────────────────────────────┘

         ↔ RF 433.95 MHz (Semi-dúplex TDD) ↔

┌──────────────────────────────────────────┐
│  NODO PTAC (Receptor o Emisor)           │
│  [Idéntico al nodo anterior]             │
└──────────────────────────────────────────┘
```

**Conexiones físicas:**

| Conexión | Protocolo | Velocidad | Dirección |
|---|---|---|---|
| Pi Zero 2W ↔ RP2040 | UART | 115200 bps | Bidireccional |
| RP2040 ↔ CC1101 | SPI | ≤4 MHz | Bidireccional |
| CC1101 ↔ Aire | RF 4-GFSK | 250 kbps | Semi-dúplex TDD |
| PC Diagnóstico ↔ Nodo | UART via USB | 115200 bps | Bidireccional |

### 3.6.6 Modelo de la Base de Datos

El sistema utiliza **SQLite** en modo WAL para persistencia local. El modelo de datos consta de tres tablas:

**Tabla: sessions**

| Columna | Tipo | Restricción | Descripción |
|---|---|---|---|
| session_id | TEXT | PRIMARY KEY | Identificador único de sesión (UUID) |
| peer_address | TEXT | NOT NULL | Dirección del nodo par |
| started_at | REAL | NOT NULL | Timestamp de inicio de sesión |
| file_name | TEXT | NOT NULL | Nombre del archivo transferido |
| file_size | INTEGER | NOT NULL | Tamaño del archivo en bytes |
| file_hash | TEXT | NOT NULL | Hash SHA-256 del archivo original |
| status | TEXT | NOT NULL | Estado: completed, failed, aborted |

**Tabla: transfer_logs**

| Columna | Tipo | Restricción | Descripción |
|---|---|---|---|
| log_id | INTEGER | PRIMARY KEY AUTOINCREMENT | Identificador único del log |
| session_id | TEXT | FOREIGN KEY → sessions | Sesión asociada |
| frame_seq | INTEGER | NOT NULL | Número de secuencia del frame |
| frame_type | INTEGER | NOT NULL | Tipo de frame (DATA, ACK, NACK, etc.) |
| direction | TEXT | NOT NULL | TX o RX |
| timestamp | REAL | NOT NULL | Timestamp del evento |
| notes | TEXT | NULL | Notas adicionales |

**Tabla: metrics**

| Columna | Tipo | Restricción | Descripción |
|---|---|---|---|
| session_id | TEXT | PRIMARY KEY | Identificador de sesión |
| frames_sent | INTEGER | NOT NULL | Total de frames enviados |
| frames_acked | INTEGER | NOT NULL | Frames confirmados |
| frames_retransmitted | INTEGER | NOT NULL | Frames retransmitidos |
| bytes_sent | INTEGER | NOT NULL | Total de bytes enviados |
| bytes_payload | INTEGER | NOT NULL | Bytes útiles de payload |
| start_time | REAL | NOT NULL | Timestamp de inicio |
| end_time | REAL | NOT NULL | Timestamp de fin |
| fer | REAL | NOT NULL | Frame Error Rate |
| pdr | REAL | NOT NULL | Packet Delivery Ratio |
| throughput_bps | REAL | NOT NULL | Throughput en bits por segundo |
| latency_ms | REAL | NOT NULL | Latencia total en milisegundos |

**Índices:**
- `idx_sessions_status` en sessions(status)
- `idx_sessions_started` en sessions(started_at)
- `idx_logs_session` en transfer_logs(session_id)
- `idx_logs_timestamp` en transfer_logs(timestamp)

---

## 3.7 CRONOGRAMA DEL PROYECTO

El cronograma del proyecto PTAC integra tanto la metodología de gestión (Scrum) como la metodología de desarrollo (modelo V para validación de capas), distribuido en 5 meses (Abril-Julio 2026):

| Semanas | Período | Sprint | Actividad Principal | Entregable |
|---|---|---|---|---|
| 1-2 | Abril 2026 | Sprint 0 | Documentación y Diseño Detallado | Especificación técnica v1.0, Marco teórico, Estado del Arte |
| 3-5 | Abril 2026 | Sprint 1 | Simulación Python del Protocolo | Reed-Solomon, CRC, fragmentación, validación loopback |
| 6-8 | Mayo 2026 | Sprint 2 | Firmware Pi Pico para CC1101 | Driver SPI, frames físicos, RTL-SDR inspección |
| 9-11 | Mayo-Jun 2026 | Sprint 3 | Integración End-to-End | Transferencias de archivos, link budget, métricas |
| 12-14 | Junio 2026 | Sprint 4 | Validación Formal y Pruebas | FER, PDR, throughput, latencia |
| 15-18 | Jun-Jul 2026 | Sprint 5 | Escritura Final y Entrega | Tesis completa, revisión, portafolio |

El cronograma incluye un buffer de 2 semanas distribuido entre los sprints para absorber imprevistos técnicos propios del desarrollo de sistemas embebidos (debugging de hardware, ajustes de link budget, optimización de firmware).
