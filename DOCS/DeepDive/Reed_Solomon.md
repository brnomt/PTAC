# Technical Deep Dive: Reed-Solomon FEC in PTAC

> **Technical Reference Document**  
> Project: PTAC (Critical File Transmission Protocol)  
> Module: Layer 2 (Link)  
> Status: Design Specification (See also: `BUG-04` regarding documentation vs. code parameter alignment)

---

## 1. Purpose and Context

En canales de RF ruidosos, los códigos de Corrección de Errores hacia Adelante (Forward Error Correction, FEC) son esenciales para recuperar datos sin requerir retransmisiones constantes. PTAC utiliza códigos **Reed-Solomon (RS)** sobre el campo de Galois GF(2⁸), lo que permite tratar cada byte (8 bits) como un único símbolo. Esto es ideal para corregir **errores en ráfaga** (burst errors), ya que una ráfaga de bits corruptos a menudo afecta solo unos pocos símbolos (bytes) completos.

---

## 2. Theoretical Foundations

Un código Reed-Solomon se denota como **RS(n, k)**, donde:
- **$n$**: Longitud total del bloque de código en símbolos (bytes).
- **$k$**: Número de símbolos de datos útiles (payload).
- **$2t = n - k$**: Número de símbolos de paridad (redundancia).
- **$t$**: Capacidad máxima de corrección de errores (símbolos erróneos por bloque).

El código opera en el campo finito **GF(2⁸)**, donde cada símbolo es un byte (0-255). Las operaciones matemáticas (suma, multiplicación, división) se realizan mediante aritmética de polinomios con módulo un polinomio primitivo (típicamente $x^8 + x^4 + x^3 + x^2 + 1$).

---

## 3. PTAC Implementation Details

### Parámetros Configured
Aunque la documentación inicial menciona RS(255, 193), la implementación actual en `ptac/config.py` utiliza un **código acortado (shortened code)**: **RS(240, 178)**.
- $n = 240$ (Longitud del codeword)
- $k = 178$ (Datos útiles)
- $2t = 62$ (Símbolos de paridad)
- $t = 31$ (Capacidad de corrección: hasta 31 bytes erróneos por bloque)

### Shortened Code & Virtual Padding
El estándar RS opera naturalmente en bloques de 255 bytes. Para usar bloques más pequeños (240 bytes), el codificador "pretende" que los primeros 15 bytes son ceros (padding virtual). Estos ceros **no se transmiten**, pero el algoritmo de codificación los incluye en el cálculo de la paridad. En el receptor, el decodificador añade los ceros virtuales antes de procesar los síndromes, logrando la misma capacidad de corrección con menor overhead de transmisión.

### Overhead y Coding Gain
- **Overhead**: $(240 - 178) / 178 \approx 34.8\%$ (o $62/178$). Se sacrifica ~35% de throughput a cambio de robustez.
- **Coding Gain**: Aproximadamente **6.7 dB**. Esto significa que el sistema puede operar con una relación Señal/Ruido (SNR) 6.7 dB más baja que un sistema sin FEC para lograr la misma tasa de error (BER).

---

## 4. Decoding Pipeline (Receiver)

Cuando el receptor obtiene un bloque potencialmente corrupto, ejecuta el siguiente pipeline matemático:

1. **Cálculo de Síndromes ($S_i$)**: Evalúa el polinomio recibido en las raíces del polinomio generador. Si todos los síndromes son 0, no hay errores.
2. **Algoritmo de Berlekamp-Massey**: Utiliza los síndromes para encontrar el **Polinomio Localizador de Errores** ($\Lambda(x)$), cuyas raíces indican las posiciones de los errores.
3. **Búsqueda de Chien (Chien Search)**: Evalúa $\Lambda(x)$ en todos los elementos de GF(2⁸) para encontrar las raíces (posiciones de los errores).
4. **Algoritmo de Forney**: Calcula la magnitud del error en cada posición identificada y los corrige sumando (XOR) el valor de error al símbolo corrupto.

*Nota de rendimiento*: En la Raspberry Pi Zero 2W, este proceso para un bloque de 240 bytes toma menos de 1 ms, siendo totalmente viable en tiempo real para un throughput de ~170 kbps.

---

## 5. Trade-offs and Limitations

| Aspect | Impact in PTAC | Mitigation / Justification |
|---|---|---|
| **Throughput Penalty** | ~35% de los bytes transmitidos son paridad. | Aceptable para archivos críticos donde la integridad > velocidad. |
| **Error Floor** | Si un bloque tiene >31 errores, el decodificador falla o, peor, "corrige" hacia un codeword válido pero incorrecto (decoding failure). | Mitigado por el **Interleaving** (dispersa ráfagas) y el **CRC-16** externo (detecta fallos de decodificación). |
| **Computational Load** | Berlekamp-Massey es $O(t^2)$. | Delegado a la Pi Zero 2W (ARM Cortex-A53), no al RP2040. |

---

## 6. Cross-References
- `Interleaving.md`: Cómo los bloques RS se dispersan para proteger contra ráfagas >31 bytes.
- `BUG-04`: Discrepancia documentada entre RS(255,193) en especificaciones y RS(240,178) en `config.py`.
