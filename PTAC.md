# 🎯 PTAC — Protocolo de Transmisión de Archivos Críticos

> **Documento de Referencia para IA — Visión Completa del Proyecto**
>
> Autor: Bruno Moraga Torres  
> Carrera: Ingeniería en Computación e Informática — UNAB  
> Asignaturas: Ingeniería de Software II · Portafolio de Proyecto  
> Fecha: Mayo 2026  
> Entrega final: noviembre / principios de diciembre 2026

---

## 📌 RESUMEN EJECUTIVO

**PTAC** (Protocolo de Transmisión de Archivos Críticos) es una **PoC experimental funcional** de un **sistema embebido hardware-software**: protocolo de 4 capas + plataforma de hardware base (Pi Zero 2W, Pico, CC1101), con validación RF de laboratorio (≤100 m a 0 dBm), para Ingeniería en Computación e Informática, UNAB (entrega **noviembre / principios de diciembre 2026**).

> **Naturaleza del proyecto (encuadre para la defensa).** PTAC es una **PoC experimental funcional**, no un producto de campo ni un radio operacional desplegado. El **objeto principal** de desarrollo y evaluación es el protocolo (arquitectura, integridad, trazabilidad, comportamiento); el hardware es la **plataforma experimental** sobre la que se implementa y valida. Evidencia: 308 tests (pytest `tests/`) + E2E 9 escenarios en loopback; bitácora RF 2026-09-23 (throughput ≈**14–15 kbps**, SHA-256 OK). Alcance de campo y campañas sistemáticas FER/PDR siguen abiertos — no son garantías de producto. Carril legal experimental: §Marco Normativo y `compliance/04-PERMISO-EXPERIMENTAL-SUBTEL.md`.

La coordinación en catástrofes es la **motivación y el trabajo futuro**, no el producto de esta entrega. No se atribuyen a PTAC resultados de rescate ni eficacia institucional.

La PoC de laboratorio opera en la banda de **433 MHz** (nominal **433.95 MHz**; frecuencia real sintetizada 434,007 MHz y medida con RTL-SDR 433,9906 MHz — ver §Capa 1 «Offset de frecuencia observado») con **2-GFSK a 250 kbps**, stack de **4 capas**, hardware base propuesto < **USD 60**/nodo. Un archivo se **acepta solo si el SHA-256 coincide al 100%** con el original; si no, se **descarta**.

**Frase que resume el proyecto:** *"Autenticidad sin Ocultamiento"* — postura de campo / radioaficionado (DS 523/2006): el payload viaja en claro y se verifica bit a bit con SHA-256. En laboratorio el régimen es SRD (RE 1985/2017), no la licencia de aficionado.

---

## 🌋 PROBLEMA QUE RESUELVE

### Brecha Táctica Comunicacional

En Chile —uno de los países más sísmicos del mundo— terremotos, tsunamis, incendios forestales y aluviones destruyen o saturan las redes de telecomunicaciones, generando **zonas de silencio digital** donde los equipos de rescate quedan incomunicados.

| Tecnología | ¿Funciona en catástrofe? | ¿Transmite archivos binarios? | Costo |
|---|---|---|---|
| 4G/5G | ❌ Colapsa | ✅ | Alto |
| WiFi | ❌ Colapsa | ✅ | Medio |
| Starlink | ✅ | ✅ | Muy alto |
| Radio de voz | ✅ | ❌ (solo audio) | Bajo |
| LoRa (SF12 ~300 bps / SF7 ~5.5 kbps; sí puede enviar archivos) | ✅ | ❌ (muy lento) | Bajo |
| Meshtastic | ✅ | ❌ (solo texto corto) | Bajo |
| **PTAC (lab ≤100 m)** | ✅ | ✅ (SHA-256 match o descarte; throughput lab 35–38 kbps de payload (98,6 efectivos con LZ4 2,6×), ver §Métricas) | **< USD 60/nodo** |

### Consecuencias sin PTAC
- Aislamiento operativo entre Bomberos, Carabineros, SAR y SENAPRED
- Imposibilidad de compartir mapas tácticos, planos estructurales y reportes médicos
- Duplicidad de esfuerzos y descoordinación en las horas críticas post-desastre
- Aumento de víctimas y daños materiales

### Causas raíz identificadas (Diagrama de Ishikawa)

1. **Dependencia estructural** de infraestructura centralizada (torres, fibra, red eléctrica)
2. **Ancho de banda insuficiente** en tecnologías alternativas de bajo costo
3. **Pérdida de integridad** por falta de corrección de errores en canales RF ruidosos
4. **Normativa restrictiva** que prohíbe cifrado pero no aborda autenticidad

---

## 🛠️ SOLUCIÓN PTAC

### Filosofía de diseño

```
INTEGRIDAD  >  ROBUSTEZ  >  VELOCIDAD
   (crítica)     (alta)      (media)
```

PTAC sacrifica velocidad a cambio de que cada archivo aceptado llegue **idéntico bit a bit** al original (SHA-256: match o descarte). El valor demostrable es integridad y trazabilidad en laboratorio; no se afirma un impacto operacional directo.

### ¿Qué hace PTAC?

1. **Calcula** el hash SHA-256 del archivo original (antes de comprimir)
2. **Comprime** el archivo con LZ4 (~30-50% de reducción)
3. **Fragmenta** los datos comprimidos en chunks de ≤162 bytes (payload ARQ)
4. **Codifica** cada chunk con Reed-Solomon RS(240,178) — corrige hasta 31 bytes erróneos
5. **Permuta** los bytes de cada codeword (interleaving depth 16 — hoy no añade protección extra contra ráfagas; ver §Interleaving, BUG-39)
6. **Transmite** vía radio en 433.95 MHz con 2-GFSK a 250 kbps
7. **Verifica** CRC-16 por trama + SHA-256 end-to-end
8. **Retransmite** selectivamente (ARQ) solo los paquetes que fallaron
9. **Registra** toda la sesión en SQLite para trazabilidad

### Principios clave

| Principio | Implementación |
|---|---|
| **Descentralización** | Topología P2P, sin torres, sin internet, sin gateways |
| **Integridad** | CRC-16 (hardware) → RS(240,178) corrige → CRC-16 (in-FEC) valida → SHA-256 |
| **Autenticidad sin ocultamiento** | Payload en texto plano + HMAC-SHA256/64 opcional |
| **Robustez** | FEC + Interleaving + ARQ selectivo + timeout adaptativo EWMA |
| **Transparencia** | Lab: RE 1985/2017 SRD. Campo/aficionado: DS 523/2006 (autenticidad sin ocultamiento). Ley 18.168 Art. 36 = sanciones |
| **Bajo costo** | < USD 60/nodo, hardware open-source, Python y MicroPython |
| **Modularidad** | 4 capas como módulos independientes, desacoplados por convención de imports (sin interfaces ABC; la única abstracción es `CC1101RadioBase`) |

---

## 🔩 HARDWARE

### Componentes por nodo PTAC

| Componente | Modelo | Rol | Especificaciones clave |
|---|---|---|---|
| **Computador embebido** | Raspberry Pi Zero 2W | Orquestador principal | Quad-core ARM A53, 512 MB RAM, ejecuta Python 3.x |
| **Microcontrolador** | Raspberry Pi Pico (RP2040) | Control del transceptor | Cortex-M0+ @ 133 MHz, 264 KB SRAM, 2 MB Flash |
| **Transceptor RF** | CC1101 (Texas Instruments) | Modulación/demodulación | Sub-1 GHz, 2-GFSK, 250 kbps, SPI |
| **Antena** | Omnidireccional 433 MHz | Radiación/recepción | Sintonizada a banda 430-440 MHz |

### Interconexiones

```
┌─────────────────────────────────────────────┐
│              NODO PTAC                       │
│                                              │
│  ┌──────────────────┐     UART 921600 binario    │
│  │ Raspberry Pi      │◄─────────────────────►│
│  │ Zero 2W           │                       │
│  │ (Python 3.x)      │     ┌──────────────┐  │
│  └──────────────────┘     │ Raspberry Pi  │  │
│                           │ Pico (RP2040) │  │
│                           └──────┬───────┘  │
│                                  │ SPI 8 MHz  │
│                           ┌──────▼───────┐  │
│                           │ CC1101       │  │
│                           │ Transceptor  │  │
│                           └──────┬───────┘  │
│                                  │           │
│                           ┌──────▼───────┐  │
│                           │ Antena 433   │  │
│                           │ MHz          │  │
│                           └──────────────┘  │
└─────────────────────────────────────────────┘
```

### Especificaciones de comunicación entre componentes

| Conexión | Protocolo | Velocidad | Dirección |
|---|---|---|---|
| Pi Zero 2W ↔ RP2040 | UART binario | **921600** bps (firmware 0.7.0) | Bidireccional |
| RP2040 ↔ CC1101 | SPI | 8 MHz | Bidireccional |
| CC1101 ↔ Aire | RF 2-GFSK | 250 kbps | Semi-dúplex TDD |
| PC Diagnóstico ↔ Nodo | UART via USB | 921600 bps (binario) | Bidireccional |

### Topología de despliegue

```
┌──────────────────────┐         ┌──────────────────────┐
│   NODO EMISOR         │         │   NODO RECEPTOR       │
│                        │  RF Link │                        │
│  Pi Zero 2W            │◄───────►│  Pi Zero 2W            │
│  + RP2040              │433.95 MHz│  + RP2040              │
│  + CC1101              │ 2-GFSK   │  + CC1101              │
│  + Antena              │250 kbps  │  + Antena              │
│                        │ TDD      │                        │
│  PTAC-Node-App         │         │  PTAC-Node-App         │
│  4 librerías           │         │  4 librerías           │
│  SQLite                │         │  SQLite                │
└──────────────────────┘         └──────────────────────┘
          ▲                               ▲
          │ UART                          │ UART
          ▼                               ▼
┌──────────────────────┐         ┌──────────────────────┐
│  Estación de          │         │  Estación de          │
│  Desarrollo (PC)      │         │  Desarrollo (PC)      │
│  Diagnóstico          │         │  Diagnóstico          │
└──────────────────────┘         └──────────────────────┘
```

