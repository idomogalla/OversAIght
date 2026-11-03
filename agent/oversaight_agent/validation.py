"""Validaciones determinísticas: esquema, evidencia, consistencia.

Cada control devuelve `Issue`s. Los `error` son corregibles por el agente (se
le devuelven como resultado de la herramienta para que reintente). Los
`warning` no bloquean, pero mandan la observación a revisión humana.
El LLM nunca decide si algo se aprueba: lo decide `router.py` con estos issues.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from oversaight_agent.catalog import BY_ID
from oversaight_agent.numbers import fold, parse_value, tokens
from oversaight_agent.parsing import ParsedDocument
from oversaight_agent.ratings import notch_change, parse_rating
from oversaight_agent.schema import (
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
)

Level = Literal["error", "warning"]

# Métricas que se espera encontrar en la tabla resumen de cualquier informe
# completo; si faltan todas las columnas de una, se avisa (no es error).
CORE_METRICS = ("ventas", "ebitda", "margen_ebitda", "deuda_total", "caja_inversiones")


@dataclass(frozen=True)
class Issue:
    level: Level
    path: str
    code: str
    message: str

    def as_text(self) -> str:
        return f"[{self.level}] {self.path}: {self.message} ({self.code})"


# --------------------------------------------------------------------------- evidence


def locate_quote(doc: ParsedDocument, quote: str) -> list[int]:
    """Pages whose folded text contains the folded quote."""

    q = fold(quote)
    return [p for p in range(1, doc.n_pages + 1) if q and q in doc.folded(p)]


def quote_coverage(doc: ParsedDocument, page: int, quote: str) -> float:
    """Share of quote tokens present on the page (multiset), for non-literal quotes.

    Layout text interleaves the sidebar with the main column, so a literal
    sentence can be split by a few foreign words; token coverage tolerates it.
    """

    q = Counter(tokens(quote))
    if not q:
        return 0.0
    page_tokens = Counter(tokens(doc.pages[page - 1]))
    hit = sum(min(n, page_tokens[t]) for t, n in q.items())
    return hit / sum(q.values())


def check_evidence(doc: ParsedDocument, ev: Evidence, path: str) -> list[Issue]:
    if ev.page > doc.n_pages:
        return [Issue("error", path, "page_out_of_range",
                      f"la página {ev.page} no existe (el documento tiene {doc.n_pages}).")]
    if fold(ev.quote) in doc.folded(ev.page):
        return []
    cov = quote_coverage(doc, ev.page, ev.quote)
    if cov >= 0.9:
        return [Issue("warning", path, "quote_not_literal",
                      f"la cita no es literal pero el {cov:.0%} de sus palabras está en la página {ev.page}.")]
    elsewhere = locate_quote(doc, ev.quote)
    if elsewhere:
        return [Issue("error", path, "quote_wrong_page",
                      f"la cita no está en la página {ev.page}; aparece en la(s) página(s) {elsewhere}.")]
    return [Issue("error", path, "quote_not_found",
                  f"la cita no aparece en la página {ev.page} (cobertura {cov:.0%}). "
                  "Copiá un fragmento literal y contiguo del documento.")]


def value_on_page(doc: ParsedDocument, page: int, value_raw: str) -> bool:
    raw = fold(value_raw).replace(" ", "")
    core = raw.strip("()").lstrip("<>").rstrip("x%")
    if not core:
        return False
    pattern = r"(?<![\d.,])" + re.escape(core) + r"(?![\d]|[.,]\d)"
    return re.search(pattern, doc.folded(page)) is not None


# --------------------------------------------------------------------------- sections


def validate_report_info(doc: ParsedDocument, info: ReportInfo) -> list[Issue]:
    issues: list[Issue] = []
    for i, ev in enumerate(info.evidence):
        issues += check_evidence(doc, ev, f"report.evidence[{i}]")
    if info.report_date is None:
        issues.append(Issue("warning", "report.report_date", "missing_date",
                            "no se informó la fecha del informe."))
    if info.agency == "Otra":
        issues.append(Issue("warning", "report.agency", "unknown_agency",
                            "agencia fuera del alcance inicial (FIX SCR / Moody's Local AR)."))
    return issues


def validate_ratings(
    doc: ParsedDocument, agency: str | None, ratings: list[RatingObservation]
) -> list[Issue]:
    issues: list[Issue] = []
    expected_prefix = {"FIX SCR": "fix", "Moody's Local AR": "moodys"}.get(agency or "")
    seen: set[tuple[str, str]] = set()
    for i, r in enumerate(ratings):
        path = f"ratings[{i}]"
        for j, ev in enumerate(r.evidence):
            issues += check_evidence(doc, ev, f"{path}.evidence[{j}]")
        parsed = parse_rating(r.rating)
        if parsed is None:
            issues.append(Issue("error", f"{path}.rating", "unknown_scale",
                                f"«{r.rating}» no pertenece a ninguna escala soportada; copiá la nota tal como figura."))
        else:
            if parsed.scale == "equity" and r.instrument_type != "equity":
                issues.append(Issue("error", f"{path}.instrument_type", "equity_scale",
                                    "las categorías 1-4 son de acciones: usá instrument_type=equity."))
            if expected_prefix and parsed.scale != "equity" and not parsed.scale.startswith(expected_prefix):
                issues.append(Issue("error", f"{path}.rating", "scale_agency_mismatch",
                                    f"la nota {r.rating} no corresponde a la escala de {agency}."))
            if r.instrument_type == "issuer_short_term" and not parsed.scale.endswith("_st"):
                issues.append(Issue("error", f"{path}.instrument_type", "term_mismatch",
                                    f"{r.rating} es una nota de largo plazo y el instrumento se marcó como corto plazo."))
            if r.instrument_type == "issuer_long_term" and parsed.scale.endswith("_st"):
                issues.append(Issue("error", f"{path}.instrument_type", "term_mismatch",
                                    f"{r.rating} es una nota de corto plazo y el instrumento se marcó como largo plazo."))
            if parsed.scale.endswith("_st") and r.outlook is not None:
                issues.append(Issue("warning", f"{path}.outlook", "st_outlook",
                                    "las notas de corto plazo normalmente no llevan perspectiva."))
        if not any(value_on_page(doc, ev.page, r.rating) or fold(r.rating) in doc.folded(ev.page)
                   for ev in r.evidence if ev.page <= doc.n_pages):
            issues.append(Issue("error", f"{path}.rating", "rating_not_in_evidence",
                                f"la nota {r.rating} no figura en las páginas citadas."))
        if r.previous_rating:
            change = notch_change(r.previous_rating, r.rating)
            implied = change[0] + "d" if change else "affirmed"
            if r.action in ("upgraded", "downgraded", "affirmed") and r.action != implied:
                issues.append(Issue("error", f"{path}.action", "action_inconsistent",
                                    f"action={r.action} pero {r.previous_rating} → {r.rating} implica {implied}."))
        elif r.action in ("upgraded", "downgraded"):
            issues.append(Issue("warning", f"{path}.previous_rating", "missing_previous",
                                "action indica un cambio: informá previous_rating si el informe la menciona."))
        key = (fold(r.instrument), r.rating)
        if key in seen:
            issues.append(Issue("error", path, "duplicate", "calificación duplicada."))
        seen.add(key)
    return issues


def validate_metrics(doc: ParsedDocument, metrics: list[MetricObservation]) -> list[Issue]:
    issues: list[Issue] = []
    seen: dict[tuple, int] = {}
    columns: dict[tuple, dict[str, tuple[Decimal, int]]] = defaultdict(dict)

    for i, m in enumerate(metrics):
        path = f"metrics[{i}]({m.metric} {m.period_end}/{m.period_months}m)"
        definition = BY_ID[m.metric]
        if m.kind != definition.kind:
            issues.append(Issue("error", f"{path}.kind", "kind_mismatch",
                                f"{m.metric} es de tipo {definition.kind}, no {m.kind}."))
        for j, ev in enumerate(m.evidence):
            issues += check_evidence(doc, ev, f"{path}.evidence[{j}]")
        pages = [ev.page for ev in m.evidence if ev.page <= doc.n_pages]
        if not any(value_on_page(doc, p, m.value_raw) for p in pages):
            issues.append(Issue("error", f"{path}.value_raw", "value_not_on_page",
                                f"el valor «{m.value_raw}» no aparece en la(s) página(s) {pages}."))
        if not any(fold(m.label_original) in doc.folded(p) for p in pages):
            issues.append(Issue("warning", f"{path}.label_original", "label_not_on_page",
                                f"el rótulo «{m.label_original}» no aparece literal en {pages}."))
        parsed = parse_value(m.value_raw)
        if parsed.missing:
            issues.append(Issue("warning", f"{path}.value_raw", "value_missing",
                                f"«{m.value_raw}» no es un número (NA/-): no se usa en series."))
        if m.period_type == "fiscal_year" and m.period_months != 12:
            issues.append(Issue("warning", f"{path}.period_months", "short_fiscal_year",
                                "ejercicio de duración distinta de 12 meses: verificar cambio de cierre."))
        if m.period_type == "interim" and m.period_months == 12:
            issues.append(Issue("error", f"{path}.period_type", "interim_12m",
                                "un período intermedio no puede durar 12 meses (¿es ltm o fiscal_year?)."))
        key = (m.metric, m.period_end, m.period_months, m.currency, m.period_type)
        if key in seen:
            issues.append(Issue("error", path, "duplicate",
                                f"duplica metrics[{seen[key]}] (misma métrica, período y moneda)."))
        seen[key] = i
        if parsed.is_numeric:
            columns[(m.period_end, m.period_months, m.currency, m.period_type)][m.metric] = (
                parsed.value, i)

    # Controles cruzados dentro de una misma columna: el issue se adjunta a cada
    # observación involucrada para que el router las derive juntas.
    for (period, months, currency, _), col in columns.items():
        where = f"{period}/{months}m {currency or ''}".strip()
        v = {k: val for k, (val, _) in col.items()}
        if {"ventas", "ebitda", "margen_ebitda"} <= v.keys() and v["ventas"]:
            implied = v["ebitda"] / v["ventas"] * 100
            if abs(implied - v["margen_ebitda"]) > Decimal("1.0"):
                for k in ("ventas", "ebitda", "margen_ebitda"):
                    issues.append(Issue("warning", f"metrics[{col[k][1]}]", "margin_inconsistent",
                                        f"[{where}] margen {v['margen_ebitda']} vs EBITDA/ventas = "
                                        f"{implied:.2f}: revisar columna o definición."))
        # Con EBITDA negativo el cociente invierte el signo: el control no aplica.
        if {"deuda_total_ebitda", "deuda_neta_ebitda", "ebitda"} <= v.keys() and v["ebitda"] > 0:
            if v["deuda_neta_ebitda"] > v["deuda_total_ebitda"] + Decimal("0.05"):
                for k in ("deuda_total_ebitda", "deuda_neta_ebitda"):
                    issues.append(Issue("warning", f"metrics[{col[k][1]}]", "net_above_gross",
                                        f"[{where}] deuda neta/EBITDA mayor que deuda total/EBITDA."))

    present = {m.metric for m in metrics}
    for core in CORE_METRICS:
        if metrics and core not in present:
            issues.append(Issue("warning", "metrics", "core_metric_missing",
                                f"no se reportó {core}; si figura en la tabla resumen, agregalo."))
    return issues


def validate_factors(doc: ParsedDocument, factors: list[QualitativeFactor]) -> list[Issue]:
    issues: list[Issue] = []
    seen: set[str] = set()
    for i, f in enumerate(factors):
        path = f"factors[{i}]"
        for j, ev in enumerate(f.evidence):
            issues += check_evidence(doc, ev, f"{path}.evidence[{j}]")
        key = fold(f.evidence[0].quote)[:80]
        if key in seen:
            issues.append(Issue("warning", path, "duplicate_evidence",
                                "otro factor usa la misma cita: ¿es el mismo factor?"))
        seen.add(key)
    return issues


def validate_extraction(doc: ParsedDocument, ex: ReportExtraction) -> list[Issue]:
    return (
        validate_report_info(doc, ex.report)
        + validate_ratings(doc, ex.report.agency, ex.ratings)
        + validate_metrics(doc, ex.metrics)
        + validate_factors(doc, ex.factors)
    )


def summarize(issues: list[Issue], limit: int = 25) -> str:
    errors = [i for i in issues if i.level == "error"]
    warnings = [i for i in issues if i.level == "warning"]
    lines = [f"{len(errors)} errores, {len(warnings)} advertencias."]
    lines += [i.as_text() for i in (errors + warnings)[:limit]]
    if len(issues) > limit:
        lines.append(f"... y {len(issues) - limit} más.")
    return "\n".join(lines)
