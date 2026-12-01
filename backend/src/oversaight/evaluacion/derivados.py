"""Diagnóstico de ratios derivados en `oversaight evaluar` (fuera de precisión, recall y F1).

Compara cada métrica `origin="derived"` de la corrida contra las mismas fórmulas de `oversaight.ratios`
aplicadas sobre las celdas anotadas de esa columna en el ground truth, respetando `--split` y sin `holdout`.
"""
from collections import Counter
from collections.abc import Mapping
from decimal import Decimal

from oversaight.evaluacion import dataset
from oversaight.numbers import ESCALAS
from oversaight.ratios import DERIVADO_IDS, DERIVADOS, calcular_derivado

TOLERANCIA_DIAGNOSTICO = Decimal("0.01")
_OPERANDOS = {d.metric: d.operandos for d in DERIVADOS}
_ESTADOS = ("coinciden", "difieren", "sin_referencia")


def _columnas_gt(celdas: list[dataset.Celda]) -> dict[tuple[str, int, str], dict[str, dataset.Celda]]:
    columnas: dict[tuple[str, int, str], dict[str, dataset.Celda]] = {}
    for celda in celdas:
        if celda.cota is None:
            columnas.setdefault(celda.clave[1:], {})[celda.clave[0]] = celda
    return columnas


def _valores_gt(col: dict[str, dataset.Celda],
                operandos: tuple[str, ...]) -> dict[str, Decimal | None] | None:
    celdas = [col.get(op) for op in operandos]
    if any(c is None for c in celdas):
        return None
    escalas = {c.escala for c in celdas if c is not None}
    if len(escalas) > 1:
        # Sin escala junto a una con escala no se sabe a cuánto llevarlo.
        if None in escalas:
            return None
        return {c.clave[0]: c.valor * ESCALAS[c.escala] for c in celdas if c is not None and c.escala}
    return {c.clave[0]: c.valor for c in celdas if c is not None}


def _clasificar(metrica: dict, columnas: Mapping[tuple[str, int, str], dict[str, dataset.Celda]]) -> str:
    metric_id = metrica.get("metric")
    periodo = (metrica.get("period_end"), metrica.get("period_months"), metrica.get("period_type"))
    if (metric_id not in _OPERANDOS or metrica.get("value") is None or metrica.get("currency") == "USD"
            or None in periodo):
        return "sin_referencia"
    col = columnas.get(periodo)
    valores = _valores_gt(col, _OPERANDOS[metric_id]) if col else None
    if valores is None:
        return "sin_referencia"
    calc = calcular_derivado(metric_id, valores, periodo[1])
    if calc.valor is None:
        return "sin_referencia"
    ok = abs(Decimal(str(metrica["value"])) - calc.valor) <= TOLERANCIA_DIAGNOSTICO
    return "coinciden" if ok else "difieren"


def evaluar_informe(informe: dataset.Informe, extraccion: dict | None) -> list[tuple[str, str]]:
    """Clasifica cada derivado del informe (`coinciden`, `difieren` o `sin_referencia`) contra el GT."""
    derivados = [m for m in (extraccion or {}).get("metrics", []) if m.get("origin") == "derived"]
    if not derivados:
        return []
    columnas = _columnas_gt(informe.celdas)
    return [(m["metric"], _clasificar(m, columnas)) for m in derivados]


def _conteo(pares: list[tuple[str, str]]) -> dict[str, int]:
    cuentas = Counter(estado for _, estado in pares)
    return {"total": len(pares), **{estado: cuentas[estado] for estado in _ESTADOS}}


def resumen(por_doc: Mapping[str, list[tuple[str, str]]], evaluados: set[str]) -> dict:
    """Agrega los resultados de derivados solo sobre los informes `evaluados`, por métrica y total."""
    pares = [par for doc_id, lista in por_doc.items() if doc_id in evaluados for par in lista]
    por_metrica = {m_id: _conteo([p for p in pares if p[0] == m_id]) for m_id in DERIVADO_IDS}
    return {**_conteo(pares), "por_metrica": por_metrica}


def markdown(r: dict) -> list[str]:
    """Sección `## Derivados` del reporte de evaluación."""
    lineas = [
        "## Derivados", "",
        "Quedan fuera de precisión, recall y F1. Diagnóstico contra el cálculo de `ratios` sobre las "
        "celdas anotadas del ground truth (tolerancia `0,01`).", "",
        "| Derivado | Total | Coinciden | Difieren | Sin referencia |",
        "|---|---|---|---|---|",
    ]
    for m_id, c in r["por_metrica"].items():
        lineas.append(f"| `{m_id}` | {c['total']} | {c['coinciden']} | {c['difieren']} | "
                      f"{c['sin_referencia']} |")
    lineas.append(f"| **Total** | {r['total']} | {r['coinciden']} | {r['difieren']} | "
                  f"{r['sin_referencia']} |")
    return [*lineas, ""]