---

## 🧱 ARQUITECTURA DEL PROTOCOLO (4 CAPAS)

PTAC implementa un stack de 4 capas inspirado en el modelo OSI pero simplificado y optimizado para comunicación P2P sobre radiofrecuencia.

```
┌────────────────────────────────────────────────────────────┐
│  CAPA 4 — APLICACIÓN                                        │
│  LZ4 · SHA-256 · HMAC-SHA256/64 · FileMetadata (JSON)      │
│  Responsabilidad: comprimir, verificar integridad end-to-end│
├────────────────────────────────────────────────────────────┤
│  CAPA 3 — TRANSPORTE                                        │
│  Selective-Repeat ARQ · Ventana (16) · Block ACK (16)      │
│  Timeout adaptativo EWMA · Fragmentación/Reensamblaje       │
│  Responsabilidad: control de flujo, retransmisión selectiva │
├────────────────────────────────────────────────────────────┤
│  CAPA 2 — ENLACE                                            │
│  Reed-Solomon RS(240,178) · CRC-16-CCITT · Interleaving (16)│
│  CRC-16 dentro del bloque FEC (RS corrige, CRC valida)      │
│  Responsabilidad: corrección de errores, detección corrupción│
├────────────────────────────────────────────────────────────┤
│  CAPA 1 — FÍSICA (RADIO)                                    │
│  CC1101 · 433.95 MHz · 2-GFSK · 250 kbps · SPI · UART      │
│  Sync Word: 0xD391 · CRC-16 por hardware                    │
│  Responsabilidad: transmisión/recepción de paquetes crudos  │
└────────────────────────────────────────────────────────────┘
```

### Acoplamiento entre capas (realidad del código)

No existen interfaces formales por capa en el código (no hay ABC ni contratos tipo `encodeFrame`/`decodeFrame`/`applyFEC` por capa; las tablas de «interfaces entre capas» de versiones anteriores de este documento describían un diseño que nunca se implementó). El desacoplamiento real es por **convención de imports** entre los módulos del stack; la única abstracción con interfaz es `CC1101RadioBase` (ABC en `ptac/radio/cc1101.py`), que permite sustituir el radio físico por `LoopbackRadio` / `TCPLoopbackRadio` sin tocar el resto del stack.

| Módulo | Contenido | Lo consumen |
|---|---|---|
| `ptac/radio/` (`cc1101.py`, `loopback.py`) | Radio (ABC `CC1101RadioBase`, `PicoCC1101Radio`, loopback) | Transporte, orquestador (`main.py`) |
| `ptac/link/codec.py` | RS(240,178), CRC-16, interleaving, framing (`LinkFrame`) | Transporte |
| `ptac/transport/arq.py` | Selective-Repeat ARQ, `FlowController`, `SessionState` | Orquestador (`main.py`) |
| `ptac/app/` (`file_transfer.py`, `telemetry.py`) | LZ4, SHA-256, staging `.part`, telemetría JSONL | Orquestador (`main.py`) |
| `ptac/sessions/manager.py` | `SessionManager` + SQLite | Orquestador (`main.py`) |

### Patrones arquitectónicos

| Patrón | Dónde se usa | Justificación |
|---|---|---|
| **Capas (Layered)** | Stack de 4 capas | Separación de preocupaciones, testing aislado |
| **Peer-to-Peer** | Topología de red | Sin punto único de fallo, sin infraestructura |
| **Pipeline (Tubería y Filtro)** | Flujo TX/RX | Cada etapa transforma datos → fácil test unitario |
| **Observer** | ARQ (ACK listener → ventana deslizante) | Desacoplamiento envío/confirmación |
| **Repositorio** | SessionManager + SQLite | Aísla persistencia del resto del sistema |

---

## 📡 CAPA 1 — FÍSICA

### Transceptor CC1101

| Parámetro | Valor | Justificación |
|---|---|---|
| **Frecuencia** | 433.95 MHz | Banda ISM en Chile, atribución primaria 430-440 MHz |
| **Modulación** | 2-GFSK | 1 bit por símbolo; el pulso gaussiano reduce la ocupación espectral |
| **Deviation** | ±127 kHz | DEVIATN=0x62 → (8+2)·2⁶·f_xtal/2¹⁷ ≈ 126,95 kHz; h = 2·f_dev/250 kbps ≈ 1,02 |
| **Raw bitrate** | 250 kbps | Máximo práctico para CC1101 en 2-GFSK |
| **Ancho de canal (filtro RX)** | ≈542 kHz | `MDMCFG4=0x2D` → ≈541,7 kHz (SWRS061); acorde a ±127 kHz @ 250 kbps |
| **Potencia TX** | 0 dBm (lab) | Modo laboratorio, licencia Aspirant CD3ILE |
| **Sync Word** | 0xD391 | 16 bits, robusta contra falsos positivos |
| **CRC hardware** | CRC-16 | Verificación automática en el CC1101 |
| **Modo paquete** | Variable packet length (máx 255 B) | PKTLEN=0xFF, PKTCTRL0=0x05; el firmware antepone el byte de longitud |
| **Alcance estimado** | Laboratorio ≤100 m a 0 dBm (varios km LOS es futuro — LOS) | Depende de terreno y antena |

### Justificación de CC1101 vs alternativas

| Transceptor | Ventaja | ¿Por qué no? |
|---|---|---|
| CC1101 | Económico, bien documentado, 2-GFSK nativo | — (seleccionado) |
| SX1276 (LoRa) | Largo alcance | SF12 ~300 bps; **SF7 ~5.5 kbps y sí puede enviar archivos**, solo más lento |
| Si4463 | Alta potencia (+20 dBm) | Más caro, documentación más escasa |

### Canalización

Filtro de canal RX ≈542 kHz (`MDMCFG4=0x2D`) dentro de la banda 430-440 MHz. PTAC usa un solo canal fijo operado en semi-dúplex TDD.

### Estructura del paquete físico (hardware)

```
┌──────────┬──────────┬──────────┬──────────┬──────────┐
│ Preamble │ Sync Word│ Length   │ Payload  │ CRC-16   │
│ (4 B)    │ (2 B)    │ (1 B)    │ (≤255 B) │ (2 B)    │
└──────────┴──────────┴──────────┴──────────┴──────────┘
```

Sin byte de dirección: PKTCTRL1=0x04 desactiva el filtrado por dirección (el direccionamiento lógico lo hace el `session_id` de la capa de transporte). **Streaming de FIFO (BUG-37):** las FIFOs TX/RX del CC1101 son de solo **64 bytes**, mientras el paquete por cable PTAC llega a 243 B. El firmware (0.7.0) alimenta la FIFO TX a medida que el radio la vacía y drena la FIFO RX mientras el paquete llega; sin este streaming, todo paquete >64 B se trunca u overflow.

### MCU RP2040

El RP2040 actúa como **SPI Master** para el CC1101. Ejecuta firmware en **MicroPython** (`firmware/`, **0.7.0**). Maneja el timing de radio en tiempo real, incluido el streaming de las FIFOs de 64 B para paquetes largos. Se comunica con la Pi Zero 2W vía UART **binario a 921600 8N1** (comandos binarios 0x01–0x0E más CMD_RX = 0x13; el protocolo texto/hex ≤0.2.0 quedó obsoleto).

### Realidades de la Capa Física

La especificación teórica asume condiciones ideales. En la práctica, el hardware RF presenta imperfecciones inherentes que todo operador y desarrollador debe conocer.

#### Tolerancia del cristal oscilador

El CC1101 utiliza un cristal de **26 MHz** como referencia de frecuencia. Los cristales económicos (como los usados en módulos CC1101 COTS) tienen una tolerancia típica de **±10 a ±30 ppm** (partes por millón) a 25 °C.

| Calidad del cristal | Tolerancia | Offset máximo a 433.95 MHz |
|---|---|---|
| Estándar (económico) | ±30 ppm | ±13 kHz |
| Intermedio | ±15 ppm | ±6.5 kHz |
| TCXO (compensado) | ±2.5 ppm | ±1.1 kHz |

**Impacto en PTAC:** Con un cristal de ±30 ppm, la frecuencia real puede estar hasta **±13 kHz** lejos de los 433.95 MHz teóricos. Esto es aceptable para operación en la banda ISM de 430-440 MHz (10 MHz de ancho), pero ambos nodos deben estar dentro del ancho de canal del receptor (≈542 kHz) para comunicarse.

#### Offset de frecuencia observado

Durante las pruebas con RTL-SDR, la portadora medida quedó en **433,9906 MHz**: **+40,6 kHz** sobre el nominal 433.95 MHz. El desfase **no** es atribuible al cristal: se descompone en dos términos verificables.

**Cálculo de los registros FREQ del CC1101:**

```
f_c = f_xosc / 2^16 × FREQ          (el exponente del divisor es 16)

Para el firmware actual (registros programados de `firmware/cc1101_spi.py`):
FREQ = FREQ2:FREQ1:FREQ0 = 0x10 : 0xB1 : 0x4D = 0x10B14D = 1.093.965

f_sintetizada = 1.093.965 × 26e6 / 2^16 = 434,007 MHz
(433.95 MHz exigiría FREQ = 1.093.821 = 0x10B0BD — 144 conteos menos)
```

**Descomposición del desfase vs nominal 433.95 MHz:**

```
+57,1 kHz   error de la PALABRA FREQ de programación (434,007 − 433,95)
−16,5 kHz   error de CRISTAL del módulo (−38 ppm): 433,9906 − 434,007
──────────
+40,6 kHz   total medido (433,9906 − 433,95)
```

