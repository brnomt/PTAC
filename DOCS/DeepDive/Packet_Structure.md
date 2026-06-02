# Technical Deep Dive: Packet Structure and Data Flows in PTAC

> **Technical Reference Document**  
> Project: PTAC (Critical File Transmission Protocol)  
> Module: Layer 1 & 2 (Physical & Link)  
> Status: Design Specification

---

## 1. Purpose and Context

Este documento desglosa la estructura binaria exacta de los paquetes en cada capa del stack PTAC, desde el payload de la aplicación hasta los símbolos de radiofrecuencia, incluyendo el protocolo de puente entre la Raspberry Pi Zero 2W y el Raspberry Pi Pico (RP2040).

---

## 2. Physical Layer (CC1101 Wire Format)

El transceptor CC1101 opera en modo "Fixed Packet Length". La estructura a nivel de hardware (lo que realmente modula la antena) es:

| Field | Size | Value / Description |
|---|---|---|
| **Preamble** | 4-24 bytes | `0xAA` o `0x55` para sincronización de reloj del receptor. |
| **Sync Word** | 2 bytes | `0xD391` (Configurado para minimizar falsos positivos). |
| **Length** | 1 byte | Longitud del payload (máx. 255 bytes). |
| **Address** | 1 byte | Dirección del nodo (0x00 para broadcast, o ID específico). |
| **Payload** | 1-255 bytes | El frame de la Capa de Enlace (PTAC Link Frame). |
| **CRC-16** | 2 bytes | CRC calculado por hardware del CC1101 (polinomio `0x1021`). |

*Nota*: El CC1101 descarta automáticamente paquetes con CRC de hardware inválido antes de generar una interrupción en el RP2040.

---

## 3. Link Layer (PTAC Link Frame)

Este es el payload que viaja dentro del campo "Payload" del CC1101. Su estructura es:

| Field | Size | Endianness | Description |
|---|---|---|---|
| **SOH** | 1 byte | N/A | Start of Header: `0x01`. Sincronización a nivel de software. |
| **Frame Type** | 1 byte | N/A | Tipo de frame (ej. `0x01` DATA, `0x02` ACK, `0x10` SESSION_OPEN). |
| **Sequence** | 2 bytes | Big-Endian | Número de secuencia del frame (0-65535). |
| **Payload Len** | 2 bytes | Big-Endian | Longitud del campo `Payload` (máx. `RS_NDATA`, ej. 178). |
| **Payload** | Variable | N/A | Datos entrelazados y codificados en RS (o datos de control ACK/NACK). |
| **CRC-16** | 2 bytes | Big-Endian | CRC-16-CCITT calculado por software sobre `Frame Type` hasta el final del `Payload`. |

**Presupuesto de Bytes (Byte Budget) para un frame DATA máximo:**
- Header: 1 (SOH) + 1 (Type) + 2 (Seq) + 2 (Len) = **6 bytes**.
- Payload: **178 bytes** (valor actual de `RS_NDATA` en `config.py`).
- CRC: **2 bytes**.
- **Total**: 186 bytes (encaja holgadamente en el límite de 255 bytes del CC1101).

---

## 4. Transport & Application Layer (Payload Structure)

Cuando el `Frame Type` es `DATA` (0x01), el campo `Payload` (antes de ser codificado por RS) contiene:

| Field | Size | Description |
|---|---|---|
| **Session ID** | 32 bytes | UUID string identificando la transferencia actual. |
| **Chunk Index** | 4 bytes | Índice del fragmento de archivo (permite reensamblaje). |
| **File Data** | Variable | Bytes crudos del archivo (comprimido con LZ4). |

Cuando el `Frame Type` es `FILE_META` (0x20), el payload es un string JSON codificado en UTF-8 con:
```json
{
  "name": "tactical_map.pdf",
  "size": 1048576,
  "sha256": "e3b0c44298fc1c149afbf4c8996fb924...",
  "timestamp": 1748486400.0
}
```
*(Ver `BUG-03`: Actualmente el hash se trunca a 16 caracteres hexadecimales en la implementación, reduciendo la garantía de integridad a 64 bits).*

---

## 5. UART Bridge Protocol (Pi Zero ↔ RP2040)

El RP2040 no interpreta los frames PTAC. Actúa como un puente transparente. La comunicación se gestiona mediante comandos de texto simples terminados en `\n` a 115200 bps.

### Comandos Pi Zero → RP2040
- `INIT\n`: Inicializa el CC1101 con los parámetros de `config.py` (frecuencia, modulación, potencia).
- `TX <len>\n<data>`: Transmite `<len>` bytes crudos por RF. El RP2040 responde `OK\n` o `ERR\n`.
- `RX\n`: Pone al CC1101 en modo escucha. Al recibir un paquete válido (CRC HW OK), el RP2040 envía: `RX <len>\n<data>`.
- `RSSI\n`: Devuelve la última medición de RSSI en dBm.
- `STATUS\n`: Devuelve el estado del chip (IDLE, TX, RX).

### Flujo de Transmisión Típico
1. Pi Zero construye el `Link Frame` (con RS + Interleaving + CRC-16 SW).
2. Pi Zero envía: `TX 186\n<186 bytes del frame>`.
3. RP2040 recibe por UART, escribe los 186 bytes en el FIFO del CC1101 vía SPI, y activa la transmisión.
4. RP2040 responde `OK\n` a la Pi Zero.

---

## 6. Design Justifications

1. **Big-Endian**: Elegido para consistencia con las convenciones de red y la facilidad de lectura en hex dumps durante el debugging.
2. **Separación de CRCs**: El CRC de hardware del CC1101 filtra el ruido blanco y errores de sincronización. El CRC-16 de software (CCITT) protege la integridad lógica del frame ante fallos del bus SPI o corrupción de memoria en el RP2040.
3. **Text-based UART**: Aunque menos eficiente que un protocolo binario, es extremadamente robusto para debugging. Un desalineamiento de bytes no corrompe permanentemente el estado del parser del RP2040, ya que busca el delimitador `\n`.

---

## 7. Cross-References
- `Interleaving.md`: Cómo el campo `Payload` es transformado antes de ser encapsulado en este frame.
- `Reed_Solomon.md`: Por qué el `Payload Len` está limitado a `RS_NDATA`.
- `BUG-01`: El orden crítico de aplicación del CRC-16 SW en relación con el FEC.
