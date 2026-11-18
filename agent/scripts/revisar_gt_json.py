"""revisar.py — Auditoría visual de un JSON de ground truth contra el PDF.

Cambiá GT_FILE al nombre del archivo que querés revisar.
Ejecutá:  uv run --with pandas python revisar.py
"""

# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas"]
# ///

import json
from pathlib import Path

import pandas as pd

# ──────────────────────────────────────────────────────────────────────
# ★  CAMBIÁ ACÁ EL ARCHIVO A REVISAR
# ──────────────────────────────────────────────────────────────────────
GT_FILE = "data/ground_truth/reports/mercadopago_moodys_2026-02-13.json"
# ──────────────────────────────────────────────────────────────────────

SEP = "─" * 72


def main() -> None:
    path = Path(GT_FILE)
    if not path.is_file():
        print(f"✗ No se encontró el archivo: {path}")
        return

    data = json.loads(path.read_text(encoding="utf-8"))
    ext = data["extraction"]

    # ── 1. Datos del informe ──────────────────────────────────────────
    r = ext["report"]
    print(f"\n{SEP}")
    print("  DATOS DEL INFORME")
    print(SEP)
    print(f"  Emisor:     {r.get('issuer_name', '—')}")
    print(f"  Agencia:    {r.get('agency', '—')}")
    print(f"  Fecha:      {r.get('report_date', '—')}")
    print(f"  Tipo:       {r.get('report_type', '—')}")

    status = data.get("annotation", {}).get("status", "—")
    print(f"  GT status:  {status}")

    # ── 2. Calificaciones ─────────────────────────────────────────────
    ratings = ext.get("ratings", [])
    print(f"\n{SEP}")
    print(f"  CALIFICACIONES ({len(ratings)})")
    print(SEP)
    for i, rt in enumerate(ratings, 1):
        outlook = rt.get("outlook") or "—"
        action = rt.get("action") or "—"
        prev = rt.get("previous_rating") or "—"
        print(f"  {i}. {rt['instrument']}")
        print(f"     rating: {rt['rating']}  |  outlook: {outlook}  |  action: {action}  |  prev: {prev}")

    # ── 3. Métricas financieras (tabla pandas) ────────────────────────
    metrics = ext.get("metrics", [])
    print(f"\n{SEP}")
    print(f"  MÉTRICAS FINANCIERAS ({len(metrics)} observaciones)")
    print(SEP)

    if metrics:
        columnas_clave = [
            "metric",
            "period_end",
            "period_type",
            "period_months",
            "value_raw",
            "currency",
            "scale",
            "kind",
            "currency_basis",
        ]
        df = pd.DataFrame(metrics)[columnas_clave]
        df = df.sort_values(
            ["metric", "period_end", "period_months"],
            ascending=[True, False, False],
        )
        df = df.reset_index(drop=True)

        pd.set_option("display.max_rows", None)
        pd.set_option("display.max_columns", None)
        pd.set_option("display.width", 160)
        pd.set_option("display.max_colwidth", 35)

        print(df.to_string(index=False))
    else:
        print("  (sin métricas)")

    # ── 4. Factores cualitativos ──────────────────────────────────────
    factors = ext.get("factors", [])
    print(f"\n{SEP}")
    print(f"  FACTORES CUALITATIVOS ({len(factors)})")
    print(SEP)
    for i, f in enumerate(factors, 1):
        quote = "—"
        ev_list = f.get("evidence", [])
        if ev_list:
            raw_quote = ev_list[0].get("quote", "")
            quote = raw_quote[:100] + ("…" if len(raw_quote) > 100 else "")
        kind = f.get("kind", "—")
        cat = f.get("category", "—")
        pol = f.get("polarity", "—")
        print(f"  {i}. [{kind}] {cat} ({pol})")
        print(f"     cita: «{quote}»")

    print(f"\n{SEP}\n")


if __name__ == "__main__":
    main()