"""Las fórmulas de la extracción vigente y los UUID que aportan sus operandos."""
import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from oversaight import ratios
from oversaight.base import claves
from oversaight.ratios.derivados import columna_de, operandos_originales, periodos_distintos
from oversaight.schema import MetricObservation

_LECTURAS = """SELECT m.* FROM metrica m JOIN catalogo c
    ON c.doc_id = m.doc_id AND c.extraccion_id = m.extraccion_id
    WHERE m.doc_id = ? AND m.ruta NOT GLOB 'null:*' AND m.version = (
        SELECT MAX(o.version) FROM metrica o WHERE o.metrica_id = m.metrica_id
        AND ((o.etapa IN ('reglas','llm') AND o.autor IS NULL)
             OR (o.origen = 'derived' AND o.version = 1 AND o.etapa = 'calculo')))"""


def _observacion(fila) -> MetricObservation:
    datos = claves.dato_de_fila(fila, "metrica")
    if fila["metodo_extraccion"] == "humano":
        datos["revision"] = {"estado": "corregido"}
    elif fila.get("estado") == "pendiente":
        sin_informe = json.loads(fila["confianza"]).get("ruteo_sin_informe", {})
        if sin_informe.get("ruteo") != "aprobar":
            datos["revision"] = {"estado": "pendiente"}
    return MetricObservation(**datos, metodo_extraccion=fila["metodo_extraccion"],
                             anualizado=fila["anualizado"])


def _celda(dato):
    ev = dato.evidence[0]
    return ev.bloque_ref, ev.column


@dataclass
class Formula:
    """Cálculo posible en una columna, con su fila histórica si el derivado ya tiene UUID."""

    definicion: ratios.DefinicionDerivado
    celda: tuple[str, str]
    columna: dict
    operandos: tuple[str, ...]
    dato_id: str | None
    fila: dict | None
    publicado: bool
    resultado: MetricObservation | None

    def discrepancia(self) -> list[MetricObservation]:
        """Operandos a explicar cuando sus períodos impiden obtener el ratio."""
        ops = [self.columna.get(nombre) for nombre in self.definicion.operandos]
        if (not self.publicado and all(isinstance(op, MetricObservation) for op in ops)
                and periodos_distintos(ops)):
            return ops
        return []


def _lecturas(conexion, doc_id, propuestas):
    filas = {f["metrica_id"]: dict(f) for f in conexion.execute(
        "SELECT * FROM v_metrica_vigente WHERE doc_id=? AND ruta NOT GLOB 'null:*'", (doc_id,))}
    originales = {f["metrica_id"]: _observacion(dict(f)) for f in conexion.execute(_LECTURAS, (doc_id,))
                  if f["valor_literal"] is not None}
    originales.update({uuid: _observacion(datos) for uuid, datos in propuestas.items()
                       if uuid not in originales})
    fuentes = {k: m for k, m in originales.items() if m.origin != "derived"}
    vigentes = {k: _observacion(f) for k, f in filas.items()
                if k in fuentes and f["valor_literal"] is not None
                and f["estado"] not in ("descartado", "retirado") and f["motivo"] != "conflicto_humano"}
    return filas, originales, fuentes, vigentes


def valores_fuentes(conexion: sqlite3.Connection, doc_id: str) -> dict[str, tuple]:
    """Valores, períodos y evidencia utilizables antes o después de aplicar las propuestas."""
    sql = """SELECT metrica_id, concepto, valor, valor_literal, moneda, escala, base_monetaria,
             periodo_original, fecha_cierre, meses, tipo_periodo, evidencia FROM v_metrica_vigente
             WHERE doc_id=? AND origen IS NOT 'derived' AND ruta NOT GLOB 'null:*'
             AND estado NOT IN ('retirado','descartado') AND motivo IS NOT 'conflicto_humano'"""
    return {fila[0]: tuple(fila[1:]) for fila in conexion.execute(sql, (doc_id,))}


def formulas(conexion: sqlite3.Connection, doc_id: str, cambios: set[str] | None = None,
             propuestas: dict | None = None) -> Iterator[Formula]:
    """Une la procedencia original con el valor y el período vigentes, incluso tras corregir la cita."""
    filas, originales, fuentes, vigentes = _lecturas(conexion, doc_id, propuestas or {})
    por_celda = defaultdict(list)
    for uuid in vigentes:
        por_celda[_celda(fuentes[uuid])].append(uuid)
    por_formula = {(_celda(m), m.metric): k for k, m in originales.items() if m.origin == "derived"}
    publicados = {ratios.clave_metrica(m) for m in vigentes.values()}
    conceptos_cambiados = {fuentes[k].metric for k in cambios or () if k in fuentes}
    for celda in dict.fromkeys([*por_celda, *(c for c, _ in por_formula)]):
        if None in celda:
            continue
        locales = por_celda[celda]
        conceptos = {vigentes[k].metric for k in locales}
        for definicion in ratios.DERIVADOS:
            uuid = por_formula.get((celda, definicion.metric))
            if uuid:
                filtrar = uuid in filas and definicion.metric not in conceptos_cambiados
                ids = operandos_originales(originales[uuid], fuentes, cambios if filtrar else None)
                if ids is None:
                    continue
            else:
                ids = [k for k in locales if vigentes[k].metric in definicion.operandos]
                if (not set(definicion.operandos) <= conceptos
                        or cambios is not None and not cambios.intersection(ids)):
                    continue
            operandos = tuple(k for k in ids if k in vigentes)
            col = columna_de([vigentes[k] for k in operandos])
            nuevo = ratios.recalcular(definicion.metric, col)
            publicado = definicion.metric in conceptos or (nuevo is not None and
                                                           ratios.clave_metrica(nuevo) in publicados)
            yield Formula(definicion, celda, col, operandos, uuid, filas.get(uuid), publicado, nuevo)


def altas_por_periodo(conexion: sqlite3.Connection, doc_id: str, revisado: str | None = None) -> set:
    """Antes de la corrección, fórmulas sin UUID impedidas por una discrepancia de períodos."""
    cambios = {revisado} if revisado else None
    return {(f.celda, f.definicion.metric) for f in formulas(conexion, doc_id, cambios)
            if not f.fila and f.discrepancia()}
