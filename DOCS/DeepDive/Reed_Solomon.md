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

## 4. Error Detection: ¿Cómo "sabe" RS que hay un byte malo?

Reed-Solomon no recibe una lista de "bytes buenos" y "bytes malos". Opera mediante un proceso puramente algebraico en tres fases: **detección → localización → corrección**.

### Fase 1: Detección por Síndromes

El codificador RS insertó 62 bytes de paridad calculados matemáticamente sobre los 178 bytes de datos originales mediante evaluación de un polinomio generador $g(x)$ en el campo GF(2⁸). En el receptor, cada bloque recibido (datos + paridad) se evalúa nuevamente en puntos fijos del campo: las raíces de $g(x)$. Los resultados de esta evaluación son los **síndromes** $S_0, S_1, …, S_{2t-1}$.

- **Si todos los $S_i = 0$** → El polinomio recibido es idéntico al transmitido. No hay errores. El bloque se entrega limpio sin más procesamiento.
- **Si cualquier $S_i \neq 0$** → Hay corrupción. Pero el sistema aún **no sabe dónde** están los bytes corruptos ni cuántos son. Solo sabe que algo cambió.

**Analogía útil**: Imagina que el transmisor evaluó un polinomio secreto $f(x)$ en 62 puntos distintos y te envió tanto los datos como esos 62 valores. Tú vuelves a evaluar los datos recibidos en los mismos 62 puntos. Si algún valor no coincide, sabes que hubo alteración. La diferencia entre el valor esperado y el recibido es el síndrome.

### Fase 2: Localización (Berlekamp-Massey + Chien Search)

Una vez confirmada la existencia de errores vía síndromes, el **Algoritmo de Berlekamp-Massey** construye —exclusivamente a partir de los valores de los síndromes— el **Polinomio Localizador de Errores** $\Lambda(x)$. Este polinomio tiene la propiedad de que sus raíces revelan las posiciones exactas de los bytes corruptos dentro del bloque.

La **Búsqueda de Chien** evalúa $\Lambda(x)$ byte por byte sobre todos los elementos de GF(2⁸). Cada vez que $\Lambda(\alpha^i) = 0$, la posición $i$ del bloque contiene un error. Este paso determina cuántos bytes están corruptos y exactamente en qué offsets del buffer.

### Fase 3: Corrección (Forney Algorithm)

Con las posiciones ya identificadas, el **Algoritmo de Forney** calcula la **magnitud del error** en cada posición: el valor XOR que debe aplicarse al byte corrupto para restaurarlo al original.

**Condición de fallo**: Si el número de errores excede $t = 31$, el sistema de ecuaciones no tiene solución única. El decodificador puede:
- Fallar explícitamente (lanzar `FECDecodeError` → se escala al ARQ para retransmisión).
- **Miscorregir** (decoding failure): encontrar un codeword válido que no es el original. Para detectar esto, PTAC delega en el CRC-16 externo y en la verificación SHA-256 final. Si RS "corrige" hacia datos incorrectos, el CRC-16 de capa de enlace o el hash de capa de aplicación lo revelarán.

### Resumen Visual del Pipeline RS en RX

```
Bloque recibido (240 bytes, posiblemente corrupto)
        │
        ▼
┌──────────────────┐
│ 1. Cálculo de    │   Evalúa en raíces de g(x)
│    Síndromes      │   → ¿Todos S_i = 0?
└──────┬───────────┘
       │
  ┌────┴────┐
  │ SÍ       │ NO
  ▼          ▼
 SIN       ┌──────────────────┐
 ERRORES   │ 2. Berlekamp-    │   Construye Λ(x)
           │    Massey         │   desde síndromes
           └──────┬───────────┘
                  ▼
           ┌──────────────────┐
           │ 3. Búsqueda de   │   Evalúa Λ(α^i)
           │    Chien          │   → posiciones error
           └──────┬───────────┘
                  ▼
           ┌──────────────────┐
           │ 4. Forney         │   Magnitud del error
           │    Algorithm       │   → XOR en cada posición
           └──────┬───────────┘
                  ▼
           Bloque corregido (≤31 errores reparados)
```

### Rendimiento

En la Raspberry Pi Zero 2W, este pipeline completo para un bloque de 240 bytes toma **menos de 1 ms** (~675 µs estimados para el RP2040; el Cortex-A53 de la Pi Zero es sustancialmente más rápido), siendo totalmente viable en tiempo real para un throughput de ~170 kbps.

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