Un solo conteo en FREQ0 equivale a **~396,7 Hz** (LSB de FREQ0 = f_xosc/2¹⁶ ≈ 396,7 Hz; el LSB de FREQ1 ≈ 101,6 kHz y el de FREQ2 ≈ 26 MHz). La verificación con RTL-SDR o contador de frecuencia es **obligatoria** tras cualquier cambio en estos registros. Todo el rango resultante (nominal, sintetizada y medida) queda dentro de la banda ISM **433,05–434,79 MHz**, por lo que no hay problema de cumplimiento.

#### Emisiones armónicas y espurias

Todo transmisor RF real genera energía en frecuencias distintas a la fundamental. El CC1101 no es la excepción:

| Tipo | Frecuencia | Atenuación típica | Causa |
|---|---|---|---|
| **2° armónico** | 867.9 MHz | -40 a -50 dBc | No linealidad del PA |
| **3° armónico** | 1,301.85 MHz | -50 a -60 dBc | No linealidad del PA |
| **Espurias del PLL** | Fundamental ± n×f_ref | -60 a -70 dBc | Synthesizer spurs |
| **Bandas laterales** | Fundamental ± f_data | Depende de modulación | Artifacts de modulación |

> **Nota:** dBc = decibeles respecto al carrier. Un spur a -40 dBc tiene 10,000 veces menos potencia que la señal principal.

Estas emisiones son **normales y esperadas**. El CC1101 cumple con los requisitos de la banda ISM según el datasheet de TI. En un analizador de espectro (o RTL-SDR con escala logarítmica), las espurias aparecen como picos pequeños alrededor de la fundamental y son **40-50 dB más débiles**. No causan interferencia a niveles de potencia normales (0 dBm en laboratorio).

**Mitigación:** Para aplicaciones de campo con mayor potencia, se recomienda un filtro paso bajo (LPF) de 450 MHz a la salida del CC1101 para suprimir armónicos.

#### Tiempo de bloqueo del PLL (PLL Lock Time)

Cuando el CC1101 transiciona de IDLE a TX (o RX), el sintetizador de frecuencia (PLL) necesita un tiempo para estabilizarse en la frecuencia objetivo. Este es el **PLL lock time**.

| Transición | Tiempo típico | Tiempo máximo |
|---|---|---|
| IDLE → TX | ~40 µs | ~150 µs |
| IDLE → RX | ~40 µs | ~150 µs |
| SLEEP → TX | ~750 µs | ~1000 µs |

**Impacto en Morse code (CW):** Cada vez que se keyea el transmisor (STX), hay un retardo de ~50-150 µs antes de que la señal RF sea estable. A 20 WPM, un punto dura 60 ms — el PLL lock time es despreciable (<0.3% del punto). Sin embargo, a velocidades muy altas (>50 WPM), este retardo podría distorsionar los símbolos más cortos.

**Impacto en TDD:** La transición IDLE→TX→IDLE entre paquetes introduce un overhead de ~150 µs por transición. A 250 kbps, esto equivale a ~5 bytes de overhead por paquete — negligible frente a los 243 B máximos del paquete PTAC en aire.

#### Deriva térmica (Temperature Drift)

La frecuencia del cristal varía con la temperatura. Los cristales AT-cut (los más comunes en módulos CC1101) tienen una curva de deriva parabólica:

```
Δf/f = a₀ + a₁(T - T₀) + a₂(T - T₀)² + a₃(T - T₀)³
```

| Rango de temperatura | Deriva típica | Offset a 433.95 MHz |
|---|---|---|
| 0 °C a +50 °C | ±5 ppm | ±2.2 kHz |
| -20 °C a +70 °C | ±15 ppm | ±6.5 kHz |
| -40 °C a +85 °C | ±30 ppm | ±13 kHz |

El punto de inflexión (turnover temperature) suele estar entre **+25 °C y +35 °C**, donde la deriva es mínima.

**Impacto en PTAC:** En operación de campo post-desastre, las temperaturas pueden variar significativamente (día/noche, interior/exterior). Sin embargo, la deriva térmica es **lenta** (minutos a horas) y el ancho de canal de ≈542 kHz absorbe fácilmente offsets de ±13 kHz. El **autocal del CC1101** (habilitado por defecto en MCSM0=0x18) recalibra el VCO en cada transición IDLE→TX/RX, compensando parcialmente la deriva.

**Escenario crítico:** Si dos nodos están a temperaturas muy diferentes (ej: uno en interior a 20 °C y otro en exterior a -10 °C), el offset diferencial puede ser de hasta **±20 kHz**. Esto sigue siendo muy inferior al ancho de canal de ≈542 kHz y no debería causar pérdida de comunicación.

#### Resumen de márgenes de seguridad

| Parámetro | Valor teórico | Margen real | Dentro de spec |
|---|---|---|---|
| Frecuencia central | 433.95 MHz (nominal) | 434,007 MHz sintetizada; 433,9906 MHz medida (+40,6 kHz) | ✅ dentro de 433,05–434,79 MHz |
| Ancho de canal (RX) | ≈542 kHz | Offset máx ~40 kHz | ✅ ~7% del canal |
| Armónicos | 0 (ideal) | -40 a -50 dBc | ✅ ISM compliant |
| PLL lock | 0 (ideal) | ~150 µs | ✅ <0.3% del punto CW |
| Deriva térmica | 0 (ideal) | ±13 kHz (-40 a +85 °C) | ✅ <7% del canal |

**Conclusión:** Las imperfecciones físicas del hardware están **dentro de los márgenes operativos** del diseño PTAC. El ancho de canal de ≈542 kHz y el autocal del CC1101 proporcionan suficiente margen para absorber tolerancias de cristal, deriva térmica y offsets de registro sin pérdida de comunicación.

---

## 🔗 CAPA 2 — ENLACE

### Reed-Solomon RS(240,178)

Es el mecanismo principal de **Forward Error Correction (FEC)**. Permite corregir hasta **31 bytes erróneos** por cada bloque de 240 bytes transmitidos. Es un **acortamiento de RS(255,193)**: mismos 62 símbolos de paridad y misma capacidad t = 31, con 15 símbolos virtuales (ceros) que no se transmiten.

| Parámetro | Símbolo | Valor | Significado |
|---|---|---|---|
| Longitud de bloque | n | 240 | Acortado de 255 (15 símbolos virtuales) |
| Símbolos de datos | k | 178 | Payload útil por bloque (176 B de info + 2 B CRC-16) |
| Símbolos de paridad | 2t | 62 | Redundancia añadida |
| Capacidad de corrección | t | 31 | Errores de símbolo corregibles |
| Bits por símbolo | s | 8 | Un byte por símbolo |
| **Overhead** | — | **34,8% sobre datos (25,8% del codeword)** | n/k − 1 (paridad/codeword = 62/240) |
| **Tasa de código** | — | **0.742** | k/n |

### ¿Por qué RS(240,178) y no RS(255,193)?

La restricción dura es el **paquete máximo del CC1101: 255 bytes** (registro PKTLEN en modo variable; las FIFOs de 64 B se sirven con streaming, ver §Capa 1). El paquete por cable PTAC es:

```
[SOH:1][len:2][codeword RS intercalado:240]  =  243 bytes ≤ 255 ✓
```

Con RS(255,193) el paquete sería 258 bytes (y 259 si se entrelaza en una matriz 16×16 con 1 byte de padding) — **imposible de transmitir** en un solo paquete CC1101. Además, 240 = 15 × 16: la matriz del interleaver de profundidad 16 divide exactamente el bloque, sin padding. Se conserva la capacidad de corrección t = 31, que era el objetivo de diseño.

| Configuración RS | Overhead | Corrección | Uso |
|---|---|---|---|
| RS(255,239) | 6.7% | 8 símbolos | DVB, baja interferencia |
| RS(255,223) | 14.3% | 16 símbolos | CD, DVD, Voyager |
| **RS(240,178)** | **34.8%** | **31 símbolos** | **PTAC — alta interferencia** |
| RS(255,127) | 100.8% | 64 símbolos | Canales extremadamente degradados |

El 34.8% de overhead es un **tradeoff intencional**: se sacrifica velocidad para garantizar integridad en canales RF ruidosos post-desastre.

### CRC-16 dentro del bloque FEC

A diferencia del diseño clásico (CRC fuera del FEC), PTAC coloca el CRC-16 **dentro** del área de datos protegida por RS. En recepción, Reed-Solomon **corrige primero** los errores del canal y sólo entonces el CRC valida el bloque limpio. Si el CRC validara antes de decodificar, un solo bit erróneo descartaría la trama y la FEC nunca tendría oportunidad de repararla — anulando por completo la inversión de 31 bytes de redundancia.

```
TX:  [payload ≤176 B][CRC-16:2] → RS encode (+62 B paridad) → interleave (mismo largo) → [SOH][len] → radio
RX:  radio → codeword = paquete[3:] → deinterleave → RS decode (corrige ≤31 B) → CRC-16 valida → payload
```

### Acortamiento RS y payloads cortos

RS(240,178) es un **acortamiento de RS(255,193)**: los 15 símbolos de información faltantes son ceros virtuales que el codificador/decodificador asume sin transmitirlos. Además, el codeword transmitido es de **largo variable**: un payload de información de `m` bytes (m ≤ 176, más 2 B de CRC) genera un codeword de `m + 2 + 62` bytes — solo los payloads completos de 176 B producen el codeword máximo de 240 B. Combinado con el modo de paquete variable del CC1101, los frames de control (SYN, ACK, META) no pagan el costo de aire de un frame completo.

```
Payload completo (176 B):  [D₀..D₁₇₅, CRC₀, CRC₁, P₀..P₆₁]   (240 B + headers)
Payload de 50 B:           [D₀..D₄₉, CRC₀, CRC₁, P₀..P₆₁]    (114 B + headers)
```

