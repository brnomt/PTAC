# 🎯 PTAC — Protocolo de Transmisión de Archivos Críticos

> **Documento de Referencia para IA — Visión Completa del Proyecto**
>
> Autor: Bruno Moraga Torres  
> Carrera: Ingeniería en Computación e Informática — UNAB  
> Asignaturas: Ingeniería de Software II · Portafolio de Proyecto  
> Fecha: Mayo 2026  
> Entrega final: Octubre 2026

---

## 📌 RESUMEN EJECUTIVO

**PTAC** (Protocolo de Transmisión de Archivos Críticos) es un sistema embebido de radiofrecuencia diseñado para permitir la transmisión **íntegra, descentralizada y transparente** de archivos binarios críticos entre equipos de primera respuesta durante catástrofes naturales, cuando las infraestructuras de telecomunicaciones convencionales han colapsado (zonas de "silencio digital").

El sistema opera en la banda ISM de **433.95 MHz** usando modulación **2-GFSK a 250 kbps**, con un stack de **4 capas** propietarias que priorizan integridad y robustez sobre velocidad. Cada nodo cuesta menos de **USD 50** en componentes y emplea hardware de código abierto ampliamente disponible.

**Frase que resume el proyecto:** *"Autenticidad sin Ocultamiento"* — la información viaja en texto plano (cumpliendo la Ley 18.168 chilena), pero es verificable bit a bit mediante hash criptográfico SHA-256.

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
| LoRaWAN (~300 bps) | ✅ | ❌ (muy lento) | Bajo |
| Meshtastic | ✅ | ❌ (solo texto corto) | Bajo |
| **PTAC** | ✅ | ✅ (~150-250 kbps) | **< USD 50/nodo** |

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

PTAC sacrifica velocidad a cambio de garantizar que cada archivo llegue **idéntico bit a bit** al original. En emergencias, un plano estructural corrupto puede costar vidas.

### ¿Qué hace PTAC?

1. **Comprime** el archivo con LZ4 (~30-50% de reducción)
2. **Calcula** el hash SHA-256 del archivo original
3. **Fragmenta** los datos comprimidos en chunks de ≤138 bytes (payload ARQ)
4. **Codifica** cada chunk con Reed-Solomon RS(240,178) — corrige hasta 31 bytes erróneos
5. **Aplica interleaving** (profundidad 16) para dispersar errores en ráfaga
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
| **Transparencia** | Cumplimiento estricto de Ley 18.168 chilena |
| **Bajo costo** | < USD 50/nodo, hardware open-source, Python y MicroPython |
| **Modularidad** | 4 capas independientes con interfaces bien definidas |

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
│  ┌──────────────────┐     UART 115200 bps    │
│  │ Raspberry Pi      │◄─────────────────────►│
│  │ Zero 2W           │                       │
│  │ (Python 3.x)      │     ┌──────────────┐  │
│  └──────────────────┘     │ Raspberry Pi  │  │
│                           │ Pico (RP2040) │  │
│                           └──────┬───────┘  │
│                                  │ SPI ≤4 MHz│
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
| Pi Zero 2W ↔ RP2040 | UART | 115200 bps | Bidireccional |
| RP2040 ↔ CC1101 | SPI | ≤4 MHz | Bidireccional |
| CC1101 ↔ Aire | RF 2-GFSK | 250 kbps | Semi-dúplex TDD |
| PC Diagnóstico ↔ Nodo | UART via USB | 115200 bps | Bidireccional |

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
│  Selective-Repeat ARQ · Ventana deslizante (8) · Sesiones   │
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

### Interfaces entre capas

