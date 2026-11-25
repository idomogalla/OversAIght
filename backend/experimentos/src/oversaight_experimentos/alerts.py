"""Motor de alertas determinístico.

El LLM no decide si hay alerta (principio 2 del documento de arquitectura).
Se comparan observaciones ya validadas del informe nuevo contra el informe
anterior del mismo emisor y agencia, recuperado de la base.

Tipos de alerta:
- rating_change: suba o baja de nota, con notches en la escala de la agencia.
- outlook_change: cambio de perspectiva.
- rating_withdrawn: retiro de calificación.
- metric_threshold: un ratio cruza un umbral configurado.
- metric_change: variación relevante de un indicador entre períodos
  comparables (misma duración y tipo de período).
- data_restatement: anomalía de datos (no financiera): el mismo período
  publicado con otro valor en un informe anterior. Si la base monetaria
  cambió es una reexpresión esperable; si no, es una discrepancia a revisar.

Comparabilidad: los montos en pesos de distintos informes están en distinta
moneda homogénea/constante, así que las variaciones de montos se calculan
solo DENTRO de un mismo informe. Entre informes se comparan solo ratios
(%/x), que no dependen de la base monetaria, y siempre de la misma agencia.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from oversaight_experimentos.numbers import decimals_of, fold
from oversaight_experimentos.ratings import notch_change, parse_rating
from oversaight_experimentos.store import Store

SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3}


@dataclass
class AlertConfig:
    usable_status: tuple[str, ...] = ("approved", "pending_review")
    leverage_thresholds: tuple[Decimal, ...] = (Decimal(2), Decimal(3), Decimal(4))
    coverage_thresholds: tuple[Decimal, ...] = (Decimal(3), Decimal("1.5"))
    margin_drop_pp: Decimal = Decimal(5)
    leverage_jump_x: Decimal = Decimal("1.0")
    amount_drop_pct: Decimal = Decimal(20)
    amount_metrics: tuple[str, ...] = ("ebitda", "ventas")
    ratio_metrics: tuple[str, ...] = ("deuda_total_ebitda", "deuda_neta_ebitda",
                                      "ebitda_intereses", "margen_ebitda")


@dataclass
class Alert:
    type: str
    severity: str
    title: str
    details: dict[str, Any]
    evidence: list[dict[str, Any]] = field(default_factory=list)
    unvalidated: bool = False
    narrative: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"type": self.type, "severity": self.severity, "title": self.title,
                "details": self.details, "evidence": self.evidence,
                "unvalidated": self.unvalidated, "narrative": self.narrative}


def _ev(obs: dict[str, Any], report_date: str | None) -> list[dict[str, Any]]:
    return [{"report_date": report_date, "page": e["page"], "quote": e["quote"]}
            for e in obs.get("evidence") or []][:2]


def _instrument_key(r: dict[str, Any]) -> tuple[str, str, str]:
    name = fold(r["instrument"])
    for noise in ("calificacion de ", "calificacion ", "a largo plazo", "de largo plazo",
                  "a corto plazo", "de corto plazo", " (ml)", "(*)"):
        name = name.replace(noise, " ")
    return (r["instrument_type"], r["currency_scope"], " ".join(name.split()))


def _match_previous(cur: dict[str, Any], prev: list[dict[str, Any]]) -> dict[str, Any] | None:
    key = _instrument_key(cur)
    exact = [p for p in prev if _instrument_key(p) == key]
    if exact:
        return exact[0]
    # Fallback: mismo tipo de instrumento, misma escala y moneda compatible.
    # Para emisores alcanza; para ONs además deben compartir ≥2 palabras
    # («clase», «1»...), para no cruzar series distintas.
    cur_scale = (parse_rating(cur["rating"]) or None)
    if cur_scale is None:
        return None
    words = set(key[2].split())

    def compatible(p: dict[str, Any]) -> bool:
        ps = parse_rating(p["rating"])
        scopes = {p["currency_scope"], cur["currency_scope"]}
        return (p["instrument_type"] == cur["instrument_type"] and ps is not None
                and ps.scale == cur_scale.scale
                and (len(scopes) == 1 or "unspecified" in scopes))

    cands = sorted((p for p in prev if compatible(p)),
                   key=lambda p: -len(words & set(_instrument_key(p)[2].split())))
    if not cands:
        return None
    if cur["instrument_type"] in ("issuer_long_term", "issuer_short_term"):
        return cands[0]
    return cands[0] if len(words & set(_instrument_key(cands[0])[2].split())) >= 2 else None


def _tol(obs: dict[str, Any] | None) -> Decimal:
    """Half a unit of the last printed digit: «(1)» → 0.5, «1,73» → 0.005."""

    if obs is None:
        return Decimal(0)
    return Decimal(5) * Decimal(10) ** (-(decimals_of(obs["value_raw"]) + 1))


def _same_printed(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return abs(Decimal(a["value"]) - Decimal(b["value"])) <= max(_tol(a), _tol(b))


def rating_alerts(cur_ratings, prev_ratings, report_date, prev_date, cfg) -> list[Alert]:
    alerts: list[Alert] = []
    for r in cur_ratings:
        if r["status"] not in cfg.usable_status:
            continue
        unval = r["status"] != "approved"
        prev = _match_previous(r, prev_ratings) if prev_ratings else None
        prev_rating = prev["rating"] if prev else r.get("previous_rating")
        prev_source = f"informe del {prev_date}" if prev else (
            "declarado en el informe" if r.get("previous_rating") else None)
        if r["action"] == "withdrawn":
            alerts.append(Alert("rating_withdrawn", "medium",
                                f"Retiro de calificación: {r['instrument']}",
                                {"instrument": r["instrument"], "previous_rating": prev_rating},
                                _ev(r, report_date), unval))
            continue
        if prev_rating:
            change = notch_change(prev_rating, r["rating"],
                                  prev_date if prev else report_date, report_date)
            if change:
                direction, notches = change
                sev = "high" if direction == "downgrade" or notches >= 2 else "medium"
                alerts.append(Alert(
                    "rating_change", sev,
                    f"{'Suba' if direction == 'upgrade' else 'Baja'} de calificación: {r['instrument']} "
                    f"{prev_rating} → {r['rating']}",
                    {"instrument": r["instrument"], "direction": direction, "notches": notches,
                     "previous_rating": prev_rating, "new_rating": r["rating"],
                     "previous_source": prev_source, "declared_action": r["action"]},
                    _ev(r, report_date), unval))
            elif parse_rating(prev_rating) is None or parse_rating(r["rating"]) is None:
                pass  # escala desconocida: el validador ya lo reportó
        prev_outlook = (prev or {}).get("outlook") or r.get("previous_outlook")
        if prev_outlook and r.get("outlook") and prev_outlook != r["outlook"]:
            sev = "high" if r["outlook"] == "negativa" else "medium"
            alerts.append(Alert(
                "outlook_change", sev,
                f"Cambio de perspectiva: {r['instrument']} {prev_outlook} → {r['outlook']}",
                {"instrument": r["instrument"], "previous_outlook": prev_outlook,
                 "new_outlook": r["outlook"], "previous_source": prev_source},
                _ev(r, report_date), unval))
    return alerts


def _usable(metrics, cfg) -> list[dict[str, Any]]:
    return [m for m in metrics if m["status"] in cfg.usable_status and m["value"] is not None
            and not m["qualifier"]]


def _latest_column(metrics: list[dict[str, Any]], metric: str) -> dict[str, Any] | None:
    """Most recent 12-month column (ltm or fiscal_year) of a metric."""

    cands = [m for m in metrics if m["metric"] == metric and m["period_months"] == 12]
    cands.sort(key=lambda m: (m["period_end"], m["period_type"] == "ltm"))
    return cands[-1] if cands else None


def metric_alerts(cur_metrics, prev_metrics, report_date, prev_date, cfg) -> list[Alert]:
    alerts: list[Alert] = []
    cur = _usable(cur_metrics, cfg)
    prev = _usable(prev_metrics, cfg) if prev_metrics else []

    # 1) Umbrales y saltos en ratios, contra el informe anterior (misma agencia).
    for metric in cfg.ratio_metrics:
        c = _latest_column(cur, metric)
        if c is None:
            continue
        p = _latest_column(prev, metric) if prev else None
        cv, pv = Decimal(c["value"]), (Decimal(p["value"]) if p else None)
        unval = c["status"] != "approved" or (p is not None and p["status"] != "approved")
        base = {"metric": metric, "current": str(cv), "current_period": c["period_end"],
                "current_period_type": c["period_type"]}
        if p is not None:
            base |= {"previous": str(pv), "previous_period": p["period_end"],
                     "previous_report_date": prev_date}
        ev = _ev(c, report_date) + (_ev(p, prev_date) if p else [])

        if metric in ("deuda_total_ebitda", "deuda_neta_ebitda"):
            # Cruce: según el valor publicado (si la agencia imprime 2,0x, alcanzó 2x).
            # Salto: debe superar el umbral aun descontando la precisión publicada.
            slack = _tol(c) + _tol(p)
            crossed = [t for t in cfg.leverage_thresholds if cv >= t and (pv is None or pv < t)]
            if crossed and pv is not None:
                alerts.append(Alert("metric_threshold", "high",
                                    f"{metric} cruzó {max(crossed)}x ({pv}x → {cv}x)",
                                    base | {"threshold": str(max(crossed))}, ev, unval))
            elif pv is not None and cv - pv - slack >= cfg.leverage_jump_x:
                alerts.append(Alert("metric_change", "medium",
                                    f"Suba de {metric}: {pv}x → {cv}x",
                                    base | {"delta": str(cv - pv)}, ev, unval))
        elif metric == "ebitda_intereses":
            crossed = [t for t in cfg.coverage_thresholds if cv < t and (pv is None or pv >= t)]
            if crossed and pv is not None:
                alerts.append(Alert("metric_threshold", "high",
                                    f"Cobertura EBITDA/intereses bajo {min(crossed)}x ({pv}x → {cv}x)",
                                    base | {"threshold": str(min(crossed))}, ev, unval))
        elif (metric == "margen_ebitda" and pv is not None
              and pv - cv - _tol(c) - _tol(p) >= cfg.margin_drop_pp):
            alerts.append(Alert("metric_change", "medium",
                                f"Caída del margen EBITDA: {pv}% → {cv}% ({cv - pv:+} pp)",
                                base | {"delta_pp": str(cv - pv)}, ev, unval))

    # 2) Montos: variación dentro del MISMO informe (misma base monetaria),
    #    último período de 12 meses vs. el ejercicio anterior.
    for metric in cfg.amount_metrics:
        cols = sorted((m for m in cur if m["metric"] == metric and m["period_months"] == 12),
                      key=lambda m: (m["period_end"], m["period_type"] == "ltm"))
        if len(cols) < 2:
            continue
        last = cols[-1]
        earlier = [m for m in cols[:-1] if m["period_type"] == "fiscal_year"
                   and m["period_end"] < last["period_end"]]
        if not earlier:
            continue
        ref = earlier[-1]
        if any(m["metric"] == metric and m["period_end"] == last["period_end"]
               and m["period_type"] == last["period_type"] for m in prev):
            continue  # misma comparación ya evaluada en el informe anterior
        lv, rv = Decimal(last["value"]), Decimal(ref["value"])
        if rv > 0:
            pct = (lv - rv) / rv * 100
            if pct <= -cfg.amount_drop_pct:
                alerts.append(Alert(
                    "metric_change", "medium",
                    f"Caída de {metric} en términos reales: {pct:.1f}% "
                    f"({ref['period_end']} → {last['period_end']}, misma base monetaria)",
                    {"metric": metric, "current": str(lv), "current_period": last["period_end"],
                     "previous": str(rv), "previous_period": ref["period_end"],
                     "pct_change": f"{pct:.1f}", "currency_basis": last["currency_basis"]},
                    _ev(last, report_date), last["status"] != "approved"))
    return alerts


def restatement_alerts(cur_metrics, prev_metrics, prev_date, cfg) -> list[Alert]:
    """Same metric/period published with a different value in the previous report."""

    if not prev_metrics:
        return []
    index = {(m["metric"], m["period_end"], m["period_months"], m["period_type"], m["currency"]): m
             for m in _usable(prev_metrics, cfg)}
    restated, discrepant = [], []
    for m in _usable(cur_metrics, cfg):
        p = index.get((m["metric"], m["period_end"], m["period_months"], m["period_type"], m["currency"]))
        if p is None or _same_printed(p, m):
            continue
        row = {"metric": m["metric"], "period": f"{m['period_end']}/{m['period_months']}m",
               "previous": p["value_raw"], "current": m["value_raw"]}
        same_basis = fold(m["currency_basis"] or "") == fold(p["currency_basis"] or "")
        if m["kind"] == "currency" and not same_basis:
            restated.append(row)
        else:
            discrepant.append(row)
    alerts = []
    if restated:
        alerts.append(Alert("data_restatement", "info",
                            f"{len(restated)} valores reexpresados por cambio de base monetaria "
                            f"respecto del informe del {prev_date}",
                            {"kind": "currency_basis_change", "count": len(restated),
                             "examples": restated[:5]}))
    if discrepant:
        alerts.append(Alert("data_restatement", "medium",
                            f"{len(discrepant)} valores del mismo período difieren del informe del "
                            f"{prev_date} sin cambio de base: revisar",
                            {"kind": "same_period_discrepancy", "count": len(discrepant),
                             "examples": discrepant[:8]}))
    return alerts


def evaluate_alerts(store: Store, report_id: str, cfg: AlertConfig | None = None) -> list[Alert]:
    cfg = cfg or AlertConfig()
    rep = store.get_report(report_id)
    if rep is None:
        raise KeyError(report_id)
    previous = store.previous_reports(rep.issuer_key, rep.report_date, agency=rep.agency)
    prev = previous[0] if previous else None
    cur_r, cur_m = store.ratings(report_id), store.metrics(report_id)
    prev_r = store.ratings(prev.id) if prev else []
    prev_m = store.metrics(prev.id) if prev else []
    prev_date = prev.report_date if prev else None

    alerts = (rating_alerts(cur_r, prev_r, rep.report_date, prev_date, cfg)
              + metric_alerts(cur_m, prev_m, rep.report_date, prev_date, cfg)
              + restatement_alerts(cur_m, prev_m, prev_date, cfg))
    alerts.sort(key=lambda a: -SEVERITY_ORDER[a.severity])
    return alerts
