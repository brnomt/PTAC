# Profundización Técnica: Block Interleaving en PTAC

> **Documento de Referencia Técnica**  
> Proyecto: PTAC (Protocolo de Transmisión de Archivos Críticos)  
> Módulo: Capa 2 (Enlace)  
> Estado: Especificación de diseño (Ver también: `BUG-01` para estado actual del pipeline CRC/FEC)

---

## 1. Propósito y Contexto

En canales de radiofrecuencia (RF) reales, especialmente en bandas ISM de 433 MHz en entornos de catástrofe, los errores de transmisión no suelen distribuirse de manera uniforme o aleatoria. Tienden a agruparse en **ráfagas de error** (*burst errors*) causadas por:
- Interferencia impulsiva (chispas de motores, conmutación de relés).
- Desvanecimiento por multitrayectoria (*multipath fading*).
- Bloqueos físicos transitorios.

Un código de Corrección de Errores hacia Adelante (FEC) como Reed-Solomon es excelente corrigiendo errores aleatorios, pero puede saturarse si una ráfaga corrompe más símbolos de los que su capacidad de corrección ($t$) permite en un solo bloque. 

El **Block Interleaving** (entrelazado por bloques) resuelve este problema dispersando los datos de un bloque FEC a través de múltiples bloques de transmisión. Convierte una ráfaga de errores consecutivos (catastrófica para un solo bloque) en errores aleatorios aislados (fácilmente corregibles por el FEC).

---

## 2. Fundamentos Teóricos

El interleaving en PTAC utiliza una matriz bidimensional. El proceso se define por dos operaciones inversas:

1. **Interleave (TX)**: Escritura por filas (*row-write*), lectura por columnas (*column-read*).
2. **Deinterleave (RX)**: Escritura por columnas (*column-write*), lectura por filas (*row-read*).

### Parámetros del Sistema PTAC
- **Profundidad ($D$)**: `INTERLEAVE_DEPTH = 16` (configurado en `ptac/config.py`).
- **Tamaño de bloque RS**: 255 bytes (con 193 bytes de datos y 62 de paridad, o su versión acortada 240/178).
- **Mecanismo de padding**: Si los datos no son múltiplo exacto de $D$, se rellenan con bytes nulos (`\x00`) antes de entrelazar. La longitud original se preserva en un header de 2 bytes (`>H`) para recuperar el tamaño exacto al deinterleaving.

---

## 3. Ejemplo Práctico Paso a Paso

Para visualizar el mecanismo, simplificaremos los bloques a 4 bytes de longitud y una profundidad $D = 4$.

### Estado Inicial (Post Reed-Solomon Encode)
Tenemos 4 bloques de datos ya protegidos por FEC:
- Bloque 1: `A B C D`
- Bloque 2: `E F G H`
- Bloque 3: `I J K L`
- Bloque 4: `M N O P`

### Paso A: Interleaving (Escritura por filas)
El algoritmo construye la siguiente matriz:
```text
Fila 1:  A  B  C  D   (Proviene del Bloque 1)
Fila 2:  E  F  G  H   (Proviene del Bloque 2)
Fila 3:  I  J  K  L   (Proviene del Bloque 3)
Fila 4:  M  N  O  P   (Proviene del Bloque 4)
```

### Paso B: Transmisión (Lectura por columnas)
El sistema lee la matriz columna por columna y envía estos nuevos bloques al canal RF:
- Bloque TX 1 (Col 1): `A E I M`
- Bloque TX 2 (Col 2): `B F J N`
- Bloque TX 3 (Col 3): `C G K O`
- Bloque TX 4 (Col 4): `D H L P`

### Paso C: Ocurrencia de una Ráfaga de Error
Supongamos que una interferencia corrompe los primeros 4 bytes consecutivos de la transmisión. Los bytes `A`, `E`, `I` y `M` se reciben corruptos (representados como `X`, `Y`, `Z`, `W`).

Flujo recibido: `[X, Y, Z, W]`, `[B, F, J, N]`, `[C, G, K, O]`, `[D, H, L, P]`

### Paso D: Deinterleaving (Reconstrucción en RX)
El receptor escribe los datos recibidos **por columnas** para reconstruir la matriz:
```text
Col 1:  X  Y  Z  W   (Bytes corruptos)
Col 2:  B  F  J  N
Col 3:  C  G  K  O
Col 4:  D  H  L  P
```
Luego, lee la matriz **por filas** para recuperar los bloques originales:
- Bloque RX 1: `X B C D` → **1 error** (el byte `A`)
- Bloque RX 2: `Y F G H` → **1 error** (el byte `E`)
- Bloque RX 3: `Z J K L` → **1 error** (el byte `I`)
- Bloque RX 4: `W N O P` → **1 error** (el byte `M`)

