"""Puntuación de corridas contra el ground truth y reporte comparativo.

Para cada sistema (agente, B1, B1.5, B2) y cada grupo de variables:
- Métricas tabulares: precision / recall / F1 estrictos (celda + valor +
  escala), y recall «relajado» que ignora el tipo de período.
- Calificaciones: P/R/F1 sobre la nota y exactitud de perspectiva, acción,
  nota anterior y alcance de moneda.
- Factores cualitativos: P/R/F1 y exactitud de categoría y polaridad (no
  aplica a B2).
- Evidencia: % de ítems cuya cita se verifica literalmente en la página.
- Alertas: se recalculan con el motor determinístico a partir de las
  extracciones de cada sistema (en orden cronológico) y se comparan con las
  alertas que produce el mismo motor sobre el ground truth; además, recall
  de los eventos clave etiquetados a mano.
- Economía: latencia por informe, tokens, costo y minutos humanos
  (data/experimentos/ground_truth/review_log.csv, si existe).
Solo se puntúa lo que el ground truth anota en cada informe (`alcance_*` de
gt_informes.csv); lo extraído fuera de ese alcance se cuenta como no evaluado.
Los intervalos de confianza (95%) se estiman con bootstrap por documento.
"""

from __future__ import annotations

import csv
import json
import random
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from oversaight_experimentos.alerts import evaluate_alerts
from oversaight_experimentos.evaluation.dataset import GTRecord, load_ground_truth, load_manifest, select
from oversaight_experimentos.evaluation.matching import (
    Counts,
    match_factors,
    match_metrics,
    match_ratings,
    prf,
)
from oversaight_experimentos.parsing import ParsedDocument, parse_pdf
from oversaight_experimentos.schema import ReportExtraction
from oversaight_experimentos.store import Store
from oversaight_experimentos.validation import check_evidence

GROUPS = ("metrics", "metrics_relaxed", "ratings", "factors")


@dataclass
class DocScore:
    doc_id: str
    counts: dict[str, Counts]
    report_fields: dict[str, bool]
    evidence: tuple[int, int]  # (verified, total)
    latency_s: float | None
    usage: dict[str, Any] | None
    alerts: tuple[set, set] = (set(), set())  # (system, reference)
    key_events: tuple[int, int] = (0, 0)
    extra: dict[str, Any] = field(default_factory=dict)
    factores_puntuados: bool = True  # False si el ground truth del informe no anota factores


# --------------------------------------------------------------------------- helpers


def _evidence_rate(doc: ParsedDocument, ex: ReportExtraction) -> tuple[int, int]:
    ok = total = 0
    items = [*ex.ratings, *ex.metrics, *ex.factors]
    for item in items:
        for ev in item.evidence:
            total += 1
            issues = check_evidence(doc, ev, "")
            ok += int(not issues)
    return ok, total


def _signature(alert: dict[str, Any]) -> tuple:
    d = alert["details"]
    if alert["type"] in ("rating_change", "outlook_change", "rating_withdrawn"):
        return (alert["type"], d.get("instrument_type") or d.get("instrument", ""), d.get("direction"))
    if alert["type"].startswith("metric"):
        return (alert["type"], d.get("metric"), None)
    return (alert["type"], d.get("kind"), None)


def _alerts_by_doc(extractions: dict[str, ReportExtraction], manifest_rows,
                   statuses: dict[str, dict[str, list[str]]] | None = None) -> dict[str, list[dict]]:
    """Run the deterministic alert engine over a sequence of extractions."""

    store = Store(":memory:")
    out: dict[str, list[dict]] = {}
    for row in manifest_rows:  # chronological
        ex = extractions.get(row.doc_id)
        if ex is None:
            continue
        st = (statuses or {}).get(row.doc_id) or {
            k: ["approved"] * len(getattr(ex, k)) for k in ("ratings", "metrics", "factors")}
        empty = {k: [[] for _ in getattr(ex, k)] for k in ("ratings", "metrics", "factors")}
        report_id, _ = store.save(sha256=row.sha256, file_name=row.file_name, extraction=ex,
                                  statuses=st, issues_by_item=empty, system="eval", model="-",
                                  prompt_version="-", usage=None, run_issues=[])
        alerts = evaluate_alerts(store, report_id)
        out[row.doc_id] = []
        for a in alerts:
            d = a.as_dict()
            inst = d["details"].get("instrument")
            if inst:
                match = next((r for r in ex.ratings if r.instrument == inst), None)
                d["details"]["instrument_type"] = match.instrument_type if match else None
            out[row.doc_id].append(d)
    return out


