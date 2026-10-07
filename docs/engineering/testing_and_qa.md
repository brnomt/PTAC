# 🧪 Testing Strategy, Verification & QA

PTAC enforces a 4-tier verification model aligned with the V-Model development lifecycle.

---

## 🏛️ The 4-Level Verification Model

```
 LEVEL 4: Field RF Validation (RTL-SDR spectrum analysis, LOS range testing)
   ▲
 LEVEL 3: End-to-End System Simulation (test_e2e.py suite, fault injection)
   ▲
 LEVEL 2: Multi-layer Integration Testing (ARQ + FEC pipelines, SQLite CRUD)
   ▲
 LEVEL 1: Isolated Unit Tests (RS Codec, CRC-16, Interleaver, LZ4, SHA-256)
```

---

## 🚀 Running the Automated Test Suite

```bash
# 1. Run full unit test suite (297 tests, incl. BUG-34/35/41/42/43 regressions)
python3 -m pytest tests/ -q          # use -v for per-test detail

# 2. Run Layer-specific sandboxes
python3 -m ptac.link.codec
python3 -m ptac.transport.arq

# 3. Run full End-to-End simulation harness
python3 tests/test_e2e.py --suite
```

> ⚠️ **`tests/test_e2e.py` is a script** (`--suite`, 9 scenarios), not a pytest
> module — run it with `python3 tests/test_e2e.py --suite`, not via pytest.

---

## 📻 Simulated Channel Model (`LoopbackRadio`)

The testing harness incorporates a high-fidelity software radio simulator with configurable channel impairment parameters:

| Parameter | Model Semantics | Physical Analogy |
|---|---|---|
| `ber` | Bit Error Rate: Inverts individual bits with probability $p$. | Thermal AWGN noise. |
| `error_rate` | Frame Corruption Rate: Corrupts byte sequences per frame. | Transient interference. |
| `burst_error_len` | Length of contiguous damaged bytes when triggered. | Spark / Motor burst noise. |
| `latency_ms` | One-way fixed propagation delay. | Distance delay. |
| `half_duplex` | Shared medium collision model: overlapping TX lose both frames. | True half-duplex RF air. |
