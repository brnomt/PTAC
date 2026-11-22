# Telemetría y monitoreo en tiempo real

> Documento técnico de la **capa de aplicación**: rutina de registro concurrente
> del estado de transmisión, log estructurado para análisis con IA y panel de
> consola en vivo.
>
> Componente: `ptac/app/telemetry.py` · Demo: `tools/telemetry_demo.py` ·
> Tests: `tests/test_telemetry.py`

---

## 1. Objetivo y alcance

PTAC necesita observar el comportamiento de una transmisión en dos frentes a la
vez:

1. **Máquina (IA/análisis):** un log estructurado, fácil de parsear y de
   correlacionar, con cada variable relevante del enlace.
2. **Humano (operador):** un panel de consola compacto que se actualice in-place
   sin inundar el scroll de la terminal.

La telemetría **vive en la capa de aplicación del nodo, de forma local**. Es una
rutina de muestreo concurrente que se añade *al lado* de la transferencia.

### Garantía de no injerencia (crítica)

> **El módulo de telemetría no altera la comunicación.**
>
> * **No envía nada por radio.** No txea ni rxea; no toca el formato por cable.
> * **No modifica el protocolo** ni el flujo SYN/META/DATA/END del ARQ.
> * **Es de sólo lectura:** muestrea contadores que el resto del stack ya
>   mantiene en memoria (`node.active_arq`, `node._rxq`, contadores del driver) —
>   exactamente los mismos que ya consume el dashboard de `main.py`.
> * **Nunca hace I/O de radio dentro del lazo de muestreo.** Un `CMD_STATUS` o
>   `get_rssi()` cada 100–250 ms robaría el radio a la transferencia (es el
>   mismo motivo por el que `_live_link_stats()` lee los contadores del driver en
>   lugar de llamar a `radio.get_stats()`).

La prueba `tests/test_telemetry.py::NodeIntegrationTest` demuestra esto de forma
empírica: ejecuta una transferencia real sobre `LoopbackRadio` con la telemetría
adjunta y verifica que el archivo llega idéntico (SHA-256) y que el enlace no se
altera.

---

## 2. Arquitectura del módulo

```
                 ┌───────────────────────────────────────────────┐
   PTACNode  ──► │  NodeTelemetrySource.snapshot()  (sólo lectura) │
  (active_arq,   │   • frames_sent / acked / retransmitted / lost  │
   _rxq, radio)  │   • RSSI / LQI / FREQEST (media acumulada)      │
                 │   • radiotel. cacheada (MARC/FIFO, opcional)    │
                 └───────────────────┬───────────────────────────┘
                                     ▼
                 ┌───────────────────────────────────────────────┐
                 │  TelemetryRecorder  (tarea asyncio, 100/250 ms) │
                 │   deriva: tput inst/avg, FER acum/ventana       │
                 │   escribe: ptac_telemetry.jsonl  (flush+fsync)  │
                 │   pinta:   panel ANSI de 2 líneas in-place      │
                 └───────────────────────────────────────────────┘
```

* `TelemetryRecorder` — el muestreador concurrente (tarea asyncio).
* `NodeTelemetrySource` — adaptador listo para un `PTACNode` real (sólo lectura).
* `CallableSource` — fuente genérica desde un callable (tests, simulaciones).
* `read_host_memory()` — heap/RAM disponible y pausas de GC del host.

Todos los campos de hardware que el enlace **no** reporta hoy (MARCSTATE,
ocupación de FIFO, flags de overflow/underflow) son **opcionales**: se aceptan
por un `radio_telemetry_fn` que devuelve valores **cacheados**. Si no se
configura, quedan en `null` — nunca se inventa un valor (misma postura que
`get_rssi()` devolviendo `None` en vez del sentinela `-120.0`, BUG-29).

---

## 3. Formato del archivo `ptac_telemetry.jsonl`

**JSON Lines puro:** un JSON autocontenido por línea, sin indentar. La primera
línea es la cabecera de la corrida; el resto son muestras.

