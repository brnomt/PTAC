# Bitácora — 2026-09-23 · Puesta en marcha del enlace RF

**Resultado del día: primeras transferencias de archivo completas por aire, verificadas con SHA-256.**
Antes de esta sesión ningún paquete de más de 63 bytes había cruzado el enlace, y
por lo tanto ninguna trama del protocolo real (el SYN son 149 B, el FILE_META
229 B, los DATA 245 B) podía llegar jamás.

Commits: `dfecffb` → `327985d`. Firmware `0.3.2` → `0.4.2`. Tests: 108 → 123.

---

## 1. Lo que se logró

| Prueba | Resultado |
|---|---|
| Archivo de 258 B, 3 chunks | completo, SHA-256 idéntico |
| `demo.txt` 19 KB (comprime a 131 B) | completo, SHA-256 idéntico |
| **20 KB incompresibles, 146 chunks** | completo, 11,1 s, 14,4 kbps, 0 retransmisiones |
| **200 KB incompresibles, 1452 frames** | completo, 107 s, 14,9 kbps, 0 retransmisiones |
| 2 MB, 14 494 chunks | 2868 chunks sin una retransmisión antes de cortar la prueba a mano |
| Archivos de 2 KB y 11 KB (operador, nodo A → B) | completos |
| Enlace crudo A↔B, 229 B por trama | 100% bit-perfect en ambas direcciones |

Nodos: dos Pi Pico *knockoff* con CC1101 a 433,95 MHz, 2-GFSK, 250 kbps.
Serial `152a3f44e8422484` (nodo A) y `d26614a5cf181c28` (nodo B).

---

## 2. Causas raíz encontradas, con su evidencia

Diez defectos, ninguno de ellos en el lugar donde el diagnóstico previo los
ubicaba. El orden es el de descubrimiento, que también es el orden en que se
desbloquearon unos a otros.

### 2.1 BUG-40 no era el USB-CDC: era Ctrl-C

