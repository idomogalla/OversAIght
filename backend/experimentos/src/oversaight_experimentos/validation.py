"""Validaciones determinísticas: esquema, evidencia, consistencia.

Cada control devuelve `Issue`s. Los `error` son corregibles por el agente (se
le devuelven como resultado de la herramienta para que reintente). Los
`warning` no bloquean, pero mandan la observación a revisión humana.
El LLM nunca decide si algo se aprueba: lo decide `router.py` con estos issues.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from oversaight_experimentos.catalog import BY_ID
from oversaight_experimentos.numbers import fold, parse_period_label, parse_value, tokens
from oversaight_experimentos.parsing import ParsedDocument
from oversaight_experimentos.ratings import ESCALA_NO_VERIFICADA, notch_change, parse_rating, simbolo_en_texto
from oversaight_experimentos.schema import (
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
    if not tokens(doc.pages[ev.page - 1]):
        return [Issue("warning", path, "evidence_unverifiable",
                      f"la página {ev.page} no tiene texto verificable; requiere OCR o revisión visual.")]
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


# --------------------------------------------------------------------------- columns
#
# `value_on_page` solo dice que el valor está en la página. Con tablas de
# columnas parecidas, un valor de «sep-25 año móvil» cargado en «sep-25 9 meses»
# pasa ese control. Acá se ubica el valor en la fila de su rótulo y se mira qué
# encabezado de período tiene encima, usando la alineación de `pdftotext -layout`.
# Si algo no se puede ubicar con seguridad, no se opina (no hay issue).

# Saldos de balance: valen lo mismo para «año móvil» y «9 meses» al mismo cierre,
# así que para ellos solo se controla el cierre, no la duración.
STOCK_METRICS = {"total_activos", "caja_inversiones", "deuda_total", "patrimonio"}
HEADER_BLOCK = 4  # líneas alrededor de la fila de períodos donde puede haber duraciones
MAX_HEADER_DISTANCE = 10  # caracteres entre el centro del valor y el del encabezado
_LTM = re.compile(r"ano movil|ult\.?\s*12\s*meses|ultimos\s*12\s*meses|\bltm\b")
_MONTHS = re.compile(r"\b(\d{1,2})\s*meses\b|\b(\d{1,2})m\b")
_PERIOD_TOKEN = re.compile(r"\(?[a-z]{3,10}[-/ .]*\d{2,4}\)?|\d{1,2}/\d{1,2}/\d{4}")


def _plain(line: str) -> str:
    """Lowercase without accents, keeping every character position (no collapsing)."""

    return "".join(c for c in unicodedata.normalize("NFD", line.lower())
                   if unicodedata.category(c) != "Mn")


@dataclass(frozen=True)
class _Header:
    center: float
    period_end: str | None = None
    ltm: bool = False
    months: int | None = None


def _periods(line: str) -> list[_Header]:
    s = _plain(line)
    return [_Header((m.start() + m.end()) / 2, period_end=p)
            for m in _PERIOD_TOKEN.finditer(s) if (p := parse_period_label(m.group(0)))]


def _headers_above(lines: list[str], row_idx: int) -> list[_Header]:
    """Header block of the table the row belongs to: the nearest line above with two or
    more period labels, plus the lines around it (Moody's spreads headers over 2-3 lines)."""

    anchor = next((j for j in range(row_idx - 1, -1, -1) if len(_periods(lines[j])) >= 2), None)
    if anchor is None:
        return []
    out: list[_Header] = []
    for line in lines[max(0, anchor - HEADER_BLOCK):min(row_idx, anchor + HEADER_BLOCK + 1)]:
        s = _plain(line)
        out += _periods(line)
        masked = s
        for m in _LTM.finditer(s):
            out.append(_Header((m.start() + m.end()) / 2, ltm=True))
            masked = masked[:m.start()] + " " * (m.end() - m.start()) + masked[m.end():]
        for m in _MONTHS.finditer(masked):
            out.append(_Header((m.start() + m.end()) / 2, months=int(m.group(1) or m.group(2))))
    return out


def _nearest(headers: list[_Header], x: float, attr: str) -> _Header | None:
    cands = [h for h in headers if getattr(h, attr)]
    if not cands:
        return None
    best = min(cands, key=lambda h: abs(h.center - x))
    return best if abs(best.center - x) <= MAX_HEADER_DISTANCE else None


def column_mismatch(doc: ParsedDocument, m: MetricObservation) -> str | None:
    """Why the value sits under another column's header, or None (fine or undecidable)."""

    core = fold(m.value_raw).replace(" ", "").strip("()").lstrip("<>").rstrip("x%")
    label = _plain(" ".join(m.label_original.split()))
    if not core or not label:
        return None
    value_re = re.compile(r"(?<![\d.,])\(?-?" + re.escape(core.lstrip("-")) + r"\)?(?![\d]|[.,]\d)")
    verdicts: list[str | None] = []
    for ev in m.evidence:
        if ev.page > doc.n_pages:
            continue
        lines = doc.pages[ev.page - 1].splitlines()
        for idx, line in enumerate(lines):
            s = _plain(line)
            pos = len(s) - len(s.lstrip())
            if not s.startswith(label, pos):  # el rótulo encabeza la fila
                continue
            headers = _headers_above(lines, idx)
            for hit in value_re.finditer(s, pos + len(label)):
                x = (hit.start() + hit.end()) / 2
                period = _nearest(headers, x, "period_end")
                if period is None:
                    continue
                if period.period_end != m.period_end:
                    verdicts.append(f"bajo el encabezado {period.period_end}, no {m.period_end}")
                    continue
                if m.metric in STOCK_METRICS:
                    verdicts.append(None)
                    continue
                ltm = _nearest(headers, x, "ltm")
                months = _nearest(headers, x, "months")
                if ltm and abs(ltm.center - x) <= abs((months or ltm).center - x) and m.period_type != "ltm":
                    verdicts.append("bajo un encabezado de año móvil / últimos 12 meses")
                elif months and not ltm and months.months != m.period_months:
                    verdicts.append(f"bajo un encabezado de {months.months} meses, no {m.period_months}")
                else:
                    verdicts.append(None)
    if not verdicts or None in verdicts:
        return None  # sin ubicación segura, o al menos una aparición coincide
    return verdicts[0]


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
    doc: ParsedDocument, agency: str | None, ratings: list[RatingObservation],
    report_date: date | str | None = None,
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
        paginas = [ev.page for ev in r.evidence
                   if ev.page <= doc.n_pages and tokens(doc.pages[ev.page - 1])]
        if paginas and not any(simbolo_en_texto(r.rating, doc.pages[p - 1]) for p in paginas):
            issues.append(Issue("error", f"{path}.rating", "rating_not_in_evidence",
                                f"la nota {r.rating} no figura en las páginas citadas."))
        if r.previous_rating:
            motivos: list[str] = []
            change = notch_change(r.previous_rating, r.rating, report_date, report_date,
                                  advertencias=motivos)
            implied = change[0] + "d" if change else "affirmed"
            determinable = change is not None or not motivos or motivos == [ESCALA_NO_VERIFICADA]
            if determinable and r.action in ("upgraded", "downgraded", "affirmed") and r.action != implied:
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


def validate_metrics(doc: ParsedDocument, metrics: list[MetricObservation],
                     agency: str | None = None) -> list[Issue]:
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
        pages = [ev.page for ev in m.evidence
                 if ev.page <= doc.n_pages and tokens(doc.pages[ev.page - 1])]
        if pages and not any(value_on_page(doc, p, m.value_raw) for p in pages):
            issues.append(Issue("error", f"{path}.value_raw", "value_not_on_page",
                                f"el valor «{m.value_raw}» no aparece en la(s) página(s) {pages}."))
        elif (why := column_mismatch(doc, m)) is not None:
            issues.append(Issue("error", f"{path}.period_end", "value_wrong_column",
                                f"el valor «{m.value_raw}» de «{m.label_original}» está {why}: "
                                "revisá a qué columna corresponde."))
        if not any(fold(m.label_original) in doc.folded(p) for p in pages):
            issues.append(Issue("warning", f"{path}.label_original", "label_not_on_page",
                                f"el rótulo «{m.label_original}» no aparece literal en {pages}."))
        # Una fila con otro rótulo puede ser otro concepto (p. ej. FGO cargado como FCO).
        # Sin alias para la agencia (formato nuevo) no se opina.
        aliases = definition.aliases.get(agency or "")
        if aliases and fold(m.label_original) not in {fold(a) for a in aliases}:
            issues.append(Issue("warning", f"{path}.label_original", "label_not_alias",
                                f"«{m.label_original}» no es un rótulo conocido de {m.metric} para {agency} "
                                f"({' / '.join(aliases)}): ¿es la misma métrica?"))
        parsed = parse_value(m.value_raw)
        if parsed.missing:
            issues.append(Issue("warning", f"{path}.value_raw", "value_missing",
                                f"«{m.value_raw}» no es un número (NA/-): no se usa en series."))
        elif m.value is None:
            issues.append(Issue("warning", f"{path}.value", "value_ambiguous",
                                f"«{m.value_raw}» requiere revisión para asignar el número normalizado."))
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
        if m.value is not None and parsed.qualifier is None:
            columns[(m.period_end, m.period_months, m.currency, m.period_type)][m.metric] = (
                m.value, i)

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
        + validate_ratings(doc, ex.report.agency, ex.ratings, ex.report.report_date)
        + validate_metrics(doc, ex.metrics, ex.report.agency)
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