| Interfaz | Operaciones | Capa proveedora | Capa consumidora |
|---|---|---|---|
| IPhysicalLayer | configure(), transmit(), receive() | Física | Transporte |
| ILinkLayer | encodeFrame(), decodeFrame(), applyFEC() | Enlace | Transporte, Física |
| ITransportLayer | fragment(), reassemble(), sendACK() | Transporte | Aplicación |
| IApplicationLayer | compress(), decompress(), calculateHash() | Aplicación | Orquestador |
| IPTACService | sendFile(), receiveFile(), getStatus() | Orquestador | Operador |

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
| **Modulación** | 2-GFSK | 2 bits por símbolo (vs 1 bit en 2-GFSK) |
| **Deviation** | ±158 kHz | Optimizado para 250 kbps en 2-GFSK |
| **Raw bitrate** | 250 kbps | Máximo práctico para CC1101 en 2-GFSK |
| **Ancho de canal** | 200 kHz | Canalización estándar |
| **Potencia TX** | 0 dBm (lab) | Modo laboratorio, licencia Aspirant CD3ILE |
| **Sync Word** | 0xD391 | 16 bits, robusta contra falsos positivos |
| **CRC hardware** | CRC-16 | Verificación automática en el CC1101 |
| **Modo paquete** | Fixed packet length (255 bytes) | Simplifica framing |
| **Alcance estimado** | Varios km (línea de vista — LOS) | Depende de terreno y antena |

### Justificación de CC1101 vs alternativas

| Transceptor | Ventaja | ¿Por qué no? |
|---|---|---|
| CC1101 | Económico, bien documentado, 2-GFSK nativo | — (seleccionado) |
| SX1276 (LoRa) | Largo alcance | Solo ~300 bps en modo LoRa; modos FSK limitados |
| Si4463 | Alta potencia (+20 dBm) | Más caro, documentación más escasa |

### Canalización

Canales de 200 kHz dentro de la banda 430-440 MHz. PTAC usa un solo canal fijo operado en semi-dúplex TDD.

### Estructura del paquete físico (hardware)

```
┌──────────┬──────────┬──────────┬──────────┬──────────┬──────────┐
│ Preamble │ Sync Word│ Length   │ Address  │ Payload  │ CRC-16   │
│ (4-24 B) │ (2 B)    │ (1 B)    │ (1 B)    │ (≤255 B) │ (2 B)    │
└──────────┴──────────┴──────────┴──────────┴──────────┴──────────┘
```

### MCU RP2040

El RP2040 actúa como **SPI Master** para el CC1101. Ejecuta firmware en **MicroPython** (desarrollo) y **C++ con Pico SDK** (producción). Maneja timing de radio en tiempo real. Se comunica con la Pi Zero 2W vía UART a 115200 bps mediante un protocolo de comandos texto (INIT, TX, RX, RSSI, STATUS, RESET, SLEEP, WAKE, VER).

### Realidades de la Capa Física

La especificación teórica asume condiciones ideales. En la práctica, el hardware RF presenta imperfecciones inherentes que todo operador y desarrollador debe conocer.

#### Tolerancia del cristal oscilador

El CC1101 utiliza un cristal de **26 MHz** como referencia de frecuencia. Los cristales económicos (como los usados en módulos CC1101 COTS) tienen una tolerancia típica de **±10 a ±30 ppm** (partes por millón) a 25 °C.

| Calidad del cristal | Tolerancia | Offset máximo a 433.95 MHz |
|---|---|---|
| Estándar (económico) | ±30 ppm | ±13 kHz |
| Intermedio | ±15 ppm | ±6.5 kHz |
| TCXO (compensado) | ±2.5 ppm | ±1.1 kHz |

**Impacto en PTAC:** Con un cristal de ±30 ppm, la frecuencia real puede estar hasta **±13 kHz** lejos de los 433.95 MHz teóricos. Esto es aceptable para operación en la banda ISM de 430-440 MHz (10 MHz de ancho), pero ambos nodos deben estar dentro del ancho de canal del receptor (200 kHz) para comunicarse.

#### Offset de frecuencia observado

Durante las pruebas con RTL-SDR, se observó un offset de **~40 kHz** respecto a la frecuencia teórica (433.990600 MHz vs 433.95 MHz). Esto corresponde a **~92 ppm**, lo que sugiere que el cristal del módulo probado tiene una tolerancia superior al promedio o que factores adicionales (capacidad de carga del PCB, envejecimiento) contribuyen al desvío.

**Cálculo de los registros FREQ del CC1101:**

