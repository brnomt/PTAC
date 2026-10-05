#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Analizador de telemetría PTAC
=============================

Lee uno o más logs ``ptac_telemetry.jsonl`` (formato JSON Lines) y ayuda a
**entender las métricas**:

  * estadística descriptiva por serie;
  * **matriz de correlación de Pearson** entre todas las variables — la clave
    para descubrir relaciones *directas* (suben juntas) e *inversas* (una sube,
    la otra baja);
  * ranking de los pares más correlacionados (y más anticorrelacionados);
  * **correlación con retardo (lag)** de un objetivo (por defecto el throughput)
    contra el resto: detecta relaciones *indirectas* donde una variable cambia
    *antes* que otra (un indicador adelantado);
  * un **reporte HTML autocontenido** (sin dependencias ni internet) con gráficos
    en canvas, mapa de calor de correlaciones y tablas;
  * export CSV opcional; PNG opcional si ``matplotlib`` está instalado.

Uso::

    python3 tools/telemetry_analyze.py ptac_telemetry.jsonl
    python3 tools/telemetry_analyze.py ptac_telemetry.jsonl ptac_telemetry.rx.jsonl
    python3 tools/telemetry_analyze.py ptac_telemetry.jsonl --target tput_kbps --max-lag 5
    python3 tools/telemetry_analyze.py ptac_telemetry.jsonl --html report.html --csv data.csv

