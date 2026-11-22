# Panel de transferencia en vivo (`ptac/ui.py`)

> Un solo dashboard para dos topologías: **un nodo** (`send` / `receive`) y
> **el par completo A↔B** (`test`, loopback in-process).

---

## 1. Qué muestra

Existen dos implementaciones del panel en `ptac/ui.py`, ambas basadas en
`rich.live.Live` (repintado a 4 Hz) y con el mismo contrato público:

| Clase | Uso | Disposición |
|---|---|---|
| `TransferDisplay` | `send` (TX) y `receive` (RX), un solo nodo con hardware o TCP | header · progreso · estadísticas · calidad de enlace · logs |
| `DualTransferDisplay` | `main.py test` (loopback in-process) | header · **A (TX) y B (RX) lado a lado** · log compartido |

`DualTransferDisplay` es la versión **compacta** del primero: cada nodo cabe en
media terminal (barras más cortas, métricas en dos líneas de texto) para que el
par se vea junto en una ventana de 80×24.

Cada lado se obtiene con `display.node("A")` / `display.node("B")` y expone los
mismos métodos que `TransferDisplay`:

```python
display.node("A").update_target(file_name="f.bin", file_size=50000, total_frames=309)
display.node("A").update_progress(bytes_done, frames_done)
display.node("A").update_stats(frames_sent=..., frames_acked=..., fer=..., pdr=...)
display.node("A").set_status("TRANSFERRING")
display.node("A").add_log("SYN sent")
```

### Filas de cada panel

| Fila | TX (A) | RX (B) |
|---|---|---|
| `📦` | barra de bytes + `hecho/total` | ídem (placeholder hasta `FILE_META`) |
| `📡` | barra de frames + `hechos/total` | ídem |
| contadores | `Sent · ACK · RTX` | `Recv · NACK` |
| `FER` / `PDR` | medidos de retransmisiones | `FER —` (el RX **no puede** medir pérdida; sólo el TX ve los ACK que faltan) |
| tasas | `payload` (comprimido) · `file` (original, LZ4 incluido) | ídem |
| enlace | `RTT · RTO · win · RSSI` | ídem (sin RSSI en loopback) |

---

## 2. Cómo se alimenta (sin callbacks nuevos)

`main.py test` corre TX y RX en el **mismo proceso** y en el mismo event loop,
así que un único muestreador (`_drive_dual_display`) lee cada 250 ms los
contadores que los nodos ya mantienen en memoria:

* TX: `node_tx.active_arq` (`frames_sent`, `frames_acked`, `frames_retransmitted`,
  `nacks_received`, `_rtt_estimate`, `ack_timeout`, `window_size`,
  `_send_started_at`).
* RX: `node_rx.active_arq` (`_recv_count`, `nacks_sent`, `_total_frames`,
  `start_seq`) y la fila de sesión (`session_mgr.list_sessions()`) para el
  nombre/tamaño del archivo anunciado en `FILE_META`.

Esto respeta dos invariantes del proyecto:

1. **No cambia las firmas** de `send_file` / `receive_file` (los tests las
   mockean con firmas fijas).
2. **No hace I/O de radio** dentro del lazo de muestreo, igual que la telemetría
   (`ptac/app/telemetry.py`).

El muestreo sigue pintando cuando un nodo está **atascado** (reintentando, sin
ACKs): un panel sólo con callbacks de progreso quedaba congelado justo en el
caso que más importa.

---

## 3. Cuándo se dibuja

| Situación | Comportamiento |
|---|---|
| `test` en terminal interactiva | `DualTransferDisplay` en vivo (por defecto) |
| `test` con stdout redirigido (CI, pipe, test suite) | **apagado** — sin repintado a 4 Hz |
| `--live` | lo fuerza; con salida redirigida imprime **un snapshot final** al terminar |
| `--no-live` | nunca lo dibuja (salida plana) |

La decisión la toma `_dual_display_enabled(args)` consultando
`sys.stdout.isatty()`. Los tests existentes capturan stdout, por lo que la suite
no ve el dashboard.

Sin `rich` instalado, `DualTransferDisplayFallback` mantiene el mismo contrato
(`node()`, `start()`, `stop()`, `add_log()`, `set_status()`) y vuelca el estado
final del par en texto plano.

---

## 4. Logs

`attach_log_panel(display)` reencamina los `logging` records al panel mientras
el `Live` es dueño de la terminal (si no, cada warning se pinta encima y
desaparece en un refresco). `detach_log_panel()` restaura el handler de consola y
`replay_warnings()` reimprime al final los `WARNING`/`ERROR` que el panel
transitorio se llevó consigo — el mismo contrato que `send` / `receive`.

---

## 5. Verificación

* `tests/test_ui_progress.py::DualDashboardTest` — ambos nodos en 80×24, `FER —`
  en RX, métrica desconocida reportada, prefijo de nodo en los logs y paridad de
  contrato del fallback.
* Prueba manual: `python3 main.py test --size 50000` en una terminal real.
