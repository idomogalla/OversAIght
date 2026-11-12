"""Agrega repeticiones de un mismo sistema (corridas `<nombre>_s<n>`) en media ± desvío.

Lee el JSON que escribe `oversaight score` (todas las corridas puntuadas juntas) y
agrupa por nombre sin el sufijo de semilla. Con `--alias viejo=nuevo` se renombra
una corrida antes de agrupar (p. ej. una corrida previa que cuenta como la semilla 1).

Uso (desde la raíz del repo):
    uv run --package oversaight-agent python agent/scripts/aggregate_repeats.py \
        reports/evaluacion.json [--alias a=b ...] [--exclude run ...] [--out reports/repeticiones.md]
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

from oversaight_agent.evaluation.score import LABELS

ROOT = Path(__file__).resolve().parents[2]
_SEED = re.compile(r"_s\d+$")

ROWS = [
    ("F1 métricas tabulares", lambda s: s["groups"]["metrics"]["f1"], "pct"),
    ("F1 calificaciones", lambda s: s["groups"]["ratings"]["f1"], "pct"),
    ("F1 factores cualitativos", lambda s: s["groups"]["factors"]["f1"], "pct"),
    ("Evidencia verificada", lambda s: s["evidence_verified"], "pct"),
    ("Recall de alertas", lambda s: s["alerts"]["recall"], "pct"),
    ("Latencia media por informe (s)", lambda s: s["economics"]["latency_mean_s"], "num"),
    ("Tokens de entrada por informe", lambda s: s["economics"]["input_tokens_per_doc"], "int"),
    ("Tokens de salida por informe", lambda s: s["economics"]["output_tokens_per_doc"], "int"),
]


def fmt(values: list[float], kind: str) -> str:
    if not values:
        return "—"
    mean = statistics.mean(values)
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    if kind == "pct":
        return f"{mean:.1%} ± {sd:.1%} ({min(values):.1%}–{max(values):.1%})"
    if kind == "int":
        return f"{mean:,.0f} ± {sd:,.0f}".replace(",", ".")
    return f"{mean:.1f} ± {sd:.1f}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("summary", type=Path)
    ap.add_argument("--alias", nargs="*", default=[])
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--out", type=Path, default=ROOT / "reports/repeticiones.md")
    args = ap.parse_args()

    alias = dict(a.split("=", 1) for a in args.alias)
    groups: dict[str, list[dict]] = defaultdict(list)
    for s in json.loads(args.summary.read_text(encoding="utf-8"))["systems"]:
        if s["run"] in args.exclude:
            continue
        groups[_SEED.sub("", alias.get(s["run"], s["run"]))].append(s)

    names = sorted(groups, key=lambda g: list(LABELS).index(groups[g][0]["meta"]["system"]))
    head = [LABELS.get(groups[g][0]["meta"]["system"], g) for g in names]
    lines = ["# Repeticiones: media ± desvío (mín–máx)", "",
             "| | " + " | ".join(head) + " |", "|---|" + "---|" * len(names),
             "| Corridas | " + " | ".join(str(len(groups[g])) for g in names) + " |"]
    for label, get, kind in ROWS:
        cells = []
        for g in names:
            vals = [v for s in groups[g] if (v := get(s)) is not None]
            cells.append(fmt(vals, kind))
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", "Corridas por sistema: " + "; ".join(
        f"{h}: {', '.join(s['run'] for s in groups[g])}" for h, g in zip(head, names, strict=True))]
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
