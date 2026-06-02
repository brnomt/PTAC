# Technical Deep Dive: Selective-Repeat ARQ in PTAC

> **Technical Reference Document**  
> Project: PTAC (Critical File Transmission Protocol)  
> Module: Layer 3 (Transport)  
> Status: Design Specification (See also: `BUG-02` regarding EWMA timeout implementation)

---

## 1. Purpose and Context

Mientras que la Capa 2 (Reed-Solomon + Interleaving) maneja errores *dentro* de un bloque, la Capa 3 maneja la pérdida total de bloques o errores no corregibles. PTAC implementa un protocolo **Automatic Repeat Request (ARQ)** de tipo **Selective-Repeat (SR)** para garantizar la entrega confiable de todos los fragmentos de un archivo sin retransmitir datos que ya llegaron correctamente.

---

## 2. Theoretical Foundations: Selective-Repeat vs. Go-Back-N

- **Go-Back-N (GBN)**: Si se pierde el frame $N$, el receptor descarta $N$ y todos los frames posteriores, obligando al emisor a retransmitir desde $N$. Ineficiente en enlaces con alta latencia o pérdida de paquetes.
- **Selective-Repeat (SR)**: El receptor almacena en un buffer los frames que llegan fuera de orden (ej. $N+1$, $N+2$) y solo solicita la retransmisión del frame perdido ($N$). Es más complejo (requiere buffers en ambos extremos), pero maximiza el throughput en enlaces ruidosos.

---

## 3. PTAC Implementation Details

### Window Size and Sequence Numbers
- **Ventana Deslizante (Window Size)**: $W = 8$ frames.
- **Números de Secuencia**: 16 bits (0 a 65535). 
  - *Advertencia*: Ver `BUG-06`. El reensamblaje actual usa aritmética absoluta, lo que puede fallar por *wraparound* en archivos cercanos al límite de 7.5 MB (~56k chunks).
- **Condición de Ventana**: Para evitar ambigüedad, se debe cumplir $W \leq 2^{m-1}$, donde $m$ es el número de bits de secuencia. Con $m=16$, $W=8$ es ampliamente seguro.

### Frame Types (Transport Layer)
| Type | Hex | Direction | Purpose |
|---|---|---|---|
| `SESSION_OPEN` | 0x10 | TX → RX | Handshake inicial (SYN). |
| `FILE_META` | 0x20 | TX → RX | Metadatos del archivo (JSON: nombre, tamaño, hash SHA-256). |
| `DATA` | 0x01 | TX → RX | Fragmento de datos del archivo. |
| `ACK` | 0x02 | RX → TX | Confirmación positiva de un frame específico. |
| `NACK` | 0x03 | RX → TX | Solicitud explícita de retransmisión (frame perdido o corrupto). |
| `FILE_END` | 0x22 | TX → RX | Indicador de fin de transmisión. |
| `ABORT` | 0xFF | Bidireccional | Cancelación inmediata de la sesión. |

---

## 4. Timeout Management (EWMA)

Un timeout fijo es ineficiente: si es muy corto, genera retransmisiones innecesarias; si es muy largo, introduce latencia injustificada. PTAC está diseñado para usar un cálculo **Exponentially Weighted Moving Average (EWMA)**, similar a RFC 6298 (TCP):

1. **Muestra de RTT**: $RTT_{sample} = t_{ACK\_received} - t_{frame\_sent}$
2. **Smoothed RTT (SRTT)**: $SRTT = (1 - \alpha) \cdot SRTT + \alpha \cdot RTT_{sample}$  (donde $\alpha = 0.125$)
3. **RTT Variance (RTTVAR)**: $RTTVAR = (1 - \beta) \cdot RTTVAR + \beta \cdot |RTT_{sample} - SRTT|$ (donde $\beta = 0.25$)
4. **Timeout Calculado**: $RTO = SRTT + 4 \cdot RTTVAR$

*Estado Actual*: Ver `BUG-02`. La lógica EWMA existe en `FlowController`, pero el `SelectiveRepeatARQ` actual utiliza un `ack_timeout` fijo de 2 segundos. La inyección del controlador dinámico es un trabajo pendiente.

---

## 5. Session State Machine

El flujo de una transferencia sigue esta máquina de estados estricta:

```text
[IDLE] 
  │ (TX: SESSION_OPEN)
  ▼
[SYN_SENT] ──(Timeout 3s)──> [FAILED]
  │ (RX: ACK/SESSION_OPEN)
  ▼
[SYNCED] 
  │ (TX: FILE_META)
  ▼
[TX_DATA / RX_DATA] ◄──(NACK / Timeout)──┐
  │ (Ventana deslizante activa)          │
  │ (Buffer de reensamblaje en RX)       │
  ▼                                      │
[WAIT_END]                               │
  │ (TX/RX: FILE_END)                    │
  ▼                                      │
[COMPLETED] ◄────────────────────────────┘
  │ (Verificación SHA-256 final)
  ▼
[CLOSED]
```

---

## 6. Trade-offs and Limitations

| Aspect | Impact in PTAC | Mitigation / Justification |
|---|---|---|
| **Buffer Memory** | El receptor debe almacenar frames fuera de orden hasta que llegue el hueco. | Con $W=8$ y payloads de ~140 bytes, el buffer máximo es ~1.1 KB, trivial para la Pi Zero. |
| **Latencia por NACK** | Un frame perdido añade al menos 1 RTT (ida y vuelta) de retraso. | Aceptable para archivos; el FEC de Capa 2 minimiza la frecuencia de NACKs. |
| **Duplicados** | Ver `BUG-07`. Los frames retransmitidos que llegan después de ser ACKeados pueden generar NACKs espurios si no se filtran correctamente. | El receptor debe enviar ACK (no NACK) para secuencias ya confirmadas (`seq < _recv_expected`). |

---

## 7. Cross-References
- `Packet_Structure.md`: Formato binario de los frames ARQ.
- `BUG-02`: Estado pendiente de la integración del timeout EWMA.
- `BUG-06`: Riesgo de wraparound en secuencias de 16 bits.