```
FREQ = (f_objetivo / f_cristal) × 2²⁴

Para 433.95 MHz con cristal de 26 MHz:
FREQ = (433.95e6 / 26e6) × 16,777,216 = 279,361,937
     = 0x10B14D

Registros: FREQ2=0x10, FREQ1=0xB1, FREQ0=0x4D
```

Un error de un solo conteo en FREQ0 equivale a **~100 kHz** de desvío. La verificación con RTL-SDR o contador de frecuencia es **obligatoria** tras cualquier cambio en estos registros.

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

**Impacto en TDD:** La transición IDLE→TX→IDLE entre paquetes introduce un overhead de ~150 µs por transición. A 250 kbps, esto equivale a ~5 bytes de overhead por paquete — negligible frente a los 255 bytes de payload.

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

**Impacto en PTAC:** En operación de campo post-desastre, las temperaturas pueden variar significativamente (día/noche, interior/exterior). Sin embargo, la deriva térmica es **lenta** (minutos a horas) y el ancho de canal de 200 kHz absorbe fácilmente offsets de ±13 kHz. El **autocal del CC1101** (habilitado por defecto en MCSM0=0x18) recalibra el VCO en cada transición IDLE→TX/RX, compensando parcialmente la deriva.

**Escenario crítico:** Si dos nodos están a temperaturas muy diferentes (ej: uno en interior a 20 °C y otro en exterior a -10 °C), el offset diferencial puede ser de hasta **±20 kHz**. Esto sigue siendo muy inferior al ancho de canal de 200 kHz y no debería causar pérdida de comunicación.

#### Resumen de márgenes de seguridad

| Parámetro | Valor teórico | Margen real | Dentro de spec |
|---|---|---|---|
| Frecuencia central | 433.95 MHz | 433.95 ± 0.04 MHz | ✅ ±0.01% |
| Ancho de canal | 200 kHz | Offset máx ~40 kHz | ✅ 20% del canal |
| Armónicos | 0 (ideal) | -40 a -50 dBc | ✅ ISM compliant |
| PLL lock | 0 (ideal) | ~150 µs | ✅ <0.3% del punto CW |
| Deriva térmica | 0 (ideal) | ±13 kHz (-40 a +85 °C) | ✅ <7% del canal |

**Conclusión:** Las imperfecciones físicas del hardware están **dentro de los márgenes operativos** del diseño PTAC. El ancho de canal de 200 kHz y el autocal del CC1101 proporcionan suficiente margen para absorber tolerancias de cristal, deriva térmica y offsets de registro sin pérdida de comunicación.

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
| **Overhead** | — | **34.8%** | n/k − 1 |
| **Tasa de código** | — | **0.742** | k/n |

### ¿Por qué RS(240,178) y no RS(255,193)?

La restricción dura es el **paquete máximo del CC1101: 255 bytes**. El paquete por cable PTAC es:

```
[SOH:1][len:2][codeword RS intercalado:240]  =  243 bytes ≤ 255 ✓
```