def _key_event_hit(event: dict[str, Any], alerts: list[dict[str, Any]]) -> bool:
    for a in alerts:
        if a["type"] != event["type"]:
            continue
        d = a["details"]
        if "metric" in event and d.get("metric") != event["metric"]:
            continue
        if "instrument_type" in event and d.get("instrument_type") != event["instrument_type"]:
            continue
        if "direction" in event and d.get("direction") != event["direction"]:
            continue
        if "new_outlook" in event and d.get("new_outlook") != event["new_outlook"]:
            continue
        return True
    return False


# --------------------------------------------------------------------------- scoring


def score_run(run_dir: Path, gt: dict[str, GTRecord], manifest_path: Path, corpus_dir: Path,
              split: str, docs_cache: dict[tuple[str | None, str], ParsedDocument]) -> dict[str, Any]:
    """Las citas se verifican con el parser del `meta.json` de la corrida; sin él (corridas viejas,
    zero_shot_pdf), con el que elige `parse_pdf`. El caché es por (parser, doc_id)."""
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    parser = meta.get("parser")
    rows = select(load_manifest(manifest_path), split)
    all_rows = load_manifest(manifest_path)
    preds: dict[str, dict[str, Any]] = {}
    for row in all_rows:  # todas, para reconstruir el historial de alertas
        p = run_dir / "predictions" / f"{row.doc_id}.json"
        if p.is_file():
            preds[row.doc_id] = json.loads(p.read_text(encoding="utf-8"))

    extractions = {k: ReportExtraction.model_validate(v["extraction"])
                   for k, v in preds.items() if v.get("extraction")}
    statuses = {k: v["statuses"] for k, v in preds.items() if v.get("statuses")}
    gt_ex = {k: g.extraction for k, g in gt.items()}
    sys_alerts = _alerts_by_doc(extractions, all_rows, statuses)
    ref_alerts = _alerts_by_doc(gt_ex, all_rows)

    doc_scores: list[DocScore] = []
    for row in rows:
        g = gt.get(row.doc_id)
        if g is None:
            continue
        if (parser, row.doc_id) not in docs_cache:
            docs_cache[(parser, row.doc_id)] = parse_pdf(corpus_dir / row.file_name, backend=parser)
        doc = docs_cache[(parser, row.doc_id)]
        pred = preds.get(row.doc_id)
        ex = extractions.get(row.doc_id) or ReportExtraction.model_validate(
            {"report": {"issuer_name": "-", "agency": "Otra", "evidence": [{"page": 1, "quote": "---"}]}})
        counts = {
            "metrics": match_metrics(ex.metrics, g.extraction.metrics, strict=True,
                                     alcance=g.alcance_metricas),
            "metrics_relaxed": match_metrics(ex.metrics, g.extraction.metrics, strict=False,
                                             alcance=g.alcance_metricas),
            "ratings": match_ratings(ex.ratings, g.extraction.ratings, alcance=g.alcance_ratings),
            "factors": (match_factors(ex.factors, g.extraction.factors, g.factor_regions)
                        if g.alcance_factores else Counts(no_evaluadas=len(ex.factors))),
        }
        rf = {
            "agency": ex.report.agency == g.extraction.report.agency,
            "report_date": ex.report.report_date == g.extraction.report.report_date,
        }
        sa = {_signature(a) for a in sys_alerts.get(row.doc_id, [])}
        ra = {_signature(a) for a in ref_alerts.get(row.doc_id, [])}
        ke_hits = sum(_key_event_hit(e, sys_alerts.get(row.doc_id, [])) for e in g.key_events)
        usage = (pred or {}).get("usage")
        doc_scores.append(DocScore(
            row.doc_id, counts, rf, _evidence_rate(doc, ex),
            (pred or {}).get("latency_s"), usage, (sa, ra), (ke_hits, len(g.key_events)),
            {"missing_prediction": pred is None or pred.get("extraction") is None,
             "error": (pred or {}).get("error"),
             "status_counts": (pred or {}).get("status_counts"),
             "agent_turns": (pred or {}).get("agent_turns"),
             "salvage": (pred or {}).get("salvage")},
            g.alcance_factores,
        ))
    return {"meta": meta, "docs": doc_scores}