### Interleaving (profundidad 16)

El **block interleaver** (depth=16) permuta los bytes *dentro de cada codeword RS* (escritura por filas en una matriz de 16 filas × ⌈L/16⌉ columnas, lectura por columnas). La permutación queda definida por el largo L del codeword, **sin padding ni cabecera**: la salida mide exactamente L bytes, y el codeword completo de 240 B es una matriz exacta de 16 × 15.

**Ningún byte fuera de RS puede descartar una trama corregible.** Hasta la v1.1, el interleaver anteponía 2 bytes de largo original (`orig_len`), y el envelope `[SOH][len]` se validaba de forma estricta. Esos 5 bytes viajaban fuera de Reed-Solomon, así que **un solo byte erróneo en ellos descartaba la trama** aunque RS pudiera corregir el codeword. Hoy `orig_len` no existe, y `SOH`/`len` son solo indicios: el receptor toma el codeword del largo real del paquete que entrega el CC1101. Simulación reproducible del pipeline de enlace (`python tools/fer_byte_errors.py`, 1500 tramas completas por punto, seed 1, errores de byte aleatorios e independientes):

| P(byte erróneo) | Errores medios/trama | FER v1.1 (245 B) | FER actual (243 B) |
|---|---|---|---|
| 1 % | 2,4 | 5,1 % | 0,0 % |
| 3 % | 7,3 | 13,5 % | 0,0 % |
| 5 % | 12,2 | 21,6 % | 0,0 % |
| 8 % | 19,4 | 34,7 % | 0,1 % |
| 10 % | 24,3 | 46,1 % | 6,9 % |

En v1.1, el 100 % de las pérdidas hasta 5 % se debían a la cabecera. Ahora la FER sigue el límite teórico de RS (P[errores > 31]). Es una simulación de software, no una medición RF.

> **Nota de honestidad técnica (BUG-39):** como cada paquete PTAC transporta **un solo** codeword RS, la permutación ocurre dentro de ese único bloque — y Reed-Solomon corrige errores de símbolo sin importar su posición dentro del bloque. Por tanto el interleaving **no añade hoy protección extra contra ráfagas**: una ráfaga de N bytes consecutivos en el aire sigue siendo N errores de símbolo sobre el mismo codeword tras el deinterleaving. La protección real contra ráfagas requiere intercalar **varios** codewords (trabajo futuro, v2.0). El interleaver se mantiene en el pipeline porque su costo es nulo y habilita esa mejora sin cambiar el formato por cable.

### CRC-16-CCITT

- **Polinomio**: 0x1021
- **Valor inicial**: 0xFFFF
- **Por paquete de enlace** (adicional al CRC-16 por hardware del CC1101)
- Defensa en profundidad: si el CRC del hardware falla, el CRC del software lo detecta

### Dónde corre el decodificador RS

Toda la capa de enlace (RS, CRC, interleaving) corre en el **Pi Zero 2W** (Python, librería `reedsolo`) — el RP2040 solo transporta bytes entre la UART y el CC1101 (no implementa FEC). El tiempo de decodificación por bloque es despreciable frente al tiempo en aire del paquete (~8 ms a 250 kbps) y frente al cuello de botella real del sistema: el presupuesto de aire/TDD. El UART es ahora **binario @ 921600** (firmware 0.7.0); las cifras hex@115200 (~43 ms/frame) son **obsoletas**. Lab RF midió ≈14–15 kbps (2026-09-23; ver §Métricas y Rendimiento).

---

## 📦 CAPA 3 — TRANSPORTE

### Control de flujo: Selective-Repeat ARQ

| Parámetro | Valor |
|---|---|
| Tipo de ARQ | Selective-Repeat (retransmite solo frames fallidos) |
| Ventana deslizante | 16 frames |
| Confirmación por bloques (block ACK) | `ARQ_ACK_EVERY` = 16: el RX responde una vez cada 16 tramas DATA (y además en la última trama, en reparaciones y tras pausas del stream) |
| Máximo de reintentos | 5 por frame |
| Timeout ACK | Adaptativo (EWMA, α=0.125, β=0.25, margen 4·RTTVAR; suelo 0,2 s / techo 10 s) |
| Timeout SYN-ACK | 2000 ms por intento; SYN retransmitido hasta 5 veces. Agotados los intentos, el TX **continúa en modo simplex** con una advertencia (no es error fatal) |
| Handshake FILE_META | META-ACK; el TX retransmite META hasta 5 veces (BUG-31). Si el RX ya tiene los chunks `[0, seq)` de ese archivo (`.part` de una transferencia interrumpida), responde `META-ACK`+`seq:2` y el TX retoma desde `seq`, aunque haya sesión nueva o reinicio (ver `docs/protocol/application_layer.md`) |
| Handshake FILE_END | FILE_ACK; el TX retransmite END hasta 5 veces y el RX puede completar por contigüidad si END se pierde (BUG-22) |
| Presupuesto de progreso RX | Sin presupuesto fijo: el de 500 s fue abolido (BUG-36). El presupuesto de no-progreso de la fase DATA se **deriva del deadline restante** de `--timeout` cuando arranca la fase de datos. La cota de sesión es `ARQ_SESSION_TIMEOUT_S` = 300 s (defecto de `receive --timeout`, que acota handshake + datos) |
| Gap-NACK reactivo | Si la contigüidad no avanza en 1500 ms (`ARQ_RX_NACK_IDLE_MS`), el RX pide exactamente los seq que le faltan: payload `b"G"[count:1][seq:2 BE]×count` (máx 60 seqs por trama), con ≥1000 ms entre NACKs y máx 64 NACKs/sesión. También se acepta el NACK legado `b"OOO"` |
| Frames ajenos | Tramas de otra sesión se descartan sin ACK ni buffering (`frames_foreign_dropped`, BUG-23): no resetean el presupuesto de no-progreso |

### Flujo de sesión (sin FSM formal)

No hay máquina de estados formal en el código. `SessionState` (`ptac/transport/arq.py`) es un enum de 8 miembros del que sólo se **asignan 5**: `IDLE`, `TX_DATA`, `TX_END`, `COMPLETED`, `FAILED` (los otros 3 — `SYN_SENT`, `SYNCED`, `WAIT_ACK` — están reservados para un futuro handshake y nunca se asignan). Tampoco hay FSM de recepción. El flujo real es:

```
TX: validación → hash SHA-256 → compresión LZ4 → SYN (SESSION_OPEN ×N, máx 5)
    ──(sin SYN-ACK: continúa en simplex con advertencia)──►
    FILE_META → META-ACK (máx 5; puede pedir reanudar desde un chunk)
    → TX_DATA (ventana 16, block-ACK cada 16 frames)
    → TX_END (FILE_END ×N, máx 5) → espera FILE_ACK
    → COMPLETED  (reintentos agotados / sin progreso → FAILED)

RX: espera SYN (omitido con --skip-syn) → SYN-ACK
    → FILE_META → validación de esquema → META-ACK (con seq de reanudación)
    → RX_DATA (staging a disco: .part + mapa de chunks)
    → FILE_END (o buffer contiguo completo) → descompresión + SHA-256 (+HMAC opcional)
    → FILE_ACK sólo si el hash coincide (BUG-38) → COMPLETED / FAILED
```

### Tipos de paquete (FrameType)

| Tipo | Valor | Dirección | Propósito |
|---|---|---|---|
| DATA | 0x01 | TX→RX | Datos fragmentados |
| ACK | 0x02 | RX→TX | Confirmación positiva (también transporta los marcadores `SYN-ACK`, `META-ACK`, `DUP`) |
| NACK | 0x03 | RX→TX | Confirmación negativa. Payload real: gap-NACK `b"G"[count:1][seq:2 BE]×count` (máx 60) o legado `b"OOO"`. Una trama irrecuperable se trata como **pérdida** (la recuperan el RTO o el gap-NACK); no existe «NACK irreparable» |
| SESSION_OPEN | 0x10 | TX→RX | Inicio de sesión (SYN) |
| SESSION_CLOSE | 0x11 | TX→RX / RX→TX | Cierre de sesión (definido, no usado: no se emite ni se procesa) |
| FILE_META | 0x20 | TX→RX | Metadatos del archivo (JSON) |
| FILE_DATA | 0x21 | TX→RX | Datos de archivo (API `FileTransfer`; el CLI usa DATA) |
| FILE_END | 0x22 | TX→RX | Fin de transmisión (END) |
| FILE_ACK | 0x23 | RX→TX | Confirmación de FILE_END a nivel transporte |
| HEARTBEAT | 0x30 | TX→RX / RX→TX | Keepalive (definido, no usado: no se emite ni se procesa) |
| ABORT | 0xFF | TX→RX / RX→TX | Abortar sesión (definido, no usado: no se emite ni se procesa) |

### Timeout adaptativo EWMA

El timeout no es fijo. Se recalcula dinámicamente:

```
SRTT = (1 − α) × SRTT + α × RTT_muestra    (α = 0.125)
RTTVAR = (1 − β) × RTTVAR + β × |RTT_muestra − SRTT|    (β = 0.25)
Timeout = SRTT + 4 × RTTVAR   (acotado a [0,2 s … 10 s])
```

Esto permite que PTAC se adapte a condiciones de canal variables sin abortar prematuramente ni esperar innecesariamente.

### Fragmentación y reensamblaje

- Cada chunk de datos comprimidos se fragmenta en unidades de ≤**162 bytes** (`PAYLOAD_MAX_SIZE`, derivado: 178 datos RS − 2 CRC − 6 header ARQ `[type:1][seq:2][sid_len:1][payload_len:2]` − 8 session-ID binario = 16 hex)
- El receptor reensambla en orden usando el número de secuencia
- Confirmación por bloques: un ACK cada 16 tramas (`ARQ_ACK_EVERY`); los huecos se piden con gap-NACK reactivo (1500 ms sin avanzar la contigüidad)
- El RX stagea los chunks aceptados en disco (`.part` + mapa de chunks, por offset de seq), con RAM O(64 KiB), de modo que una caída deja un `.part` reanudable — nunca un archivo final truncado
- El **FlowController** gestiona el pipeline completo

