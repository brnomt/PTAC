# Telemetry and real-time monitoring

> Technical document for the **application layer**: concurrent recording routine
> for the transmission state, structured log for AI analysis and live console
> dashboard.
>
> Component: `ptac/app/telemetry.py` · Demo: `tools/telemetry_demo.py` ·
> Tests: `tests/test_telemetry.py`

---

## 1. Goal and scope

PTAC needs to observe the behaviour of a transmission on two fronts at
once:

1. **Machine (AI/analysis):** a structured log, easy to parse and to
   correlate, with every relevant variable of the link.
2. **Human (operator):** a compact console dashboard that updates in-place
   without flooding the terminal scroll.

Telemetry **lives in the node's application layer, locally**. It is a
concurrent sampling routine added *alongside* the transfer.

### Non-interference guarantee (critical)

> **The telemetry module does not alter the communication.**
>
> * **It sends nothing over the radio.** It does not tx or rx; it does not touch the on-wire format.
> * **It does not modify the protocol** or the ARQ's SYN/META/DATA/END flow.
> * **It is read-only:** it samples counters that the rest of the stack already
>   keeps in memory (`node.active_arq`, `node._rxq`, driver counters) —
>   exactly the same ones the `main.py` dashboard already consumes.
> * **It never performs radio I/O inside the sampling loop.** A `CMD_STATUS` or
>   `get_rssi()` every 100–250 ms would steal the radio from the transfer (this is
>   the same reason why `_live_link_stats()` reads the driver counters
>   instead of calling `radio.get_stats()`).

The test `tests/test_telemetry.py::NodeIntegrationTest` demonstrates this
empirically: it runs a real transfer over `LoopbackRadio` with the telemetry
attached and verifies that the file arrives identical (SHA-256) and that the link is not
altered.

---

## 2. Module architecture

```
                 ┌───────────────────────────────────────────────┐
   PTACNode  ──► │  NodeTelemetrySource.snapshot()  (read-only)  │
  (active_arq,   │  • frames_sent / acked / retransmitted / lost │
   _rxq, radio)  │  • RSSI / LQI / FREQEST (accumulated avg)     │
                 │  • cached radiotel. (MARC/FIFO, optional)     │
                 └───────────────────┬───────────────────────────┘
                                     ▼
                 ┌───────────────────────────────────────────────┐
                 │  TelemetryRecorder (asyncio task, 100/250 ms) │
                 │  derives: tput inst/avg, FER accum/window     │
                 │  writes:  ptac_telemetry.jsonl (flush+fsync)  │
                 │  paints:  2-line ANSI panel in-place          │
                 └───────────────────────────────────────────────┘
```

* `TelemetryRecorder` — the concurrent sampler (asyncio task).
* `NodeTelemetrySource` — ready-made adapter for a real `PTACNode` (read-only).
* `CallableSource` — generic source from a callable (tests, simulations).
* `read_host_memory()` — available heap/RAM and host GC pauses.

All the hardware fields that the link does **not** report today (MARCSTATE,
FIFO occupancy, overflow/underflow flags) are **optional**: they are accepted
through a `radio_telemetry_fn` that returns **cached** values. If it is not
configured, they stay `null` — a value is never invented (same stance as
`get_rssi()` returning `None` instead of the sentinel `-120.0`, BUG-29).

---

## 3. Format of the `ptac_telemetry.jsonl` file

**Pure JSON Lines:** one self-contained JSON per line, unindented. The first
line is the run header; the rest are samples.

```jsonl
{"kind":"meta","v":1,"sid":"d4523f2495ee6b5f","interval_ms":250,"window":20,"host":"linux","ts":1791227017.0}
{"kind":"sample","n":1,"sid":"d4523f2495ee6b5f","t_ms":250,"tput_kbps":14.9,"tput_avg_kbps":14.9,"bytes":466,"fer":0.0,"fer_win":0.0,"sent":3,"acked":3,"dropped":0,"retx":0,"rssi":-55.0,"lqi":48,"freq_dev_khz":0.8,"marc":"RX","rx_fifo":12,"tx_fifo":0,"ovf":0,"unf":0,"heap_free":145446912,"gc":2,"warn":false,"flags":""}
```

### Fields of each sample

