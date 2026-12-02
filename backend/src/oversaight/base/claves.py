"""Clave natural de cada dato dentro de su informe: liga una decisión humana con el dato reextraído.

No depende del orden ni de la página (cambian al reprocesar), sino de qué dice el dato:
- métrica: indicador, período (cierre, o el encabezado tal como figura si no hay cierre), meses, tipo,
  moneda y base monetaria;
- nota: instrumento, tipo y alcance de moneda; la de emisor, solo tipo y alcance (una por informe: la tabla y
  el texto la nombran distinto, «Emisor de Largo Plazo» y «emisor de largo plazo»);
- factor: tipo, categoría y un hash del enunciado.

Dos datos de la misma clave son el mismo si dicen lo mismo (`contenido`), aunque vengan de tablas distintas
con otro rótulo: queda uno. Si dicen otra cosa, el informe no puede elegir solo: los dos van a staging.
"""
import hashlib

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
    if isinstance(dato, MetricObservation):
        return dato.value, dato.value_raw if dato.value is None else None, dato.kind, dato.scale
    if isinstance(dato, RatingObservation):
        return dato.rating, dato.outlook, dato.rating_watch, dato.action, dato.previous_rating
    return dato.polarity, dato.statement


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
