# 🔍 Análisis Completo de PTAC — Código vs Especificación

> **Instantánea histórica (mayo/junio 2026).** Este documento describe el estado del código en esa fecha. Sus conclusiones de "hardware no funcional" y los valores de registros que cita corresponden a esa instantánea, no al código vigente. Varios hallazgos (CRC fuera del FEC, RS(255,193) como código de cable, SHA-256 truncado, UART hex @ 115200 / firmware v0.2.0) están corregidos.
>
> **Estado actual (2026-10-27, firmware 0.7.0):**
>
> | Tema | Valor vigente | Evidencia |
> |---|---|---|
> | Frecuencia | `FREQ2/1/0 = 0x10/0xB1/0x4D` → 433.95 MHz | `firmware/cc1101_spi.py:212-214` |
> | Modulación | `MDMCFG2 = 0x13` → 2-GFSK, 30/32 sync | `firmware/cc1101_spi.py:217` |
> | Paquete | `PKTCTRL0 = 0x05` → variable length + `CRC_EN=1` | `firmware/cc1101_spi.py:207` |
> | Estado RX | `PKTCTRL1 = 0x04` → `APPEND_STATUS=1`, `CRC_AUTOFLUSH=0` | `firmware/cc1101_spi.py:206` |
> | CRC del radio | Informativo: CRC malo → `ST_CRCFAIL` → RS; **no** se descarta antes del FEC | `firmware/main.py:432-439`, `ptac/radio/cc1101.py:658-668` |
> | Orden en RX | deinterleave → RS(240,178) → CRC-16-CCITT | `ptac/link/codec.py:356-388` |
> | UART / firmware | Binario @ 921600, firmware 0.7.0 | `firmware/main.py:61` |
>
> **Regla operativa:** no habilitar `PKTCTRL1` bit 3 (`0x0C`): reintroduce el descarte por CRC antes de Reed-Solomon.

