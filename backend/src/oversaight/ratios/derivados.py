"""Cálculo de ratios derivados en `Decimal` exacto desde operandos de la misma tabla y columna.

Derivados: `margen_ebitda`, `deuda_total_ebitda`, `deuda_neta_ebitda` y `cfo_deuda` (los tres últimos,
solo en columnas de 12 meses). Ningún cálculo usa `float`.
"""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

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
_POR_METRICA = {d.metric: d for d in DERIVADOS}


@dataclass(frozen=True)
class ResultadoCalculo:
    """Valor `Decimal` calculado o `None` con el motivo por el cual no es calculable."""

    valor: Decimal | None
    razon: str | None = None


def clave_metrica(dato: MetricObservation) -> str:
    """Clave natural de una métrica, equivalente a `base.claves.metrica` sin depender de capa 5."""
    partes = (dato.metric, *_periodo_y_moneda(dato))
    return "|".join(["metrica", *("" if p is None else str(p) for p in partes)])


def _periodo_y_moneda(dato: MetricObservation) -> tuple:
    return (dato.period_end or dato.period_raw, dato.period_months, dato.period_type,
            dato.currency, dato.currency_basis)


def contenido(dato: MetricObservation) -> tuple:
    """Lo que dice una métrica, equivalente a `base.claves.contenido`: valor (o el literal si no lo hay),
    tipo y escala."""
    return dato.value, dato.value_raw if dato.value is None else None, dato.kind, dato.scale


def claves_repetidas(metricas: Sequence[MetricObservation]) -> set[str]:
    """Claves naturales que se repiten con otro contenido: la base manda esos datos a `pendiente` con
    `clave_repetida`, así que un derivado que los usa no puede quedar `automatico`. Una clave de
    `claves_resueltas` no cuenta si ninguna copia está `pendiente`: la base guarda una sola, aprobada (con una
    copia pendiente, la que guarda, la más precisa, puede ser esa)."""
    contenidos: dict[str, set[tuple]] = defaultdict(set)
    pendientes = set()
    for dato in metricas:
        contenidos[clave_metrica(dato)].add(contenido(dato))
        if dato.revision is not None and dato.revision.estado == "pendiente":
            pendientes.add(clave_metrica(dato))
    repetidas = {clave for clave, distintos in contenidos.items() if len(distintos) > 1}
    return repetidas - (claves_resueltas(metricas) - pendientes)


def utilizable(dato: MetricObservation) -> str | None:
    """Motivo de rechazo si el operando carece de valor o trae cota (`<` / `>`), o `None`."""
    if dato.value is None:
        return "operando_sin_valor"
    return "operando_con_cota" if parse_value(dato.value_raw).qualifier is not None else None


def en_escala_base(a: MetricObservation, b: MetricObservation) -> tuple[Decimal, Decimal, Decimal] | str:
    """Los dos valores en escala base y la tolerancia (una unidad del último dígito del menos preciso), o el
    motivo por el que no se pueden comparar."""
    if motivo := (utilizable(a) or utilizable(b)):
        return motivo
    if any(x.kind == "currency" and x.scale is None for x in (a, b)):
        return "sin_escala"
    fa = ESCALAS[a.scale] if a.kind == "currency" else Decimal(1)
    fb = ESCALAS[b.scale] if b.kind == "currency" else Decimal(1)
    tol = max(Decimal(1).scaleb(min(0, a.value.as_tuple().exponent)) * fa,
              Decimal(1).scaleb(min(0, b.value.as_tuple().exponent)) * fb)
    return a.value * fa, b.value * fb, tol


def _coinciden(a: MetricObservation, b: MetricObservation) -> bool:
    medidos = en_escala_base(a, b)
    return not isinstance(medidos, str) and abs(medidos[0] - medidos[1]) <= medidos[2]


