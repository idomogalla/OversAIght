"""Comparaciones puras de coherencia intra-informe en `Decimal` exacto.

Cubren margen publicado contra `ebitda / ventas * 100`, deuda neta contra bruta en la misma columna y
el mismo dato publicado en dos tablas distintas (`bloque_ref`), distinguiendo `consistente`,
`inconsistente` y `no_calculable`. Ningún cálculo usa `float`.
"""
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from typing import Literal

from oversaight.numbers import ESCALAS
from oversaight.ratios.derivados import (
    agrupar_columnas,
    calcular_margen_ebitda,
    clave_metrica,
    contenido,
    preparar_operandos,
    utilizable,
)
from oversaight.schema import MetricObservation

TOLERANCIA_MARGEN = Decimal("1.0")
TOLERANCIA_DEUDA = Decimal("0.05")


@dataclass(frozen=True)
class ReferenciaDato:
    """Identificación de un dato en una comparación: clave natural, tabla (`bloque_ref`) y métrica."""

    clave: str
    bloque_ref: str | None
    metric: str


@dataclass(frozen=True)
class ResultadoComparacion:
    """Resultado de una comparación de coherencia intra-informe."""

    comparacion: str
    estado: Literal["consistente", "inconsistente", "no_calculable"]
    razon: str | None
    esperado: Decimal | None
    observado: Decimal | None
    tolerancia: Decimal | None
    involucrados: tuple[ReferenciaDato, ...]


def _no_calc(comp: str, razon: str, refs: tuple[ReferenciaDato, ...],
             tol: Decimal | None = None, obs: Decimal | None = None) -> ResultadoComparacion:
    return ResultadoComparacion(comp, "no_calculable", razon, None, obs, tol, refs)


def _comparacion_margen(col: dict) -> ResultadoComparacion:
    margen = col.get("margen_ebitda")
    refs = tuple(ReferenciaDato(clave_metrica(col[k]), col[k].evidence[0].bloque_ref, k)
                 for k in ("margen_ebitda", "ebitda", "ventas") if isinstance(col.get(k), MetricObservation))
    if margen is None or margen == "operando_duplicado":
        return _no_calc("margen", "margen_faltante" if margen is None else margen, refs, TOLERANCIA_MARGEN)
    if motivo := utilizable(margen):
        return _no_calc("margen", motivo, refs, TOLERANCIA_MARGEN)
    ops, valores, motivo = preparar_operandos(col, ("ebitda", "ventas"))
    if ops is None or valores is None:
        return _no_calc("margen", motivo or "operando_faltante", refs, TOLERANCIA_MARGEN, margen.value)
    calc = calcular_margen_ebitda(valores["ebitda"], valores["ventas"])
    if calc.valor is None:
        return _no_calc("margen", calc.razon or "no_calculable", refs, TOLERANCIA_MARGEN, margen.value)
    ok = abs(margen.value - calc.valor) <= TOLERANCIA_MARGEN
    return ResultadoComparacion("margen", "consistente" if ok else "inconsistente",
                                None if ok else "margen_fuera_de_tolerancia", calc.valor, margen.value,
                                TOLERANCIA_MARGEN, refs)


def comparar_margen(metricas: Sequence[MetricObservation]) -> list[ResultadoComparacion]:
    """Compara `margen_ebitda` publicado contra `ebitda / ventas * 100` en cada columna (tolerancia 1 pp)."""
    return [_comparacion_margen(col) for col in agrupar_columnas(metricas).values()
            if {"margen_ebitda", "ebitda", "ventas"} & col.keys()]


def _comparacion_deuda(col: dict) -> ResultadoComparacion:
    neta, bruta = col.get("deuda_neta_ebitda"), col.get("deuda_total_ebitda")
    refs = tuple(ReferenciaDato(clave_metrica(m), m.evidence[0].bloque_ref, m.metric)
                 for m in (bruta, neta) if isinstance(m, MetricObservation))
    if neta is None or bruta is None or "operando_duplicado" in (neta, bruta):
        motivo = "operando_duplicado" if "operando_duplicado" in (neta, bruta) else "operando_faltante"
        return _no_calc("deuda_neta_contra_bruta", motivo, refs, TOLERANCIA_DEUDA)
    if motivo := (utilizable(bruta) or utilizable(neta)):
        return _no_calc("deuda_neta_contra_bruta", motivo, refs, TOLERANCIA_DEUDA)
    if bruta.value <= 0:
        return ResultadoComparacion("deuda_neta_contra_bruta", "no_calculable",
                                    "deuda_total_ebitda_no_positiva", bruta.value, neta.value,
                                    TOLERANCIA_DEUDA, refs)
    ok = neta.value <= bruta.value + TOLERANCIA_DEUDA
    return ResultadoComparacion("deuda_neta_contra_bruta", "consistente" if ok else "inconsistente",
                                None if ok else "deuda_neta_mayor_que_bruta", bruta.value, neta.value,
                                TOLERANCIA_DEUDA, refs)


def comparar_deuda(metricas: Sequence[MetricObservation]) -> list[ResultadoComparacion]:
    """Compara `deuda_neta_ebitda` contra `deuda_total_ebitda` publicados por columna (+0,05x)."""
    return [_comparacion_deuda(col) for col in agrupar_columnas(metricas).values()
            if {"deuda_neta_ebitda", "deuda_total_ebitda"} & col.keys()]


def _comparar_par_tablas(lista_a: list[MetricObservation],
                         lista_b: list[MetricObservation]) -> ResultadoComparacion:
    refs = tuple(ReferenciaDato(clave_metrica(x[0]), x[0].evidence[0].bloque_ref, x[0].metric)
                 for x in (lista_a, lista_b))
    if len(lista_a) > 1 or len(lista_b) > 1:
        return _no_calc("mismo_dato_dos_tablas", "duplicado_en_misma_tabla", refs)
    a, b = lista_a[0], lista_b[0]
    if motivo := (utilizable(a) or utilizable(b)):
        return _no_calc("mismo_dato_dos_tablas", motivo, refs)
    if a.kind == "currency" and (a.scale is None or b.scale is None):
        return _no_calc("mismo_dato_dos_tablas", "sin_escala", refs)
    fa = ESCALAS[a.scale] if a.kind == "currency" else Decimal(1)
    fb = ESCALAS[b.scale] if b.kind == "currency" else Decimal(1)
    va, vb = a.value * fa, b.value * fb
    tol = max(Decimal(1).scaleb(min(0, a.value.as_tuple().exponent)) * fa,
              Decimal(1).scaleb(min(0, b.value.as_tuple().exponent)) * fb)
    ok = abs(va - vb) <= tol
    return ResultadoComparacion("mismo_dato_dos_tablas", "consistente" if ok else "inconsistente",
                                None if ok else "valores_distintos_entre_tablas", va, vb, tol, refs)


def comparar_dos_tablas(metricas: Sequence[MetricObservation]) -> list[ResultadoComparacion]:
    """Compara métricas no derivadas con la misma clave natural en distinto `bloque_ref`."""
    por_clave: dict[str, dict[str, list[MetricObservation]]] = {}
    for m in metricas:
        ref = m.evidence[0].bloque_ref
        if m.origin == "derived" or ref is None:
            continue
        tabla = por_clave.setdefault(clave_metrica(m), {}).setdefault(ref, [])
        if not any(contenido(x) == contenido(m) for x in tabla):
            tabla.append(m)
    return [_comparar_par_tablas(tablas[ra], tablas[rb])
            for tablas in por_clave.values() if len(tablas) >= 2
            for ra, rb in combinations(tablas, 2)]