Nota metodológica: **correlación no implica causalidad**. Pearson mide relación
lineal; un valor alto puede deberse a una tercera variable. El lag ayuda a
distinguir dirección temporal, no causalidad.
"""

import argparse
import csv
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

# Orden curado de las métricas para los gráficos (las extra se añaden al final).
DEFAULT_METRICS = [
    "tput_kbps", "tput_avg_kbps",           # rendimiento
    "fer", "fer_win",                        # fiabilidad
    "bytes", "sent", "acked", "retx", "dropped",
    "rssi", "lqi", "freq_dev_khz",           # radio
    "rx_fifo", "tx_fifo", "ovf", "unf",
    "heap_free", "gc",                       # host
]
# Métricas que no se grafican ni correlacionan (identificadores / flags / ejes).
NON_NUMERIC = {"kind", "sid", "marc", "flags", "warn", "n", "t_ms"}


# =====================================================================
#  Carga
# =====================================================================


def load_jsonl(path: str) -> Tuple[dict, List[dict]]:
    """Devuelve ``(meta, samples)`` de un archivo JSON Lines de telemetría."""
    meta: dict = {}
    samples: List[dict] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue  # línea corrupta/incompleta: se ignora
            if obj.get("kind") == "meta":
                meta = obj
            else:
                samples.append(obj)
    return meta, samples


def numeric_keys(samples: List[dict]) -> List[str]:
    """Claves con valor numérico en al menos una muestra, en orden curado."""
    present = set()
    for s in samples:
        for k, v in s.items():
            if k in NON_NUMERIC:
                continue
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                present.add(k)
    ordered = [k for k in DEFAULT_METRICS if k in present]
    ordered += sorted(present - set(ordered))
    return ordered


# =====================================================================
#  Estadística
# =====================================================================


def _column(samples: List[dict], key: str) -> List[Optional[float]]:
    return [s.get(key) if isinstance(s.get(key), (int, float)) else None for s in samples]


def describe(values: List[Optional[float]]) -> dict:
    xs = [v for v in values if v is not None]
    n = len(xs)
    if n == 0:
        return {"n": 0}
    mean = sum(xs) / n
    var = sum((x - mean) ** 2 for x in xs) / n
    return {
        "n": n,
        "min": min(xs),
        "max": max(xs),
        "mean": mean,
        "std": math.sqrt(var),
        "last": xs[-1],
    }


def pearson(pairs: List[Tuple[float, float]]) -> Optional[float]:
    """Coeficiente de Pearson sobre pares completos (sin nulos). Devuelve None
    si hay menos de 3 pares o si alguna serie es constante (sin varianza)."""
    n = len(pairs)
    if n < 3:
        return None
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    num = sum((x - mx) * (y - my) for x, y in pairs)
    dx = math.sqrt(sum((x - mx) ** 2 for x, _ in pairs))
    dy = math.sqrt(sum((y - my) ** 2 for _, y in pairs))
    if dx == 0.0 or dy == 0.0:
        return None
    return num / (dx * dy)


def corr_matrix(samples: List[dict], keys: List[str]) -> List[List[Optional[float]]]:
    cols = {k: _column(samples, k) for k in keys}
    m: List[List[Optional[float]]] = []
    for a in keys:
        row: List[Optional[float]] = []
        for b in keys:
            pairs = [(x, y) for x, y in zip(cols[a], cols[b]) if x is not None and y is not None]
            row.append(pearson(pairs))
        m.append(row)
    return m


def top_pairs(keys: List[str], matrix: List[List[Optional[float]]], top: int
              ) -> List[Tuple[str, str, float]]:
    out: List[Tuple[str, str, float]] = []
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            r = matrix[i][j]
            if r is not None:
                out.append((keys[i], keys[j], r))
    out.sort(key=lambda t: abs(t[2]), reverse=True)
    return out[:top]


def lagged_corr(samples: List[dict], target: str, key: str, max_lag: int
                ) -> List[Tuple[int, Optional[float]]]:
    """r(target[t], key[t+lag]) para lag en [-max_lag, +max_lag].

    ``lag > 0`` significa que ``key`` va *adelantada* respecto a ``target``
    (relación indirecta: key cambia antes).
    """
    tv = _column(samples, target)
    kv = _column(samples, key)
    out: List[Tuple[int, Optional[float]]] = []
    for lag in range(-max_lag, max_lag + 1):
        pairs = []
        for i in range(len(samples)):
            j = i + lag
            if 0 <= j < len(samples) and tv[i] is not None and kv[j] is not None:
                pairs.append((tv[i], kv[j]))
        out.append((lag, pearson(pairs)))
    return out


def best_lag(lag_rows: List[Tuple[int, Optional[float]]]) -> Optional[Tuple[int, float]]:
    best: Optional[Tuple[int, float]] = None
    for lag, r in lag_rows:
        if r is None:
            continue
        if best is None or abs(r) > abs(best[1]):
            best = (lag, r)
    return best


# =====================================================================
#  Reporte
# =====================================================================


def build_dataset(name: str, samples: List[dict], target: str, max_lag: int,
                  top: int) -> dict:
    keys = numeric_keys(samples)
    matrix = corr_matrix(samples, keys)
    stats = {k: describe(_column(samples, k)) for k in keys}
    tkeys = []
    if target in keys:
        for k in keys:
            if k != target:
                rows = lagged_corr(samples, target, k, max_lag)
                bl = best_lag(rows)
                tkeys.append({"key": k, "rows": rows, "best": bl})
        tkeys.sort(key=lambda d: abs(d["best"][1]) if d["best"] else -1, reverse=True)
    # Series para los gráficos: sólo los valores (nulos → None).
    series = {k: _column(samples, k) for k in keys}
    return {
        "name": name,
        "n": len(samples),
        "keys": keys,
        "matrix": matrix,
        "stats": stats,
        "top": top_pairs(keys, matrix, top),
        "target": target,
        "target_lags": tkeys,
        "max_lag": max_lag,
        "series": series,
        "t_ms": [s.get("t_ms", 0) for s in samples],
    }


def print_report(ds: dict) -> None:
    """Resumen legible en consola: stats, correlaciones top y lag."""
    name = os.path.basename(ds["name"])
    print(f"\n{'═' * 74}")
    print(f"  {name}   ·   {ds['n']} muestras   ·   {len(ds['keys'])} series")
    print(f"{'═' * 74}")

    print("\n  ── Estadística descriptiva ──")
    print(f"  {'serie':<16}{'n':>5}{'min':>12}{'mean':>12}{'max':>12}{'std':>12}")
    for k in ds["keys"]:
        st = ds["stats"][k]
        if not st.get("n"):
            continue
        # %.4g evita que valores grandes (heap_free en bytes) rompan la tabla.
        print(f"  {k:<16}{st['n']:>5}{st['min']:>12.4g}{st['mean']:>12.4g}"
              f"{st['max']:>12.4g}{st['std']:>12.4g}")

    print(f"\n  ── Pares más correlacionados (|r|, Pearson) ──")
    print(f"  {'r':>7}  relación")
    for a, b, r in ds["top"]:
        sign = "directa  (+)" if r >= 0 else "inversa  (−)"
        print(f"  {r:>+7.3f}  {a} ↔ {b}   · {sign}")

    if ds["target_lags"]:
        t = ds["target"]
        print(f"\n  ── ¿Quién se adelanta a «{t}»? (mejor lag) ──")
        print(f"  lag>0 ⇒ la serie va ADELANTADA a {t} (indicador temprano)")
        for d in ds["target_lags"][:8]:
            if not d["best"]:
                continue
            lag, r = d["best"]
            when = "0 (simultáneo)" if lag == 0 else (
                f"+{lag} (adelanta)" if lag > 0 else f"{lag} (atrasa)")
            print(f"  {d['key']:<16} r={r:+.3f}  lag={when}")
    print()


def write_csv(path: str, samples: List[dict]) -> None:
    keys = numeric_keys(samples)
    extra = ["kind", "n", "t_ms", "sid"]
    header = extra + [k for k in keys if k not in extra]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        for s in samples:
            w.writerow(s)
    print(f"  CSV escrito: {path}")


def _fmt(v, nd=3):
    return "—" if v is None else f"{v:.{nd}f}"


_HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>PTAC · Reporte de telemetría</title>
<style>
  :root { color-scheme: dark; }
  body { background:#0f1216; color:#e6e6e6; font-family: ui-monospace, Menlo, Consolas, monospace; margin:0; padding:24px; }
  h1 { color:#ff7ae0; margin:0 0 4px; }
  h2 { color:#7ad1ff; border-bottom:1px solid #2a2f37; padding-bottom:6px; margin-top:36px; }
  h3 { color:#a7b0bd; margin:22px 0 8px; font-weight:600; }
  .muted { color:#8b95a3; font-size:13px; }
  .grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(430px,1fr)); gap:14px; }
  .card { background:#161a20; border:1px solid #232a33; border-radius:8px; padding:10px 12px; }
  canvas { display:block; width:100%; height:auto; }
  table { border-collapse:collapse; width:100%; margin-top:8px; font-size:13px; }
  th,td { border-bottom:1px solid #232a33; padding:5px 8px; text-align:right; }
  th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) { text-align:left; }
  .pos { color:#ff6b6b; } .neg { color:#6b9bff; }
  .legend { font-size:12px; color:#8b95a3; margin:6px 0 0; }
  .series { display:flex; flex-wrap:wrap; gap:8px 18px; font-size:12px; }
  .series span { display:inline-flex; align-items:center; gap:6px; }
  .chip { width:11px; height:11px; border-radius:2px; display:inline-block; }
</style>
</head>
<body>
<h1>PTAC · Reporte de telemetría</h1>
<div class="muted" id="subtitle"></div>
<div id="report"></div>

<script>
const DATA = __DATA__;

// Paleta para las series en un mismo gráfico.
const PALETTE = ["#ff7ae0","#7ad1ff","#54e0a0","#ffd166","#ff6b6b","#b48cff","#4fd6d6","#c0c0c0","#f08c3a"];

function el(tag, attrs={}, text=null) {
  const e = document.createElement(tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== null) e.textContent = text;
  return e;
}

// Dibuja una o más series sobre un canvas (cada una normalizada a su min/max
// cuando `shareScale` es falso; si es true, usan la escala común del grupo).
function drawChart(canvas, labels, cols, title, shareScale=false) {
  const DPR = window.devicePixelRatio || 1;
  const W = canvas.clientWidth || 420, H = 130;
  canvas.width = W*DPR; canvas.height = H*DPR;
  const ctx = canvas.getContext('2d');
  ctx.scale(DPR,DPR);
  ctx.clearRect(0,0,W,H);
  const padL=46, padR=8, padT=20, padB=18;
  const plotW = W-padL-padR, plotH = H-padT-padB;

  // Rango global si comparten escala, si no, por serie.
  const ranges = cols.map(vals => {
    const xs = vals.filter(v=>v!==null && v!==undefined);
    if (!xs.length) return null;
    let mn=Math.min(...xs), mx=Math.max(...xs);
    if (mn===mx){ mn-=1; mx+=1; }
    return [mn,mx];
  });
  let gmn=Infinity, gmx=-Infinity;
  ranges.forEach(r=>{ if(r){ gmn=Math.min(gmn,r[0]); gmx=Math.max(gmx,r[1]); }});
  if(!isFinite(gmn)){ gmn=0; gmx=1; }

  const n = labels.length || 1;
  const X = i => padL + plotW * (n<=1?0:i/(n-1));
  const Y = (v,mn,mx) => padT + plotH * (1 - (v-mn)/(mx-mn));

  // Rejilla + eje
  ctx.strokeStyle="#232a33"; ctx.fillStyle="#8b95a3"; ctx.font="10px ui-monospace,monospace";
  ctx.lineWidth=1;
  for(let g=0; g<=2; g++){
    const y = padT + plotH*g/2;
    ctx.beginPath(); ctx.moveTo(padL,y); ctx.lineTo(W-padR,y); ctx.stroke();
  }
  ctx.textAlign="left";
  ctx.fillStyle="#a7b0bd"; ctx.font="11px ui-monospace,monospace";
  ctx.fillText(title, 4, 12);

  // Etiquetas min/max del primer rango disponible
  const r0 = shareScale ? [gmn,gmx] : (ranges.find(r=>r)||[0,1]);
  ctx.fillStyle="#8b95a3"; ctx.font="9px ui-monospace,monospace";
  ctx.fillText(r0[1].toFixed(2), 3, padT+7);
  ctx.fillText(r0[0].toFixed(2), 3, padT+plotH-1);

  cols.forEach((vals,ci)=>{
    const r = shareScale ? [gmn,gmx] : (ranges[ci]||[0,1]);
    ctx.strokeStyle = PALETTE[ci % PALETTE.length];
    ctx.lineWidth=1.6; ctx.beginPath();
    let started=false;
    for(let i=0;i<vals.length;i++){
      const v=vals[i];
      if(v===null || v===undefined){ started=false; continue; }
      const x=X(i), y=Y(v,r[0],r[1]);
      if(!started){ ctx.moveTo(x,y); started=true; } else ctx.lineTo(x,y);
    }
    ctx.stroke();
  });
}

function divergingColor(r){
  const a = Math.min(1, Math.abs(r));
  if (r >= 0) return `rgba(255,90,90,${0.15+0.85*a})`;
  return `rgba(90,130,255,${0.15+0.85*a})`;
}

function drawHeatmap(canvas, labels, matrix){
  const DPR = window.devicePixelRatio || 1;
  const n = labels.length;
  const cell = Math.max(16, Math.min(30, Math.floor(720/Math.max(n,1))));
  const labW = 96, labT = 96;
  const W = labW + n*cell + 8, H = labT + n*cell + 8;
  canvas.width = W*DPR; canvas.height = H*DPR;
  canvas.style.width = W+"px"; canvas.style.height = H+"px";
  const ctx = canvas.getContext('2d'); ctx.scale(DPR,DPR);
  ctx.clearRect(0,0,W,H);
  ctx.font="10px ui-monospace,monospace"; ctx.textBaseline="middle";
  for(let i=0;i<n;i++){
    // etiqueta superior (rotada)
    ctx.save();
    ctx.translate(labW + i*cell + cell/2, labT-4);
    ctx.rotate(-Math.PI/3.4);
    ctx.fillStyle="#a7b0bd"; ctx.textAlign="left";
    ctx.fillText(labels[i], 0, 0);
    ctx.restore();
    // etiqueta izquierda
    ctx.fillStyle="#a7b0bd"; ctx.textAlign="right";
    ctx.fillText(labels[i], labW-6, labT + i*cell + cell/2);
    for(let j=0;j<n;j++){
      const r = matrix[i][j];
      ctx.fillStyle = (r===null||r===undefined) ? "#1b2027" : divergingColor(r);
      ctx.fillRect(labW + j*cell, labT + i*cell, cell-1, cell-1);
      if (r!==null && r!==undefined && cell>=20){
        ctx.fillStyle="#e6e6e6"; ctx.textAlign="center";
        ctx.fillText(r.toFixed(1), labW + j*cell + cell/2, labT + i*cell + cell/2);
      }
    }
  }
}

function table(headers, rows, kind){
  const t = el("table");
  const tr = el("tr"); headers.forEach(h=>tr.appendChild(el("th",{},h))); t.appendChild(tr);
  rows.forEach(r=>{
    const row = el("tr");
    r.forEach((c,i)=>{
      const td = el("td",{},c);
      if(kind==="corr" && i===2){ td.className = parseFloat(c)>=0 ? "pos":"neg"; }
      row.appendChild(td);
    });
    t.appendChild(row);
  });
  return t;
}

function renderDataset(ds){
  const wrap = el("div");
  wrap.appendChild(el("h2", {}, `${ds.name}  ·  ${ds.n} muestras`));

  // 1) Gráficos (small multiples)
  wrap.appendChild(el("h3",{}, "Series temporales"));
  const grid = el("div", {class:"grid"});
  ds.keys.forEach((k,idx)=>{
    const card = el("div",{class:"card"});
    const c = el("canvas"); c.height=130;
    card.appendChild(c);
    grid.appendChild(card);
    drawChart(c, ds.t_ms, [ds.series[k]], k);
  });
  wrap.appendChild(grid);

  // 2) Overlay de rendimiento con la serie de radio elegida (doble escala)
  wrap.appendChild(el("h3",{}, "Rendimiento vs. radio (normalizado, doble escala)"));
  const overlayKeys = ["tput_kbps","freq_dev_khz","rssi","fer_win"].filter(k=>ds.keys.includes(k));
  if (overlayKeys.length){
    const card = el("div",{class:"card"});
    const c = el("canvas"); c.style.height="180px"; c.height=180;
    card.appendChild(c);
    const legend = el("div",{class:"series"});
    overlayKeys.forEach((k,i)=>{
      const s = el("span"); const chip = el("span",{class:"chip"});
      chip.style.background = PALETTE[i%PALETTE.length];
      s.appendChild(chip); s.appendChild(document.createTextNode(k));
      legend.appendChild(s);
    });
    card.appendChild(legend);
    wrap.appendChild(card);
    drawChart(c, ds.t_ms, overlayKeys.map(k=>ds.series[k]), "todas normalizadas 0..1", false);
  }

  // 3) Mapa de calor de correlaciones
  wrap.appendChild(el("h3",{}, "Matriz de correlación (Pearson)"));
  const hmWrap = el("div",{class:"card"});
  const hm = el("canvas"); hmWrap.appendChild(hm);
  hmWrap.appendChild(el("div",{class:"legend"},
    "rojo = relación directa (+) · azul = relación inversa (−) · oscuro = sin relación"));
  wrap.appendChild(hmWrap);
  drawHeatmap(hm, ds.keys, ds.matrix);

  // 4) Pares más correlacionados
  wrap.appendChild(el("h3",{}, "Pares más correlacionados"));
  const rows = ds.top.map(([a,b,r])=>[a,b,r.toFixed(3),
     r>=0?"directa (+)":"inversa (−)"]);
  wrap.appendChild(table(["serie A","serie B","r","tipo"], rows, "corr"));

  // 5) Lag respecto al objetivo
  if (ds.target_lags && ds.target_lags.length){
    wrap.appendChild(el("h3",{}, `¿Quién se adelanta a «${ds.target}»?`));
    const lrows = ds.target_lags.filter(d=>d.best).map(d=>{
      const [lag,r]=d.best;
      const when = lag===0 ? "0 (simultáneo)" : (lag>0?`+${lag} (adelanta)`:`${lag} (atrasa)`);
      return [d.key, r.toFixed(3), when];
    });
    wrap.appendChild(table(["serie","mejor r","lag"], lrows, "corr"));
  }
  return wrap;
}

(function(){
  const root = document.getElementById("report");
  document.getElementById("subtitle").textContent =
    "Correlación no implica causalidad · generado por tools/telemetry_analyze.py";
  DATA.forEach(ds => root.appendChild(renderDataset(ds)));
})();
</script>
</body>
</html>
"""