Con RS(255,193) el paquete sería 258 bytes — **imposible de transmitir** en un solo paquete de longitud fija. Además, 240 = 15 × 16: la matriz del interleaver de profundidad 16 divide exactamente el bloque, sin padding residual. Se conserva la capacidad de corrección t = 31, que era el objetivo de diseño.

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
TX:  [payload ≤176 B][CRC-16:2] → RS encode → [178+62 = 240 B] → interleave → [SOH][len] → radio
RX:  radio → [SOH][len] → deinterleave → RS decode (corrige ≤31 B) → CRC-16 valida → payload
```

### Padding virtual (payloads cortos)

Para payloads menores a 176 bytes, el área de datos se completa con ceros **virtuales** (implícitos en el decodificador, no se transmiten). Esto permite usar el mismo código para cualquier tamaño de payload ≤ 176 bytes.

```
Datos originales:     [D₀, ..., D₁₇₅, CRC₀, CRC₁]            (178 bytes)
Con padding virtual:  [0×15, D₀, ..., D₁₇₅, CRC₀, CRC₁]      (255 conceptuales)
Codificación RS:      [0×15, D₀, ..., CRC₁, P₀, ..., P₆₁]
Transmitido real:     [D₀, ..., D₁₇₅, CRC₀, CRC₁, P₀, ..., P₆₁]  (240 bytes)
```

### Interleaving (profundidad 16)

El **block interleaving** con depth=16 dispersa errores en ráfaga a través de 16 bloques RS diferentes. Una ráfaga que corrompería 60 bytes consecutivos se convierte en ~4 bytes erróneos por bloque (muy por debajo de la capacidad de corrección de 31).

| Profundidad | Ráfaga máxima protegida | Latencia añadida |
|---|---|---|
| 8 | 2040 bytes | ~65 ms |
| **16** | **4080 bytes** | **~130 ms** |
| 32 | 8160 bytes | ~260 ms |

### CRC-16-CCITT

- **Polinomio**: 0x1021
- **Valor inicial**: 0xFFFF
- **Por paquete de enlace** (adicional al CRC-16 por hardware del CC1101)
- Defensa en profundidad: si el CRC del hardware falla, el CRC del software lo detecta

### Rendimiento del decodificador RS en RP2040

| Operación | Ciclos | Tiempo @ 133 MHz |
|---|---|---|
| Codificación (240 B) | ~20,000 | ~150 µs |
| Cálculo de síndromes | ~32,000 | ~240 µs |
| Berlekamp-Massey | ~15,000 | ~113 µs |
| Chien + Forney | ~40,000 | ~300 µs |
| **Decodificación total** | **~90,000** | **~675 µs** |

---

## 📦 CAPA 3 — TRANSPORTE

### Control de flujo: Selective-Repeat ARQ

| Parámetro | Valor |
|---|---|
| Tipo de ARQ | Selective-Repeat (retransmite solo frames fallidos) |
| Ventana deslizante | 8 frames |
| Máximo de reintentos | 5 por frame |
| Timeout ACK | Adaptativo (EWMA, α=0.125, margen 4σ) |
| Timeout inicial SYN-ACK | 2000 ms |

### Máquina de estados de sesión

```
IDLE → SYN_SENT → SYNCED → TX_DATA → TX_END → WAIT_ACK → COMPLETED
  │                                       │          │
  └───────────────────────────────────────┴──────────┴──→ FAILED
