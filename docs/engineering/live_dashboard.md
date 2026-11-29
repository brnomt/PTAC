# Live transfer dashboard (`ptac/ui.py`)

> A single dashboard for two topologies: **one node** (`send` / `receive`) and
> **the full A↔B pair** (`test`, in-process loopback).

---

## 1. What it shows

There are two implementations of the dashboard in `ptac/ui.py`, both based on
`rich.live.Live` (repaint at 4 Hz) and with the same public contract:

| Class | Use | Layout |
|---|---|---|
| `TransferDisplay` | `send` (TX) and `receive` (RX), a single node over hardware or TCP | header · progress · statistics · link quality · logs |
| `DualTransferDisplay` | `main.py test` (in-process loopback) | header · **A (TX) and B (RX) side by side** · shared log |

`DualTransferDisplay` is the **compact** version of the former: each node fits in
half a terminal (shorter bars, metrics in two lines of text) so that the pair can
be seen together in an 80×24 window.

Each side is obtained with `display.node("A")` / `display.node("B")` and exposes
the same methods as `TransferDisplay`:

```python
display.node("A").update_target(file_name="f.bin", file_size=50000, total_frames=309)
display.node("A").update_progress(bytes_done, frames_done)
display.node("A").update_stats(frames_sent=..., frames_acked=..., fer=..., pdr=...)
display.node("A").set_status("TRANSFERRING")
display.node("A").add_log("SYN sent")
```

### Rows of each panel

| Row | TX (A) | RX (B) |
|---|---|---|
| `📦` | byte bar + `done/total` | same (placeholder until `FILE_META`) |
| `📡` | frame bar + `done/total` | same |
| counters | `Sent · ACK · RTX` | `Recv · NACK` |
| `FER` / `PDR` | measured from retransmissions | `FER —` (the RX **cannot** measure loss; only the TX sees the missing ACK) |
| rates | `payload` (compressed) · `file` (original, LZ4 included) | same |
| link | `RTT · RTO · win · RSSI` | same (no RSSI on loopback) |

---

## 2. How it is fed (no new callbacks)

`main.py test` runs TX and RX in the **same process** and in the same event loop,
so a single sampler (`_drive_dual_display`) reads every 250 ms the counters that
the nodes already keep in memory:

* TX: `node_tx.active_arq` (`frames_sent`, `frames_acked`, `frames_retransmitted`,
  `nacks_received`, `_rtt_estimate`, `ack_timeout`, `window_size`,
  `_send_started_at`).
* RX: `node_rx.active_arq` (`_recv_count`, `nacks_sent`, `_total_frames`,
  `start_seq`) and the session row (`session_mgr.list_sessions()`) for the
  file name/size announced in `FILE_META`.

This respects two invariants of the project:

1. It **does not change the signatures** of `send_file` / `receive_file` (the tests
   mock them with fixed signatures).
2. It **performs no radio I/O** inside the sampling loop, just like the telemetry
   (`ptac/app/telemetry.py`).

Sampling keeps painting when a node is **stuck** (retrying, without ACKs): a panel
driven only by progress callbacks froze exactly in the case that matters most.

---

## 3. When it is drawn

| Situation | Behaviour |
|---|---|
| `test` in an interactive terminal | `DualTransferDisplay` live (default) |
| `test` with stdout redirected (CI, pipe, test suite) | **off** — no repaint at 4 Hz |
| `--live` | forces it; with redirected output it prints **a final snapshot** when finishing |
| `--no-live` | never draws it (flat output) |

The decision is made by `_dual_display_enabled(args)` by querying
`sys.stdout.isatty()`. The existing tests capture stdout, so the suite
never sees the dashboard.

Without `rich` installed, `DualTransferDisplayFallback` keeps the same contract
(`node()`, `start()`, `stop()`, `add_log()`, `set_status()`) and dumps the final
state of the pair as plain text.

---

## 4. Logs

`attach_log_panel(display)` reroutes the `logging` records to the panel while
the `Live` owns the terminal (otherwise each warning is painted over and
disappears on a refresh). `detach_log_panel()` restores the console handler and
`replay_warnings()` reprints at the end the `WARNING`/`ERROR` records that the
transient panel took with it — the same contract as `send` / `receive`.

---

## 5. Verification

* `tests/test_ui_progress.py::DualDashboardTest` — both nodes in 80×24, `FER —`
  on RX, unknown metric reported, node prefix in the logs and contract parity of
  the fallback.
* Manual test: `python3 main.py test --size 50000` in a real terminal.