| Field | Meaning | Unit |
|---|---|---|
| `kind` | `"sample"` | — |
| `n` | sample number | — |
| `sid` | session id (correlation with SQLite) | — |
| `t_ms` | timestamp relative to the start | ms |
| `tput_kbps` | instantaneous throughput (window = interval) | kbps |
| `tput_avg_kbps` | accumulated average throughput | kbps |
| `bytes` | bytes transferred (cumulative) | B |
| `fer` | accumulated FER = `retx / sent` | — |
| `fer_win` | FER of the moving window | — |
| `sent` | frames sent (cumulative) | — |
| `acked` | acknowledged frames (cumulative) | — |
| `dropped` | dropped/lost frames (cumulative) | — |
| `retx` | accumulated ARQ retries | — |
| `rssi` | received power | dBm |
| `lqi` | Link Quality Indication (lower = better) | 0..127 |
| `freq_dev_khz` | frequency deviation (FREQEST) | kHz |
| `marc` | CC1101 FSM state | TX/RX/IDLE/… |
| `rx_fifo` / `tx_fifo` | FIFO occupancy | 0..64 |
| `ovf` / `unf` | cumulative RXFIFO_OVERFLOW / TXFIFO_UNDERFLOW | — |
| `heap_free` | available RAM (Linux `MemAvailable`) or `gc.mem_free()` | B |
| `gc` | accumulated GC pauses (if applicable) | — |
| `warn` | did this sample trigger a warning? | bool |
| `flags` | tags: `OVF`, `UNF`, `FER` (comma-separated) | — |

### Correlations the log lets you compute

The schema is designed to answer questions of the type *"why did the
throughput drop?"* by crossing columns within the same time series:

* `tput_kbps` ↓ vs. `freq_dev_khz` ↑ (frequency drift / calibration).
* `tput_kbps` ↓ vs. saturated `rx_fifo`/`tx_fifo` and `ovf`/`unf` ↑.
* `fer_win` ↑ vs. `rssi` ↓ or `lqi` ↑.
* `tput_avg_kbps` flat after a drop ⇒ the cause is sustained, not a spike.

### Non-blocking writes and concurrent reads

* `flush()` **per line**: every complete sample is immediately visible to a
  concurrent reader (the file uses `buffering=1`).
* **Periodic** `fsync()` (every 1 s by default) offloaded to a thread with
  `asyncio.to_thread`, so that a slow SD card does not stall the transfer loop.
* The demo includes a **concurrent reader** that walks the file while it is
  being written and validates each line: `tools/telemetry_demo.py`.

---

## 4. Console dashboard (operator)

A **two-line** dashboard, updated in-place with ANSI sequences (`\r`, `\033[K`,
`\033[<n>A`). The first line uses the requested format; the second, the
correlation detail.

```
[00:03] | Throughput:   4.9 kbps | FER: 0.045 | RSSI: -64 dBm | FreqDev: +7.7 kHz | FIFO: 8/64 | State: RX
  #7     avg   9.9 kbps | winFER 0.045 avgFER 0.045 | sent 22 ack 19 retx 1 drop 0 | LQI 53 RXQ 4 TXQ 0 | heap 13866MB gc 2 | bytes 3722
```

**Warning highlighting:** line 1 is coloured and prefixed with `!!` and the
tags when an event occurs:

```
!! OVF [00:03] | Throughput:   4.9 kbps | FER: 0.045 | RSSI: -64 dBm | FreqDev: +7.7 kHz | FIFO: 4/64 | State: RX
```

| Condition | Colour / tag |
|---|---|
| `RXFIFO_OVERFLOW` (`ovf` increments) | red · `OVF` |
| `TXFIFO_UNDERFLOW` (`unf` increments) | red · `UNF` |
| `fer_win > 0.10` (alert) | red |
| `fer_win > 0.05` (warning; field KPI ≤5 %) | yellow · `FER` |
| Normal | green |

If the output **is not a TTY** (redirected to a file/pipe), the dashboard is not
painted on every sample —only the warnings are emitted— to avoid filling the log
with noise. Use `force_console=True` (or `--force-console` in the demo) to force it.

---

## 5. Integration

Telemetry **is already wired into the CLI** (`main.py`), additively and without
touching the protocol: running `send`, `receive` or `test` writes the log
automatically. Shared flags:

```bash
python3 main.py send archivo.pdf                 # writes ptac_telemetry.jsonl (250 ms)
python3 main.py receive                          # same, receiving end
python3 main.py test --size 40000                 # loopback: TX and RX in separate .jsonl
python3 main.py send a.pdf --telemetry-interval-ms 100
python3 main.py send a.pdf --no-telemetry        # disables the log for this run
python3 main.py send a.pdf --telemetry-file /tmp/t.jsonl
```

In the `test` subcommand, the exit code is `0` only if the transfer
completes and the SHA-256 matches; a transfer failure (TX/RX error) or a
hash mismatch returns `!= 0`.

In the CLI the console dashboard is **off** (`console=False`): the `rich`
dashboard already owns the terminal and two writers would overwrite each other. The log is what
matters here; the dashboard can be seen with `tools/telemetry_demo.py`. In the
`test` subcommand, TX writes `ptac_telemetry.jsonl` and RX `ptac_telemetry.rx.jsonl`, and in
an interactive terminal the compact A↔B dashboard described in
[`live_dashboard.md`](live_dashboard.md) is also drawn (it samples the same counters, at
250 ms, without touching the radio).