```

### Tipos de paquete (FrameType)

| Tipo | Valor | Dirección | Propósito |
|---|---|---|---|
| DATA | 0x01 | TX→RX | Datos fragmentados |
| ACK | 0x02 | RX→TX | Confirmación positiva |
| NACK | 0x03 | RX→TX | Confirmación negativa (retransmitir) |
| SESSION_OPEN | 0x10 | TX→RX | Inicio de sesión (SYN) |
| FILE_META | 0x20 | TX→RX | Metadatos del archivo (JSON) |
| FILE_DATA | 0x21 | TX→RX | Datos de archivo |
| FILE_END | 0x22 | TX→RX | Fin de transmisión (END) |
| ABORT | 0xFF | TX→RX / RX→TX | Abortar sesión |

### Timeout adaptativo EWMA

El timeout no es fijo. Se recalcula dinámicamente:

```
SRTT = (1 − α) × SRTT + α × RTT_muestra    (α = 0.125)
RTTVAR = (1 − β) × RTTVAR + β × |RTT_muestra − SRTT|
Timeout = SRTT + 4 × RTTVAR
```

Esto permite que PTAC se adapte a condiciones de canal variables sin abortar prematuramente ni esperar innecesariamente.

### Fragmentación y reensamblaje

- Cada chunk de datos comprimidos se fragmenta en unidades de ≤**138 bytes** (`PAYLOAD_MAX_SIZE`, derivado: 178 datos RS − 2 CRC − 6 header ARQ − 32 session-ID)
- El receptor reensambla en orden usando el número de secuencia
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
- Si los hashes no coinciden → **Error 0x05**

### Autenticación: HMAC-SHA256/64 (opcional)

- **Clave pre-compartida** (PSK) entre emisor y receptor
- Autentica al emisor **sin cifrar** el contenido
- Cumple la Ley 18.168: el payload sigue siendo legible
- Longitud: 64 bits (8 bytes) de tag HMAC

### Metadatos de archivo (FileMetadata JSON)

Esquema canónico por cable (claves cortas para caber en el payload ARQ):

```json
{"f": "mapa_tactico.pdf", "s": 1572864, "c": 892314, "h": "e3b0c44298fc1c149afbf4c8996fb924…(64 hex)", "m": "a1b2c3d4e5f60708"}
```

| Clave | Significado |
|---|---|
| `f` | Nombre de archivo (sanitizado, sin path) |
| `s` | Tamaño original en bytes |
| `c` | Tamaño comprimido en bytes |
| `h` | SHA-256 completo del original (64 hex) |
| `m` | Tag HMAC-SHA256/64 (opcional) |

### Límite de tamaño de archivo

- **~7.5 MB** con secuencia de 2 bytes (2¹⁶ × 138 bytes de payload = ~9.0 MB teóricos, limitado a ~7.5 MB práctico por memoria en Pi Zero 2W)
- Para archivos mayores: dividir en múltiples transferencias
- Toggle de laboratorio: `--no-size-limit` deshabilita el límite (advertencia visible; el guard de 2¹⁶ fragmentos de BUG-06 sigue activo)
- Trabajo futuro: extender a 4 bytes → límite de ~490 GB

### Modo simplex (sin handshake SYN)

`--skip-syn` (emisor y receptor) omite el handshake SESSION_OPEN/SYN-ACK: el emisor transmite directamente y el receptor entra en espera de FILE_META. Útil en operación táctica cuando el receptor ya está escuchando. **Riesgo:** no hay arbitraje de canal — colisiones multi-emisor no se detectan.

---

## 🔄 FLUJO COMPLETO DE TRANSMISIÓN

### Pipeline TX (14 pasos)

```
1. Operador selecciona archivo
2. Sistema valida tamaño ≤ 7.5 MB    ──→ si excede: RECHAZO
3. Compresión LZ4 del archivo
4. Cálculo SHA-256 del original
5. Construcción de FileMetadata JSON
6. Fragmentación en chunks ≤ 138 bytes
7. Apertura de sesión: SYN → SYN-ACK ──→ si timeout: Error 0x01
8. Para cada fragmento:
   a. CRC-16 sobre los bytes de información (dentro del bloque FEC)
   b. Codificación RS(240,178)
   c. Interleaving (depth=16)
   d. Envelope [SOH][len] + transmisión vía CC1101
9. Espera ACK/NACK (timeout adaptativo)
10. Si NACK o timeout: retransmitir    ──→ máx 5 reintentos
11. FILE_END al completar todos los fragmentos
12. Receptor reensambla, descomprime, calcula SHA-256
13. Si hash coincide → FILE_ACK
    Si hash no coincide → Error 0x05
14. Registro en SQLite (sessions, transfer_logs, metrics)
```

### Pipeline RX (pasos inversos)

```
1. Recepción de paquete físico vía CC1101
2. Lectura de envelope [SOH][len]
3. Deinterleaving (depth=16)
4. Decodificación RS (síndromes → Berlekamp-Massey → Chien + Forney)
                                     ──→ si irreparable: Error 0x04
5. Verificación CRC-16-CCITT del bloque reparado
                                     ──→ si falla: trama perdida (ARQ retransmite)
6. Envío ACK (re-ACK si la trama es duplicada)
7. Almacenamiento en buffer de recepción (ordenado por nº secuencia)
8. Reensamblaje de fragmentos
9. Descompresión LZ4
10. Cálculo y verificación SHA-256 (igualdad exacta de 256 bits)
                                     ──→ si mismatch: Error 0x05