---

## 📄 CAPA 4 — APLICACIÓN

### Compresión LZ4

| Propiedad | Valor |
|---|---|
| Algoritmo | LZ4 (block linked mode) |
| Tamaño de bloque | 64 KB |
| Ratio típico (PDF/texto) | 30-50% |
| Ratio típico (binarios) | 10-20% |
| Velocidad compresión | Cientos de MB/s |
| Content checksum | Sí (xxHash32) |

**¿Por qué LZ4 y no zlib/gzip?** LZ4 prioriza velocidad sobre ratio de compresión. En Pi Zero 2W (512 MB RAM, CPU limitada), comprimir/descomprimir en tiempo real es crítico. LZ4 es órdenes de magnitud más rápido que zlib con ratios aceptables.

### Integridad end-to-end: SHA-256

- **Se calcula sobre el archivo original** (antes de comprimir)
- Se transmite como parte de los metadatos (FileMetadata JSON)
- El receptor recalcula el hash después de descomprimir
- Si los hashes no coinciden → **archivo descartado** (log «Error 0x05»: cadena de log, no código transmitido)

### Autenticación: HMAC-SHA256/64 (opcional)

- **Clave pre-compartida** (PSK) entre emisor y receptor
- La clave efectiva puede venir de `ptac_config.yaml` (`hmac_key`) o de `--hmac-key`; el flag de CLI tiene prioridad. Una clave en el YAML, sin flags, activa HMAC de extremo a extremo
- HMAC queda activo **sí y sólo si** existe clave efectiva: `hmac_enabled` por sí solo no autentica nada, y `main.py config` nunca reporta "enabled" sin clave aplicable
- Autentica al emisor **sin cifrar** el contenido
- Postura campo/aficionado (DS 523/2006): el payload sigue siendo legible; lab es SRD (RE 1985)
- Longitud: 64 bits (8 bytes) de tag HMAC
- Una configuración desalineada nunca es silenciosa: receptor con clave y sin `m` en los metadatos → avisa de que el emisor puede no haber autenticado; `m` presente y receptor sin clave → avisa de que el emisor **NO** quedó autenticado (el tag se ignora). En ambos casos el archivo se entrega igual — la aceptación la gobierna el SHA-256 — pero el operador queda advertido. Sólo con clave coincidente en ambos extremos se registra «sender authenticated»

### Metadatos de archivo (FileMetadata JSON)

Esquema canónico por cable (claves cortas para caber en el payload ARQ):

```json
{"f": "mapa_tactico.pdf", "s": 1572864, "c": 892314, "h": "e3b0c44298fc1c149afbf4c8996fb924…(64 hex)", "m": "a1b2c3d4e5f60708", "o": "Estacion-A"}
```

| Clave | Significado |
|---|---|
| `f` | Nombre de archivo (sanitizado, sin path) |
| `s` | Tamaño original en bytes |
| `c` | Tamaño comprimido en bytes (el RX lo valida al parsear: entero y `0 < c <= MAX_FILE_SIZE`; si no, `MetadataError` antes de asignar memoria) |
| `h` | SHA-256 completo del original (64 hex) |
| `m` | Tag HMAC-SHA256/64 (opcional) |
| `o` | Origen: nombre de la estación emisora (opcional, máx 16 bytes UTF-8; se descarta si no cabe con ≥16 B libres para el nombre) |

**Presupuesto del nombre.** El metadata debe caber en un payload ARQ (`PAYLOAD_MAX_SIZE` = 162 B) y el presupuesto de `f` se mide sobre el **JSON serializado** (las comillas, backslashes y caracteres de control se escapan, así que un byte del nombre puede costar varios bytes en el aire). El nombre se recorta hasta que el JSON serializado cabe de verdad; un nombre legal siempre se envía, truncado si hace falta, con la extensión conservada y sin cortar caracteres UTF-8 a la mitad.

### Límite de tamaño de archivo

- **7.5 MB** (`MAX_FILE_SIZE` = 7.864.320 bytes). El techo de la secuencia de 16 bits es 65535 chunks × 162 B ≈ **10,6 MB**; el límite de 7,5 MB está por debajo a propósito (margen de seguridad). La memoria del receptor **no** es la razón: el RX stagea a disco (`.part`) con RAM O(64 KiB)
- Para archivos mayores: dividir en múltiples transferencias
- Toggle de laboratorio: `--no-size-limit` deshabilita el límite (advertencia visible; el guard de 65535 fragmentos de BUG-06 sigue activo)
- Trabajo futuro: extender a 4 bytes → límite de ~490 GB

### Modo simplex (sin handshake SYN)

`--skip-syn` (emisor y receptor) omite el handshake SESSION_OPEN/SYN-ACK: el emisor transmite directamente y el receptor entra en espera de FILE_META. Útil en operación táctica cuando el receptor ya está escuchando. El handshake FILE_META→META-ACK (BUG-31) **se mantiene en ambos modos**. **Riesgo:** no hay arbitraje de canal — colisiones multi-emisor no se detectan.

### Turnaround half-duplex (falla Windows→Ubuntu)

Cada nodo tiene un solo radio half-duplex y ejecuta un comando host↔Pico a la vez. Después de transmitir, el emisor solo escucha cuando su host vuelve a armar el RX: 13,6 ms medidos en Linux (`tools/host_latency.py`). El ACK del receptor sale unos 27 ms después de recibir la trama. Un host emisor más lento que eso queda sordo justo cuando llega **cada** ACK: falla como emisor y recibe sin problemas. Eso explica que Ubuntu→Windows funcione y Windows→Ubuntu no, y que la falla siga al host al intercambiar los nodos. Hay tres defensas:

1. **Puerto serie:** reasignar `ser.timeout` reconfiguraba el puerto en cada lectura. En Windows eso es un `SetCommState` completo, que se reenvía al Pico por USB. Ahora el timeout se fija una sola vez.
2. **Guarda de respuesta** (`ARQ_REPLY_GUARD_MS` = 20 ms, `receive --reply-guard-ms`): el receptor espera ese tiempo, contado desde que oyó la trama, antes de responder. Con la guarda se tolera un turnaround del emisor de hasta ~48 ms; sin ella, el enlace muere desde ~28 ms. Cuesta ~10 % de throughput entre dos hosts Linux.
3. **El listener de ACK no acapara el radio:** no escucha si no hay nada en vuelo, y si el emisor tiene la siguiente trama lista, escucha como máximo `min(2·SRTT, 0,5 s)`. Antes podía ganarle el radio al emisor y quedarse una ventana completa de 2·ack_timeout (4 s al inicio) sin nada que oír. Ese era el patrón «rápido unas 8 tramas (~1,1 KB), luego se detiene».

Todo esto se reproduce con `create_loopback_pair(half_duplex=True, pico_timing=(PicoTiming(), PicoTiming()))`, una loopback fiel a los tiempos medidos. En esa simulación, 8 KB con el emisor llegando tarde al radio pasaron de 0,99 kbps (20 detenciones, 29 retransmisiones) a 5,8 kbps (0 y 0). **Falta validarlo en hardware con el nodo Windows.**

---

## 🔄 FLUJO COMPLETO DE TRANSMISIÓN

### Pipeline TX (14 pasos)

```
1. Operador selecciona archivo
2. Sistema valida tamaño ≤ 7.5 MB    ──→ si excede: RECHAZO
3. Cálculo SHA-256 del original (se hace ANTES de comprimir: main.py hashea primero y comprime después)
4. Compresión LZ4 del archivo
5. Construcción de FileMetadata JSON
6. Apertura de sesión: SYN → SYN-ACK ──→ si timeout: se continúa en simplex
   (warning visible; no es un error fatal)
7. FILE_META → META-ACK              ──→ hasta 5 reintentos; agotados: TransportError (BUG-31)
8. Fragmentación en chunks ≤ 162 bytes
9. Para cada fragmento:
   a. CRC-16 sobre los bytes de información (dentro del bloque FEC)
   b. Codificación RS(240,178)
   c. Interleaving (depth=16)
   d. Envelope [SOH][len] + transmisión vía CC1101
      (el firmware antepone el byte de longitud y hace streaming de la FIFO, BUG-37)
10. Espera ACK/NACK (timeout adaptativo)
11. Si NACK o timeout: retransmitir    ──→ máx 5 reintentos
12. FILE_END al completar todos los fragmentos ──→ retransmisión hasta FILE_ACK (máx 5, BUG-22)
13. FILE_ACK se envía **después** de que el SHA-256 coincida (BUG-38) — la verificación
    si el hash falla el archivo se descarta y el TX no registra éxito
14. Registro en SQLite (sessions, transfer_logs, metrics)
```

### Pipeline RX (pasos inversos)