```jsonl
{"kind":"meta","v":1,"sid":"d4523f2495ee6b5f","interval_ms":250,"window":20,"host":"linux","ts":1791227017.0}
{"kind":"sample","n":1,"sid":"d4523f2495ee6b5f","t_ms":250,"tput_kbps":14.9,"tput_avg_kbps":14.9,"bytes":466,"fer":0.0,"fer_win":0.0,"sent":3,"acked":3,"dropped":0,"retx":0,"rssi":-55.0,"lqi":48,"freq_dev_khz":0.8,"marc":"RX","rx_fifo":12,"tx_fifo":0,"ovf":0,"unf":0,"heap_free":145446912,"gc":2,"warn":false,"flags":""}
```

### Campos de cada muestra

| Campo | Significado | Unidad |
|---|---|---|
| `kind` | `"sample"` | — |
| `n` | número de muestra | — |
| `sid` | id de sesión (correlación con SQLite) | — |
| `t_ms` | timestamp relativo al inicio | ms |
| `tput_kbps` | throughput instantáneo (ventana = intervalo) | kbps |
| `tput_avg_kbps` | throughput promedio acumulado | kbps |
| `bytes` | bytes transferidos (acumulado) | B |
| `fer` | FER acumulado = `retx / sent` | — |
| `fer_win` | FER de la ventana móvil | — |
| `sent` | tramas enviadas (acumulado) | — |
| `acked` | tramas confirmadas (acumulado) | — |
| `dropped` | tramas descartadas/pérdidas (acumulado) | — |
| `retx` | reintentos ARQ acumulados | — |
| `rssi` | potencia recibida | dBm |
| `lqi` | Link Quality Indication (menor = mejor) | 0..127 |
| `freq_dev_khz` | desviación de frecuencia (FREQEST) | kHz |
| `marc` | estado de la FSM del CC1101 | TX/RX/IDLE/… |
| `rx_fifo` / `tx_fifo` | ocupación de FIFO | 0..64 |
| `ovf` / `unf` | acumulados de RXFIFO_OVERFLOW / TXFIFO_UNDERFLOW | — |
| `heap_free` | RAM disponible (Linux `MemAvailable`) o `gc.mem_free()` | B |
| `gc` | pausas de GC acumuladas (si aplica) | — |
| `warn` | ¿esta muestra disparó advertencia? | bool |
| `flags` | etiquetas: `OVF`, `UNF`, `FER` (coma-separadas) | — |

### Correlaciones que el log permite calcular

El esquema está pensado para responder preguntas del tipo *«¿por qué cayó el
throughput?»* cruzando columnas dentro de la misma serie temporal:

* `tput_kbps` ↓ vs. `freq_dev_khz` ↑ (deriva de frecuencia / calibración).
* `tput_kbps` ↓ vs. `rx_fifo`/`tx_fifo` saturadas y `ovf`/`unf` ↑.
* `fer_win` ↑ vs. `rssi` ↓ o `lqi` ↑.
* `tput_avg_kbps` plano tras una caída ⇒ la causa es sostenida, no un pico.

### Escritura no bloqueante y lectura concurrente

* `flush()` **por línea**: cada muestra completa es visible de inmediato para un
  lector concurrente (el archivo usa `buffering=1`).
* `fsync()` **periódico** (por defecto cada 1 s) descargado a un hilo con
  `asyncio.to_thread`, para que una SD lenta no frene el bucle de transferencia.
* La demo incluye un **lector concurrente** que recorre el archivo mientras se
  escribe y valida cada línea: `tools/telemetry_demo.py`.

---

## 4. Panel de consola (operador)

Panel de **dos líneas**, actualizado in-place con secuencias ANSI (`\r`, `\033[K`,
`\033[<n>A`). La primera línea usa el formato pedido; la segunda, el detalle de
correlación.

```
[00:03] | Throughput:   4.9 kbps | FER: 0.045 | RSSI: -64 dBm | FreqDev: +7.7 kHz | FIFO: 8/64 | State: RX
  #7     avg   9.9 kbps | winFER 0.045 avgFER 0.045 | sent 22 ack 19 retx 1 drop 0 | LQI 53 RXQ 4 TXQ 0 | heap 13866MB gc 2 | bytes 3722
```

**Resaltado de advertencias:** la línea 1 se colorea y se prefija con `!!` y las
etiquetas cuando ocurre un evento:

