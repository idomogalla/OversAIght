"""Cálculo de ratios derivados en `Decimal` exacto desde operandos de la misma tabla y columna.

Derivados: `margen_ebitda`, `deuda_total_ebitda`, `deuda_neta_ebitda` y `cfo_deuda` (los tres últimos,
solo en columnas de 12 meses). Ningún cálculo usa `float`.
"""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from oversaight.catalog import POR_ID
from oversaight.numbers import ESCALAS, formatear_decimal, parse_value
from oversaight.schema import MetricObservation, ReportExtraction, Revision

_ORDEN_ESCALA = {"unidades": 0, "miles": 1, "millones": 2, "miles_de_millones": 3}


@dataclass(frozen=True)
class DefinicionDerivado:
    """Fórmula declarativa de un ratio derivable desde operandos de la misma tabla y columna."""

    metric: str
    operandos: tuple[str, ...]
    solo_anual: bool


DERIVADOS: tuple[DefinicionDerivado, ...] = (
    DefinicionDerivado("margen_ebitda", ("ebitda", "ventas"), False),
    DefinicionDerivado("deuda_total_ebitda", ("deuda_total", "ebitda"), True),
    DefinicionDerivado("deuda_neta_ebitda", ("deuda_total", "caja_inversiones", "ebitda"), True),
    DefinicionDerivado("cfo_deuda", ("flujo_caja_operativo", "deuda_total"), True),
)
DERIVADO_IDS: tuple[str, ...] = tuple(d.metric for d in DERIVADOS)


@dataclass(frozen=True)
class ResultadoCalculo:
    """Valor `Decimal` calculado o `None` con el motivo por el cual no es calculable."""

    valor: Decimal | None
    razon: str | None = None


def clave_metrica(dato: MetricObservation) -> str:
    """Clave natural de una métrica, equivalente a `base.claves.metrica` sin depender de capa 5."""
    periodo = dato.period_end or dato.period_raw
    partes = (dato.metric, periodo, dato.period_months, dato.period_type, dato.currency, dato.currency_basis)
    return "|".join(["metrica", *("" if p is None else str(p) for p in partes)])


def contenido(dato: MetricObservation) -> tuple:
    """Lo que dice una métrica, equivalente a `base.claves.contenido`: valor (o el literal si no lo hay),
    tipo y escala."""
    return dato.value, dato.value_raw if dato.value is None else None, dato.kind, dato.scale


def claves_repetidas(metricas: Sequence[MetricObservation]) -> set[str]:
    """Claves naturales que se repiten con otro contenido: la base manda esos datos a `pendiente` con
    `clave_repetida`, así que un derivado que los usa no puede quedar `automatico`."""
    contenidos: dict[str, set[tuple]] = defaultdict(set)
    for dato in metricas:
        contenidos[clave_metrica(dato)].add(contenido(dato))
    return {clave for clave, distintos in contenidos.items() if len(distintos) > 1}


def utilizable(dato: MetricObservation) -> str | None:
    """Motivo de rechazo si el operando carece de valor o trae cota (`<` / `>`), o `None`."""
    if dato.value is None:
        return "operando_sin_valor"
    return "operando_con_cota" if parse_value(dato.value_raw).qualifier is not None else None


def _cociente(num: Decimal | None, den: Decimal | None, razon_den: str,
              factor: Decimal = Decimal(1)) -> ResultadoCalculo:
    if num is None or den is None:
        return ResultadoCalculo(None, "operando_faltante")
    return ResultadoCalculo(None, razon_den) if den <= 0 else ResultadoCalculo(num / den * factor)


def calcular_margen_ebitda(ebitda: Decimal | None, ventas: Decimal | None) -> ResultadoCalculo:
    """Calcula `ebitda / ventas * 100` en `Decimal`; requiere `ventas > 0`."""
    return _cociente(ebitda, ventas, "ventas_no_positivas", Decimal(100))


def calcular_deuda_total_ebitda(deuda_total: Decimal | None, ebitda: Decimal | None,
                                meses: int | None) -> ResultadoCalculo:
    """Calcula `deuda_total / ebitda` en columnas de 12 meses; requiere `ebitda > 0`."""
    if meses != 12:
        return ResultadoCalculo(None, "periodo_no_anual")
    return _cociente(deuda_total, ebitda, "ebitda_no_positivo")


def calcular_deuda_neta_ebitda(deuda_total: Decimal | None, caja: Decimal | None, ebitda: Decimal | None,
                               meses: int | None) -> ResultadoCalculo:
    """Calcula `(deuda_total - caja_inversiones) / ebitda` en columnas de 12 meses; requiere `ebitda > 0`."""
    if meses != 12:
        return ResultadoCalculo(None, "periodo_no_anual")
    neta = None if deuda_total is None or caja is None else deuda_total - caja
    return _cociente(neta, ebitda, "ebitda_no_positivo")


def calcular_cfo_deuda(cfo: Decimal | None, deuda_total: Decimal | None,
                       meses: int | None) -> ResultadoCalculo:
    """Calcula `flujo_caja_operativo / deuda_total * 100` en columnas de 12 meses; requiere `deuda > 0`."""
    if meses != 12:
        return ResultadoCalculo(None, "periodo_no_anual")
    return _cociente(cfo, deuda_total, "deuda_no_positiva", Decimal(100))