> **Análisis realizado**: 30 de mayo de 2026  
> **Archivos analizados**: 19 archivos fuente, 2 archivos de pruebas, firmware, YAML  
> **Referencia**: [PTAC.md](file:///home/brnomt/Desktop/PTAC/PTAC.md)

---

## 📊 Resumen Ejecutivo

| Categoría | Estado |
|---|---|
| **Estructura del proyecto** | ✅ Completa — 4 capas + firmware + tests + sesiones |
| **Cumplimiento de config vs spec** | ✅ ~95% — parámetros correctos, 3 FrameTypes extras |
| **Simulación (LoopbackRadio)** | ⚠️ Funcional con reservas — bugs en transport/link |
| **Hardware real** | 🔴 NO funcional — bugs críticos en firmware |
| **Bugs totales** | **23+**: 8 críticos, 8 moderados, 7+ menores |

---

## 🔴 BUGS CRÍTICOS (8)

### C1 — Registros de frecuencia incorrectos en firmware
**Archivo**: [cc1101_spi.py](file:///home/brnomt/Desktop/PTAC/firmware/cc1101_spi.py)

> [!CAUTION]
> Los registros FREQ configuran **~432.98 MHz en vez de 433.95 MHz** — error de ~1 MHz.

> **Estado actual (0.7.0): corregido.** `FREQ2/1/0 = 0x10/0xB1/0x4D` → 433.95 MHz (`firmware/cc1101_spi.py:212-214`). El bloque siguiente es el hallazgo histórico.

```
Código en mayo/junio 2026:  FREQ2=0x10, FREQ1=0xA7, FREQ0=0x62  → 432.98 MHz
Correcto:                   FREQ2=0x10, FREQ1=0xB1, FREQ0=0x4D  → 433.95 MHz

Cálculo: FREQ = (433,950,000 × 65,536) / 26,000,000 = 1,093,965 = 0x10B14D
```

---

### C2 — Modulación GFSK (2-level) en vez de 4-FSK
**Archivo**: [cc1101_spi.py](file:///home/brnomt/Desktop/PTAC/firmware/cc1101_spi.py)

> [!CAUTION]
> `MDMCFG2 = 0x13` → MOD_FORMAT = 001 = **GFSK (2-level)**, no 4-FSK. Para 4-FSK se necesita MOD_FORMAT = 100.

> **Estado actual (0.7.0): no es un defecto.** El CC1101 sí soporta GFSK de 2 niveles (además de 2-FSK, 4-FSK, ASK/OOK y MSK). El spec vigente pide 2-GFSK y `MDMCFG2 = 0x13` (GFSK, 30/32 bits de sync) es la configuración correcta (`firmware/cc1101_spi.py:217`). La nota histórica de que el CC1101 "no soporta 2-GFSK" es incorrecta.

```diff
# Hallazgo histórico (mayo/junio 2026), descartado: el spec vigente usa 2-GFSK.
-MDMCFG2 = 0x13
+MDMCFG2 = 0x43
```

> [!NOTE]
> No confundir la FEC de hardware del CC1101 (`MDMCFG1` bit 7, deshabilitada) con Reed-Solomon. PTAC usa RS(240,178) por software en la capa de link; el FEC integrado del radio no participa.

---

### C3 — CRC de hardware y modo de paquete
**Archivo**: [cc1101_spi.py](file:///home/brnomt/Desktop/PTAC/firmware/cc1101_spi.py)

> **Estado actual (0.7.0): corregido y ampliado.**
>
> `PKTCTRL0 = 0x05` (`firmware/cc1101_spi.py:207`):
> - bits 1:0 = `01` → **variable length mode** (el wire format vigente es variable, con byte de longitud)
> - bit 2 = `1` → **CRC_EN habilitado**
>
> `PKTCTRL1 = 0x04` (`firmware/cc1101_spi.py:206`):
> - bit 2 = `1` → **APPEND_STATUS** (añade `[RSSI][LQI | CRC_OK<<7]`)
> - bit 3 = `0` → **CRC_AUTOFLUSH deshabilitado**: el CC1101 **no** borra el FIFO cuando el CRC falla; entrega el payload demodulado con `CRC_OK=0`.
>
> El CRC del radio es **informativo, no una compuerta**. Un paquete con CRC malo se responde como `ST_CRCFAIL | ST_QUALITY` con sus bytes (`firmware/main.py:432-439`), el host lo acepta (`ptac/radio/cc1101.py:658-668`) y lo pasa a Reed-Solomon. El CRC-16-CCITT del protocolo viaja **dentro** del bloque RS y se valida **después** de la corrección (`ptac/link/codec.py:356-388`).
>
> ⚠️ **No configurar `PKTCTRL1 = 0x0C`**: habilitaría `CRC_AUTOFLUSH` y descartaría en hardware exactamente los paquetes que la FEC debe rescatar.
>
> Hallazgo histórico (mayo/junio 2026): el firmware de entonces tenía `PKTCTRL0 = 0x01` (variable length, **sin** CRC). La recomendación de este informe (`0x04`, fixed length) también era incorrecta para el wire format vigente; la correcta es `0x05`.

---

### C4 — Lectura de registros de estado envía command strobes
**Archivo**: [cc1101_spi.py](file:///home/brnomt/Desktop/PTAC/firmware/cc1101_spi.py)

> [!CAUTION]
> Los registros de estado (0x30–0x3D) requieren el **burst bit (0x40)** para distinguirlos de command strobes. El código usa `addr | 0x80` (solo read bit), lo que envía un **strobe** en vez de leer el registro.

**Impacto**:
- `verify_chip()` → envía SRES (reset!) en vez de leer PARTNUM
- `get_marcstate()` → envía STX strobe en vez de leer MARCSTATE
- `get_rssi()` → envía SRX en vez de leer RSSI
- `receive()` → envía SFRX en vez de leer RXBYTES

```diff
 # Para leer status registers, se necesita read+burst: addr | 0xC0
-partnum = self._spi_write(CC1101_PARTNUM | 0x80)
+partnum = self._spi_read_status(CC1101_PARTNUM)  # Usar 0xC0 en vez de 0x80
```

---

### C5 — Retry counter siempre se resetea a 0 → reintentos infinitos
**Archivo**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

> [!CAUTION]
> `_transmit_frame()` siempre pone `retries=0` en `_outstanding`. Cuando se retransmite un frame, el contador se resetea en vez de incrementarse, haciendo que `max_retries=5` **nunca se alcance**.

```python
# ACTUAL (INCORRECTO):
async def _transmit_frame(self, frame):
    ...
    self._outstanding[frame.seq] = (frame, 0, time.monotonic())  # ← SIEMPRE 0

# En _retransmit_expired:
    await self._transmit_frame(frame)  # ← resetea retries a 0
```

```diff
 # FIX: Incrementar retries en retransmisión
-await self._transmit_frame(frame)
+self._outstanding[frame.seq] = (frame, retries + 1, time.monotonic())
+await self._radio_send(frame.to_bytes())
```

---

### C6 — EWMA usa α para ambos SRTT y RTTVAR (debería usar β para RTTVAR)
**Archivo**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

> [!CAUTION]
> El spec dice que RTTVAR usa β (RFC 6298: β=0.25), pero el código usa `α=0.125` para ambos.

```python
# ACTUAL (INCORRECTO):
self._rtt_dev += self._rtt_alpha * (abs(delta) - self._rtt_dev)  # ← usa alpha
```

```diff
-self._rtt_dev += self._rtt_alpha * (abs(delta) - self._rtt_dev)
+self._rtt_dev += self._rtt_beta * (abs(delta) - self._rtt_dev)  # β = 0.25
```

---

### C7 — `rstrip(b'\x00')` en decode corrompe archivos binarios
**Archivo**: [codec.py](file:///home/brnomt/Desktop/PTAC/ptac/link/codec.py)

> [!CAUTION]
> `decode_from_rx()` hace `clean_payload.rstrip(b"\x00")` que **elimina bytes NULL legítimos** al final de archivos binarios. Un PDF, imagen o ejecutable que termine en 0x00 se corromperá.

```diff
-clean_payload = clean_payload.rstrip(b"\x00")
+# El tamaño real debe comunicarse via metadatos, no via stripping
+# clean_payload mantiene su longitud completa
```

---

### C8 — Interleaver guarda longitud con padding en vez de longitud original
**Archivo**: [codec.py](file:///home/brnomt/Desktop/PTAC/ptac/link/codec.py)

> [!CAUTION]
> El header de 2 bytes del interleaver guarda `len(data)` **después** del padding. Al deinterleave, el `original_len` es el tamaño paddeado, no el original → bytes de padding permanecen.

```diff
 def interleave(self, data: bytes) -> bytes:
+    original_len = len(data)           # Capturar ANTES del padding
     data = self._pad(data, self.depth)
     ...
-    return struct.pack(">H", len(data)) + bytes(out)  # Guarda tamaño paddeado
+    return struct.pack(">H", original_len) + bytes(out)  # Guarda original
```

---

## 🟠 BUGS MODERADOS (8)

### M1 — Doble retransmisión en `_ack_listener`
**Archivo**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

`_retransmit_expired()` se llama dos veces en timeout: una en el `except` y otra incondicional después. Causa retransmisiones duplicadas.

---

### M2 — Receiver loop infinito si el sender muere
**Archivo**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

`receive()` hace `continue` en timeout sin ningún límite máximo → loop infinito si se pierde el enlace.

---

### M3 — Receiver acepta cualquier seq# sin bounded window
**Archivo**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

No hay validación de que el seq# recibido esté dentro de `[recv_expected, recv_expected + window_size)`. Cualquier seq# se acepta y buferea.

---

### M4 — Sender nunca envía FILE_END; receiver lo espera
**Archivo**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

`send()` solo envía frames DATA. `receive()` espera FILE_END para terminar. Son **incompatibles entre sí** — el receptor cuelga esperando. Se asume que el orquestador (main.py) maneja esto separadamente.

---

### M5 — No hay manejo de NACK
**Archivo**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

El spec define NACK (0x03) como "solicitar retransmisión inmediata". El receptor nunca envía NACKs y el sender no los procesa en `_ack_listener`.

---

### M6 — No hay máquina de estados de sesión en transport
**Archivo**: [arq.py](file:///home/brnomt/Desktop/PTAC/ptac/transport/arq.py)

Spec requiere: `IDLE → SYN_SENT → SYNCED → TX_DATA → TX_END → WAIT_ACK → COMPLETED/FAILED`. No existe ningún SessionState enum ni tracking de estado en el transport layer. La lógica está parcialmente en main.py pero no modularizada.

---

### M7 — SQL injection en `update_session()`
**Archivo**: [manager.py](file:///home/brnomt/Desktop/PTAC/ptac/sessions/manager.py)

```python
set_clause = ", ".join(f"{k} = ?" for k in kwargs)
# ← Column names interpolated directly into SQL
```

Los nombres de columna vienen de `**kwargs` sin validación contra whitelist.

---

### M8 — Silent exception swallow en `send_file()`
**Archivo**: [file_transfer.py](file:///home/brnomt/Desktop/PTAC/ptac/app/file_transfer.py)

```python
try:
    await arq.send(chunks, session_id="")
except Exception:
    pass  # TODOS los errores tragados silenciosamente
```

---

## 🟡 BUGS MENORES (7+)

| # | Bug | Archivo | Impacto |
|---|---|---|---|
| m1 | No hay `sleep_us()` entre CS low y primer byte SPI | firmware/cc1101_spi.py | Fallas de comunicación SPI |
| m2 | RXBYTES overflow bit no enmascarado (bit 7) | firmware/cc1101_spi.py | Over-read de FIFO |
| m3 | `from_bytes` min length check `< 7` debería ser `< 8` | ptac/link/codec.py | Off-by-one |
| m4 | `encode_for_tx` muta `self.payload` (design smell) | ptac/link/codec.py | Confuso, error-prone |
| m5 | `asyncio.Lock()` creado en `__init__` antes del event loop | ptac/radio/cc1101.py | RuntimeError en Python 3.10+ |
| m6 | LoopbackRadio permite packets > 255 bytes (max=260) | ptac/radio/loopback.py | Oculta bugs de padding |
| m7 | No hay RESET/WAKE commands en PicoCC1101Radio | ptac/radio/cc1101.py | Spec gap |

---

## ✅ Cumplimiento con la Especificación

### Configuración — 20/20 parámetros ✅

| Parámetro | Spec | Código | ✓ |
|---|---|---|---|
| RS(n,k) | (255,193) | (255,193) | ✅ |
| RS 2t / t | 62 / 31 | 62 / 31 | ✅ |
| CRC Poly | 0x1021 | 0x1021 | ✅ |
| CRC Init | 0xFFFF | 0xFFFF | ✅ |
| Interleave Depth | 16 | 16 | ✅ |
| Sync Word | 0xD391 | 0xD391 | ✅ |
| Frecuencia | 433.95 MHz | 433.95 | ✅ |
| Modulación | 2-GFSK | 2-GFSK | ✅ |
| Data Rate | 250 kbps | 250 | ✅ |
| Channel BW | ≈542 kHz (`MDMCFG4=0x2D`) | ≈542 | ✅ |
| TX Power | 0 dBm | 0 | ✅ |
| Packet Length | 255 bytes | 255 | ✅ |
| UART Baud | 115200 | 115200 | ✅ |
| Window Size | 8 | 8 | ✅ |
| Max Retries | 5 | 5 | ✅ |
| SYN Timeout | 2000 ms | 2000 | ✅ |
| EWMA α | 0.125 | 0.125 | ✅ |
| LZ4 Block Size | 64 KB | 65536 | ✅ |
| Max File Size | ~7.5 MB | 7,864,320 | ✅ |
| HMAC Tag Len | 8 bytes | 8 | ✅ |

### Frame Types — 8/8 + 3 extras

| FrameType | Spec | Código | ✓ |
|---|---|---|---|
| DATA | 0x01 | 0x01 | ✅ |
| ACK | 0x02 | 0x02 | ✅ |
| NACK | 0x03 | 0x03 | ✅ |
| SESSION_OPEN | 0x10 | 0x10 | ✅ |
| FILE_META | 0x20 | 0x20 | ✅ |
| FILE_DATA | 0x21 | 0x21 | ✅ |
| FILE_END | 0x22 | 0x22 | ✅ |
| ABORT | 0xFF | 0xFF | ✅ |
| SESSION_CLOSE | — | 0x11 | ⚠️ Extra |
| FILE_ACK | — | 0x23 | ⚠️ Extra |
| HEARTBEAT | — | 0x30 | ⚠️ Extra |

### Error Codes — 10/10 ✅

Todos los códigos de error (0x00–0x08, 0xFF) coinciden exactamente.

---

### Algoritmos Core

| Algoritmo | Implementación | Correcto |
|---|---|---|
| CRC-16-CCITT | Bitwise, poly=0x1021, init=0xFFFF | ✅ Standard-compliant |
| Reed-Solomon | `reedsolo.RSCodec(62)` → RS(255,193) | ✅ Correcto |
| Interleaving | Matrix transposition (rows×cols) | ✅ Matemáticamente correcto |
| LZ4 | `lz4.frame.compress(block_linked=True, 64KB, content_checksum=True)` | ✅ |
| SHA-256 | `hashlib.sha256()` sobre original | ✅ Antes de comprimir |
| HMAC-SHA256/64 | `hmac.new(key, data, sha256).digest()[:8]` | ✅ Truncamiento a 64 bits |
| EWMA | SRTT + 4×RTTVAR | ✅ Fórmula correcta (pero β bug) |

### Pipeline TX/RX

| # | Paso TX | ✓ | # | Paso RX | ✓ |
|---|---|---|---|---|---|
| 1 | Seleccionar archivo | ✅ | 1 | Recibir vía radio | ✅ |
| 2 | Validar ≤ 7.5 MB | ✅ | 2 | CRC-16 verify | ✅ |
| 3 | Comprimir LZ4 | ✅ | 3 | Deinterleave | ✅ |
| 4 | SHA-256 original | ✅ | 4 | RS decode | ✅ |
| 5 | FileMetadata JSON | ✅ | 5 | ACK/NACK | ⚠️ |
| 6 | Fragmentar ≤193B | ✅ | 6 | Buffer + seq | ✅ |
| 7 | SESSION_OPEN | ✅ | 7 | Reassemble | ✅ |
| 8 | RS+IL+CRC+TX | ✅ | 8 | Decompress LZ4 | ✅ |
| 9 | Wait ACK/NACK | ⚠️ | 9 | SHA-256 verify | ✅ |
| 10 | Retransmit | ⚠️ | 10 | FILE_ACK | ✅ |
| 11 | FILE_END | ✅ | 11 | SQLite log | ✅ |
| 12-14 | Verify+ACK+Log | ✅ | | | |

### SQLite — 3/3 tablas ✅

Todas las tablas (sessions, transfer_logs, metrics) con las columnas del spec. WAL mode activado. Foreign keys habilitadas.

### Tests — 10/10 Smoke Tests ✅

Los 10 puntos del smoke test están cubiertos por `test_ptac.py` con 45 funciones de test.

---

## 🔬 Firmware: Tabla de Registros CC1101

| Registro | Valor vigente (0.7.0) | Estado | Nota |
|---|---|---|---|
| FREQ2/1/0 | `0x10/0xB1/0x4D` → 433.95 MHz | ✅ | C1 corregido |
| MDMCFG2 | `0x13` → 2-GFSK, 30/32 sync | ✅ | Coincide con el spec |
| PKTCTRL0 | `0x05` → variable length + `CRC_EN=1` | ✅ | C3 corregido |
| PKTCTRL1 | `0x04` → `APPEND_STATUS=1`, `CRC_AUTOFLUSH=0` | ✅ | El CRC del radio no descarta |
| PKTLEN | `0xFF` | ✅ | — |
| SYNC1/0 | `0xD391` | ✅ | — |
| MDMCFG4/3 | `0x2D/0x3B` → 250 kbps | ✅ | — |
| DEVIATN | `0x62` → ±127 kHz | ✅ | `(8+2)·2⁶·fxtal/2¹⁷ ≈ 126,95 kHz` (SWRS061) |
| Status regs | Read+Burst (`0xC0`) | ✅ | C4 corregido |

### Camino del CRC en recepción (vigente)

```
CC1101: CRC-16 OTA → CRC_OK en el byte LQI (informativo, no descarta)
   └─ firmware: CRC malo → CRCError(payload) → ST_CRCFAIL | ST_QUALITY
        └─ host: acepta el payload → deinterleave → RS(240,178) → CRC-16-CCITT
             └─ si RS/CRC-16 fallan: pérdida → ARQ retransmite
```

Hay **dos CRCs distintos**: el CRC-16 del CC1101 (hardware, OTA, solo telemetría) y el CRC-16-CCITT del protocolo (`0x1021`/`0xFFFF`, software, dentro del bloque RS). Solo el segundo decide si la corrección de Reed-Solomon fue válida.

**Límites pre-FEC que sí existen** (no son el CRC): overflow del FIFO RX, paquete truncado y byte de longitud del CC1101 corrupto. En esos casos se perdieron bytes o se desconoce el límite del codeword, así que RS no puede recuperarlos; los cubre el ARQ (`firmware/cc1101_spi.py:795,837`, `ptac/link/codec.py:370-380`).

---

## 🏗️ ¿Es Funcional el Protocolo?

### En Simulación (LoopbackRadio)

| Aspecto | Estado | Notas |
|---|---|---|
| Compresión LZ4 | ✅ | Round-trip correcto |
| SHA-256 integrity | ✅ | Verificación correcta |
| RS encode/decode | ✅ | Hasta 31 errores corregidos |
| Interleaving | ⚠️ | Bug C8 en header de longitud |
| CRC-16 | ✅ | Detección correcta |
| ARQ | ⚠️ | Reintentos infinitos (C5), sin NACK (M5) |
| File transfer | ⚠️ | Funciona para archivos simples, bugs en edge cases |
| SQLite logging | ✅ | CRUD correcto |

> [!IMPORTANT]
> **Veredicto simulación**: El protocolo transmite archivos exitosamente en condiciones ideales (canal limpio, chunks exactos), pero tiene bugs que se manifiestan en condiciones adversas (errores, último chunk corto, archivos binarios con trailing nulls).

### En Hardware Real

| Aspecto | Estado | Blocker |
|---|---|---|
| Radio CC1101 | 🔴 | C1 (freq), C2 (mod), C3 (CRC/mode), C4 (status regs) |
| SPI communication | 🔴 | C4 (status reads = strobes) |
| FIFO management | ⚠️ | No hay manejo de overflow para > 64 bytes |
| UART protocol | ✅ | 9 comandos implementados |

> [!CAUTION]
> **Veredicto hardware (histórico)**: El firmware tiene **4 bugs críticos** que impiden cualquier comunicación RF real. El CC1101 no está configurado correctamente en frecuencia, modulación, ni modo de paquete.

> **Estado actual (0.7.0):** este veredicto ya no aplica. C1–C4 están corregidos y el enlace RF ha transferido archivos completos verificados con SHA-256 (ver `docs/bitacora/BITACORA_2026-09-23_bringup_RF.md`).

---

## 🎯 Plan de Corrección Priorizado

> **Nota (2026-10-27):** plan histórico. En firmware 0.7.0, C1–C4 (frecuencia, modulación, `PKTCTRL0/PKTCTRL1`, lecturas de estado) están corregidos; ver la tabla de registros vigente más arriba.

```mermaid
graph TD
    subgraph "🔴 Firmware (Día 1)"
        F1["C1: Fix FREQ registers"] 
        F2["C2: Fix MDMCFG2 → 4-FSK"]
        F3["C3: Fix PKTCTRL0 → Fixed+CRC"]
        F4["C4: Fix status reg reads (|0xC0)"]
    end
    subgraph "🔴 Transport (Día 2)"
        T1["C5: Fix retry counter"]
        T2["C6: Add β for RTTVAR"]
        T3["M1: Fix double retransmit"]
        T4["M2: Add receive timeout limit"]
        T5["M5: Implement NACK handling"]
    end
    subgraph "🔴 Link (Día 2)"
        L1["C7: Remove rstrip null"]
        L2["C8: Fix interleaver length header"]
    end
    subgraph "🟠 Integración (Día 3)"
        I1["M6: Session state machine"]
        I2["M7: SQL injection fix"]
        I3["M8: Fix exception handling"]
        I4["Add FIFO management"]
    end
    F1 --> F2 --> F3 --> F4
    T1 --> T2 --> T3
    L1 --> L2
    F4 --> I4
    T3 --> I1
```

| # | Bug | Esfuerzo | Impacto |
|---|---|---|---|
| 1 | C1 — FREQ registers | 5 min | 🔴 Radio no sintoniza |
| 2 | C2 — MDMCFG2 modulation | 5 min | 🔴 Modulación incorrecta |
| 3 | C3 — PKTCTRL0 CRC+mode | 5 min | 🔴 Sin CRC HW + modo incorrecto |
| 4 | C4 — Status reg reads | 30 min | 🔴 SPI no lee correctamente |
| 5 | C5 — Retry counter | 15 min | 🔴 Reintentos infinitos |
| 6 | C6 — EWMA β | 10 min | 🔴 Timeout se adapta mal |
| 7 | C7 — rstrip null | 5 min | 🔴 Corrompe binarios |
| 8 | C8 — Interleaver length | 15 min | 🔴 Deinterleave incorrecto |
| 9 | M1 — Double retransmit | 10 min | 🟠 Desperdicio de ancho de banda |
| 10 | M2 — Infinite receive | 15 min | 🟠 Hang del receptor |
| 11 | M5 — NACK handling | 1-2 hrs | 🟠 Retransmisión reactiva |
| 12 | M6 — State machine | 2-3 hrs | 🟠 Trazabilidad |
| 13 | M7 — SQL injection | 15 min | 🟠 Seguridad |
| 14 | FIFO management | 3-4 hrs | 🟠 Paquetes > 64B en HW |

---

## 💡 Fortalezas del Proyecto

A pesar de los bugs, PTAC tiene una base arquitectónica sólida:

- ✅ **Arquitectura modular**: 4 capas bien separadas con abstracciones limpias
- ✅ **20/20 parámetros de config** correctos respecto al spec
- ✅ **Algoritmos core correctos**: RS, CRC-16, LZ4, SHA-256, HMAC todos implementados correctamente
- ✅ **10/10 smoke tests** cubiertos con 45 funciones
- ✅ **SQLite bien diseñado**: 3 tablas, WAL mode, foreign keys, índices
- ✅ **LoopbackRadio elegante**: Diseño con asyncio.Queue pairs, error injection, latency simulation
- ✅ **UI rica**: Dashboard con `rich` library, progress bars, link quality, métricas
- ✅ **Cross-platform**: Auto-detección de puerto serial, fallbacks por OS
- ✅ **HMAC-SHA256/64**: Cumple Ley 18.168 (autenticidad sin cifrado)
- ✅ **Pipeline TX completo**: Los 14 pasos del spec implementados end-to-end

> [!TIP]
> Los bugs críticos del firmware (C1-C4) son fixes de registros — **5-30 minutos** cada uno. Los bugs de transport (C5-C6) también son fixes puntuales. El proyecto está más cerca de funcionar de lo que parece.