def write_html(path: str, datasets: List[dict]) -> None:
    payload = json.dumps(datasets, ensure_ascii=False)
    html = _HTML.replace("__DATA__", payload)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"  Reporte HTML escrito: {path}")


def write_png(datasets: List[dict], out_prefix: str) -> None:
    """PNG opcional por dataset (requiere matplotlib)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt  # noqa: F401
    except ImportError:
        print("  (matplotlib no instalado: se omite PNG — pip install matplotlib)")
        return
    import matplotlib.pyplot as plt

    for ds in datasets:
        keys = [k for k in ds["keys"] if ds["stats"][k].get("n")]
        if not keys:
            continue
        cols = min(3, len(keys))
        rows = math.ceil(len(keys) / cols)
        fig, axes = plt.subplots(rows, cols, figsize=(4.2 * cols, 1.6 * rows), squeeze=False)
        x = range(len(ds["t_ms"]))
        for i, k in enumerate(keys):
            ax = axes[i // cols][i % cols]
            ax.plot(x, [v if v is not None else float("nan") for v in ds["series"][k]],
                    linewidth=1.0, color="#d0338f")
            ax.set_title(k, fontsize=8)
            ax.tick_params(labelsize=6)
        for j in range(len(keys), rows * cols):
            axes[j // cols][j % cols].axis("off")
        fig.suptitle(ds["name"], fontsize=9)
        fig.tight_layout()
        out = f"{out_prefix}_{os.path.splitext(os.path.basename(ds['name']))[0]}.png"
        fig.savefig(out, dpi=130)
        plt.close(fig)
        print(f"  PNG escrito: {out}")


# =====================================================================
#  CLI
# =====================================================================


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Analiza y grafica la telemetría de PTAC")
    p.add_argument("files", nargs="*", default=["ptac_telemetry.jsonl"],
                   help="Uno o más archivos .jsonl (por defecto ptac_telemetry.jsonl)")
    p.add_argument("--html", default="ptac_telemetry_report.html",
                   help="Ruta del reporte HTML ('' para omitir)")
    p.add_argument("--csv", default="", help="Exportar las muestras a CSV")
    p.add_argument("--png", default="", help="Prefijo para PNG por dataset (requiere matplotlib)")
    p.add_argument("--target", default="tput_kbps",
                   help="Serie objetivo para el análisis de lag (por defecto tput_kbps)")
    p.add_argument("--max-lag", type=int, default=5, help="Retardo máximo (± muestras)")
    p.add_argument("--top", type=int, default=15, help="Nº de pares a listar")
    return p


def main() -> int:
    args = build_parser().parse_args()

    datasets: List[dict] = []
    for path in args.files:
        if not os.path.isfile(path):
            print(f"  Aviso: no existe {path!r} — se omite", file=sys.stderr)
            continue
        meta, samples = load_jsonl(path)
        if not samples:
            print(f"  Aviso: {path!r} no tiene muestras — se omite", file=sys.stderr)
            continue
        ds = build_dataset(path, samples, args.target, args.max_lag, args.top)
        datasets.append(ds)
        print_report(ds)
        if args.csv:
            out = args.csv if len(args.files) == 1 else \
                f"{os.path.splitext(args.csv)[0]}_{os.path.splitext(os.path.basename(path))[0]}.csv"
            write_csv(out, samples)

    if not datasets:
        print("No hay datos para analizar.", file=sys.stderr)
        return 1

    if args.html:
        write_html(args.html, datasets)
    if args.png:
        write_png(datasets, args.png)
    return 0


if __name__ == "__main__":
    sys.exit(main())
