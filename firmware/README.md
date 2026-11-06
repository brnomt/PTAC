# PTAC Firmware para Raspberry Pi Pico

Este directorio contiene el firmware en MicroPython para el Raspberry Pi Pico (RP2040), diseñado para actuar como controlador de radio (interfaz entre la Pi Zero 2W y el módulo CC1101) dentro del proyecto PTAC.

Constantes físicas del driver (`cc1101_spi.py`): **2-GFSK** a **250 kbps**, desviación **±127 kHz**, banda de 433 MHz, bus **SPI a 8 MHz**.

## Requisitos Hardware

- Raspberry Pi Pico (RP2040)
- Módulo RF Texas Instruments CC1101 (433 MHz)
- Antena de 433 MHz (conectada al CC1101)

## Conexiones (Pinout)

Las conexiones SPI entre el Pi Pico y el módulo CC1101 son (bus **SPI a 8 MHz**,
`baudrate=8_000_000` en `cc1101_spi.py`; el CC1101 admite hasta ~10 MHz):

| Raspberry Pi Pico | CC1101 | Función |
|-------------------|--------|---------|
| `GP2` (Pin 4)     | `SCLK` | SPI Clock |
| `GP3` (Pin 5)     | `MOSI` | SPI Master Out Slave In |
| `GP4` (Pin 6)     | `MISO` | SPI Master In Slave Out |
| `GP5` (Pin 7)     | `CSN`  | SPI Chip Select |
| `GP6` (Pin 9)     | `GDO0` | Interrupción/Sync word |
| `GP7` (Pin 10)    | `GDO2` | Opcional |
| `3V3(OUT)` (Pin 36)| `VCC` | Alimentación (3.3V, ¡NO usar 5V!) |
| `GND` (Pin 38 o 3)| `GND`  | Tierra común |

## Instalación