```
0. Espera SESSION_OPEN (SYN) → SYN-ACK     (omitido con --skip-syn)
0b. Espera FILE_META → validación de esquema → META-ACK (BUG-31)
    (los duplicados de META durante la fase de datos se re-responden con META-ACK)
1. Recepción de paquete físico vía CC1101 (firmware: streaming de la FIFO RX;
   CRC-16 hardware — fallas de CRC/overflow/truncamiento se reportan como
   pérdida de trama, no como error fatal)
2. Lectura de envelope [SOH][len]
3. Deinterleaving (depth=16)
4. Decodificación RS (síndromes → Berlekamp-Massey → Chien + Forney)
                                     ──→ si irreparable: trama perdida (ARQ retransmite)
5. Verificación CRC-16-CCITT del bloque reparado
                                     ──→ si falla: trama perdida (ARQ retransmite)
6. Envío ACK (block-ACK cada 16 tramas; re-ACK si la trama es duplicada)
7. Almacenamiento en staging a disco (`.part` + mapa de chunks, por offset de nº secuencia; RAM O(64 KiB) — el buffer en memoria está acotado por la ventana)
8. FILE_END (o buffer contiguo completo, BUG-22) → FILE_ACK diferido hasta SHA-256
9. Reensamblaje de fragmentos (stream desde el `.part`)
10. Descompresión LZ4 (en streaming, con RAM O(64 KiB))
11. Cálculo y verificación SHA-256 (igualdad exacta de 256 bits)
                                      ──→ si mismatch: archivo descartado (log «Error 0x05»;
                                          la sesión RX queda failed y FILE_ACK se retiene — BUG-38)
11b. Verificación HMAC-SHA256/64 (opcional: sólo si hay clave efectiva y tag `m`;
     configuración desalineada → aviso al operador, nunca silencioso)
12. Registro en SQLite
```

---

## 🗄️ BASE DE DATOS Y PERSISTENCIA

### Motor: SQLite 3 (modo WAL)

Tres tablas para trazabilidad completa de cada transferencia:

#### Tabla `sessions`

| Columna | Tipo | Descripción |
|---|---|---|
| session_id | TEXT PK | Aleatorio de 64 bits (16 hex, `SESSION_ID_BYTES`) |
| peer_address | TEXT | Dirección del nodo par |
| started_at | REAL | Timestamp de inicio |
| ended_at | REAL | Timestamp de cierre (NULL mientras la sesión está abierta) |
| file_name | TEXT | Nombre del archivo |
| file_size | INTEGER | Tamaño en bytes |
| file_hash | TEXT | SHA-256 del original |
| status | TEXT | Valores reales: `open` (creación), `transferring`, `completed`, `failed` (no hay estado de cancelación) |

#### Tabla `transfer_logs`

| Columna | Tipo | Descripción |
|---|---|---|
| log_id | INTEGER PK | Auto-incremental |
| session_id | TEXT FK | Referencia a sessions |
| frame_seq | INTEGER | Número de secuencia |
| frame_type | TEXT | Tipo de frame (nombre del FrameType, p. ej. "DATA") |
| direction | TEXT | TX o RX |
| timestamp | REAL | Timestamp del evento |
| notes | TEXT | Notas adicionales |

#### Tabla `metrics`

| Columna | Tipo | Descripción |
|---|---|---|
| session_id | TEXT PK | ID de sesión |
| frames_sent | INTEGER | Total frames enviados |
| frames_acked | INTEGER | Frames confirmados |
| frames_retransmitted | INTEGER | Frames retransmitidos |
| nacks_sent | INTEGER | Gap-NACKs emitidos por este nodo (RX) |
| nacks_received | INTEGER | Gap-NACKs recibidos y atendidos (TX) |
| frames_foreign_dropped | INTEGER | Tramas de otra sesión descartadas |
| bytes_sent | INTEGER | Total bytes transmitidos |
| bytes_payload | INTEGER | Bytes útiles (payload) |
| start_time | REAL | Timestamp inicio |
| end_time | REAL | Timestamp fin |
| fer | REAL | Frame Error Rate |
| pdr | REAL | Packet Delivery Ratio |
| throughput_bps | REAL | Throughput en bps |
| latency_ms | REAL | Latencia total en ms |
| rx_quality_frames | INTEGER | Tramas con telemetría de radio (0 = sin datos, loopback/firmware viejo) |
| lqi_avg | REAL | LQI medio (0..127, menor = mejor) |
| lqi_max | INTEGER | LQI peor trama de la transferencia |
| rssi_avg_dbm | REAL | RSSI medio en dBm |
| foff_avg_hz | REAL | Offset de portadora medio (FREQEST × 1587 Hz) |

---

## ⚖️ MARCO NORMATIVO

PTAC opera bajo la legislación chilena de telecomunicaciones:

| Norma | Relevancia para PTAC |
|---|---|
| **Ley 18.168** — Ley General de Telecomunicaciones | Marco general. El **Art. 36° es sancionatorio** (amonestación / multa / caducidad), **no** la prohibición de cifrado. |
| **Decreto Supremo 523/2006** — Reglamento de Radioaficionados | Prohíbe transitar **codificado para ocultar el significado** entre estaciones de aficionados. Aplica en modo amateur/campo, no automáticamente al laboratorio SRD. |
| **Resolución Exenta 1985/2017** — Equipos de Alcance Reducido | Régimen de **laboratorio**: 0 dBm / 1 mW, 430–440 y/o 433,05–434,79 MHz, ≤10 mW, sin licencia. |

### Paradigma de "Autenticidad sin Ocultamiento"

Postura de **campo / radioaficionado** (DS 523/2006). En **laboratorio** PTAC opera como SRD (RE 1985/2017); el ban amateur **no se activa automáticamente**. Igual se mantiene el diseño en claro:

- ✅ Payload en **texto plano** (legible por cualquier receptor en la frecuencia)
- ✅ **SHA-256** para verificar integridad (no oculta el contenido, solo lo verifica)
- ✅ **HMAC-SHA256/64 opcional** para autenticar al emisor (no cifra)
- ✅ **CRC-16** para detección de corrupción (no es cifrado)
- ❌ Sin AES, ChaCha20 ni ningún cifrado de capa de aplicación

---

## 📊 MÉTRICAS Y RENDIMIENTO

### Throughput efectivo

| Métrica | Valor |
|---|---|
| Raw bitrate (aire) | 250 kbps |
| Eficiencia de enlace (162 B payload / 243 B por cable) | 66.7% |
| UART actual | **Binario @ 921600** (firmware 0.7.0); ya no hay overhead hex ASCII |
| Throughput lab RF (2026-10-26) | **35–38 kbps de payload** en aire (90,7–90,7–98,6 kbps efectivos con LZ4 2,6×; FER 1,2–1,4 %, PDR 98,5–98,7 %; SHA-256 OK) |
| Throughput lab RF (2026-09-23, histórico) | **≈14–15 kbps** — transferencias aire con SHA-256 OK (20 KB ≈14,4; 200 KB ≈14,9), ACK por trama |
| Throughput hex@115200 (histórico) | **~20-25 kbps** — estimación **obsoleta**; reemplazada por medición lab |
| Throughput efectivo estimado (canal degradado) | **~10-20 kbps** (estimación) |

> El UART ya no es el cuello (firmware **0.7.0** binario @ 921600). El techo teórico de aire es ~167 kbps de payload (66,7 % de 250 kbps). Medido en laboratorio: **35–38 kbps de payload** el 2026-10-26 (2044 chunks de 162 B en 71,08 s, FER 1,40 %, PDR 98,6 %; 57,9 kbps de aire bruto = 23 % del canal) y 14–15 kbps el 2026-09-23 con ACK por trama. Las cifras ~20–25 kbps **preciaban hex @ 115200** y están obsoletas. **Ojo con la métrica:** `throughput_bps` divide bytes del archivo original por el tiempo, así que incluye la ganancia de LZ4 (2,6× en ese HTML: 90,7–90,7–98,6 kbps efectivos); para comparar enlaces se cita el payload. Campañas sistemáticas de FER/PDR/alcance siguen abiertas.

### Tiempo estimado de transmisión

| Tamaño de archivo | LZ4 (30%) | Tiempo estimado @ ≈35–38 kbps de payload (ritmo lab medido 2026-10-26; estimación) |
|---|---|---|
| 500 KB | 350 KB | ~1.3 minutos |
| 1 MB | 700 KB | ~2.5 minutos |
| 2 MB | 1.4 MB | ~5 minutos |
| 5 MB | 3.5 MB | ~12.5 minutos |
| 7.5 MB | 5.25 MB | ~18.8 minutos |

### Comparativa de throughput

| Tecnología | Throughput efectivo | PTAC es... |
|---|---|---|
| LoRa (SF12) | ~300 bps (sí puede enviar archivos, muy lento) | ~124× más rápido (vs 35–38 kbps de payload medidos en lab) |
| LoRa (SF7) | **~5.5 kbps** (LoRa **sí** envía archivos a SF7) | ~6.8× más rápido (misma base medida) |
| Meshtastic | ~1-3 kbps | **~12–37× más rápido** (misma base medida) |

### Métricas de calidad objetivo

| Métrica | Laboratorio | Campo |
|---|---|---|
| Integridad (SHA-256) | **100% match o archivo descartado** | N/A esta entrega (campo = futuro) |
| Packet Delivery Ratio (PDR) | ≥ 98% | ≥ 95% |
| Frame Error Rate (FER) | ≤ 2% | ≤ 5% |
| Corrección RS exitosa | 100% (≤31 errores) | ≥ 95% |

### Ganancia de codificación RS (estimación teórica, sin medición)

Sobre el papel, el código RS(240,178) puede aportar del orden de **~6 dB** de ganancia de codificación (valor típico teórico para t=31 a BER moderada). **No hay medición de esta ganancia en PTAC**, por lo que las cifras siguientes son proyecciones teóricas, no capacidades demostradas:
- Operar con ~4× menos potencia de transmisión (**estimación**), **o**
- Aumentar el alcance en ~2× (en espacio libre, ~6 dB por duplicación de distancia; **estimación**), **o**
- Tolerar mayor interferencia manteniendo la misma BER (cualitativo)

Lo medido en laboratorio es el comportamiento del pipeline completo (FER simulada y throughput de 35–38 kbps de payload en aire, 2026-10-26); las campañas FER/PDR que permitirían cuantificar la ganancia real siguen abiertas.

---

## 🗓️ METODOLOGÍA Y CRONOGRAMA

### Metodología híbrida: Scrum + Modelo V

| Marco | Propósito |
|---|---|
| **Scrum** | Gestión de sprints, entregas incrementales, adaptación |
| **Modelo V** | Verificación y validación de cada capa antes de integrar |

