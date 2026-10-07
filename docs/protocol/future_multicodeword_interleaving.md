# 🔮 Trabajo Futuro (v2.0) — Interleaving Multi-Codeword: Análisis de Viabilidad

> **Estado:** propuesta evaluada y **descartada para la PoC experimental funcional de esta entrega**. Se documenta como trabajo futuro guiado por medición de canal. Ver Fizzy card #60 (BUG-39).
>
> **Contexto:** el interleaver actual (depth=16) opera **intra-codeword** (1 codeword RS por paquete físico) y, por tanto, **no añade protección anti-ráfaga** — Reed-Solomon corrige `t=31` símbolos sin importar su posición dentro del bloque. Este documento evalúa rigurosamente la mejora propuesta: un **Matrix Interleaver por bloques de D=4 codewords**.

---

## 1. Parámetros de referencia (anclados en `ptac/config.py`)

| Constante | Valor | Fuente |
|---|---|---|
| Codeword RS `n` | 240 B | `RS_NSymbols` |
| Datos RS `k` | 178 B | `RS_NDATA` |
| Paridad `2t` | 62 B | `RS_PARITY` |
| Capacidad corrección `t` | **31 B/codeword** | `RS_MAX_CORRECT` |
| Payload ARQ útil | 162 B | `PAYLOAD_MAX_SIZE` (178 − 2 CRC − 6 cabecera ARQ − 8 session id) |
| Paquete máx CC1101 | 255 B | `MAX_PACKET_SIZE` |
| Ventana ARQ | 16 frames | `ARQ_WINDOW_SIZE` (el `ptac_config.yaml` entregado la fija en 8: `transport.window_size`) |
| Airtime/frame @250 kbps | ~7.78 ms (243 B) | benchmarks |

Punto de partida: **hoy 1 paquete físico = 1 codeword RS(240,178)**.

---

## 2. Ganancia teórica anti-ráfaga

Teorema del block interleaver: con profundidad `D` codewords de capacidad `t`, una ráfaga contigua de `b` símbolos se reparte en `⌈b/D⌉` errores por codeword. El sistema sobrevive mientras `⌈b/D⌉ ≤ t`, es decir:

$$b_{max} = D \cdot t$$

| Configuración | Ráfaga máx corregible | Airtime equivalente @250 kbps |
|---|---|---|
| **D=1 (hoy real, solo RS)** | **31 B** | ~1.0 ms |
| **D=4 (propuesta)** | **124 B** (4×) | ~4.0 ms |
| D=8 | 248 B | ~7.9 ms |
| D=16 | 496 B | ~15.9 ms |

**Matiz clave:** la ráfaga se mide en la matriz intercalada. Un bloque D=4 son 4×240 = **960 B** de codewords, que **no caben** en un paquete CC1101 (255 B) → requiere **≥4 paquetes físicos**, cada uno con su propio preámbulo + sync word. Esto separa dos patrones de error que el interleaver trata de forma **opuesta** (ver §4).

---

## 3. Footprint en embebidos (NO es el obstáculo)

El FEC/interleaving corre en la **Pi Zero 2W** (Python, 512 MB RAM), no en el RP2040 (que solo hace de puente UART↔SPI).

| Recurso | Costo D=4 | Veredicto |
|---|---|---|
| Buffer TX/RX | 4×240 = 960 B/bloque | Trivial en Pi (512 MB) y en RP2040 (264 KB SRAM → 0.36%) |
| CPU (transposición) | matriz 4×240 ≈ µs | Despreciable frente a ~31 ms de airtime del bloque |
| CPU (RS decode) | 4× RS(240,178) | Mismo trabajo total que hoy (1 RS/paquete), solo reagrupado |

**Conclusión:** RAM y CPU **no son la razón** para descartar la mejora. Quien argumente "no se hizo por falta de memoria" está equivocado — la razón es el modo de falla (§4).

---

## 4. Modo de falla — razón principal del rechazo

Hay que distinguir dos patrones de error de canal:

**Patrón A — ruido/ráfaga *dentro* de paquetes recibidos** (BER, interferencia corta).
El interleaver dispersa la ráfaga entre 4 codewords → RS corrige. Ganancia real 4×. ✅

**Patrón B — pérdida de un paquete físico completo** (pérdida de sync word, fading profundo, colisión TDD).
El CC1101 no entrega nada: el paquete es un **borrado de 240 B**. Tras desintercalar, ese borrado se reparte como **60 símbolos perdidos en *cada uno* de los 4 codewords** (240/4 = 60 > t=31) → **los 4 codewords se vuelven irreparables de golpe.**