### Resultado
En lugar de tener un bloque con 4 errores (que podría exceder la capacidad de corrección $t$ del RS), ahora tenemos cuatro bloques con 1 error cada uno. El decodificador Reed-Solomon corrige estos errores aislados trivialmente.

---

## 4. Integración en el Pipeline de PTAC

### Pipeline de Transmisión (TX) Ideal
1. **Aplicación**: Compresión LZ4 + Hash SHA-256.
2. **Transporte**: Fragmentación en chunks de tamaño máximo `RS_NDATA`.
3. **Enlace (FEC)**: Codificación Reed-Solomon (`rs.encode`).
4. **Enlace (Interleaving)**: Entrelazado del bloque codificado (`il.interleave`).
5. **Enlace (Protección)**: Cálculo de CRC-16 sobre el payload ya entrelazado *(Nota: Ver BUG-01, el orden de validación CRC vs FEC requiere ajuste para que el FEC pueda corregir antes de que el CRC rechace la trama)*.
6. **Física**: Envío del stream de bytes opaco vía UART (115200 bps) al RP2040.

### Pipeline de Recepción (RX) Ideal
1. **Física**: Recepción del stream de bytes opaco desde el RP2040 vía UART.
2. **Enlace (Validación)**: Verificación de CRC-16.
3. **Enlace (Deinterleaving)**: Desentrelazado del payload (`il.deinterleave`).
4. **Enlace (FEC)**: Decodificación y corrección Reed-Solomon (`rs.decode`).
5. **Transporte**: Reensamblaje de chunks y control ARQ.

---

## 5. Interacción con el Hardware (RP2040)

Es crítico entender que el **RP2040 actúa como una "tubería ciega" (*dumb pipe*)**. 

- **No realiza entrelazado**: Todas las operaciones de `interleave` y `deinterleave` se ejecutan en la Raspberry Pi Zero 2W (Python).
- **Justificación**: El entrelazado requiere buffers de memoria y operaciones de reordenamiento de matrices que, si bien son factibles en el RP2040, consumirían ciclos de CPU y SRAM valiosos que deben dedicarse al timing estricto del SPI con el CC1101 y al manejo de interrupciones UART.
- **Flujo de datos**: La Pi Zero envía el bloque ya entrelazado como un stream continuo de bytes. El firmware del Pico simplemente lee del buffer UART y escribe en el FIFO del CC1101, sin interpretar el contenido.

---

## 6. Trade-offs y Limitaciones

| Aspecto | Impacto en PTAC | Mitigación / Justificación |
|---|---|---|
| **Latencia añadida** | ~130 ms de retraso por el buffering de la matriz (depth 16). | Aceptable para transferencia de archivos. No apto para streaming de voz en tiempo real. |
| **Overhead de Memoria** | Requiere asignar un `bytearray` del tamaño del bloque entrelazado en la Pi Zero. | La Pi Zero 2W tiene 512 MB de RAM, por lo que este overhead es despreciable. |
| **Ineficacia contra errores aislados** | Si los errores son verdaderamente aleatorios y dispersos, el interleaving no aporta beneficio (solo añade latencia). | Por eso se usa en conjunto con Reed-Solomon: RS maneja lo aleatorio, Interleaving maneja las ráfagas. |
| **Padding** | Añade bytes nulos al final si la longitud no es múltiplo de $D$. | El header de 2 bytes (`original_len`) garantiza que estos bytes se recorten limpiamente en el RX sin corromper el archivo final. |

---

## 7. Referencias Cruzadas y Próximos Documentos

Este documento es parte de una serie de especificaciones técnicas profundas (*Deep Dives*) que complementan al `PTAC.md` principal.

- **Reed-Solomon.md** *(Pendiente)*: Detalle del código RS(255,193), polinomios de Galois y algoritmo de Berlekamp-Massey.
- **ARQ_Selective_Repeat.md** *(Pendiente)*: Máquina de estados, ventana deslizante y cálculo EWMA de timeouts.
- **Estructura_de_Paquetes.md** *(Pendiente)*: Desglose byte a byte de los headers, tipos de frame y flujo UART.
- **Persistencia.md** *(Pendiente)*: Esquema SQLite, modo WAL y trazabilidad de sesiones.

> **Nota de Mantenimiento**: Cualquier cambio en `INTERLEAVE_DEPTH` en `ptac/config.py` debe reflejarse inmediatamente en este documento y validarse con las pruebas de inyección de ráfagas en `tests/test_ptac.py`.