### Programmatic use

It can also be attached by hand (public API):

```python
from ptac.app.telemetry import NodeTelemetrySource, TelemetryRecorder

recorder = TelemetryRecorder(
    source=NodeTelemetrySource(node),   # reads node.active_arq / node._rxq
    path="ptac_telemetry.jsonl",
    interval_ms=250,                    # or 100 ms
    window=20,
)
recorder.start()                        # launches the sampling task
try:
    metrics = await node.send_file(path)     # or node.receive_file(...)
finally:
    await recorder.stop()               # final flush + fsync guaranteed
```

or the shortcut `attach_telemetry(node, ...)`.

### Hardware telemetry (MARCSTATE / FIFO)

Today the firmware reports MARCSTATE through `CMD_STATUS` (serial response) and does **not**
expose FIFO levels or overflow flags. To avoid altering the communication and
stealing the radio, these fields are injected as **cached values** through
a callable:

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

Without this callable, the hardware fields go in `null` and the rest of the
telemetry (throughput, FER, bytes, ARQ counters, heap) is still valid.

---

## 6. Demo and tests

```bash
# Standalone demo (no radio): .jsonl writes + dashboard + concurrent reader
python3 tools/telemetry_demo.py --duration 6 --interval 100
python3 tools/telemetry_demo.py --force-console          # paints the dashboard even if not a TTY

# Tests
python3 -m pytest tests/test_telemetry.py -v
```

The demo simulates a link (~15 kbps) with a **throughput valley** between t=2 s and
t=3.2 s, correlated with a rise in FREQEST, a window FER spike and a
`RXFIFO_OVERFLOW` event — that is, it exercises exactly the correlations that
the log must allow you to discover.

---

## 7. Technical honesty notes

* **CPython has no public "free heap".** On the Pi Zero 2W (Linux) it reports
  `MemAvailable` from `/proc/meminfo`; on MicroPython, `gc.mem_free()`. GC pauses
  are approximated with the total number of collections from `gc.get_stats()`. If it does not
  apply, the field goes in `null`.
* **`bytes` from `NodeTelemetrySource` is an estimate** (data frames ×
  `PAYLOAD_MAX_SIZE`): exact except for the last partial chunk. For an exact count,
  pass `bytes_fn`.
* **The `sid` is discovered on the fly** from the ARQ (`_rx_session_id` on RX; the
  first frame in flight on TX). It may come back empty during the initial handshake.
* Telemetry **is never fatal**: a failure of the source or the disk is logged,
  the sample is skipped and the transfer continues (the same as the contract of the
  `ptac/ui.py` dashboard).

---

## 8. Metric analysis and charts

The `tools/telemetry_analyze.py` tool turns the `.jsonl` into
interpretation. It **requires no dependencies** (stdlib only): it produces a **self-contained
HTML report** with `<canvas>` charts, a **correlation heat map**
and tables, plus a console summary.

```bash
python3 tools/telemetry_analyze.py ptac_telemetry.jsonl
python3 tools/telemetry_analyze.py ptac_telemetry.jsonl ptac_telemetry.rx.jsonl
python3 tools/telemetry_analyze.py ptac_telemetry.jsonl --target tput_kbps --max-lag 5
python3 tools/telemetry_analyze.py ptac_telemetry.jsonl --html report.html --csv data.csv
# Optional PNG if matplotlib is installed:  --png output
```

### What it delivers

1. **Descriptive statistics** per series (min/mean/max/std).
2. **Pearson correlation matrix** between all variables. Red = *direct* relationship
   (they rise together), blue = *inverse* (one rises, the other falls). The key
   to answering "what moves with what?".
3. **Pair ranking** by |r|, with the direct/inverse label.
4. **Lag analysis**: correlation of `target` (`tput_kbps` by default) against
   each shifted series. A better `r` with `lag > 0` means that series
   **leads** the target (*indirect* relationship / early indicator); with
   `lag < 0`, that it lags behind.
5. **HTML report** with small-multiples of each series, a normalised overlay of
   throughput vs. radio and the heat map.

### How to read it (examples)

In the demo's simulated dataset, the tool reports e.g.:

```
  rssi        r=+0.773  lag=0  (simultaneous)
  fer_win     r=-0.634  lag=+4 (leads)
  ovf         r=-0.565  lag=+3 (leads)
```

Reading: the **window FER deteriorates ~4 samples before** the
throughput drops, and the **FIFO overflow ~3 samples before**: they are
*indirect* relationships with a temporal direction, not mere simultaneity. That is exactly what
the column-wise log lets you discover.

> **Correlation does not imply causation.** Pearson measures a *linear* relationship; a high |r|
> may be due to a third variable. The lag orients temporally, it does not
> prove cause. To claim causality you have to intervene on the variable (e.g.
> calibrate FREQOFF and measure again).