def claves_resueltas(metricas: Sequence[MetricObservation]) -> set[str]:
    """Claves de un dato publicado en dos o más tablas, uno por tabla, con el mismo valor en escala base (D10
    `consistente` en cada par): la base guarda solo el de más precisión y no los marca `clave_repetida`."""
    por_clave: dict[str, dict[str | None, list[MetricObservation]]] = defaultdict(dict)
    for m in metricas:
        if m.origin == "derived":
            continue
        tabla = por_clave[clave_metrica(m)].setdefault(m.evidence[0].bloque_ref, [])
        if all(contenido(x) != contenido(m) for x in tabla):
            tabla.append(m)
    return {clave for clave, tablas in por_clave.items()
            if len(tablas) > 1 and None not in tablas and all(len(t) == 1 for t in tablas.values())
            and all(_coinciden(a[0], b[0]) for a, b in combinations(tablas.values(), 2))}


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
        _agregar_operando(col, m)
    return columnas


def _agregar_operando(columna: dict, dato: MetricObservation) -> None:
    previo = columna.get(dato.metric)
    if previo is None:
        columna[dato.metric] = dato
    elif previo != "operando_duplicado" and (
            periodos_distintos((previo, dato))
            or (previo.value, previo.scale, previo.currency, previo.currency_basis) !=
            (dato.value, dato.scale, dato.currency, dato.currency_basis)):
        columna[dato.metric] = "operando_duplicado"


def periodos_distintos(operandos: Sequence[MetricObservation]) -> bool:
    """Compara los tres campos normalizados, incluso si alguno es desconocido."""
    return len({(op.period_end, op.period_months, op.period_type) for op in operandos}) > 1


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
    if periodos_distintos(ops):
        return None, None, "periodos_distintos"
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


def _construir_derivado(defn: DefinicionDerivado, ops: list[MetricObservation], valor: Decimal,
                        repetidas: set[str]) -> tuple[MetricObservation, tuple[int, int]]:
    pendiente = any((op.revision is not None and op.revision.estado == "pendiente")
                    or clave_metrica(op) in repetidas for op in ops)
    revision = Revision(estado="pendiente", senales=["operando_pendiente"]) if pendiente else Revision()
    literal = formatear_decimal(valor)
    dato = MetricObservation(
        metric=defn.metric, label_original=POR_ID[defn.metric].nombre, value_raw=literal,
        value=parse_value(literal).value, kind=POR_ID[defn.metric].kind, currency=ops[0].currency,
        scale=None, currency_basis=ops[0].currency_basis, period_raw=ops[0].period_raw,
        period_end=ops[0].period_end, period_months=ops[0].period_months,
        period_type=ops[0].period_type, anualizado=None, origin="derived",
        metodo_extraccion="regla", revision=revision, evidence=[ev for op in ops for ev in op.evidence],
    )
    return dato, (1 if pendiente else 0, max(_ORDEN_ESCALA.get(op.scale or "", 9) for op in ops))


def _derivar(defn: DefinicionDerivado, col: dict,
             repetidas: set[str]) -> tuple[MetricObservation, tuple[int, int]] | None:
    """El derivado de una columna y su prioridad, o `None` si un operando falta, no sirve o el cálculo no
    da."""
    ops, valores, _ = preparar_operandos(col, defn.operandos)
    res = calcular_derivado(defn.metric, valores, ops[0].period_months) if ops else None
    if res is None or res.valor is None:
        return None
    return _construir_derivado(defn, ops, res.valor, repetidas)


def recalcular(metric: str, col: dict) -> MetricObservation | None:
    """El derivado `metric` con los operandos de una columna de `agrupar_columnas` (al decidir un operando en
    la revisión), o `None` si no se puede calcular."""
    derivado = _derivar(_POR_METRICA[metric], col, set())
    return derivado[0] if derivado else None


def deriva_de(derivado: MetricObservation, operando: MetricObservation) -> bool:
    """Si el derivado sale de ese operando: su fórmula lo nombra y está en su misma tabla y columna."""
    ev = operando.evidence[0]
    origen = derivado.evidence[0]
    return (operando.metric in _POR_METRICA[derivado.metric].operandos
            and (ev.bloque_ref, ev.column) == (origen.bloque_ref, origen.column))