```
!! OVF [00:03] | Throughput:   4.9 kbps | FER: 0.045 | RSSI: -64 dBm | FreqDev: +7.7 kHz | FIFO: 4/64 | State: RX
```

| Condición | Color / etiqueta |
|---|---|
| `RXFIFO_OVERFLOW` (`ovf` incrementa) | rojo · `OVF` |
| `TXFIFO_UNDERFLOW` (`unf` incrementa) | rojo · `UNF` |
| `fer_win > 0.10` (alerta) | rojo |
| `fer_win > 0.05` (aviso; KPI de campo ≤5 %) | amarillo · `FER` |
| Normal | verde |

Si la salida **no es una TTY** (redirección a archivo/pipe), el panel no se
pinta en cada muestra —sólo se emiten las advertencias— para no llenar el log de
ruido. Usar `force_console=True` (o `--force-console` en la demo) para forzarlo.

---

## 5. Integración

La telemetría **ya está cableada en la CLI** (`main.py`), de forma aditiva y sin
tocar el protocolo: al correr `send`, `receive` o `test` se escribe el log
automáticamente. Banderas compartidas:

```bash
python3 main.py send archivo.pdf                 # escribe ptac_telemetry.jsonl (250 ms)
python3 main.py receive                          # ídem, extremo receptor
python3 main.py test --size 40000                 # loopback: TX y RX en .jsonl separados
python3 main.py send a.pdf --telemetry-interval-ms 100
python3 main.py send a.pdf --no-telemetry        # desactiva el log en esta corrida
python3 main.py send a.pdf --telemetry-file /tmp/t.jsonl
```

En el subcomando `test`, el código de salida es `0` sólo si la transferencia
completa y el SHA-256 coincide; un fallo de transferencia (error TX/RX) o un
hash mismatch devuelve `!= 0`.

En la CLI el panel de consola va **apagado** (`console=False`): el dashboard
`rich` ya es dueño de la terminal y dos escritores se pisarían. El log es lo que
importa aquí; el panel se ve con `tools/telemetry_demo.py`. En el subcomando
`test`, TX escribe `ptac_telemetry.jsonl` y RX `ptac_telemetry.rx.jsonl`, y en
una terminal interactiva se dibuja además el panel compacto A↔B descrito en
[`live_dashboard.md`](live_dashboard.md) (muestrea los mismos contadores, a
250 ms, sin tocar el radio).

### Uso programático

También se puede enlazar a mano (API pública):

```python
from ptac.app.telemetry import NodeTelemetrySource, TelemetryRecorder

recorder = TelemetryRecorder(
    source=NodeTelemetrySource(node),   # lee node.active_arq / node._rxq
    path="ptac_telemetry.jsonl",
    interval_ms=250,                    # o 100 ms
    window=20,
)
recorder.start()                        # lanza la tarea de muestreo
try:
    metrics = await node.send_file(path)     # o node.receive_file(...)
finally:
    await recorder.stop()               # flush + fsync finales garantizados
```

o el atajo `attach_telemetry(node, ...)`.

### Telemetría de hardware (MARCSTATE / FIFO)

Hoy el firmware reporta MARCSTATE por `CMD_STATUS` (respuesta serie) y **no**
expone niveles de FIFO ni flags de overflow. Para no alterar la comunicación y
no robar el radio, estos campos se inyectan como **valores cacheados** mediante
un callable:

```python
from ptac.app.telemetry import RadioTelemetry

def cached_radio() -> RadioTelemetry:
    return RadioTelemetry(
        rssi_dbm=last.get("rssi"), lqi=last.get("lqi"),
        freq_dev_khz=last.get("foff_hz", 0) / 1000,
        marcstate=last.get("marcstate"),
        rx_fifo=last.get("rxbytes"), tx_fifo=last.get("txbytes"),
        rx_overflow=driver.rx_overflows, tx_underflow=driver.tx_underflows,
    )

recorder = TelemetryRecorder(
    source=NodeTelemetrySource(node, radio_telemetry_fn=cached_radio), ...
)
```

Sin este callable, los campos de hardware van en `null` y el resto de la
telemetría (throughput, FER, bytes, contadores ARQ, heap) sigue siendo válida.

---

## 6. Demo y tests