11. FILE_ACK si exitoso
12. Registro en SQLite
```

---

## 🗄️ BASE DE DATOS Y PERSISTENCIA

### Motor: SQLite 3 (modo WAL)

Tres tablas para trazabilidad completa de cada transferencia:

#### Tabla `sessions`

| Columna | Tipo | Descripción |
|---|---|---|
| session_id | TEXT PK | Aleatorio de 128 bits (32 hex) |
| peer_address | TEXT | Dirección del nodo par |
| started_at | REAL | Timestamp de inicio |
| file_name | TEXT | Nombre del archivo |
| file_size | INTEGER | Tamaño en bytes |
| file_hash | TEXT | SHA-256 del original |
| status | TEXT | completed / failed / aborted |

#### Tabla `transfer_logs`

| Columna | Tipo | Descripción |
|---|---|---|
| log_id | INTEGER PK | Auto-incremental |
| session_id | TEXT FK | Referencia a sessions |
| frame_seq | INTEGER | Número de secuencia |
| frame_type | INTEGER | Tipo de frame (FrameType) |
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
| bytes_sent | INTEGER | Total bytes transmitidos |
| bytes_payload | INTEGER | Bytes útiles (payload) |
| start_time | REAL | Timestamp inicio |
| end_time | REAL | Timestamp fin |
| fer | REAL | Frame Error Rate |
| pdr | REAL | Packet Delivery Ratio |
| throughput_bps | REAL | Throughput en bps |
| latency_ms | REAL | Latencia total en ms |

---

## ⚖️ MARCO NORMATIVO

PTAC opera bajo la legislación chilena de telecomunicaciones:

| Norma | Relevancia para PTAC |
|---|---|
| **Ley 18.168** — Ley General de Telecomunicaciones | Marco legal general. El Artículo 36 prohíbe codificación/encriptación en bandas libres. |
| **Decreto Supremo 523/2006** — Reglamento de Radioaficionados | Define requisitos de licencia para operar en 433.95 MHz. |
| **Resolución Exenta 1985/2017** — Equipos de Alcance Reducido | Establece límites de potencia para dispositivos de corto alcance. |

### Paradigma de "Autenticidad sin Ocultamiento"

Para cumplir con la prohibición de cifrado:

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
| Raw bitrate | 250 kbps |
| Overhead RS(240,178) | 34.8% |
| Overhead CRC + headers | ~5% |
| Throughput efectivo (canal limpio) | **150-190 kbps** |
| Throughput efectivo (canal degradado) | **100-150 kbps** |

### Tiempo estimado de transmisión

| Tamaño de archivo | LZ4 (30%) | Tiempo estimado @ 170 kbps |
|---|---|---|
| 500 KB | 350 KB | ~17 segundos |
| 1 MB | 700 KB | ~33 segundos |
| 2 MB | 1.4 MB | ~66 segundos |
| 5 MB | 3.5 MB | ~165 segundos |
| 7.5 MB | 5.25 MB | ~250 segundos (~4 min) |

### Comparativa de throughput

| Tecnología | Throughput efectivo | PTAC es... |
|---|---|---|
| LoRa (SF12) | ~300 bps | **~500× más rápido** |
| LoRa (SF7) | ~5.5 kbps | **~30× más rápido** |
| Meshtastic | ~1-3 kbps | **~60× más rápido** |

### Métricas de calidad objetivo

| Métrica | Laboratorio | Campo |
|---|---|---|
| Integridad (SHA-256 match) | ≥ 98% | ≥ 90% |
| Packet Delivery Ratio (PDR) | ≥ 98% | ≥ 95% |
| Frame Error Rate (FER) | ≤ 2% | ≤ 5% |
| Corrección RS exitosa | 100% (≤31 errores) | ≥ 95% |

### Ganancia de codificación RS

El código RS(240,178) proporciona una ganancia de codificación de aproximadamente **6.7 dB**, lo que permite:
- Operar con ~16.7 dB menos de potencia de transmisión, **o**
- Aumentar el alcance en ~6.8×, **o**
- Tolerar mayor interferencia manteniendo la misma BER

---

## 🗓️ METODOLOGÍA Y CRONOGRAMA

### Metodología híbrida: Scrum + Modelo V

| Marco | Propósito |
|---|---|
| **Scrum** | Gestión de sprints, entregas incrementales, adaptación |
| **Modelo V** | Verificación y validación de cada capa antes de integrar |

Cada capa del protocolo se desarrolla, prueba unitariamente y valida **antes** de integrarse con la capa superior, siguiendo el modelo V.

### Cronograma de 5 meses (Abril – Julio 2026)

| Sprint | Período | Duración | Entregable |
|---|---|---|---|
| **Sprint 0** | Abril (Sem 1-2) | 2 sem | Documentación, diseño detallado, preparación entorno |
| **Sprint 1** | Abril (Sem 3-5) | 3 sem | Simulación Python del protocolo (RS, CRC, fragmentación, LoopbackRadio) |
| **Sprint 2** | Mayo (Sem 6-8) | 3 sem | Firmware Pi Pico para CC1101, driver SPI, frames físicos |
| **Sprint 3** | Mayo-Jun (Sem 9-11) | 3 sem | Integración end-to-end Pi Zero 2W ↔ Pi Pico, primeras transferencias |
| **Sprint 4** | Junio (Sem 12-14) | 3 sem | Validación formal (FER, PDR, throughput, latencia) |
| **Sprint 5** | Jun-Jul (Sem 15-18) | 4 sem | Escritura final de tesis, revisión y entrega |

**Buffer:** 2 semanas distribuidas para absorber imprevistos de hardware.

### Herramientas de desarrollo

| Herramienta | Categoría | Propósito |
|---|---|---|
| Python 3.x | Lenguaje principal | Stack PTAC en Pi Zero 2W |
| MicroPython / C++ (Pico SDK) | Firmware | Control del CC1101 en RP2040 |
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
| R2 | Exposición de datos sensibles por falta de cifrado (restricción legal) | Alta | Medio | HMAC-SHA256/64 obligatorio en campo. Documentar restricción legal en manual de operador |
| R3 | Colisiones si múltiples nodos transmiten simultáneamente (TDD sin coordinación) | Media | Alto | Implementar LBT (Listen Before Talk) usando RSSI del CC1101. Evaluar CSMA/CA en v2.0 |
| R4 | Firmware RP2040 como punto único de fallo | Baja | Alto | Watchdog timer en RP2040. Heartbeat UART entre Pi Zero 2W y RP2040 |
| R5 | Licencia de radioaficionado (Aspirant CD3ILE) requerida legalmente | Media | Crítico | Documentar en guía de despliegue. Explorar migración a 868 MHz (sin licencia en Chile) en v2.0 |

### Áreas sin riesgo (Non-Risks)

- **NR1 — Modularidad:** Las 4 capas con interfaces definidas permiten testing aislado. Los smoke tests existentes lo confirman.
- **NR2 — Componentes COTS:** Raspberry Pi, RP2040 y CC1101 tienen documentación extensa, comunidades activas y cadenas de suministro estables.
- **NR3 — Defensa en profundidad:** CRC-16 (HW) → RS(240,178) corrige → CRC-16 (in-FEC) valida → SHA-256. Incluso si un mecanismo falla, los demás protegen.

---

## 🧪 PLAN DE PRUEBAS (4 NIVELES)

| Nivel | Tipo | Qué prueba | Herramienta |
|---|---|---|---|
| **Nivel 1** | Unitarias | CRC-16, RS(240,178), Interleaving, LZ4, SHA-256, ARQ, SessionManager | Pytest |
| **Nivel 2** | Integración | Pipeline de enlace completo, ARQ Selective-Repeat, FileTransfer pipeline | Pytest |
| **Nivel 3** | End-to-End | Transmisión completa con LoopbackRadio, inyección de errores, verificación SHA-256, métricas SQLite | test_e2e.py |
| **Nivel 4** | Campo (futuro) | Transmisión con hardware real, medición de alcance, inspección RTL-SDR, interferencia ISM | RTL-SDR, analizador lógico |

### Smoke Test (10 puntos)

Validación rápida de salud del stack:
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
| Sin recuperación ante fallo total del enlace | Debe reiniciarse desde cero si el enlace se pierde permanentemente |
| Sin cifrado (restricción legal) | El contenido es visible para cualquier radio en la frecuencia |
| Requiere licencia de radioaficionado | Barrera de entrada legal en Chile |
| Canal único fijo | Sin frequency hopping ni selección dinámica de canal |

### Trabajo futuro

- **v1.5:** Interfaz gráfica (GUI Wrapper) para operadores en campo
- **v1.5:** LBT (Listen Before Talk) para evitar colisiones
- **v2.0:** Secuencia de 4 bytes → límite de ~490 GB por archivo
- **v2.0:** HMAC-SHA256/64 obligatorio en todos los modos
- **v2.0:** Topología mesh de 2-3 saltos (store-and-forward)
- **v2.0:** Frequency hopping para robustez ante interferencia
- **v2.0:** Migración a banda 868 MHz (sin requisito de licencia en Chile)
- **v2.0:** FEC convolucional por hardware del CC1101 como capa adicional
- **Futuro:** Soporte para broadcast (1 TX → múltiples RX simultáneos)
- **Futuro:** Compresión con pérdida controlada para imágenes
- **Futuro:** Modo "batería baja" con reducción de potencia y velocidad

---

## 📁 ESTRUCTURA DEL PROYECTO

El repositorio del proyecto contiene **dos carpetas de código** principales y una carpeta de documentación:

### `ptac/` — Stack Python en Pi Zero 2W

El protocolo de 4 capas implementado como librerías independientes. Contiene los módulos de configuración, capa física (radio), capa de enlace (Reed-Solomon, CRC, interleaving), capa de transporte (ARQ, control de flujo), capa de aplicación (LZ4, SHA-256, metadatos) y persistencia (SQLite).

### `firmware/` — Firmware RP2040 en MicroPython

Código de bajo nivel que se ejecuta en el Raspberry Pi Pico. Controla el CC1101 vía SPI y expone comandos por UART (115200 bps) para que el Pi Zero 2W envíe y reciba paquetes. Incluye el driver SPI completo del CC1101 y el punto de entrada con el protocolo de comandos.

### `tests/` — Pruebas automatizadas

Pruebas unitarias, de integración y end-to-end usando Pytest.

### `DOCS/` — Documentación académica

Contiene los entregables formales del portafolio de Ingeniería de Software II:

| Documento | Formato | Contenido |
|---|---|---|
| **PTAC v1.0** | DOCX | Especificación técnica completa (17 secciones, 19 páginas). Cubre todas las capas, marco normativo, análisis de rendimiento, plan de pruebas, limitaciones y trabajo futuro. |
| **CAPI_Planteamiento_del_Problema_PTAC** | DOCX | Capítulo I: Planteamiento del problema, restricciones, contribución, supuestos, Diagrama de Ishikawa, alcance, objetivos y métricas. |
| **CAPII_Identificacion_Poblema_PTAC** | DOCX | Capítulo II: Identificación del problema/oportunidad, marco teórico, estado del arte, restricciones, contribución, objetivos generales y específicos. |
| **Control2_Vistas4Plus1_PTAC** | DOCX | Control 2: Diseño de Vistas 4+1 del software (Escenarios, Procesos, Lógica, Componentes, Física). Incluye herramientas de desarrollo. |
| **Control3_ATAM_PTAC** | DOCX | Control 3: Aplicación del método ATAM completo (9 pasos). Árbol de utilidad con 8 escenarios, puntos de sensibilidad, tradeoffs, riesgos y mitigaciones. |
| **Capitulo_III_Marco_Metodologico** | PDF + DOCX + MD | Capítulo III: Marco metodológico. Cubre metodología híbrida Scrum + Modelo V, PMBOK, materiales, ingeniería de requerimientos, arquitectura, casos de uso, modelo de datos y cronograma. |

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

| Código | Descripción |
|---|---|
| 0x00 | Éxito |
| 0x01 | Timeout SYN-ACK |
| 0x02 | Timeout END-ACK |
| 0x03 | Máximo de retransmisiones alcanzado |
| 0x04 | Reed-Solomon: paquete irreparable |
| 0x05 | SHA-256 no coincide (archivo corrupto) |
| 0x06 | HMAC inválido |
| 0x07 | Sesión abortada por receptor |
| 0x08 | Buffer de recepción lleno |
| 0xFF | Error desconocido |

---

> **Este documento está diseñado para ser la fuente única de verdad sobre PTAC para cualquier IA que asista en el desarrollo de esta tesis.**
>
> *"Building a thesis in public, one validated piece at a time."*