def _equivalente(derivado: MetricObservation, indice: int,
                 candidatas: dict[str, MetricObservation]) -> list[str]:
    """Reconoce una celda unificada de otra tabla por la evidencia del operando."""
    if len(derivado.evidence) != len(_POR_METRICA[derivado.metric].operandos):
        return []
    fuente = derivado.evidence[indice]
    coincidencias = [(k, m) for k, m in candidatas.items()
                     if (m.currency, m.currency_basis) == (derivado.currency, derivado.currency_basis)
                     and (m.evidence[0].column, m.evidence[0].row, m.evidence[0].quote)
                     == (fuente.column, fuente.row, fuente.quote)]
    if len(coincidencias) != 1:
        return []
    # El período solo no identifica cuál de dos celdas se usó.
    dato_id, candidata = coincidencias[0]
    return [dato_id] if _periodo_y_moneda(candidata) == _periodo_y_moneda(derivado) else []


def operandos_originales(derivado: MetricObservation, originales: dict[str, MetricObservation],
                        cambios: set[str] | None = None) -> list[str] | None:
    """UUID de la fórmula original. Devuelve None si ninguna fuente modificada interviene.

    D07 puede guardar una sola lectura de dos tablas. Si falta la celda de la fórmula se reconoce su
    equivalente solo con clave original única, misma cita, rótulo y columna. Con duda no se calcula.
    Un operando descartado conserva su identidad entre los originales y no aporta valor.
    """
    nombres = _POR_METRICA[derivado.metric].operandos
    fuente = derivado.evidence[0]
    operandos, afectado = [], False
    for i, nombre in enumerate(nombres):
        candidatas = {k: m for k, m in originales.items() if m.metric == nombre}
        locales = [k for k, m in candidatas.items() if deriva_de(derivado, m)]
        if not locales:
            locales = _equivalente(derivado, i, candidatas)
        posibles = (cambios or set()).intersection(candidatas) if not locales else ()
        for revisado in posibles:
            # El dato pudo ser el operando unificado aun con otro rótulo. En ese caso el valor anterior
            # caduca, pero falta la evidencia para calcular el nuevo. Una columna de otro cierre queda fuera.
            candidata = candidatas[revisado]
            ev = candidata.evidence[0]
            misma_columna = ev.column == fuente.column
            otro_bloque_con_cierre = ev.bloque_ref != fuente.bloque_ref and candidata.period_end is not None
            if _periodo_y_moneda(candidata) == _periodo_y_moneda(derivado) and (
                    misma_columna or otro_bloque_con_cierre):
                afectado = True
        afectado |= bool(cambios and cambios.intersection(locales))
        operandos.extend(locales)
    return operandos if cambios is None or afectado else None


def columna_de(operandos: Sequence[MetricObservation]) -> dict:
    """Reúne los operandos vinculados a una columna, incluidas las celdas unificadas de otra tabla."""
    columna = {}
    for dato in operandos:
        _agregar_operando(columna, dato)
    return columna


def agregar_derivados(extraccion: ReportExtraction) -> ReportExtraction:
    """Agrega los ratios derivables no publicados en su columna ni en otra tabla; idempotente."""
    base = [m for m in extraccion.metrics if m.origin != "derived"]
    publicados, elegidos, orden = {clave_metrica(m) for m in base}, {}, 0
    repetidas = claves_repetidas(base)
    for col in agrupar_columnas(base).values():
        for defn in DERIVADOS:
            if defn.metric in col:
                continue
            derivado = _derivar(defn, col, repetidas)
            if derivado is None:
                continue
            dato, prio = derivado
            clave = clave_metrica(dato)
            if clave not in publicados and (clave not in elegidos or (*prio, orden) < elegidos[clave][0]):
                elegidos[clave] = ((*prio, orden), dato)
            orden += 1
    nuevos = [dato for _, dato in sorted(elegidos.values(), key=lambda item: item[0][2])]
    return extraccion.model_copy(update={"metrics": [*base, *nuevos]})