Cada capa del protocolo se desarrolla, prueba unitariamente y valida **antes** de integrarse con la capa superior, siguiendo el modelo V.

### Cronograma (Abril – Noviembre 2026)

| Sprint | Período | Duración | Entregable |
|---|---|---|---|
| **Sprint 0** | Abril (Sem 1-2) | 2 sem | Documentación, diseño detallado, preparación entorno |
| **Sprint 1** | Abril (Sem 3-5) | 3 sem | Simulación Python del protocolo (RS, CRC, fragmentación, LoopbackRadio) |
| **Sprint 2** | Mayo (Sem 6-8) | 3 sem | Firmware Pi Pico para CC1101, driver SPI, frames físicos |
| **Sprint 3** | Mayo-Jun (Sem 9-11) | 3 sem | Integración end-to-end Pi Zero 2W ↔ Pi Pico, primeras transferencias |
| **Sprint 4** | Junio (Sem 12-14) | 3 sem | Validación formal (FER, PDR, throughput, latencia) |
| **Sprint 5** | Ago–Nov/Dic 2026 | — | Validación lab ≤100 m, escritura final, **entrega Nov/Dic 2026** |

**Buffer:** 2 semanas distribuidas para absorber imprevistos de hardware.

### Herramientas de desarrollo

| Herramienta | Categoría | Propósito |
|---|---|---|
| Python 3.x | Lenguaje principal | Stack PTAC en Pi Zero 2W |
| MicroPython | Firmware | Control del CC1101 en RP2040 |
| VS Code | Editor | Entorno multi-lenguaje con extensiones |
| Git + Gitea | Control de versiones | Repositorio local offline |
| draw.io / PlantUML / Mermaid | Modelado UML | Diagramas de arquitectura |
| Pytest | Testing | Pruebas unitarias e integración |
| RTL-SDR | Instrumentación | Inspección de espectro RF |
| Sigrok PulseView | Analizador lógico | Verificación SPI y tramas RF |
| SQLite | Base de datos | Persistencia embebida |

---

## ⚠️ RIESGOS Y MITIGACIONES

| ID | Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|---|
| R1 | Límite de 7.5 MB insuficiente para planos de alta resolución | Media | Alto | Extender secuencia a 4 bytes en v2.0. En v1.0, dividir archivos en múltiples transferencias |
| R2 | Exposición de datos sensibles por falta de cifrado (restricción legal) | Alta | Medio | HMAC-SHA256/64 **opcional** con PSK efectiva (hoy: `--hmac-key` o `hmac_key` en YAML; obligatorio en todos los modos sólo en v2.0). Documentar restricción legal en manual de operador |
| R3 | Colisiones si múltiples nodos transmiten simultáneamente (TDD sin coordinación) | Media | Alto | Implementar LBT (Listen Before Talk) usando RSSI del CC1101. Evaluar CSMA/CA en v2.0 |
| R4 | Firmware RP2040 como punto único de fallo | Baja | Alto | Sin mitigación implementada hoy (no hay watchdog ni heartbeat en el firmware 0.7.0); watchdog y keepalive UART quedan como trabajo futuro |
| R5 | Licencia de radioaficionado (Aspirant CD3ILE) requerida legalmente | Media | Crítico | Documentar en guía de despliegue. Explorar migración a 868 MHz (sin licencia en Chile) en v2.0 |

### Áreas sin riesgo (Non-Risks)

- **NR1 — Modularidad:** Las 4 capas son módulos independientes (desacoplados por convención de imports) y la ABC `CC1101RadioBase` permite sustituir el radio por loopback: testing aislado por capa. La suite `tests/` (308 tests) lo confirma.
- **NR2 — Componentes COTS:** Raspberry Pi, RP2040 y CC1101 tienen documentación extensa, comunidades activas y cadenas de suministro estables.
- **NR3 — Defensa en profundidad:** CRC-16 (in-FEC) → RS(240,178) → CRC HW del CC1101 (opcional en radio) → SHA-256 end-to-end. Incluso si un mecanismo falla, los demás protegen.

---

## 🧪 PLAN DE PRUEBAS (4 NIVELES)

| Nivel | Tipo | Qué prueba | Herramienta |
|---|---|---|---|
| **Nivel 1** | Unitarias | CRC-16, RS(240,178), Interleaving, LZ4, SHA-256, ARQ, SessionManager | Pytest |
| **Nivel 2** | Integración | Pipeline de enlace completo, ARQ Selective-Repeat, FileTransfer pipeline | Pytest |
| **Nivel 3** | End-to-End | Transmisión completa con LoopbackRadio, inyección de errores, verificación SHA-256, métricas SQLite | test_e2e.py |
| **Nivel 4** | Campo (futuro) | Transmisión con hardware real, medición de alcance, inspección RTL-SDR, interferencia ISM | RTL-SDR, analizador lógico |

### Smoke Test (10 puntos)

Validación rápida de salud del stack. **No es un script ejecutable aparte**: los 10 puntos están cubiertos como tests pytest dentro de `tests/test_ptac.py` (junto al resto de la suite):
1. Config — constantes y enumeraciones
2. CRC-16 — cálculo y verificación
3. Reed-Solomon — codificación/decodificación
4. Interleaving — interleave/deinterleave
5. Link framing — pipeline TX/RX completo
6. ARQ frames — serialización/deserialización
7. Flow control — fragmentación/reensamblaje
8. Session management — CRUD SQLite
9. LZ4 + SHA-256 — compresión + integridad
10. LoopbackRadio — transmisión simulada

### Semántica del canal simulado (LoopbackRadio)

Qué modela exactamente cada parámetro del harness de pruebas (BUG-25 —
para no sobreestimar la robustez validada en software):

| Parámetro | Modelo | Qué NO es |
|---|---|---|
| `ber` | **BER real**: cada bit recibido se invierte con probabilidad `ber`. Supervivencia de paquete = `(1-ber)^(8·bytes)`. BER 1 % destruye ~100 % de paquetes de 243 B | — |
| `error_rate` | **Tasa de corrupción por paquete**: con probabilidad `error_rate` se corrompe *un solo byte* (o una ráfaga) del paquete. `error_rate=0.01` equivale a BER ≈ 5×10⁻⁶, no a BER 1 % | No es BER |
| `burst_error_len` | Largo de ráfaga contigua corrompida cuando `error_rate` dispara | No modela desvanecimiento |
| `latency_ms` | Retardo de propagación unidireccional fijo | No modela jitter |
| `half_duplex` | Medio compartido (`SharedMedium`): cada TX ocupa el canal por su tiempo de aire real (`bytes·8 / 250 kbps`); TX solapadas **colisionan y ambas se pierden**; un nodo nunca se escucha a sí mismo | Modo por defecto (colas/TCP) es full-duplex: DATA y ACKs *nunca* colisionan |

**Advertencia:** en el modo por defecto (full-duplex), las colisiones
TX/ACK y el escenario multi-nodo (2 TX + 2 RX en la misma frecuencia) son
invisibles. Las afirmaciones de robustez multi-nodo deben validarse con
`--half-duplex` o en hardware.

---

## 🔮 LIMITACIONES Y TRABAJO FUTURO

### Limitaciones conocidas (v1.0)