| Escenario | Sin interleaving (D=1) | Con interleaving D=4 |
|---|---|---|
| Ruido intra-paquete (patrón A) | RS corrige ≤31 B | RS corrige ≤124 B ✅ |
| Pérdida de 1 paquete (patrón B) | Retransmitir **1 paquete** (ARQ) | Corromper el bloque → retransmitir **4 paquetes** ❌ |

> **Consecuencia crítica:** en canales con **fading severo** —exactamente el escenario post-catástrofe que motiva PTAC— el patrón dominante es la **pérdida de paquetes enteros**, no el ruido de bits distribuido. En ese régimen, el interleaver multi-codeword **amplifica el daño**: convierte una pérdida localizada (1 paquete) en una pérdida de bloque (4 paquetes). *El remedio es peor que la enfermedad para el caso de uso objetivo.*

El interleaving multi-codeword solo es ganancia neta si el **patrón A domina sobre el patrón B**. Con sync word por paquete y CRC hardware que descarta el paquete completo ante fallo, el patrón B tiende a dominar en RF real.

---

## 5. Latencia y acople con el ARQ

- **Atomicidad de bloque:** el RX no puede desintercalar/decodificar hasta tener los 4 paquetes → +~24 ms de buffering inicial por bloque y flujo rígido en bloques (hoy cada paquete se decodifica de inmediato y el ACK se agrupa por bloque: block-ACK cada `ARQ_ACK_EVERY`, no por paquete).
- **Ventana ARQ:** un bloque D=4 ocupa 4 de los 16 frames de la ventana (un cuarto, no la mitad). D=8 consumiría la mitad y D=16 la agotaría por completo → con W=16 el límite práctico sube a **D≤8** sin rediseñar también el control de flujo.

---

## 6. Wire format v2.0 (si se implementa)

Formato actual: `[SOH:1][len:2][interleave(RS(payload+CRC))]`.

Propuesta multi-codeword (+3 B de header):

```
[SOH:1][len:2][BLK:2][POS:1][fragmento intercalado]
                │      └─ posición 0..3 en el bloque + D efectivo (bloques finales cortos)
                └─ índice de bloque (16 bits, aritmética modular como el seq ARQ)
```

- **BLK (2 B):** índice de bloque, modular (reutiliza `seq_before`/`seq_diff` existentes). Permite agrupar los 4 fragmentos y detectar bloques incompletos.
- **POS (1 B):** bits 0-1 = posición 0..3; bits 2-7 = `D` efectivo, para el último bloque cuando el nº de codewords no es múltiplo de 4.
- **Costo:** 243 → 246 B (< 255, cabe). Overhead +1.2%.
- **Complicación real:** el ACK/retransmisión pasa a **dos niveles** (paquete y bloque). Un paquete con CRC OK no es "útil" hasta que su bloque está completo. Requiere rediseñar el contrato **capa 2 ↔ capa 3** (ACK por paquete vs. validación por bloque). **No es "liviano".**

---

## 7. Veredicto y recomendación

**Mantener D=1 en la PoC experimental funcional de esta entrega.** No implementar el interleaver multi-codeword como entregable. Razones, en orden de peso:

1. **Modo de falla adverso para el caso de uso (§4):** en fading severo, D=4 amplifica el daño (1 paquete perdido → 4 codewords muertos).
2. **El ARQ ya resuelve mejor el problema:** Selective-Repeat retransmite solo el paquete afectado — granularidad óptima, sin acoplar codewords. FEC intra-paquete (RS t=31) + ARQ cubren el espacio: RS absorbe ruido de bits, ARQ absorbe pérdidas de paquete.
3. **Complejidad desproporcionada para un PoC:** wire format nuevo, contrato capa2↔capa3 rediseñado, buffering de bloque, bloques finales cortos, y tests para todos esos caminos.
4. **El footprint NO es el obstáculo (§3):** que quede claro para no usar un argumento equivocado en la defensa.

**Cuándo sí valdría la pena (condición para activar v2.0):** si una **medición de laboratorio con RTL-SDR/hardware** demuestra que el canal real está dominado por **ráfagas cortas intra-paquete** (p. ej. interferencia periódica ISM) y no por pérdida de paquetes, entonces D=4 daría 4× de tolerancia con costo trivial de CPU/RAM. Es una decisión **guiada por datos de canal medidos**, no a priori — y caracterizar ese perfil de error es en sí un objetivo experimental legítimo para v2.0.

> **Valor para la defensa:** haber **evaluado rigurosamente** esta mejora y descartarla con fundamento (modo de falla + redundancia con ARQ) puntúa más que implementarla a medias. Demuestra criterio de ingeniería, no solo capacidad de codificar.
