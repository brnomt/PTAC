# Bitácora — 2026-10-05 · Throughput 14,9 → ~32 kbps, telemetría y GUI

**Resultado del día: el enlace RF pasó de 14,9 kbps (medido 2026-09-23) a un pico
observado de ~32 kbps en las transferencias reales, y una transferencia de 2,72 MB
(un `.mp3`) se completó de punta a punta con SHA-256 OK.**
El día atacó, en orden, el cuello de botella que la bitácora anterior había dejado
identificado (el framing host↔Pico), añadió telemetría local con analizador, y un
launcher gráfico. Sobre el cierre, el operador reportó que el archivo llegaba con el
nombre truncado y sin extensión — corregido en el mismo día.

Commits: `690bc59` → `43a63a4`. Firmware `0.4.2` → `0.6.0`. Tests: 123 → 236.

---

## 1. Lo que se logró

| Prueba | Resultado |
|---|---|
| **Pico observado por el operador** en las transferencias reales | **~32 kbps** |
| Transferencia real `.mp3` de **2,72 MB** | **completa, SHA-256 OK** |
| Métricas TX de esa transferencia (sesión `38b6226d…`) | 19,9 kbps promedio, FER 9,3 %, PDR 90,6 %, LQI 48,3, RSSI −44,8 dBm, Δf −76,6 kHz |
| Benchmark de banco 500 KB, SHA-256 OK (`perf: block ACK`) | 65,5 kbps reportado en el commit (canal limpio; ver nota) |
| Enlace RF, 500 KB, SHA-256 OK (`continuous RX`) | 18,5 kbps, 1 retx / 3090 frames |
| Loopback con 10 % de pérdida real por trama | completa en 12–42 s (vs 46–56 s con ACK por trama) |

> **Nota sobre las cifras de throughput.** El número que importa es el **~32 kbps que
> vio el operador en el panel**. La telemetría registró un pico *instantáneo* de
> 82,8 kbps, pero ese campo es `Δbytes/Δt` entre dos muestras: con **block ACK** los
> bytes llegan en ráfagas de bloque, así que el cociente se dispara con el tamaño del
> bloque y **no** es throughput sostenido — no debe citarse como pico. El 65,5 kbps del
> commit `bea60bd` es un **benchmark de banco** (500 KB, SHA-256 OK) en el que el canal
> estaba limpio; en las corridas reales del operador la tasa fue bastante menor, con
> FER alto. Queda como pendiente reconciliar ambas mediciones (§4).

La transferencia real del `.mp3` (`Alex Warren - PASSENGER … .mp3`) necesitó varios
intentos — sesiones de 21:03 a 21:21, con dos `failed` y cuatro `transferring` antes
de la `completed`. El promedio de 19,9 kbps con FER 9,3 % está muy por debajo del
benchmark de 65,5: el enlace de esa corrida no estaba limpio (ver §4).

---

## 2. Cambios del día, con su causa

### 2.1 El framing USB-CDC deja de leer byte a byte (firmware 0.6.0)

Es exactamente el cuello que la bitácora 2026-09-23 §4.1 había medido y dejado
pendiente: `read(1)` por byte porque USB-CDC no expone cuántos bytes hay disponibles
en `stdin` → 0,084 ms/byte → ~20 ms de framing por trama de 245 B.

Ahora el payload se lee con **un solo `read(n)`** tras validar la cabecera, acotado
por `MAX_PAYLOAD`; si el host muere a mitad de trama se pierde un comando y se
resincroniza. Medido: **245 B `CMD_TX`: 41,5 → 15,4 ms**.

### 2.2 El GC de MicroPython fuera del camino crítico

El recolector asignaba memoria dentro del loop y volvía a provocar los `TX FIFO
underflow` ya vistos en el bring-up. Ahora el GC automático está **desactivado** en el
loop de comandos, con un `gc.collect()` deliberado **antes de cada TX** (cada 16
comandos, backstop a 48) que nunca recolecta mientras un paquete puede estar en el
aire; se re-habilita al salir al REPL. Remueve ~6,6 ms por trama.