def _aggregate(docs: list[DocScore], group: str) -> dict[str, Any]:
    total = Counts()
    for d in docs:
        total.merge(d.counts[group])
    if group == "factors":
        matched, gt_n = total.field_hits.get("_gt_matched", [0, 0])
        out = prf(total, recall_tp=matched, gt_total=gt_n)
    else:
        out = prf(total)
    out["tp"], out["fp"], out["fn"] = total.tp, total.fp, total.fn
    out["no_evaluadas"] = total.no_evaluadas
    if group == "factors":
        out["informes_puntuados"] = sum(d.factores_puntuados for d in docs)
    out["fields"] = {k: (v[0] / v[1] if v[1] else None) for k, v in total.field_hits.items()
                     if not k.startswith("_")}
    out["errors"] = total.errors
    return out


def _bootstrap(docs: list[DocScore], group: str, stat: str, n: int = 1000,
               seed: int = 13) -> tuple[float, float] | None:
    if len(docs) < 2:
        return None
    rng = random.Random(seed)
    values = []
    for _ in range(n):
        sample = [rng.choice(docs) for _ in docs]
        v = _aggregate(sample, group)[stat]
        if v is not None:
            values.append(v)
    if not values:
        return None
    values.sort()
    return values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]


def _alert_prf(docs: list[DocScore]) -> dict[str, Any]:
    tp = fp = fn = 0
    for d in docs:
        s, r = d.alerts
        tp += len(s & r)
        fp += len(s - r)
        fn += len(r - s)
    c = Counts(tp, fp, fn)
    out = prf(c)
    ke = sum(d.key_events[0] for d in docs), sum(d.key_events[1] for d in docs)
    out |= {"tp": tp, "fp": fp, "fn": fn, "key_events_hit": ke[0], "key_events_total": ke[1]}
    return out


def _economics(docs: list[DocScore], review: dict[tuple[str, str], float], system: str) -> dict[str, Any]:
    lat = [d.latency_s for d in docs if d.latency_s is not None]
    tok_in = tok_out = calls = 0
    cost: float | None = 0.0
    for d in docs:
        t = (d.usage or {}).get("total") if d.usage else None
        if not t:
            continue
        tok_in += t["input_tokens"]
        tok_out += t["output_tokens"]
        calls += t["calls"]
        cost = None if (cost is None or t["cost_usd"] is None) else cost + t["cost_usd"]
    n = len(docs) or 1
    minutes = [review[(d.doc_id, system)] for d in docs if (d.doc_id, system) in review]
    return {
        "latency_mean_s": statistics.mean(lat) if lat else None,
        "latency_median_s": statistics.median(lat) if lat else None,
        "llm_calls_per_doc": calls / n,
        "input_tokens_per_doc": tok_in / n,
        "output_tokens_per_doc": tok_out / n,
        "cost_usd_per_doc": (cost / n) if cost is not None and tok_in else (0.0 if not tok_in else None),
        "review_minutes_per_doc": statistics.mean(minutes) if minutes else None,
        "review_docs": len(minutes),
    }


def load_review_log(path: Path) -> dict[tuple[str, str], float]:
    if not path.is_file():
        return {}
    out: dict[tuple[str, str], list[float]] = {}
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("minutes"):
                out.setdefault((r["doc_id"], r["system"]), []).append(float(r["minutes"]))
    return {k: statistics.mean(v) for k, v in out.items()}