1.  **Flashear MicroPython en el Pico**:
    - Mantén presionado el botón `BOOTSEL` en el Pico mientras lo conectas a la PC vía USB.
    - Descarga el archivo UF2 oficial de MicroPython desde [micropython.org](https://micropython.org/download/rp2-pico/).
    - Copia el archivo `.uf2` a la unidad `RPI-RP2` que apareció en tu computadora. El Pico se reiniciará.

2.  **Copiar los archivos del firmware**:
    Puedes usar `mpremote` (recomendado) o Thonny IDE para copiar los archivos.

    *Usando mpremote:*
    ```bash
    pip install mpremote
    
    # Copiar el driver SPI
    mpremote cp cc1101_spi.py :
    
    # Copiar el loop principal como main.py (para que corra al inicio)
    mpremote cp main.py :
    ```

3.  **Verificar el funcionamiento**:
    El Pico hará parpadear su LED integrado 3 veces al iniciar y luego quedará encendido, indicando que el firmware está listo.

## Protocolo UART (binario, 921600 8N1)

El firmware se comunica con el host (Pi Zero 2W) mediante un protocolo binario
con framing de longitud, sin hex ASCII (el protocolo de texto/hex ≤0.2.0
duplicaba los bytes y limitaba el throughput a ~20 kbps — card 62).

Formato (todos los enteros little-endian):

    Host -> Pico:  [CMD:1][LEN:2][PAYLOAD:LEN]
    Pico -> Host:  [STATUS:1][LEN:2][PAYLOAD:LEN]
       STATUS: 0x00 OK, 0x01 ERR, 0x02 TIMEOUT (pérdida de trama RX, BUG-37),
               0x03 CRCFAIL (el CRC del CC1101 falló; el payload se entrega igual
               para que el RS(240,178) del host lo repare),
               0x80 QUALITY (flag que se ORa a OK/CRCFAIL en CMD_RX: el payload
               termina con 3 bytes de calidad [RSSI raw][LQI|CRC_OK<<7][FREQEST])

Comandos:

| CMD | Nombre  | Payload (host -> Pico)                 | Respuesta (Pico -> host)        |
|-----|---------|----------------------------------------|---------------------------------|
| 0x01| INIT    | —                                      | `INIT partnum=.. version=.. marcstate=..` |
| 0x02| TX      | bytes crudos del paquete (≤255)        | `TX N bytes` (trama entera en la FIFO, ver abajo) |
| 0x13| RX      | 2 bytes LE: timeout_ms                 | paquete crudo recibido          |
| 0x04| RSSI    | —                                      | `RSSI raw=.. dbm=..`            |
| 0x05| STATUS  | —                                      | `STATUS marcstate=..`           |
| 0x06| RESET   | —                                      | `RESET`                         |
| 0x07| SLEEP   | —                                      | `SLEEP`                         |
| 0x08| WAKE    | —                                      | `WAKE`                          |
| 0x09| VER     | —                                      | versión (p.ej. `0.7.0`)         |
| 0x0A| MORSE   | texto ASCII                            | `MORSE`                         |
| 0x0B| REPL    | —                                      | `REPL` (sale del loop al `>>>`) |
| 0x0C| RXINFO  | —                                      | `RXINFO rssi_raw=.. lqi=.. crc_ok=.. freqest=.. foff_hz=..` (último paquete oído) |
| 0x0D| FREQOFF | `[offset:1 signed][save:1]`            | `FREQOFF n (Hz)`                |
| 0x0E| ECHO    | bytes cualquiera (≤512)                | el mismo payload (prueba de BER del enlace host↔Pico) |

`RX` es `0x13` y no `0x03` a propósito: el firmware corre con
`micropython.kbd_intr(-1)` porque MicroPython intercepta `0x03` (Ctrl-C) en
stdin, lo descarta y agenda un `KeyboardInterrupt` — eso borraba bytes en medio
de la trama y desincronizaba el stream (BUG-40). La única puerta al `>>>` es
`CMD_REPL` (0x0B), que restaura `kbd_intr(3)` al salir.

### Pipelining de CMD_TX (0.7.0)

El firmware responde los comandos estrictamente en orden, y desde 0.7.0 el `OK`
de `TX` significa "la trama entera está en la FIFO del CC1101 y en el aire", no
"terminó de salir": la cola (≤64 B, ~2 ms a 250 kbps) termina sola mientras el
firmware lee el comando siguiente, y todo comando que toca la radio (`TX`, `RX`,
`SLEEP`, `WAKE`, `FREQOFF`, `MORSE`) espera primero a que termine. Nunca hay dos
paquetes en el aire ni se corta uno.

Con firmware ≥ 0.7.0 el host escribe la trama N+1 (o el `CMD_RX` del ACK) antes
de leer el `OK` de la N, con a lo sumo una respuesta pendiente: la trama
siguiente ya espera en el buffer USB cuando la radio se libera y el ida y vuelta
host↔Pico sale del camino crítico. Un fallo de la trama N llega en la llamada
siguiente, con la misma recuperación (`INIT`). Medición A/B en hardware:
`python3 tools/host_latency.py` ("TX 245 B" vs "TX 245 B pipelined").

El host `PicoCC1101Radio` (ptac/radio/cc1101.py) implementa este protocolo
automáticamente. El baudrate se configura en `ptac_config.yaml`
(`hardware.uart_baudrate`, default 921600).

### Enlace host↔Pico: USB-CDC (default) o UART de hardware (card #68)

Por defecto el firmware habla por **USB-CDC** (`stdin`/`stdout`), donde el baudrate
es irrelevante. Ese canal tiene un techo: `sys.stdin.buffer` no expone cuántos
bytes hay disponibles y no tiene lectura parcial (`read(n)` y `readinto()` bloquean
hasta recibir los n bytes; ver `stdio_buffer_read` en MicroPython), así que la única
lectura segura es `read(1)` tras un poll: 0,084 ms/byte, ~20 ms por trama de 245 B.
No hay forma de leer "por chunks" sobre USB-CDC sin reintroducir el cuelgue de BUG-40.

La UART de hardware sí entrega `uart.any()`, y el firmware lee chunks acotados por
lo ya recibido (nunca bloquea). Para activarla:

1. Cablear Pico GP0 (TX) → Pi Zero GPIO15 (RX), Pico GP1 (RX) ← Pi Zero GPIO14 (TX), GND común.
   En el Pi: habilitar el UART de hardware (`enable_uart=1`, consola serie desactivada);
   `hardware.uart_port: /dev/serial0` en `ptac_config.yaml`.
2. En `firmware/main.py` poner `HOST_UART_BAUD = 921600` y volver a flashear.
   El REPL sigue en USB, así que `mpremote` / `flash.sh` siguen funcionando.
3. **Antes de usarlo**, medir el BER del enlace (sin control de flujo, un byte perdido
   es corrupción): `python3 tools/host_latency.py --echo 2000`. Debe dar `0 bad`;
   si no, volver a `HOST_UART_BAUD = 0` o bajar el baudrate.

## Calibración de frecuencia por placa (obligatoria con módulos nuevos)

Los cristales de los módulos CC1101 no coinciden entre sí. A 250 kbps la
desviación es de 127 kHz, así que unas decenas de kHz de error corren el umbral
de decisión del demodulador y los bits se dan vuelta en masa. Se mide como
`LQI 127` (el peor valor posible) con **RSSI excelente**: la potencia nunca
delata este problema.

Con los dos nodos en el mismo host:

```bash
python3 tools/freq_calibrate.py --node-a /dev/ttyACM0 --node-b /dev/ttyACM1 --apply
```

Barre `FSCTRL0` (FREQOFF) en el nodo B, mide las dos direcciones en cada paso y
persiste el mejor valor en `freqoff.txt` **dentro de la placa**, así la
corrección viaja con el módulo. El firmware lo aplica al arrancar y después de
cada `INIT` (que reescribe toda la tabla de registros).

Medición de referencia en las placas del proyecto (payload de 229 bytes):

| FREQOFF nodo B | A→B | B→A |
|---:|---:|---:|
| -28 | 12/12 | 12/12 |
| -16 | 12/12 | 12/12 |
| -4  | 12/12 | 0/9   |
| 0   | 12/12 | 0/4   |

### Calibración vigente del banco (2026-11-06)

Las dos placas se reflashearon y recalibraron. Resultado:

| Nodo | `freqoff.txt` | Hz | Justificación |
|---|---:|---:|---|
| A (`/dev/ttyACM0`) | **+20** | +31,7 kHz | Su cristal está desviado ~73 ppm; sin corrección, A→B daba 0/12 limpias y con +20 da 14/16 |
| B (`/dev/ttyACM1`) | **0** | 0 Hz | Ya alineado: el barrido en B es plano entre −25 y +25 kHz |

**Ojo con la dirección del barrido.** `freq_calibrate.py` corrige el nodo **B**;
en este banco el desvío estaba en **A**, así que el script reportó óptimos
falsos (llegó a aplicar −63 kHz sobre datos vacíos). La calibración correcta se
obtuvo barriendo `FREQOFF` sobre A y midiendo ambas direcciones:

| FREQOFF A | Hz | A→B | B→A | total |
|---:|---:|---:|---:|---:|
| 0  | 0 | 5/16 | 14/16 | 19 |
| 16 | +25,4 kHz | 11 | 12 | 23 |
| **20** | **+31,7 kHz** | **14** | **14** | **28** |
| 24 | +38,1 kHz | 12 | 9 | 21 |
| 28 | +44,4 kHz | 16 | 7 | 23 |
| 32 | +50,8 kHz | 16 | 2 | 18 |

Verificación end-to-end: transferencia de 6 000 bytes con SHA-256 idéntico
(`main.py send` + `receive`, 5,9 kbps de payload).

### Causa raíz de las tramas perdidas: FSCTRL1 (2026-11-06, mismo día)

La calibración de arriba trataba un síntoma. Con `FSCTRL1 = 0x06` (IF = 152 kHz)
y un filtro RX de 542 kHz, el tono FSK bajo (IF − 127 kHz = 25 kHz) caía casi
sobre DC: cualquier desvío de cristal o de AGC volteaba bits en los primeros
bytes tras la palabra de sincronía (la mayoría de las tramas malas diferían sólo
en el byte de longitud y en los ~20 primeros bytes). El valor de TI para 250 kbps
es `0x0C` (IF = 304,7 kHz) y quedó en `configure()`.

| Banco, 229 B, ~−32 dBm | Tramas exactas | Transferencia 100 KB (sin LZ4) |
|---|---:|---|
| `FSCTRL1 = 0x06` | ~90 % (a veces 23 %) | 11,2 kbps, FER 18 % |
| `FSCTRL1 = 0x0C` | 200/200 | **50,5 kbps**, FER 1,7 %, SHA-256 idéntico |

Con IF = 304 kHz el enlace da 30/30 en ambos sentidos para cualquier `FREQOFF`
de A entre −40 y +80 (±127 kHz); `+20` en A sólo deja `FREQEST` ≈ 0. El barrido de
arriba ya no es necesario para que el enlace funcione.

Para ver los números de calidad de un enlace en vivo, `CMD_RXINFO` (0x0C)
devuelve `rssi_raw`, `lqi`, `crc_ok` y `freqest` del último paquete recibido.