### 2.3 Block ACK: la ganancia grande (ventana 8 → 16)

Un ACK por trama obligaba a una conmutación RX/TX por trama — el mecanismo del
colapso por congestión de la bitácora §2.6. Ahora el receptor responde **una vez por
bloque** (`ARQ_ACK_EVERY = 16`): al cerrar el bloque, al reparar, o tras una pausa de
~3 gaps; y emite un gap-NACK al final del bloque si quedaron huecos. El emisor
transmite el bloque completo antes de escuchar y se detiene en el límite hasta que lo
confirman (avanzando `next_seq` antes del `await` de TX, o el listener le robaba el
radio una ventana completa por bloque). Ambos nodos deben correr esta versión.

Medido en el **benchmark de banco**: 65,5 kbps con 5 retx en 3104 frames (500 KB,
canal limpio — ver la nota sobre cifras de throughput en §1). En loopback con 10 % de
pérdida real de trama en ambos sentidos, completa en 12–42 s contra 46–56 s con ACK
por trama.

### 2.4 Continuous RX y registros volátiles (firmware 0.5.1 / 0.5.2)

- Las lecturas de estado y los strobes quedaron **sin asignación** (287 → ~130 µs), y
  el drenado del RX lee el byte de longitud y el resto en un solo paso: el FIFO de
  64 B sólo da 2 ms a 250 kbps, y perder ese margen descartaba respuestas.
- `FREQEST`/`RSSI`/`MARCSTATE` **se mueven solos** mientras el radio queda en RX (la
  verificación de errata de doble lectura nunca coincidía y lanzaba
  «SPI status read unstable» a mitad de transferencia). Se leen con reintentos
  acotados, conservando el último valor y **sin lanzar**.
- `CMD_RX` responde `[RSSI][LQI|CRC][FREQEST]`, así la calidad viaja **por trama**;
  se mantiene un `CMD_RXINFO` de respaldo 1/s para firmware viejo (probar por trama
  bajaba el throughput 14,5 → 3,5 kbps).
- La guarda de respuesta pasa a **2 ms** con firmware ≥ 0.5.2 y 20 ms si no
  (`--reply-guard-ms` en modo auto): 14,7 → **18,5 kbps**.
- `ARQ.send()` ahora **falla ruidoso** cuando su tarea de envío/listener muere — antes
  colgaba para siempre sin loguear nada («la transmisión muere a los 2-3 min»). La
  recuperación de errores TX/RX manda **`CMD_INIT`**, no `CMD_RESET` (un `SRES` pelado
  dejaba el radio sin configurar y todo comando posterior fallaba).

### 2.5 Telemetría local (commit `22814da`)

Nuevo `ptac/app/telemetry.py`: muestreo concurrente del estado de la transmisión,
volcado a `ptac_telemetry.jsonl` (JSON Lines, `flush` por muestra, `fsync` periódico)
y panel ANSI de 2 líneas. Es **estrictamente de sólo lectura**: no transmite, no toca
el protocolo, no hace I/O de radio en el lazo. Se activa por defecto en `send`/
`receive`/`test` con `--telemetry-file`/`--telemetry-interval-ms`/`--no-telemetry`.

Se sumaron dos herramientas: `tools/telemetry_demo.py` (enlace simulado + lector
concurrente) y `tools/telemetry_analyze.py` (estadística, matriz de correlación de
Pearson y análisis de lag, con reporte HTML **sin dependencias**). Del día quedó un
`ptac_telemetry.jsonl` con 10 corridas y 4321 muestras.

### 2.6 Launcher GUI (commit `43a63a4`, card #78)

Interfaz Tkinter que es un **wrapper** del TUI, no un camino nuevo: ambos producen el
mismo diccionario de lanzamiento y `main.py` los despacha a los mismos `cmd_*`.