def summarize_runs(run_dirs: list[Path], *, gt_dir: Path, manifest_path: Path, corpus_dir: Path,
                   split: str, review_log: Path | None = None) -> dict[str, Any]:
    gt = load_ground_truth(gt_dir)
    review = load_review_log(review_log) if review_log else {}
    cache: dict[tuple[str | None, str], ParsedDocument] = {}
    summary: dict[str, Any] = {"split": split, "gt_status": sorted({g.status for g in gt.values()}),
                               "systems": []}
    for run_dir in run_dirs:
        scored = score_run(run_dir, gt, manifest_path, corpus_dir, split, cache)
        docs: list[DocScore] = scored["docs"]
        system = scored["meta"]["system"]
        entry: dict[str, Any] = {"run": run_dir.name, "meta": scored["meta"], "n_docs": len(docs),
                                 "groups": {}, "per_doc": []}
        for group in GROUPS:
            agg = _aggregate(docs, group)
            agg["ci95_f1"] = _bootstrap(docs, group, "f1")
            agg["ci95_recall"] = _bootstrap(docs, group, "recall")
            entry["groups"][group] = agg
        ev_ok = sum(d.evidence[0] for d in docs)
        ev_total = sum(d.evidence[1] for d in docs)
        entry["evidence_verified"] = ev_ok / ev_total if ev_total else None
        entry["report_fields"] = {k: sum(d.report_fields[k] for d in docs) / max(1, len(docs))
                                  for k in ("agency", "report_date")}
        entry["alerts"] = _alert_prf(docs)
        entry["economics"] = _economics(docs, review, system)
        for d in docs:
            entry["per_doc"].append({
                "doc_id": d.doc_id,
                **{g: prf(d.counts[g]) for g in ("metrics", "ratings")},
                "factors": prf(d.counts["factors"],
                               recall_tp=d.counts["factors"].field_hits.get("_gt_matched", [0, 0])[0],
                               gt_total=d.counts["factors"].field_hits.get("_gt_matched", [0, 0])[1]),
                "latency_s": d.latency_s,
                "alerts_system": sorted(map(str, d.alerts[0])),
                "alerts_reference": sorted(map(str, d.alerts[1])),
                **d.extra,
            })
        summary["systems"].append(entry)
    return summary


# --------------------------------------------------------------------------- report


def _f(x: float | None, pct: bool = True) -> str:
    if x is None:
        return "—"
    return f"{x * 100:.1f}%" if pct else f"{x:.2f}"


def _ci(ci: tuple[float, float] | None) -> str:
    return f" [{ci[0] * 100:.0f}–{ci[1] * 100:.0f}]" if ci else ""


LABELS = {"agent": "Agente", "zero_shot": "B1 zero-shot", "zero_shot_pdf": "B1.5 zero-shot PDF",
          "deterministic": "B2 reglas"}


def _labels(sysl: list[dict[str, Any]]) -> list[str]:
    """Column label per run; runs of the same system (repetitions, ablations) also show the run name."""

    base = [LABELS.get(s["meta"]["system"], s["run"]) for s in sysl]
    return [f"{b} ({s['run']})" if base.count(b) > 1 else b for b, s in zip(base, sysl, strict=True)]


