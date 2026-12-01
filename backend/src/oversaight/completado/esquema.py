"""Lo único que ve el LLM: el esquema de cada respuesta, estricto (todo campo obligatorio, sin campos de más).

No tiene `revision`, `metodo_extraccion`, `bloque_ref`, `bbox` ni un campo de confianza: eso lo completa
Python o lo decide el router. Cada valor va tal como figura en el fragmento, con la cita literal que lo
contiene; lo que no está, no se lista (métricas y notas) o va `null` (atributos y datos del informe).
"""
from pydantic import BaseModel, ConfigDict

from oversaight.schema import (
    Currency,
    CurrencyScope,
    FactorCategory,
    FactorKind,
    InstrumentType,
    MetricId,
    Outlook,
    PeriodType,
    Polarity,
    RatingAction,
    Scale,
)


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ValorLeido(_Estricto):
    """Un valor de una métrica pedida, en un período."""

    metrica: MetricId
    rotulo: str
    periodo: str
    cierre: str | None
    meses: int | None
    tipo_periodo: PeriodType | None
    valor: str
    escala: Scale | None
    moneda: Currency | None
    cita: str


class Metricas(_Estricto):
    """Los valores que el fragmento da de las métricas pedidas."""

    valores: list[ValorLeido]


class NotaPropuesta(_Estricto):
    """Una calificación vigente, con lo que la acompaña."""

    instrumento: str | None
    tipo_instrumento: InstrumentType | None
    alcance: CurrencyScope
    nota: str
    perspectiva: Outlook | None
    accion: RatingAction
    nota_anterior: str | None
    cita: str


class Notas(_Estricto):
    """Las calificaciones vigentes del fragmento."""

    notas: list[NotaPropuesta]


class AtributosDe(_Estricto):
    """Acción, perspectiva y nota anterior de una calificación ya leída: la del número `pedido`. Van con
    varias citas porque en un dictamen están separadas: la frase de la acción, el renglón del instrumento en
    la lista y la perspectiva, aparte."""

    pedido: int
    accion: RatingAction
    perspectiva: Outlook | None
    nota_anterior: str | None
    citas: list[str]


class Atributos(_Estricto):
    """Los atributos de las calificaciones pedidas que el fragmento menciona."""

    atributos: list[AtributosDe]


class DatosInforme(_Estricto):
    """Emisor y fecha del informe, cada uno con su cita."""

    emisor: str | None
    cita_emisor: str | None
    fecha: str | None
    cita_fecha: str | None


class FactorPropuesto(_Estricto):
    """Un factor cualitativo extraído del fragmento."""

    tipo: FactorKind
    categoria: FactorCategory
    polaridad: Polarity
    enunciado: str
    cita: str


class Factores(_Estricto):
    """Los factores cualitativos del fragmento."""

    factores: list[FactorPropuesto]


ESQUEMAS: dict[str, type[_Estricto]] = {"metricas": Metricas, "notas": Notas, "atributos": Atributos,
                                         "informe": DatosInforme, "factores": Factores}


def _sin_titulos(nodo: object) -> object:
    if isinstance(nodo, dict):
        return {clave: _sin_titulos(valor) for clave, valor in nodo.items() if clave != "title"}
    if isinstance(nodo, list):
        return [_sin_titulos(valor) for valor in nodo]
    return nodo


def json_schema(tipo: str) -> dict:
    """El JSON Schema estricto de la respuesta de un pedido de `tipo`."""
    return _sin_titulos(ESQUEMAS[tipo].model_json_schema())
