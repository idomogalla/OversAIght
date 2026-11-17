"""Contrasta la anotación manual de Nico (Excel) con el ground truth y con las corridas.

La anotación manual es independiente del parser: sirve para verificar el GT
pre-anotado (que comparte `pdftotext -layout` y alias con B2) en los informes
que ambos cubren. Solo se usan filas completas (empresa, métrica, valor,
período y archivo) cuyo archivo está en el manifiesto del corpus.

Uso (desde la raíz del repo):
    uv run --project backend python backend/scripts/compare_manual_annotation.py \
        [--runs runs/deterministic runs/agent_...] [--out reports/anotacion_manual.md]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from decimal import Decimal
from pathlib import Path

import openpyxl

from oversaight_agent.evaluation.dataset import load_ground_truth, load_manifest
from oversaight_agent.numbers import fold, parse_value
from oversaight_agent.schema import MetricObservation

ROOT = Path(__file__).resolve().parents[2]
XLSX = ROOT / "data/ground_truth/Reportes_anotacion_manual.xlsx"

# Rótulo del Excel → metric_id del catálogo.
METRICS = {
    "ebitda (millones $ constantes)": "ebitda",
    "ebitda%": "margen_ebitda",
    "ebitda / ventas netas": "margen_ebitda",
    "deuda total / ebitda": "deuda_total_ebitda",
    "deuda / ebitda": "deuda_total_ebitda",
    "deuda neta / ebitda": "deuda_neta_ebitda",
    "ebitda / intereses": "ebitda_intereses",
}
RATING_LABEL = "calificacion de emisor en moneda local"


def period_key(raw) -> tuple[str, str] | None:
    """(period_end, period_type) del período anotado; None si no se puede interpretar."""

    if isinstance(raw, (int, float)) and 1990 < raw < 2100:
        return f"{int(raw)}-12", "fiscal_year"
    if isinstance(raw, dt.datetime):
        return None  # fechas sueltas sin tipo de período: ambiguas
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*\((.+)\)", str(raw))
    if not m:
        return None
    end = f"{m.group(3)}-{int(m.group(2)):02d}"
    kind = fold(m.group(4))
    if "movil" in kind or "ltm" in kind:
        return end, "ltm"
    if "ytd" in kind:
        return end, "interim"
    return None


def manual_value(raw, metric: str) -> Decimal | None:
    """Valor anotado como Decimal. Excel guarda algunos % como fracción (0,1474 = 14,74%)."""

    if isinstance(raw, (int, float)):
        v = Decimal(str(raw))
        if metric == "margen_ebitda" and abs(v) < 1:
            v *= 100
        return v
    parsed = parse_value(str(raw))
    return parsed.value if not parsed.missing else None


def tolerance(raw) -> Decimal:
    """Media unidad del último dígito anotado (o del que Excel conserva)."""

    text = str(raw).replace("x", "").replace("%", "").strip()
    decimals = len(text.split(",")[1]) if "," in text else (
        len(text.split(".")[1]) if isinstance(raw, float) and "." in text else 0)
    return Decimal(5) * Decimal(10) ** (-(decimals + 1))


def load_manual(manifest_files: dict[str, str]) -> tuple[list[dict], list[tuple[int, str]]]:
    ws = openpyxl.load_workbook(XLSX, data_only=True).worksheets[0]
    rows, skipped = [], []
    for i, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        company, label, value, period, _, page, file_name = r[:7]
        if not company or not label:
            continue
        if file_name not in manifest_files:
            skipped.append((i, "archivo vacío o fuera del corpus"))
            continue
        lab = fold(label)
        if lab == RATING_LABEL and value:
            rows.append({"row": i, "doc_id": manifest_files[file_name], "kind": "rating",
                         "label": label, "value": str(value)})
            continue
        metric = METRICS.get(lab)
        pk = period_key(period)
        if metric is None or value is None or pk is None:
            skipped.append((i, f"incompleta o ambigua: {label} / {value} / {period}"))
            continue
        rows.append({"row": i, "doc_id": manifest_files[file_name], "kind": "metric", "metric": metric,
                     "label": label, "raw": value, "value": manual_value(value, metric),
                     "tol": tolerance(value), "period_end": pk[0], "period_type": pk[1], "page": page})
    return rows, skipped


def find(metrics: list[dict], row: dict) -> dict | None:
    for m in metrics:
        if (m["metric"] == row["metric"] and m["period_end"] == row["period_end"]
                and m["period_type"] == row["period_type"] and m.get("currency", "ARS") == "ARS"):
            return m
    return None


def check(row: dict, extraction: dict | None) -> str:
    """ok / distinto (valor) / falta, para una fila manual contra una extracción."""

    if extraction is None:
        return "sin datos"
    if row["kind"] == "rating":
        notes = [r["rating"] for r in extraction["ratings"] if r.get("instrument_type") == "issuer_long_term"]
        ok = any(fold(n).startswith(fold(row["value"])) and
                 fold(n)[len(fold(row["value"])):][:1] not in ("+", "-") for n in notes)
        return "ok" if ok else f"distinto ({', '.join(notes) or 'falta'})"
    m = find(extraction["metrics"], row)
    if m is None:
        return "falta"
    valor = MetricObservation.model_validate(m).value
    if valor is None:
        return ("ok" if parse_value(m["value_raw"]).missing and row["value"] is None
                else f"distinto ({m['value_raw']})")
    if row["value"] is None:
        return f"distinto ({m['value_raw']})"
    decimales = max(0, -valor.as_tuple().exponent)
    slack = row["tol"] + Decimal(5) * Decimal(10) ** (-(decimales + 1))
    return "ok" if abs(valor - row["value"]) <= slack else f"distinto ({m['value_raw']})"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", type=Path, default=[])
    ap.add_argument("--out", type=Path, default=ROOT / "reports/anotacion_manual.md")
    ap.add_argument("--gt", type=Path, default=ROOT / "data/ground_truth")
    args = ap.parse_args()

    manifest = {r.file_name: r.doc_id for r in load_manifest(ROOT / "data/corpus/manifest.csv")}
    rows, skipped = load_manual(manifest)
    sources: dict[str, dict[str, dict | None]] = {"GT (Hugo)": {}}
    anotaciones = load_ground_truth(args.gt)
    for doc_id in {r["doc_id"] for r in rows}:
        registro = anotaciones.get(doc_id)
        sources["GT (Hugo)"][doc_id] = registro.extraction.model_dump(mode="json") if registro else None
    for run in args.runs:
        sources[run.name] = {}
        for doc_id in {r["doc_id"] for r in rows}:
            p = run / "predictions" / f"{doc_id}.json"
            sources[run.name][doc_id] = (json.loads(p.read_text(encoding="utf-8"))["extraction"]
                                         if p.exists() else None)

    names = list(sources)
    lines = ["# Anotación manual vs. ground truth y corridas", "",
             f"Filas manuales comparadas: {len(rows)} (de {XLSX.name}). "
             f"Filas omitidas: {len(skipped)}.", "",
             "## Resumen (filas que coinciden con la anotación manual)", "",
             "| Fuente | Coinciden | Distintas | Faltan |", "|---|---|---|---|"]
    detail = {name: [check(r, sources[name].get(r["doc_id"])) for r in rows] for name in names}
    for name in names:
        res = detail[name]
        lines.append(f"| {name} | {sum(x == 'ok' for x in res)} | "
                     f"{sum(x.startswith('distinto') for x in res)} | "
                     f"{sum(x in ('falta', 'sin datos') for x in res)} |")
    lines += ["", "## Detalle", "",
              "| Fila | Informe | Métrica | Período | Manual | " + " | ".join(names) + " |",
              "|---|---|---|---|---|" + "---|" * len(names)]
    for i, r in enumerate(rows):
        what = r.get("metric", "rating LP")
        period = f"{r['period_end']} {r['period_type']}" if r["kind"] == "metric" else "-"
        manual = r.get("raw", r.get("value"))
        lines.append(f"| {r['row']} | {r['doc_id']} | {what} | {period} | {manual} | "
                     + " | ".join(detail[n][i] for n in names) + " |")
    lines += ["", "## Filas omitidas", ""] + [f"- fila {i}: {why}" for i, why in skipped]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:12 + len(names)]))
    print(f"\nreporte: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
