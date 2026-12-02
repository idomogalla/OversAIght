"""Clave natural para comparar lecturas dentro de una extracción. El UUID identifica al dato en su historia.

No depende del orden ni de la página (cambian al reprocesar), sino de qué dice el dato:
- métrica: indicador, período (cierre, o el encabezado tal como figura si no hay cierre), meses, tipo,
  moneda y base monetaria;
- nota: instrumento, tipo y alcance de moneda; la de emisor, solo tipo y alcance (una por informe: la tabla y
  el texto la nombran distinto, «Emisor de Largo Plazo» y «emisor de largo plazo»);
- factor: tipo, categoría y un hash del enunciado.

Dos datos de la misma clave son el mismo si dicen lo mismo (`contenido`), aunque vengan de tablas distintas
con otro rótulo: queda uno. Las lecturas en conflicto llegan a la bandeja de revisión.
"""
import hashlib
import json
from decimal import Decimal

from oversaight.schema import MetricObservation, QualitativeFactor, RatingObservation

INFORME = "informe"


def _unir(tipo: str, *partes: object) -> str:
    return "|".join([tipo, *("" if parte is None else str(parte) for parte in partes)])


def metrica(dato: MetricObservation) -> str:
    """Clave de una métrica: qué indicador, de qué período y en qué moneda."""
    periodo = dato.period_end or dato.period_raw
    return _unir("metrica", dato.metric, periodo, dato.period_months, dato.period_type, dato.currency,
                 dato.currency_basis)


EMISOR = {"issuer_long_term", "issuer_short_term"}


def nota(dato: RatingObservation) -> str:
    """Clave de una calificación: de qué instrumento y en qué moneda; la de emisor, sin el texto del
    instrumento, así dos notas de emisor distintas del mismo tipo y alcance caen en `clave_repetida`."""
    instrumento = None if dato.instrument_type in EMISOR else dato.instrument
    return _unir("nota", instrumento, dato.instrument_type, dato.currency_scope)


def contenido(dato: MetricObservation | RatingObservation | QualitativeFactor) -> tuple:
    """Lo que dice el dato, sin rótulo, período tal como figura ni evidencia: valor, nota o enunciado."""
    tipo = ("metrica" if isinstance(dato, MetricObservation) else
            "nota" if isinstance(dato, RatingObservation) else "factor")
    return contenido_dict(tipo, vars(dato))


def contenido_dict(tipo: str, dato: dict) -> tuple:
    """Compara igual los valores del contrato y los de una versión vigente leída de SQLite."""
    if tipo == "metrica":
        valor = dato["value"]
        return (Decimal(valor) if valor is not None else None, dato["value_raw"] if valor is None else None,
                dato["kind"], dato["scale"])
    if tipo == "nota":
        return tuple(dato[c] for c in ("rating", "outlook", "rating_watch", "action", "previous_rating"))
    return dato["polarity"], dato["statement"]


def factor(dato: QualitativeFactor) -> str:
    """Clave de un factor: tipo, categoría y los primeros 12 caracteres del hash del enunciado."""
    huella = hashlib.sha256(dato.statement.encode("utf-8")).hexdigest()[:12]
    return _unir("factor", dato.kind, dato.category, huella)


def clave_dict(tipo: str, dato: dict) -> str:
    """Clave natural desde un diccionario del contrato (reutilizada por `evaluacion`)."""
    if tipo == "metrica":
        periodo = dato.get("period_end") or dato.get("period_raw")
        return _unir("metrica", dato.get("metric"), periodo, dato.get("period_months"),
                     dato.get("period_type"), dato.get("currency"), dato.get("currency_basis"))
    if tipo == "nota":
        inst = None if dato.get("instrument_type") in EMISOR else dato.get("instrument")
        return _unir("nota", inst, dato.get("instrument_type"), dato.get("currency_scope"))
    huella = hashlib.sha256((dato.get("statement") or "").encode("utf-8")).hexdigest()[:12]
    return _unir("factor", dato.get("kind"), dato.get("category"), huella)


def dato_de_fila(fila: dict, tipo: str) -> dict:
    """El dato con los nombres del contrato, para comparar versiones y presentar sus valores."""
    evidencia = json.loads(fila["evidencia"])
    if tipo == "metrica":
        return {"metric": fila["concepto"], "label_original": fila["etiqueta_original"],
                "value_raw": fila["valor_literal"], "value": fila["valor"], "kind": fila["tipo"],
                "currency": fila["moneda"], "scale": fila["escala"], "currency_basis": fila["base_monetaria"],
                "period_raw": fila["periodo_original"], "period_end": fila["fecha_cierre"],
                "period_months": fila["meses"], "period_type": fila["tipo_periodo"], "origin": fila["origen"],
                "evidence": evidencia}
    if tipo == "nota":
        return {"instrument": fila["instrumento"], "instrument_type": fila["tipo_instrumento"],
                "currency_scope": fila["alcance_moneda"], "rating": fila["nota"],
                "outlook": fila["perspectiva"], "rating_watch": fila["rating_watch"],
                "action": fila["accion"], "previous_rating": fila["nota_anterior"],
                "evidence": evidencia}
    return {"kind": fila["tipo"], "category": fila["categoria"], "polarity": fila["polaridad"],
            "statement": fila["enunciado"], "origin": fila["origen"], "evidence": evidencia}
