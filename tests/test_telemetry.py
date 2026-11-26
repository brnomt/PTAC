#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests del módulo de telemetría (``ptac/app/telemetry.py``).

Cubren:
  * formato JSON Lines puro y campos de correlación;
  * métricas derivadas (throughput instantáneo/promedio, FER acumulado y de
    ventana móvil);
  * advertencias por overflow de FIFO y por disparo del FER;
  * el formato exacto del panel de consola;
  * lectura concurrente del ``.jsonl`` mientras se escribe (flush por línea);
  * robustez: una fuente que falla no puede tumbar la telemetría;
  * **no injerencia**: adjuntar telemetría a un ``PTACNode`` real sobre el
    radio loopback no altera la comunicación (la transferencia sigue igual y
    el SHA-256 cuadra).
"""

import asyncio
import io
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ptac.app import telemetry  # noqa: E402
from ptac.app.telemetry import (  # noqa: E402
    CallableSource,
    NodeTelemetrySource,
    RadioTelemetry,
    RawCounters,
    TelemetryRecorder,
)


class _Clock:
    """Reloj determinista para testeos sin depender del tiempo real."""

    def __init__(self, start: float = 1000.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


def _read_jsonl(path):
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(ln) for ln in f if ln.strip()]


class JsonlFormatTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "t.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_meta_header_and_samples_are_one_json_per_line(self):
        rec = TelemetryRecorder(
            source=CallableSource(lambda: RawCounters()),
            path=self.path, console=False, interval_ms=50, header=True,
        )
        rec.sample_once()
        rec.sample_once()
        rec._finalize()

        records = _read_jsonl(self.path)
        self.assertEqual(records[0]["kind"], "meta")
        self.assertTrue(all(r["kind"] == "sample" for r in records[1:]))
        self.assertEqual(len(records), 3)

    def test_meta_names_the_host_that_wrote_it(self):
        """``host`` is ``"win32"`` on every Windows box, so a log could not be
        attributed to a machine.  The whole "this host does 30 kbps, that one
        does 3" question is a question *about which host*, so the header has to
        carry the node name too."""
        import socket

        rec = TelemetryRecorder(
            source=CallableSource(lambda: RawCounters()),
            path=self.path, console=False, header=True,
        )
        rec.sample_once()
        rec._finalize()

        meta = _read_jsonl(self.path)[0]
        self.assertEqual(meta["node"], socket.gethostname())
        self.assertTrue(meta["node"])

    def test_sample_has_correlation_fields(self):
        rec = TelemetryRecorder(
            source=CallableSource(lambda: RawCounters(
                bytes_done=1000, frames_sent=8, retries=1,
                radio=RadioTelemetry(rssi_dbm=-60.5, lqi=40, freq_dev_khz=2.5,
                                     marcstate="TX", rx_fifo=3, tx_fifo=10),
            )),
            path=self.path, console=False,
        )
        s = rec.sample_once()
        d = json.loads(s.to_json())
        for key in ("n", "t_ms", "tput_kbps", "tput_avg_kbps", "bytes", "fer",
                    "fer_win", "sent", "acked", "dropped", "retx", "rssi",
                    "lqi", "freq_dev_khz", "marc", "rx_fifo", "tx_fifo",
                    "ovf", "unf", "heap_free", "gc", "warn", "flags"):
            self.assertIn(key, d, key)
        self.assertEqual(d["marc"], "TX")
        self.assertEqual(d["rssi"], -60.5)
        rec._finalize()


class DerivedMetricsTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "t.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def _recorder(self, source, window=20):
        return TelemetryRecorder(
            source=source, path=self.path, console=False, window=window,
            fsync_interval_s=0, header=False,
        )

    def test_instant_and_average_throughput(self):
        clock = _Clock()
        state = {"bytes": 0}
        source = CallableSource(lambda: RawCounters(bytes_done=state["bytes"]))
        with mock.patch.object(telemetry.time, "monotonic", clock):
            rec = self._recorder(source)
            rec.sample_once()                       # t=0, primera muestra
            clock.advance(0.5)
            state["bytes"] = 937                    # 0.5 s a ~15 kbps
            s = rec.sample_once()
        # 937 bytes en 0.5 s = 14.99 kbps
        self.assertAlmostEqual(s.tput_kbps, 14.99, places=1)
        self.assertAlmostEqual(s.tput_avg_kbps, 14.99, places=1)
        rec._finalize()

    def test_cumulative_fer_matches_stack_definition(self):
        source = CallableSource(lambda: RawCounters(frames_sent=200, retries=10))
        rec = self._recorder(source)
        rec.sample_once()
        s = rec.sample_once()
        self.assertAlmostEqual(s.fer, 10 / 200, places=6)
        rec._finalize()

    def test_windowed_fer_uses_deltas_not_cumulative(self):
        """La ventana debe reflejar el empeoramiento *reciente*, no el histórico."""
        seq = [(0, 0), (20, 0), (40, 0), (60, 30)]  # (sent, retx)
        it = iter(seq)
        source = CallableSource(lambda: RawCounters(**_sent_retx(next(it))))
        rec = self._recorder(source, window=2)
        samples = [rec.sample_once() for _ in range(len(seq))]
        last = samples[-1]
        # Deltas de la ventana: (20,0) y (20,30) → 30/40 = 0.75.
        self.assertAlmostEqual(last.fer_win, 0.75, places=6)
        self.assertAlmostEqual(last.fer, 30 / 60, places=6)
        self.assertNotEqual(last.fer_win, last.fer)
        rec._finalize()


def _sent_retx(pair):
    sent, retx = pair
    return dict(frames_sent=sent, retries=retx)


class WarningTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "t.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_fifo_overflow_raises_warning_flag(self):
        it = iter([0, 1])
        source = CallableSource(lambda: RawCounters(
            radio=RadioTelemetry(rx_overflow=next(it))))
        rec = TelemetryRecorder(source=source, path=self.path, console=False, header=False)
        s1 = rec.sample_once()
        s2 = rec.sample_once()
        self.assertFalse(s1.warn)
        self.assertTrue(s2.warn)
        self.assertIn("OVF", s2.flags)
        rec._finalize()

    def test_fer_window_trip_raises_warning_flag(self):
        seq = [(0, 0), (20, 0), (40, 20)]  # 20/40 = 0.5 > FER_WARN
        it = iter(seq)
        source = CallableSource(lambda: RawCounters(**_sent_retx(next(it))))
        rec = TelemetryRecorder(source=source, path=self.path, console=False,
                                window=2, header=False)
        last = [rec.sample_once() for _ in range(len(seq))][-1]
        self.assertTrue(last.warn)
        self.assertIn("FER", last.flags)
        rec._finalize()

    def test_panel_matches_requested_format(self):
        stream = io.StringIO()
        source = CallableSource(lambda: RawCounters(
            bytes_done=1000, frames_sent=5,
            radio=RadioTelemetry(rssi_dbm=-71.0, lqi=30, freq_dev_khz=-3.2,
                                 marcstate="RX", rx_fifo=12, tx_fifo=0),
        ))
        rec = TelemetryRecorder(source=source, path=self.path, console=True,
                                stream=stream, force_console=True, header=False)
        rec.sample_once()
        out = stream.getvalue()
        for token in ("Throughput:", "kbps", "FER:", "RSSI:", "-71 dBm",
                      "FreqDev:", "-3.2 kHz", "FIFO: 12/64", "State: RX"):
            self.assertIn(token, out, token)
        rec._finalize()


class ConcurrencyTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "t.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_reader_parses_lines_while_the_writer_is_still_open(self):
        """flush() por línea: un lector concurrente ve líneas completas."""
        n = [0]
        source = CallableSource(lambda: RawCounters(bytes_done=n[0] * 100))
        rec = TelemetryRecorder(source=source, path=self.path, console=False,
                                header=True, fsync_interval_s=0)
        for i in range(3):
            n[0] = i
            rec.sample_once()
        # El archivo sigue abierto y sin cerrar; aun así debe leerse entero.
        self.assertIsNotNone(rec._fh)
        records = _read_jsonl(self.path)
        self.assertEqual(len(records), 4)  # meta + 3 muestras
        self.assertTrue(all(isinstance(r, dict) for r in records))
        rec._finalize()

    def test_fsync_persists_samples_to_disk(self):
        rec = TelemetryRecorder(source=CallableSource(lambda: RawCounters()),
                                path=self.path, console=False, header=False)
        rec.sample_once()
        rec._flush_and_fsync()
        # Tras fsync, el tamaño en disco debe reflejar la línea escrita.
        self.assertGreater(os.path.getsize(self.path), 0)
        rec._finalize()


class RobustnessTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "t.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_radio_fields_are_null_not_fake(self):
        rec = TelemetryRecorder(source=CallableSource(lambda: RawCounters()),
                                path=self.path, console=False, header=False)
        s = rec.sample_once()
        self.assertIsNone(s.rssi)
        self.assertIsNone(s.lqi)
        self.assertIsNone(s.freq_dev_khz)
        self.assertIsNone(s.marc)
        self.assertIsNone(s.rx_fifo)
        rec._finalize()

    def test_a_failing_source_does_not_kill_the_recorder(self):
        """La telemetría nunca debe ser fatal: un fallo se registra y se sigue."""
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("sensor caído")
            return RawCounters(bytes_done=100)

        async def drive():
            rec = TelemetryRecorder(source=CallableSource(flaky), path=self.path,
                                    console=False, interval_ms=20, header=False)
            rec.start()
            await asyncio.sleep(0.2)
            await rec.stop()
            return rec

        rec = asyncio.run(drive())  # no debe propagar la excepción
        records = _read_jsonl(self.path)
        self.assertGreaterEqual(len(records), 1)


class NodeIntegrationTest(unittest.TestCase):
    """La prueba clave: la telemetría no altera la comunicación."""

    def test_telemetry_does_not_alter_a_real_loopback_transfer(self):
        import main as ptac_main
        from ptac.radio.loopback import create_loopback_pair

        with tempfile.TemporaryDirectory() as tmp:
            radio_tx, radio_rx = create_loopback_pair()
            node_tx = ptac_main.PTACNode(radio=radio_tx, db_path=":memory:", receive_dir=tmp)
            node_rx = ptac_main.PTACNode(radio=radio_rx, db_path=":memory:", receive_dir=tmp)
            src = os.path.join(tmp, "payload.bin")
            payload = os.urandom(3000)
            with open(src, "wb") as f:
                f.write(payload)
            tpath = os.path.join(tmp, "ptac_telemetry.jsonl")

            async def run():
                await radio_tx.initialize()
                await radio_rx.initialize()
                rec = TelemetryRecorder(
                    source=NodeTelemetrySource(node_tx), path=tpath,
                    interval_ms=20, console=False,
                )
                rec.start()
                try:
                    tx_metrics, outpath = await asyncio.gather(
                        node_tx.send_file(src),
                        node_rx.receive_file(output_dir=tmp, timeout_s=20.0),
                    )
                finally:
                    await rec.stop()
                return tx_metrics, outpath

            try:
                tx_metrics, outpath = asyncio.run(run())
            finally:
                node_tx.close()
                node_rx.close()

            # 1) La comunicación quedó intacta: el archivo llegó idéntico.
            with open(outpath, "rb") as f:
                self.assertEqual(f.read(), payload)
            self.assertGreater(tx_metrics.frames_sent, 0)

            # 2) Se generó telemetría válida y coherente con la sesión.
            records = _read_jsonl(tpath)
            samples = [r for r in records if r.get("kind") == "sample"]
            self.assertGreaterEqual(len(samples), 1)
            self.assertEqual(records[0]["kind"], "meta")
            # El id de sesión se descubre durante la fase de datos y correlaciona
            # la telemetría con la sesión registrada en SQLite.
            self.assertIn(tx_metrics.session_id, {s["sid"] for s in samples})
            # Los bytes son acumulativos y las muestras avanzan en el tiempo.
            self.assertEqual(samples[-1]["bytes"], max(s["bytes"] for s in samples))
            self.assertEqual(samples[-1]["n"], len(samples))


class AnalyzerToolTest(unittest.TestCase):
    """La herramienta de análisis produce resumen en consola y reporte HTML."""

    def test_tool_reports_correlations_and_writes_selfcontained_html(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"kind": "meta", "interval_ms": 250}) + "\n")
                for i in range(12):
                    f.write(json.dumps({
                        "kind": "sample", "n": i + 1, "t_ms": i * 250,
                        "tput_kbps": 15.0 - i * 0.2,
                        "freq_dev_khz": 1.0 + i * 0.5,
                        "rssi": -55.0 - i, "fer_win": i * 0.005,
                        "bytes": i * 100, "sent": i, "retx": i // 4,
                    }) + "\n")
            html = os.path.join(tmp, "r.html")
            tool = os.path.join(PROJECT_ROOT, "tools", "telemetry_analyze.py")
            proc = subprocess.run([sys.executable, tool, path, "--html", html,
                                   "--target", "tput_kbps", "--max-lag", "3"],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("más correlacionados", proc.stdout)
            self.assertTrue(os.path.isfile(html))
            with open(html, encoding="utf-8") as f:
                content = f.read()
            self.assertIn("const DATA = [", content)
            self.assertNotIn("__DATA__", content)  # el placeholder fue reemplazado


if __name__ == "__main__":
    unittest.main(verbosity=2)



class ResumedChunksAreNotThroughputTest(unittest.TestCase):
    """A resumed transfer opens with frames_acked = start_seq.

    Counting those as bytes moved this session made tput open at hundreds of
    kbps and decay like 1/t — read in the field as "400 kbps degrading to 8".
    """

    def test_bytes_exclude_the_resumed_prefix(self):
        import types
        from ptac.app.telemetry import NodeTelemetrySource
        from ptac.config import PAYLOAD_MAX_SIZE

        arq = types.SimpleNamespace(
            start_seq=1890, _recv_count=0,
            get_metrics=lambda: {"frames_sent": 10, "frames_acked": 1900,
                                 "frames_retransmitted": 0,
                                 "frames_foreign_dropped": 0},
        )
        node = types.SimpleNamespace(active_arq=arq, _rxq=None, radio=None)
        raw = NodeTelemetrySource(node).snapshot()
        self.assertEqual(raw.bytes_done, 10 * PAYLOAD_MAX_SIZE)
