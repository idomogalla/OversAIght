"""Reglas de matching predicción ↔ ground truth (ver backend/experimentos/GUIA_GROUND_TRUTH.md §8).

Métricas: un verdadero positivo exige la misma celda (métrica + cierre +
duración + tipo de período, en la tabla ARS) Y el mismo valor publicado
(dentro de la precisión impresa) Y, para montos, la misma escala. Una cifra
parecida no alcanza (sección 9.1 del documento de arquitectura).

Calificaciones: TP si el instrumento se empareja y la nota coincide; los
demás campos (perspectiva, acción, nota anterior) se reportan como exactitud
sobre los pares emparejados.

Alcance: lo extraído fuera de lo que el ground truth anota en ese informe
(`alcance_*` de gt_informes.csv) no suma ni resta: se cuenta en `no_evaluadas`.
`None` es alcance completo.

Factores: una predicción empareja con el factor del GT cuyo párrafo
contiene su cita (≥70% de los tokens) y que es del mismo tipo (driver /
trigger de suba / trigger de baja). Varias predicciones pueden caer en el
mismo factor (p. ej. el modelo separó una condición en dos): todas cuentan
como correctas para precision, y el factor cuenta una vez para recall.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from oversaight_experimentos.numbers import decimals_of, parse_value, tokens
from oversaight_experimentos.ratings import normalize_rating
from oversaight_experimentos.schema import MetricObservation, QualitativeFactor, RatingObservation


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    no_evaluadas: int = 0  # extraídas fuera del alcance del ground truth
    errors: dict[str, int] = field(default_factory=dict)
    field_hits: dict[str, list[int]] = field(default_factory=dict)  # field -> [hits, total]

    def add_error(self, kind: str) -> None:
        self.errors[kind] = self.errors.get(kind, 0) + 1

    def add_field(self, name: str, ok: bool) -> None:
        h = self.field_hits.setdefault(name, [0, 0])
        h[0] += int(ok)
        h[1] += 1

    def merge(self, other: "Counts") -> None:
        self.tp += other.tp
        self.fp += other.fp
        self.fn += other.fn
        self.no_evaluadas += other.no_evaluadas
        for k, v in other.errors.items():
            self.errors[k] = self.errors.get(k, 0) + v
        for k, (a, b) in other.field_hits.items():
            h = self.field_hits.setdefault(k, [0, 0])
            h[0] += a
            h[1] += b


# --------------------------------------------------------------------------- metrics


def _key(m: MetricObservation, strict: bool = True) -> tuple:
    base = (m.metric, m.period_end, m.period_months)
    return base + (m.period_type,) if strict else base


def _valor_comparable(dato: str | MetricObservation) -> tuple[Decimal | None, str | None, int]:
    if isinstance(dato, MetricObservation):
        decimales = max(0, -dato.value.as_tuple().exponent) if dato.value is not None else 0
        return dato.value, parse_value(dato.value_raw).qualifier, decimales
    lectura = parse_value(dato)
    return lectura.value, lectura.qualifier, decimals_of(dato)


def same_value(pred_raw: str | MetricObservation, gt_raw: str | MetricObservation) -> bool:
    """Compara números normalizados; los literales se auditan por separado."""
    p, pq, _ = _valor_comparable(pred_raw)
    g, gq, decimales = _valor_comparable(gt_raw)
    if g is None or p is None:
        return False
    if gq or pq:
        return pq == gq and p == g
    tol = Decimal(5) * Decimal(10) ** (-(decimales + 1))
    return abs(p - g) <= tol


def match_metrics(pred: list[MetricObservation], gt: list[MetricObservation],
                  strict: bool = True, alcance: frozenset[str] | None = None) -> Counts:
    c = Counts()
    gt_scored = {_key(g, strict): g for g in gt if not parse_value(g.value_raw).missing}
    gt_missing = {_key(g, strict) for g in gt if parse_value(g.value_raw).missing}
    used: set[tuple] = set()
    for p in pred:
        if p.currency not in (None, "ARS"):
            continue  # fuera del alcance del GT (tablas en USD)
        if alcance is not None and p.metric not in alcance:
            c.no_evaluadas += 1  # indicador no anotado en este informe
            continue
        k = _key(p, strict)
        if k in gt_missing:
            continue  # celda «NA»/«-» en el GT: no se puntúa
        g = gt_scored.get(k)
        if g is None:
            c.fp += 1
            c.add_error("celda_inexistente")
            continue
        if k in used:
            c.fp += 1
            c.add_error("duplicado")
            continue
        used.add(k)
        ok_value = same_value(p, g)
        ok_scale = p.kind != "currency" or p.scale == g.scale
        c.add_field("value", ok_value)
        c.add_field("value_raw", p.value_raw == g.value_raw)
        c.add_field("scale", ok_scale)
        c.add_field("currency_basis_date", _basis_ok(p.currency_basis, g.currency_basis))
        if ok_value and ok_scale:
            c.tp += 1
        else:
            c.fp += 1
            c.add_error("valor_incorrecto" if not ok_value else "escala_incorrecta")
    c.fn = len(gt_scored) - c.tp
    return c


def _basis_ok(pred: str | None, gt: str | None) -> bool:
    """Same basis month/year (e.g. «septiembre 2024» vs «sep-2024»)."""

    from oversaight_experimentos.numbers import parse_period_label

    if gt is None:
        return pred is None
    if pred is None:
        return False
    return parse_period_label(pred) == parse_period_label(gt)


# --------------------------------------------------------------------------- ratings


def _rating_score(p: RatingObservation, g: RatingObservation) -> float:
    if p.instrument_type != g.instrument_type:
        return 0.0
    tp, tg = set(tokens(p.instrument)), set(tokens(g.instrument))
    jac = len(tp & tg) / max(1, len(tp | tg))
    scope = 0.3 if p.currency_scope == g.currency_scope else 0.0
    same = 0.5 if normalize_rating(p.rating) == normalize_rating(g.rating) else 0.0
    return 0.1 + jac + scope + same


def rating_en_alcance(r: RatingObservation, alcance: frozenset[tuple[str, str | None]]) -> bool:
    return (r.instrument_type, None) in alcance or (r.instrument_type, r.currency_scope) in alcance


def match_ratings(pred: list[RatingObservation], gt: list[RatingObservation],
                  alcance: frozenset[tuple[str, str | None]] | None = None) -> Counts:
    c = Counts()
    if alcance is not None:
        dentro = [p for p in pred if rating_en_alcance(p, alcance)]
        c.no_evaluadas = len(pred) - len(dentro)
        pred = dentro
    pairs = sorted(((_rating_score(p, g), i, j) for i, p in enumerate(pred) for j, g in enumerate(gt)),
                   reverse=True)
    used_p, used_g = set(), set()
    for score, i, j in pairs:
        if score <= 0 or i in used_p or j in used_g:
            continue
        used_p.add(i)
        used_g.add(j)
        p, g = pred[i], gt[j]
        ok = normalize_rating(p.rating) == normalize_rating(g.rating)
        c.tp += int(ok)
        if not ok:
            c.fp += 1
            c.add_error("nota_incorrecta")
        c.add_field("outlook", p.outlook == g.outlook)
        c.add_field("rating_watch", p.rating_watch == g.rating_watch)
        c.add_field("action", p.action == g.action)
        c.add_field("previous_rating",
                    (p.previous_rating and normalize_rating(p.previous_rating))
                    == (g.previous_rating and normalize_rating(g.previous_rating)))
        c.add_field("currency_scope", p.currency_scope == g.currency_scope)
    extra = len(pred) - len(used_p)
    c.fp += extra
    if extra:
        c.errors["instrumento_sobrante"] = extra
    c.fn = len(gt) - c.tp
    return c


# --------------------------------------------------------------------------- factors


def _family(kind: str) -> str:
    return kind


def match_factors(pred: list[QualitativeFactor], gt: list[QualitativeFactor],
                  regions: list[str]) -> Counts:
    c = Counts()
    region_tokens = [set(tokens(r)) for r in regions]
    region_text = [" ".join(tokens(r)) for r in regions]
    gt_quotes = [" ".join(tokens(g.evidence[0].quote)) for g in gt]
    matched_gt: set[int] = set()
    for p in pred:
        best, best_score, best_rank = None, 0.0, -1.0
        for j, g in enumerate(gt):
            if _family(p.kind) != _family(g.kind):
                continue
            score, rank = 0.0, 0.0
            for ev in p.evidence:
                q = tokens(ev.quote)
                if not q:
                    continue
                qtext = " ".join(q)
                contained = sum(t in region_tokens[j] for t in q) / len(q)
                starts_here = gt_quotes[j] in qtext or qtext in gt_quotes[j]
                if starts_here and len(q) >= 2:
                    contained = 1.0
                if len(q) < 4 and not starts_here:
                    contained = min(contained, 0.69)  # citas muy cortas: exigir la frase inicial
                # Desempate: frase contigua dentro del párrafo y, mejor aún, su frase inicial.
                r = contained + (0.5 if qtext in region_text[j] else 0) + (0.25 if starts_here else 0)
                if contained > score or (contained == score and r > rank):
                    score, rank = contained, r
            if score >= 0.7 and rank > best_rank:
                best, best_score, best_rank = j, score, rank
        if best is not None and best_score >= 0.7:
            c.tp += 1  # precision: predicción respaldada por un factor del GT
            matched_gt.add(best)
            c.add_field("category", p.category == gt[best].category)
            c.add_field("polarity", p.polarity == gt[best].polarity)
        else:
            c.fp += 1
            c.add_error("factor_sin_correspondencia")
    c.fn = len(gt) - len(matched_gt)
    c.field_hits["_gt_matched"] = [len(matched_gt), len(gt)]
    return c


def prf(c: Counts, recall_tp: int | None = None, gt_total: int | None = None) -> dict[str, Any]:
    precision = c.tp / (c.tp + c.fp) if (c.tp + c.fp) else None
    if gt_total is None:
        gt_total = c.tp + c.fn
    rtp = c.tp if recall_tp is None else recall_tp
    recall = rtp / gt_total if gt_total else None
    f1 = (2 * precision * recall / (precision + recall)
          if precision is not None and recall is not None and (precision + recall) else None)
    return {"precision": precision, "recall": recall, "f1": f1}