El informe previo daba por verificada una carrera de servicio del USB-CDC
(clase MicroPython #4155). Era incorrecto. `CMD_RX` valía `0x03`, que es Ctrl-C:
MicroPython **descarta** ese byte en `stdin` y agenda un `KeyboardInterrupt`,
así que el opcode nunca llegaba, los 4 bytes restantes se parseaban corridos
(`length = 0xD000 = 53248`) y `sys.stdin.buffer.read()` —que bloquea hasta
juntar los n bytes, ignorando cualquier deadline— dejaba el firmware mudo para
siempre, ni siquiera contestando `CMD_VER`.

Reproducido en software: `tests/test_firmware_framing.py` corre `main()` contra
un CDC falso que filtra el carácter de interrupción, y con el firmware anterior
termina exactamente en `read(53248)`.

Fix: `micropython.kbd_intr(-1)` mientras el loop binario es dueño del puerto,
`kbd_intr(3)` al salir; lectura de a un byte por poll; longitud acotada con
resincronización. `CMD_RX` se movió a `0x13` por defensa en profundidad.

Corolario que nadie había notado: **cualquier `0x03` dentro de un payload de TX
se borraba en silencio**, incluido `FrameType.NACK = 0x03`.

### 2.2 GDO0 no está cableado — y era el techo de 64 bytes

`tools/gdo_wiring_probe.py`, forzando los pines desde el chip:

```
config registers mismatched: 0 of 46
IOCFG0 forzado ALTO → GP6=0  GP7=0     ← el GDO0 del chip no llega a ningún pin
IOCFG2 forzado ALTO → GP6=1  GP7=0     ← GP6 es en realidad el GDO2
```

`receive()` esperaba GP6 creyendo que llevaba `IOCFG0=0x06` ("sync word
detectado"). Lleva `IOCFG2=0x07` ("paquete recibido con CRC OK"), que **nunca se
activa con un payload mayor al FIFO de 64 bytes**, porque el FIFO desborda antes
de que el paquete termine. De ahí el corte exacto en 63 bytes: los cortos
llegaban perfecto y todo lo demás era invisible, reportado como
`no sync word detected` con el transmisor a -55 dBm.

Fix: la recepción se maneja por SPI (`RXBYTES`, y `PKTSTATUS` bit 3 para el
sync). No se lee ningún pin GDO, así que funciona con cualquiera de los dos
cableados y sin retrabajar placas. El test construye el driver con un pin que
**explota si alguien lo lee**.

### 2.3 El recolector de basura de MicroPython corrompía paquetes

Los `TX FIFO underflow` no eran aleatorios; el patrón los delató: paquetes 63,
77, 91, 105, 119 — cada 14, cada 6 segundos. Eso es el GC. El loop de refill
asignaba memoria en cada vuelta (`bytes([addr]) + data` copiaba el bloque
completo), la asignación dispara la recolección, y la pausa alcanza para que el
RF vacíe los 2 ms de margen del FIFO.

Medido: 240 bytes de payload, **115/120 antes → 120/120 y luego 300/300 después**.

El mismo bug del otro lado: el drenado de RX asignaba con `self._spi.read(n)` y
`bytearray.extend`, y perdía paquetes por desborde del FIFO de recepción. Ambas
rutas quedaron sin asignación, con buffers preasignados y `memoryview`, más un
`gc.collect()` deliberado antes de `STX` y antes de armar RX.

### 2.4 Cristales descalibrados: 66 ppm entre placas

El instrumento que faltaba: `CMD_RXINFO` expone el LQI y el `FREQEST` que el
radio ya medía y el firmware tiraba. La potencia nunca mostró el problema.

```
A → B:  lqi= 48  freqest=+18  → +28,6 kHz  →  100% limpios
B → A:  lqi=127  freqest=-29…-41           →    0% limpios
```

LQI 127 es el peor valor posible. A 250 kbps la desviación es 127 kHz, así que
50 kHz de error es una fracción grande de ella y corre el umbral de decisión del
demodulador hasta que los bits se dan vuelta en masa — con RSSI de -55 dBm, o
sea 35 dB de margen sobre la sensibilidad.

`FSCTRL0` (FREQOFF) existe exactamente para esto, en las mismas unidades de
1587 Hz que reporta `FREQEST`. `tools/freq_calibrate.py` barre la corrección,
mide las dos direcciones en cada paso y persiste la ganadora en `freqoff.txt`
**dentro de la placa**, porque la calibración pertenece al hardware que la
necesita y viaja con el módulo:

| FREQOFF nodo B | A→B | B→A |
|---:|---:|---:|
| -28 | 12/12 | 12/12 ← elegido, centro de la banda útil |
| -16 | 12/12 | 12/12 |
| -4 | 12/12 | 0/9 |
| 0 | 12/12 | 0/4 ← el valor que estaba en la config |

B→A pasó de 2/16 (12%) a 7/7 (100%), y sobrevive al reset y al reenchufe.

### 2.5 La FEC no llegaba a trabajar

El stack paga 26% de overhead por RS(240,178), capaz de corregir 31 bytes
errados por bloque, y el firmware **descartaba todo paquete con CRC malo del
CC1101** — justo los que la FEC existe para rescatar. `CRC_AUTOFLUSH` está
apagado, así que los bytes estaban en el FIFO y no había nada que ganar
tirándolos.

Ahora el CRC del radio es informativo y la autoridad es la capa de link, que
tiene su propio CRC-16 después de decodificar: un frame que RS no puede reparar
se sigue descartando y es una pérdida normal para el ARQ. Estado nuevo
`ST_CRCFAIL` (0x03), y `rx_crc_repairs` en las métricas.

Por qué importa, medido: a -62 dBm las tramas de 229 B llegaban 32/33; con 8 dB
más de pérdida de trayecto (una antena peor) las mismas tramas pasaron a 0/30
mientras las de 13 B seguían llegando. El enlace vive al borde de un acantilado
y la FEC es todo el margen que hay.

### 2.6 Colapso por congestión en half-duplex

Una transferencia de 2 MB murió en el chunk 55 de 14 494 con
`Frame seq=55 exceeded max retries`, **con el receptor teniendo todos los
bytes**. Los dos logs en el mismo instante:

```
RX:  RX duplicate seq=57 (expected=63) — re-ACK      ← tiene todo hasta el 62
TX:  Retransmit seq=57 (attempt 4) … seq=55 exceeded max retries
```

El radio es half-duplex y el firmware de un solo hilo: el emisor está sordo
mientras transmite. La fase sana se autosincroniza y es impecable — trama, ACK
30 ms después, trama siguiente, 14 tramas/s, cero retransmisiones. Se pierde
**un** ACK: pasan dos tramas a estar en vuelo, `_retransmit_expired` manda todo
el conjunto vencido de corrido, cada ACK que el receptor genera durante esa
ráfaga se pierde, y el emisor oye exactamente un ACK por ráfaga. Una ventana de
8 no puede drenarse así. Balance de la corrida fallida: 107 tramas de las cuales
44 retransmisiones, 94 ACK enviados, 58 oídos — 38% perdidos.

Fix: los ACK llevan la marca acumulativa del receptor (hasta dónde tiene todo,
contiguo), así **un solo ACK sobreviviente retira toda la cola**; y las
retransmisiones van de a una, dejando una ventana de escucha después de cada
una. El seq por trama se conserva, así que selective repeat no cambia.

La marca se parsea por prefijo **y** longitud exacta, nunca "los últimos dos
bytes": `b"SYN-ACK"` se decodificaría como una marca de 19267 y retiraría tramas
que nunca llegaron. Lo encontró el test, no la revisión.

### 2.7 Un SYN sin reintentos

El SYN se transmitía una sola vez mientras todas las demás tramas del handshake
tenían 5 intentos. Perderlo hundía la transferencia de una forma que parecía
falla de radio: el receptor sólo acepta `SESSION_OPEN` en su primera fase, así
que se quedaba esperando mientras el emisor le tiraba FILE_META y después
abandonaba. Observado en vivo.

### 2.8 El FILE_ACK chocaba con el FILE_END

`acknowledge_file()` mandaba el FILE_ACK en el instante en que el SHA-256
coincidía, que en half-duplex es una colisión garantizada: medido, el receptor
lo transmitió **1 ms después** de que el emisor empezara a transmitir su
FILE_END. Se perdía, y el emisor pagaba los 4 s completos de timeout en **todas**
las transferencias — 27% del tiempo de una de 20 KB. Con 250 ms de gracia de
turnaround, ahora se ackea al primer intento.

### 2.9 Siete defectos en la interfaz TX/RX

El que costó tiempo real: el panel del receptor mostraba
`WAITING / 0 B / 1 B` mientras la transferencia corría hasta completarse.
Diagnosticamos 40 minutos contra un panel que mentía, y lo descubrimos por el
traceback de un Ctrl-C. Ni `send_file` ni `receive_file` aceptaban callback de
progreso; el receptor nunca adoptaba los datos reales del FILE_META;
`KeyboardInterrupt` es `BaseException` y se saltaba el `display.stop()`, dejando
la terminal con el cursor oculto; el reloj estaba congelado porque `Live`
re-renderizaba un `Layout` ya construido; `update_stats` descartaba en silencio
las claves desconocidas; el receptor no mostraba ninguna métrica al terminar; y
había un `time.sleep(1)` bloqueante en cuatro caminos de salida.

Y el reportado por el operador al final del día: los warnings aparecían y
desaparecían ilegibles, porque el panel sólo mostraba lo que se le pasaba
explícitamente y todo lo que loguean los módulos salía por stdout, donde el
display lo repintaba encima. Dos escritores sobre una pantalla.

### 2.10 Herramientas nuevas

- `firmware/flash.py` — flasher multiplataforma (Linux/macOS/Windows) en un solo
  archivo; `flash.sh` quedó en 6 líneas que lo invocan. Detecta el puerto por
  VID:PID, libera el REPL con `CMD_REPL` (con `kbd_intr(-1)` un Ctrl-C ya no
  interrumpe), corre mpremote como `python -m mpremote` porque en Windows no está
  en el PATH, y recupera por BOOTSEL buscando el volumen `RPI-RP2` en los tres
  sistemas.
- `tools/rf_probe.py` — enlace crudo sin ARQ ni codec, con modo `both` para
  manejar los dos nodos desde un comando (sin humano en el medio ni desfase de
  relojes), barrido de tamaños, relleno fijo vs aleatorio, y el motivo real de
  cada timeout.
- `tools/freq_calibrate.py` — barrido y persistencia de la corrección de
  portadora.
- `tools/gdo_wiring_probe.py` — verifica los registros de config y qué pin está
  realmente cableado.

---

## 3. Lecciones que conviene no perder

1. **El RSSI no mide calidad.** Leyó -55 dBm durante todo el rato que el enlace
   estuvo inutilizable. El número que servía era el LQI, y estaba disponible en
   los bytes de estado que el firmware ya recibía y descartaba.
2. **Un error de diagnóstico se propaga.** El informe de BUG-40 daba una causa
   por "verificada" y la dirección del fix era arquitectónica; la causa real era
   un byte. El simulador que "probaba que la lógica era correcta" no emulaba el
   filtrado de Ctrl-C, así que confirmaba lo que ya se creía.
3. **Instrumentar antes de teorizar.** Cada avance del día vino de un número
   nuevo: el barrido de tamaños encontró el corte en 64 bytes, forzar los pines
   encontró el cableado, el patrón periódico encontró el GC, `FREQEST` encontró
   los cristales, y los dos logs con timestamps encontraron el colapso del ARQ.
4. **Una UI que miente es peor que no tener UI.**

---

## 4. Pendientes, en orden de prioridad

### 4.1 Velocidad

Hoy: **14,9 kbps sobre un enlace de 250 kbps**, ~4% de eficiencia. Cada chunk
cuesta ~70 ms y se reparte entre:

- Framing host↔Pico: 0,084 ms/byte medido, o sea ~20 ms por trama de 245 B. El
  techo es que USB-CDC no expone cuántos bytes hay disponibles en `stdin`, así
  que hay que leer de a uno para no bloquear sin deadline. **Con la UART de
  hardware de un Pi Zero esto desaparece**, porque `uart.any()` sí da el conteo.
- Aire: ~8 ms por trama de 245 B a 250 kbps.
- Round-trip de ACK en half-duplex, que es donde está el resto.

La ganancia grande no está en el radio sino en amortizar el ACK: ackear por
bloque en vez de por trama, aprovechando que la marca acumulativa ya está
implementada.

### 4.2 Métricas en tiempo real en la UI

El cableado de progreso ya existe (`on_progress`, `on_meta`). Falta llevar al
panel lo que todavía no se muestra en vivo: throughput instantáneo, FER, RSSI y
LQI por trama, y `rx_crc_repairs`.

### 4.3 Desincronización de las barras TX/RX

**Reportado y sin diagnosticar:** el emisor marca 100% mientras el receptor
marca ~58%. Hipótesis a descartar, en orden:

1. Que el emisor fuerce 100% al terminar (`update_progress(file_size,
   est_frames)` se llama sin condición después de `send_file`), con lo cual el
   100% no significa nada.
2. Que `frames_acked` avance de a dos por la vía acumulativa nueva y el
   denominador `est_frames` no corresponda al conteo real de chunks.
3. Que la barra de bytes del receptor mezcle tamaño comprimido con tamaño
   original: si el archivo comprime al 58%, ese número sale exacto.

Lo que hace falta para decidirlo: los dos logs de una misma transferencia con
`--log-level DEBUG --log-file`. La observación del operador de que "cada 2
paquetes el RX recibe un ACK" apunta a la hipótesis 2 y merece mirarse primero,
porque es consecuencia de un cambio de hoy.

### 4.4 Lo demás

- **Alcance real.** Todo se midió a centímetros. Los 10-50 m con la potencia
  elegida es la prueba que falta, y ahí el presupuesto de enlace vuelve a mandar:
  8 dB de diferencia de antena convirtieron 97% de éxito en 0%.
- **Los 2 MB completos de punta a punta.** Llegó a 2868 de 14 494 chunks limpios
  antes de cortarla a mano; a 8,8 chunks/s son ~27 minutos.
- **Un `ST_ERR` de TX mata la sesión.** Un fallo local y transitorio debería
  tratarse como pérdida y dejar que el ARQ retransmita.
- **Calibrar cada par de placas nuevo**, documentado en `firmware/README.md`.
  Sin eso, dos módulos nuevos no se hablan y el síntoma no se parece a la causa.
- **El pin del LED ARGB.** Se probaron 16 pines con protocolo WS2812 y 23 como
  salida digital, en alto y en bajo, sin respuesta: en estas placas el
  encapsulado está soldado pero no parece llegar a ningún GPIO. Se resuelve con
  un multímetro en continuidad. Mientras tanto la indicación real la lleva GP25.