```bash
# Demo independiente (sin radio): escritura .jsonl + panel + lector concurrente
python3 tools/telemetry_demo.py --duration 6 --interval 100
python3 tools/telemetry_demo.py --force-console          # pinta el panel aunque no sea TTY

# Tests
python3 -m pytest tests/test_telemetry.py -v
```

La demo simula un enlace (~15 kbps) con un **valle de rendimiento** entre t=2 s y
t=3.2 s, correlacionado con un aumento de FREQEST, un pico de FER de ventana y un
evento de `RXFIFO_OVERFLOW` — es decir, ejercita exactamente las correlaciones que
el log debe permitir descubrir.

---

## 7. Notas de honestidad técnica

* **CPython no tiene «heap libre» público.** En el Pi Zero 2W (Linux) se reporta
  `MemAvailable` de `/proc/meminfo`; en MicroPython, `gc.mem_free()`. Las pausas
  de GC se aproximan con el total de colecciones de `gc.get_stats()`. Si no
  aplica, el campo va en `null`.
* **`bytes` del `NodeTelemetrySource` es una estimación** (tramas de datos ×
  `PAYLOAD_MAX_SIZE`): exacta salvo el último chunk parcial. Para un conteo exacto,
  pasar `bytes_fn`.
* **El `sid` se descubre en caliente** desde el ARQ (`_rx_session_id` en RX; la
  primera trama en vuelo en TX). Puede venir vacío durante el handshake inicial.
* La telemetría **nunca es fatal**: un fallo de la fuente o del disco se registra,
  se salta la muestra y la transferencia continúa (igual que el contrato del
  dashboard de `ptac/ui.py`).

---

## 8. Análisis y gráficos de las métricas

La herramienta `tools/telemetry_analyze.py` convierte el `.jsonl` en
interpretación. **No requiere dependencias** (solo stdlib): produce un **reporte
HTML autocontenido** con gráficos en `<canvas>`, un **mapa de calor de
correlaciones** y tablas, además de un resumen por consola.

```bash
python3 tools/telemetry_analyze.py ptac_telemetry.jsonl
python3 tools/telemetry_analyze.py ptac_telemetry.jsonl ptac_telemetry.rx.jsonl
python3 tools/telemetry_analyze.py ptac_telemetry.jsonl --target tput_kbps --max-lag 5
python3 tools/telemetry_analyze.py ptac_telemetry.jsonl --html report.html --csv data.csv
# PNG opcional si matplotlib está instalado:  --png salida
```

### Qué entrega

1. **Estadística descriptiva** por serie (min/media/max/desviación).
2. **Matriz de correlación de Pearson** entre todas las variables. Rojo = relación
   *directa* (suben juntas), azul = *inversa* (una sube, la otra baja). La clave
   para responder «¿qué se mueve con qué?».
3. **Ranking de pares** por |r|, con la etiqueta directa/inversa.
4. **Análisis de lag**: correlación de `target` (por defecto `tput_kbps`) contra
   cada serie desplazada. Un mejor `r` con `lag > 0` significa que esa serie
   **se adelanta** al objetivo (relación *indirecta* / indicador temprano); con
   `lag < 0`, que va retrasada.
5. **Reporte HTML** con small-multiples de cada serie, un overlay normalizado de
   rendimiento vs. radio y el mapa de calor.

### Cómo leerlo (ejemplos)

En el dataset simulado de la demo, la herramienta reporta p. ej.:

```
  rssi        r=+0.773  lag=0  (simultáneo)
  fer_win     r=-0.634  lag=+4 (adelanta)
  ovf         r=-0.565  lag=+3 (adelanta)
```

Lectura: el **FER de ventana se deteriora ~4 muestras antes** de que caiga el
throughput, y el **overflow de FIFO ~3 muestras antes**: son relaciones
*indirectas* con dirección temporal, no simple simultaneidad. Eso es justo lo que
el log por columnas permite descubrir.

> **Correlación no implica causalidad.** Pearson mide relación *lineal*; un |r|
> alto puede deberse a una tercera variable. El lag orienta temporalmente, no
> demuestra causa. Para afirmar causalidad hay que intervenir la variable (p. ej.
> calibrar FREQOFF y medir de nuevo).
