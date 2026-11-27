"""Router determinístico: aprobar, revisar o bloquear cada observación.

Implementa la tabla 5.3 del documento de arquitectura. Los reintentos ya
ocurrieron dentro del loop del agente (los errores se le devolvieron como
resultado de las herramientas); acá se decide el estado final.

Modos (sección 5.2):
- calibration: todo a revisión humana.
- supervised: se aprueba solo lo que no tiene ningún issue.
- autonomous: se aprueban también las advertencias de bajo riesgo.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Literal

from oversaight_experimentos.schema import ReportExtraction
from oversaight_experimentos.validation import Issue

Mode = Literal["calibration", "supervised", "autonomous"]
Status = Literal["approved", "pending_review", "blocked"]

# Sin evidencia verificable no hay dato: no entra a series ni alertas.
BLOCKING_CODES = {"quote_not_found", "value_not_on_page", "page_out_of_range",
                  "rating_not_in_evidence", "unknown_scale", "scale_agency_mismatch"}
LOW_RISK_WARNINGS = {"quote_not_literal", "label_not_on_page", "st_outlook", "duplicate_evidence"}

_PATH = re.compile(r"^(ratings|metrics|factors)\[(\d+)\]")


def issues_by_item(ex: ReportExtraction, issues: list[Issue]) -> dict[str, list[list[Issue]]]:
    out: dict[str, list[list[Issue]]] = {
        "ratings": [[] for _ in ex.ratings],
        "metrics": [[] for _ in ex.metrics],
        "factors": [[] for _ in ex.factors],
    }
    for issue in issues:
        m = _PATH.match(issue.path)
        if m and int(m.group(2)) < len(out[m.group(1)]):
            out[m.group(1)][int(m.group(2))].append(issue)
    return out


def route(item_issues: list[Issue], mode: Mode = "supervised") -> Status:
    codes = {i.code for i in item_issues}
    if codes & BLOCKING_CODES:
        return "blocked"
    if mode == "calibration":
        return "pending_review"
    if any(i.level == "error" for i in item_issues):
        return "pending_review"  # reintentos agotados: decide un humano
    if not item_issues:
        return "approved"
    if mode == "autonomous" and codes <= LOW_RISK_WARNINGS:
        return "approved"
    return "pending_review"


def route_extraction(
    ex: ReportExtraction, issues: list[Issue], mode: Mode = "supervised"
) -> tuple[dict[str, list[Status]], dict[str, list[list[str]]]]:
    grouped = issues_by_item(ex, issues)
    statuses = {k: [route(v, mode) for v in items] for k, items in grouped.items()}
    texts = {k: [[i.as_text() for i in v] for v in items] for k, items in grouped.items()}
    return statuses, texts


def status_counts(statuses: dict[str, list[Status]]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for k, values in statuses.items():
        c: dict[str, int] = defaultdict(int)
        for v in values:
            c[v] += 1
        out[k] = dict(c)
    return out