def render_markdown(summary: dict[str, Any]) -> str:
    sysl = summary["systems"]
    labels = _labels(sysl)
    head = "| | " + " | ".join(labels) + " |"
    sep = "|---|" + "---|" * len(sysl)
    lines = [
        "# OversAIght — resultados de evaluación",
        "",
        f"Partición: **{summary['split']}** · documentos: {sysl[0]['n_docs'] if sysl else 0} · "
        f"estado del ground truth: {', '.join(summary['gt_status'])}",
        "",
        "Solo se puntúa lo que el ground truth anota en cada informe (`alcance_*` de `gt_informes.csv`); "
        "lo demás se cuenta como no evaluado.",
        "",
    ]
    if "prefilled_needs_review" in summary["gt_status"]:
        lines += ["> ⚠️ El ground truth todavía no fue revisado por una persona: resultados preliminares.", ""]
    lines += ["## Modelos", "", head, sep,
              "| Modelo | " + " | ".join(str(s["meta"].get("model") or "—") for s in sysl) + " |",
              "| Prompt | " + " | ".join(str(s["meta"].get("prompt_version") or "—") for s in sysl) + " |",
              "| Parser | " + " | ".join(str(s["meta"].get("parser") or "—") for s in sysl) + " |",
              ""]

    titles = {"metrics": "Métricas tabulares (estricto: celda + valor + escala)",
              "metrics_relaxed": "Métricas tabulares (relajado: sin tipo de período)",
              "ratings": "Calificaciones (nota)", "factors": "Factores cualitativos"}
    for g, title in titles.items():
        lines += [f"## {title}", "", head, sep]
        for stat in ("precision", "recall", "f1"):
            cells = []
            for s in sysl:
                agg = s["groups"][g]
                if s["meta"]["system"] == "deterministic" and g == "factors":
                    cells.append("n/a")
                    continue
                ci = agg.get(f"ci95_{stat}") if stat in ("f1", "recall") else None
                cells.append(_f(agg[stat]) + _ci(ci))
            lines.append(f"| {stat.capitalize()} | " + " | ".join(cells) + " |")
        lines.append("| TP / FP / FN | " + " | ".join(
            f"{s['groups'][g]['tp']} / {s['groups'][g]['fp']} / {s['groups'][g]['fn']}" for s in sysl) + " |")
        lines.append("| No evaluados (fuera del alcance del ground truth) | " + " | ".join(
            str(s["groups"][g]["no_evaluadas"]) for s in sysl) + " |")
        if g == "factors":
            lines.append("| Informes con factores anotados | " + " | ".join(
                str(s["groups"][g]["informes_puntuados"]) for s in sysl) + " |")
        fields = sorted({k for s in sysl for k in s["groups"][g]["fields"]})
        for f in fields:
            lines.append(f"| exactitud `{f}` | " + " | ".join(
                _f(s["groups"][g]["fields"].get(f)) for s in sysl) + " |")
        lines.append("")

    lines += ["## Evidencia, alertas y economía", "", head, sep,
              "| Evidencia verificada literal | " + " | ".join(_f(s["evidence_verified"]) for s in sysl) + " |",
              "| Fecha del informe correcta | " + " | ".join(_f(s["report_fields"]["report_date"]) for s in sysl) + " |",
              "| Alertas: precision vs. referencia | " + " | ".join(_f(s["alerts"]["precision"]) for s in sysl) + " |",
              "| Alertas: recall vs. referencia | " + " | ".join(_f(s["alerts"]["recall"]) for s in sysl) + " |",
              "| Eventos clave detectados | " + " | ".join(
                  f"{s['alerts']['key_events_hit']}/{s['alerts']['key_events_total']}" for s in sysl) + " |",
              "| Latencia media por informe (s) | " + " | ".join(
                  _f(s["economics"]["latency_mean_s"], False) for s in sysl) + " |",
              "| Llamadas al LLM por informe | " + " | ".join(
                  _f(s["economics"]["llm_calls_per_doc"], False) for s in sysl) + " |",
              "| Tokens entrada / salida por informe | " + " | ".join(
                  f"{s['economics']['input_tokens_per_doc']:.0f} / {s['economics']['output_tokens_per_doc']:.0f}"
                  for s in sysl) + " |",
              "| Costo USD por informe | " + " | ".join(
                  "—" if s["economics"]["cost_usd_per_doc"] is None else f"{s['economics']['cost_usd_per_doc']:.4f}"
                  for s in sysl) + " |",
              "| Minutos de revisión humana por informe | " + " | ".join(
                  _f(s["economics"]["review_minutes_per_doc"], False) for s in sysl) + " |",
              ""]

    lines += ["## Errores más frecuentes", ""]
    for label, s in zip(labels, sysl, strict=True):
        errs = {}
        for g in ("metrics", "ratings", "factors"):
            for k, v in s["groups"][g]["errors"].items():
                errs[f"{g}:{k}"] = v
        top = ", ".join(f"{k} ({v})" for k, v in sorted(errs.items(), key=lambda kv: -kv[1])[:6])
        lines.append(f"- **{label}**: {top or 'sin errores'}")
    lines += ["", "## Por documento (F1 métricas / ratings / factores)", "",
              "| Documento | " + " | ".join(labels) + " |",
              "|---|" + "---|" * len(sysl)]
    doc_ids = [d["doc_id"] for d in sysl[0]["per_doc"]] if sysl else []
    for i, doc_id in enumerate(doc_ids):
        cells = []
        for s in sysl:
            d = s["per_doc"][i]
            cells.append(" / ".join(_f(d[g]["f1"]) for g in ("metrics", "ratings", "factors")))
        lines.append(f"| {doc_id} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("IC 95% por bootstrap sobre documentos (1000 remuestreos). Con pocos documentos los "
                 "intervalos son anchos: el estudio es exploratorio.")
    return "\n".join(lines) + "\n"


def write_report(summary: dict[str, Any], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_markdown(summary), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str),
                                        encoding="utf-8")