```
python3 main.py --tui      # TUI actual (textual)
python3 main.py            # GUI (Tkinter); cae a la TUI si falta Tk o display
python3 main.py <cmd>      # sin lanzador, despacho directo
```

Pestaña **Básico** con paridad de campos del TUI y botones «Examinar…» (selector del
SO) para archivo y directorio; pestaña **Avanzado** con los flags que el TUI no expone
(station, reply guard, telemetría, logging, config, parámetros de `test`) y una
sección de herramientas (analizar telemetría, ver sesiones, calibrar par). Validación
del lado GUI, incluida la **clave HMAC hex de longitud par** que al TUI le faltaba
(card #77). 15 tests nuevos.

### 2.7 Nombre de archivo truncado perdía la extensión (reporte del operador)

Al recortar el nombre para que el JSON de `FILE_META` cupiera en un payload ARQ, el
corte era `[:n]`, es decir **desde la cola** — donde vive la extensión. El receptor
guardaba `cancion` en vez de `cancion.mp3` y había que renombrarlo a mano.

El presupuesto es chico y depende del resto del metadata: ~60–66 B con `{f,s,c,h}`,
~44–50 B si viaja `o` (el `station`, que en `cmd_send` **siempre** se rellena con el
hostname), y ~21–27 B si además viaja el tag HMAC `m`.

Fix: `fit_filename()` (en `ptac/app/file_transfer.py`) recorta el **stem** y conserva
la extensión, en frontera de bytes UTF-8 (BUG-33). `canción…mp3` de 54 B con 21 B de
presupuesto pasa de `mi_cancion_favorita_e` a `mi_cancion_favori.mp3`. 6 tests
nuevos, incluido un loopback end-to-end que verifica que el `.mp3` llega con
extensión y byte-idéntico.

---

## 3. Lecciones que conviene no perder

1. **El cuello estaba donde la bitácora anterior lo dejó escrito.** No fue el radio ni
   la FEC: fue leer el USB-CDC byte a byte. Una medición buena de ayer vale más que
   una teoría nueva de hoy.
2. **Amortizar el ACK fue la ganancia grande.** El block ACK no añadió mecanismo
   nuevo: reutiliza la marca acumulativa que ya existía y convierte N conmutaciones
   RX/TX en una. El techo de un enlace half-duplex TDD está en las conmutaciones.
3. **Medir, luego teorizar — ahora con correlación.** La telemetría con Pearson y lag
   permite ver la caída de kbps alineada con `FREQEST`/FER en vez de intuirla.
4. **Un wrapper que comparte el camino de ejecución** (mismo dict → mismos `cmd_*`)
   evita que dos interfaces diverjan; la GUI no reimplementó lógica.

---

## 4. Pendientes, en orden de prioridad

- **Reconciliar las cifras de throughput.** El pico que el operador vio en el panel
  fue **~32 kbps**; el commit reporta 65,5 kbps de banco y la telemetría un pico
  *instantáneo* de 82,8 (artefacto de muestreo, §1). Hay que decidir cuál es la cifra
  representativa, arreglar la métrica instantánea de la telemetría (que con block ACK
  sobreestima) y re-medir. FER 9,3 % y Δf −76,6 kHz en la corrida real apuntan a la
  portadora / al enlace degradado (acantilado §2.4 de la bitácora anterior) y no al
  framing. Correr `tools/telemetry_analyze.py` sobre el `.jsonl` de la sesión y revisar
  `tput_kbps` ↔ `freq_dev_khz`/`fer`.
- **Alcance real 10–50 m.** Todo lo del día se midió a centímetros.
- **Calibración automática por par** (card #76): elimina el script manual de
  `freq_calibrate.py`, y probablemente sea lo que explica el Δf de la sesión fallida.
- **HMAC**: cablear `cfg.HMAC_KEY`/`hmac_enabled` de la config YAML (card #77).
- **Reducir el `session_id` en el aire** (32 hex ASCII por trama) — barato en
  throughput, sin tocar el formato.