def calcular_derivado(metric: str, valores: Mapping[str, Decimal | None],
                      meses: int | None) -> ResultadoCalculo:
    """Calcula cualquiera de los cuatro ratios derivados a partir de un mapa de valores `Decimal`."""
    if metric == "margen_ebitda":
        return calcular_margen_ebitda(valores.get("ebitda"), valores.get("ventas"))
    if metric == "deuda_total_ebitda":
        return calcular_deuda_total_ebitda(valores.get("deuda_total"), valores.get("ebitda"), meses)
    if metric == "deuda_neta_ebitda":
        return calcular_deuda_neta_ebitda(valores.get("deuda_total"), valores.get("caja_inversiones"),
                                          valores.get("ebitda"), meses)
    if metric == "cfo_deuda":
        return calcular_cfo_deuda(valores.get("flujo_caja_operativo"), valores.get("deuda_total"), meses)
    raise ValueError(f"derivado desconocido: {metric!r}")


def agrupar_columnas(metricas: Sequence[MetricObservation]) -> dict[tuple[str, str], dict]:
    """Agrupa métricas no derivadas por `(bloque_ref, column)`, marcando duplicados conflictivos."""
    columnas: dict[tuple[str, str], dict] = {}
    for m in metricas:
        ev = m.evidence[0]
        if m.origin == "derived" or ev.bloque_ref is None or ev.column is None:
            continue
        col = columnas.setdefault((ev.bloque_ref, ev.column), {})
        previo = col.get(m.metric)
        if previo is None:
            col[m.metric] = m
        elif previo != "operando_duplicado" and (previo.value, previo.scale, previo.currency) != (
                m.value, m.scale, m.currency):
            col[m.metric] = "operando_duplicado"
    return columnas


def preparar_operandos(col: dict, nombres: tuple[str, ...]) -> tuple[list | None, dict | None, str | None]:
    """Valida operandos de una columna y los normaliza a una escala común en `Decimal`."""
    ops: list[MetricObservation] = []
    for nombre in nombres:
        item = col.get(nombre)
        if item is None or item == "operando_duplicado":
            return None, None, "operando_faltante" if item is None else item
        if motivo := utilizable(item):
            return None, None, motivo
        ops.append(item)
    # Una moneda o base desconocida junto a una conocida tampoco es la misma: el derivado tomaría la conocida.
    if len({op.currency for op in ops}) > 1 or len({op.currency_basis for op in ops}) > 1:
        return None, None, "moneda_distinta"
    escalas = {op.scale for op in ops}
    if len(escalas) > 1:
        # Sin escala junto a una con escala no se sabe a cuánto llevarlo.
        if None in escalas:
            return None, None, "escala_distinta"
        return ops, {op.metric: op.value * ESCALAS[op.scale] for op in ops}, None
    return ops, {op.metric: op.value for op in ops}, None


def _primero(ops: list[MetricObservation], campo: str):
    return next((getattr(op, campo) for op in ops if getattr(op, campo) is not None), None)


def _construir_derivado(defn: DefinicionDerivado, ops: list[MetricObservation], valor: Decimal,
                        repetidas: set[str]) -> tuple[MetricObservation, tuple[int, int]]:
    pendiente = any((op.revision is not None and op.revision.estado == "pendiente")
                    or clave_metrica(op) in repetidas for op in ops)
    revision = Revision(estado="pendiente", senales=["operando_pendiente"]) if pendiente else Revision()
    literal = formatear_decimal(valor)
    dato = MetricObservation(
        metric=defn.metric, label_original=POR_ID[defn.metric].nombre, value_raw=literal,
        value=parse_value(literal).value, kind=POR_ID[defn.metric].kind, currency=_primero(ops, "currency"),
        scale=None, currency_basis=_primero(ops, "currency_basis"), period_raw=_primero(ops, "period_raw"),
        period_end=_primero(ops, "period_end"), period_months=_primero(ops, "period_months"),
        period_type=_primero(ops, "period_type"), anualizado=None, origin="derived",
        metodo_extraccion="regla", revision=revision, evidence=[ev for op in ops for ev in op.evidence],
    )
    return dato, (1 if pendiente else 0, max(_ORDEN_ESCALA.get(op.scale or "", 9) for op in ops))


def agregar_derivados(extraccion: ReportExtraction) -> ReportExtraction:
    """Agrega los ratios derivables no publicados en su columna ni en otra tabla; idempotente."""
    base = [m for m in extraccion.metrics if m.origin != "derived"]
    publicados, elegidos, orden = {clave_metrica(m) for m in base}, {}, 0
    repetidas = claves_repetidas(base)
    for col in agrupar_columnas(base).values():
        for defn in DERIVADOS:
            if defn.metric in col:
                continue
            ops, valores, _ = preparar_operandos(col, defn.operandos)
            res = calcular_derivado(defn.metric, valores, _primero(ops, "period_months")) if ops else None
            if res is None or res.valor is None:
                continue
            dato, prio = _construir_derivado(defn, ops, res.valor, repetidas)
            clave = clave_metrica(dato)
            if clave not in publicados and (clave not in elegidos or (*prio, orden) < elegidos[clave][0]):
                elegidos[clave] = ((*prio, orden), dato)
            orden += 1
    nuevos = [dato for _, dato in sorted(elegidos.values(), key=lambda item: item[0][2])]
    return extraccion.model_copy(update={"metrics": [*base, *nuevos]})