| Limitación | Impacto |
|---|---|
| Topología solo P2P (2 nodos) | Sin redes mesh ni múltiples saltos |
| Semi-dúplex TDD | Sin transmisión bidireccional simultánea |
| ~7.5 MB máximo por archivo | Archivos grandes requieren múltiples transferencias |
| Reanudación tras caída del enlace | Una transferencia interrumpida se reanuda desde el último chunk (`.part` + mapa de chunks, card #73); una caída permanente exige un nuevo intento de envío |
| Sin cifrado (restricción legal) | El contenido es visible para cualquier radio en la frecuencia |
| Requiere licencia de radioaficionado | Barrera de entrada legal en Chile |
| Canal único fijo | Sin frequency hopping ni selección dinámica de canal |
| Interleaving intra-codeword (BUG-39) | Sin protección real contra ráfagas largas hoy; requiere interleaving multi-codeword (v2.0) |
| FILE_ACK vs SHA-256 (BUG-38) | **Corregido en el path de aplicación:** FILE_ACK se envía solo si el hash coincide; si no, el archivo se descarta y el TX no registra éxito. El ARQ unitario (`defer_file_ack=False`) sigue ACKeando a nivel transporte. |
| Timeout del RX (BUG-36) | **Corregido:** `--timeout` acota la sesión completa (handshake + fase de datos). El presupuesto de no-progreso de la fase DATA se deriva del deadline restante al recibirse el FILE_META (antes: 500 s fijos aunque se configurara `--timeout 300`). |
| Throughput lab | **35–38 kbps de payload** (bitácora 2026-10-26; 90,7–90,7–98,6 kbps efectivos con LZ4 2,6×). Histórico 14–15 kbps (2026-09-23). Hex ~20–25 kbps obsoleto. Cuello: aire/TDD. |
| Alcance de esta entrega | **Lab ≤100 m a 0 dBm.** Varios km LOS y radio SENAPRED de campo son trabajo futuro. |

### Trabajo futuro

- **Hecho (v0.6):** Interfaz gráfica (Tkinter, `ptac/gui.py`) y TUI (`ptac/tui.py`) para operadores — ya implementadas, con progreso en vivo
- **v1.5:** LBT (Listen Before Talk) para evitar colisiones
- **v2.0:** Secuencia de 4 bytes → límite de ~490 GB por archivo
- **v2.0:** HMAC-SHA256/64 obligatorio en todos los modos
- **v2.0:** Topología mesh de 2-3 saltos (store-and-forward)
- **v2.0:** Frequency hopping para robustez ante interferencia
- **v2.0:** Migración a banda 868 MHz (sin requisito de licencia en Chile)
- **v2.0:** FEC convolucional por hardware del CC1101 como capa adicional
- **v2.0:** Interleaving multi-codeword para protección real contra ráfagas (BUG-39) — **análisis de viabilidad D=4 documentado** en [`docs/protocol/future_multicodeword_interleaving.md`](docs/protocol/future_multicodeword_interleaving.md): barato en CPU/RAM, pero con modo de falla adverso ante fading severo (1 paquete perdido corrompe los 4 codewords del bloque); diferido hasta medir el perfil de error del canal
- **Hecho (firmware 0.7.0):** UART binario @ 921600 (sin hex). Lab RF midió 35–38 kbps de payload (2026-10-26; 14–15 kbps el 2026-09-23); quedan campañas FER/PDR/alcance
- **Futuro:** Soporte para broadcast (1 TX → múltiples RX simultáneos)
- **Futuro:** Compresión con pérdida controlada para imágenes
- **Futuro:** Modo "batería baja" con reducción de potencia y velocidad

---

## 📁 ESTRUCTURA DEL PROYECTO

El repositorio del proyecto contiene el stack Python (`ptac/`), el firmware (`firmware/`), el punto de entrada CLI (`main.py`), las pruebas (`tests/`), herramientas (`tools/`) y la documentación (`docs/`):

### `ptac/` — Stack Python en Pi Zero 2W

El protocolo de 4 capas implementado como librerías independientes. Contiene los módulos de configuración, capa física (radio), capa de enlace (Reed-Solomon, CRC, interleaving), capa de transporte (ARQ, control de flujo), capa de aplicación (LZ4, SHA-256, metadatos) y persistencia (SQLite).

### `firmware/` — Firmware RP2040 en MicroPython

Código de bajo nivel que se ejecuta en el Raspberry Pi Pico (MicroPython, **0.7.0**). Controla el CC1101 vía SPI a 8 MHz —incluido el streaming de las FIFOs de 64 B para paquetes de hasta 255 B (BUG-37)— y expone un protocolo UART **binario a 921600 8N1**. Incluye el driver SPI completo del CC1101 y el punto de entrada con el protocolo de comandos (0x01–0x0E más CMD_RX = 0x13).

### `tests/` — Pruebas automatizadas

Pruebas unitarias, de integración y end-to-end usando Pytest (308 tests en `tests/test_ptac.py`, `test_firmware_framing.py`, `test_firmware_streaming.py`, `test_gui.py`, `test_rx_quality.py`, `test_telemetry.py`, `test_ui_progress.py`; la suite E2E de 9 escenarios es `tests/test_e2e.py`).

### `main.py` — CLI y front-ends

Punto de entrada con **7 subcomandos** (`send`, `identify`, `receive`, `status`, `config`, `test`, `info`) y ~50 flags de línea de comandos (incluye `--skip-syn`, `--hmac-key`, `--no-size-limit`, `--reply-guard-ms`, `--half-duplex`, telemetría…). Sin subcomandos lanza la **GUI** (Tkinter, `ptac/gui.py`) y con `--tui` la **TUI** (`ptac/tui.py`); ambas ya están implementadas. `identify` envía identificación en **Morse/CW** (CMD_MORSE = 0x0A en el firmware) y `send --identify` la antepone a la transferencia.

### `tools/` y telemetría

`ptac/app/telemetry.py` escribe telemetría en vivo en **JSONL** (`ptac_telemetry.jsonl`, muestras cada `--telemetry-interval-ms`, defecto 250 ms) y `tools/telemetry_analyze.py` la analiza (informe HTML/CSV). También hay utilidades de laboratorio: `fer_byte_errors.py` (simulación FER del pipeline de enlace), `freq_calibrate.py`, `rf_probe.py`, `host_latency.py`, `gdo_wiring_probe.py`.

### `docs/` — Documentación técnica de ingeniería

Estructura modular y estandarizada de especificaciones técnicas:

| Directorio / Documento | Contenido |
|---|---|
| [`docs/README.md`](docs/README.md) | Centro de documentación e índice maestro. |
| [`docs/architecture/`](docs/architecture/) | Arquitectura de 4 capas, Vistas 4+1 de Kruchten, evaluación ATAM y diagramas vectoriales. |
| [`docs/protocol/`](docs/protocol/) | Especificaciones detalladas de Capa Física, Enlace (RS/CRC/Interleaving), Transporte (ARQ) y Aplicación (LZ4/SHA-256). |
| [`docs/hardware/`](docs/hardware/) | Lista de materiales (BOM < $60 USD), esquemáticos de conexión SPI/UART y guía de firmware RP2040. |
| [`docs/engineering/`](docs/engineering/) | Marco normativo chileno (Ley 18.168 Art. 36 = sanciones; DS 523 = ban amateur; RE 1985 = lab SRD), pruebas y benchmarks. |
| [`docs/references.md`](docs/references.md) | Bibliografía académica completa y fuentes normativas en formato APA 7ª Edición. |
| [`docs/assets/`](docs/assets/) | Presentaciones técnicas (PPTX/PDF) y recursos visuales. |

---

## 📚 REFERENCIAS PRINCIPALES

### Normativa chilena
- Ley N° 18.168 — Ley General de Telecomunicaciones (1982)
- Decreto N° 523/2006 — Reglamento del Servicio de Radioaficionados (SUBTEL)
- Resolución Exenta N° 1985/2017 — Equipos de Alcance Reducido (SUBTEL)

### Datasheets técnicos
- Texas Instruments — CC1101 Low-Power Sub-1 GHz RF Transceiver (SWRS061H)
- Raspberry Pi Foundation — RP2040 Datasheet

### Algoritmos y protocolos
- Lin & Costello — Error Control Coding (2nd ed., 2004) — fundamentos de Reed-Solomon
- RFC 2104 — HMAC: Keyed-Hashing for Message Authentication
- FIPS PUB 180-4 — Secure Hash Standard (SHA-256)
- NASA/CCSDS 131.0-B-3 — TM Synchronization and Channel Coding (Reed-Solomon)
- AX.25 Link Access Protocol for Amateur Packet Radio (v2.2)
- APRS Protocol Specification (Bob Bruninga, WB4APR)

### Bibliotecas de referencia
- radiolib — C++ library for wireless modules (CC1101 support)
- reedsolo — Reed-Solomon FEC en Python (pip)
- lz4 — Bindings Python para compresión LZ4 (pip)

---

## 🧭 GLOSARIO

| Término | Definición |
|---|---|
| **ACK** | Acknowledgment — confirmación de recepción |
| **ARQ** | Automatic Repeat Request — solicitud automática de retransmisión |
| **BER** | Bit Error Rate — tasa de error de bits |
| **CC1101** | Transceptor RF sub-GHz de Texas Instruments |
| **CRC** | Cyclic Redundancy Check — verificación de integridad por redundancia cíclica |
| **EWMA** | Exponentially Weighted Moving Average — media móvil con peso exponencial |
| **FEC** | Forward Error Correction — corrección de errores hacia adelante |
| **FER** | Frame Error Rate — tasa de error de tramas |
| **GFSK** | Gaussian Frequency Shift Keying — modulación por desplazamiento de frecuencia gaussiano |
| **HMAC** | Hash-based Message Authentication Code — código de autenticación basado en hash |
| **ISM** | Industrial, Scientific and Medical — banda de frecuencia de uso libre |
| **LBT** | Listen Before Talk — escuchar antes de transmitir |
| **LOS** | Line of Sight — línea de vista |
| **LZ4** | Algoritmo de compresión sin pérdida de alta velocidad |
| **NACK** | Negative Acknowledgment — confirmación negativa (solicita retransmisión) |
| **P2P** | Peer-to-Peer — comunicación directa entre pares sin infraestructura central |
| **PDR** | Packet Delivery Ratio — tasa de entrega de paquetes |
| **RS** | Reed-Solomon — código corrector de errores |
| **SHA-256** | Secure Hash Algorithm de 256 bits |
| **SPI** | Serial Peripheral Interface — bus de comunicación serial |
| **SUBTEL** | Subsecretaría de Telecomunicaciones de Chile |
| **SYN** | Synchronization — paquete de inicio de sesión |
| **TDD** | Time Division Duplex — dúplex por división de tiempo |
| **UART** | Universal Asynchronous Receiver-Transmitter |

---

## 📌 CÓDIGOS DE ERROR

Los valores existen únicamente como el enum **`ErrorCode`** de `ptac/config.py` (definición de especificación): **nunca se transmiten por radio ni se lanzan como excepciones**. Las cadenas «Error 0x0X» que aparecen en los logs son texto de log, no códigos por cable.

| Código | Miembro del enum | Descripción (especificación) |
|---|---|---|
| 0x00 | SUCCESS | Éxito |
| 0x02 | TIMEOUT_END_ACK | Timeout END-ACK |
| 0x03 | MAX_RETRANSMISSIONS | Máximo de retransmisiones alcanzado |
| 0x05 | SHA256_MISMATCH | SHA-256 no coincide (aparece como cadena de log; el archivo se descarta) |
| 0x06 | HMAC_INVALID | HMAC inválido (aparece como cadena de log; el archivo se descarta) |
| 0xFF | UNKNOWN | Error desconocido |

El enum define además cuatro miembros sin uso real (`TIMEOUT_SYN_ACK`, `RS_IRREPARABLE`, `SESSION_ABORTED`, `BUFFER_FULL`): no se emiten ni se procesan, y `BUFFER_FULL` jamás se lanza. Una trama Reed-Solomon irreparable se trata como **pérdida de trama** (la recuperan el RTO o el gap-NACK), nunca como un «NACK irreparable».

---

> **Este documento está diseñado para ser la fuente única de verdad sobre PTAC para cualquier IA que asista en el desarrollo de esta tesis.**
>
> *"Building a thesis in public, one validated piece at a time."*
