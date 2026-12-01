"""Registros crudos: lo que lee una regla antes de pasar por el contrato, con los hechos de la lectura.

Un registro crudo trae lo leído tal como figura (rótulo, encabezado, literal), su procedencia (página,
`bloque_ref` y `bbox`) y los hechos que la validación usa como señales: qué alias coincidió y cómo, cuántos
números tenía la celda y si el período se reconoció. Al construir, cada registro queda `construido` (con la
ruta del dato en la extracción, como `metrics[3]`) o `pendiente` (con el error del contrato); nunca se
descarta ni se corrige solo. Los modelos son Pydantic para que la salida de la corrida se pueda leer y validar
de nuevo.
"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from oversaight.catalog import Coincidencia
from oversaight.documento import Bbox
from oversaight.schema import (
    Currency,
    CurrencyScope,
    InstrumentType,
    MetricId,
    Outlook,
    PeriodType,
    RatingAction,
    ReportExtraction,
    Scale,
)


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Procedencia(_Estricto):
    """Dónde está lo leído: página, bloque de Docling y caja (de la celda o del ítem)."""

    pagina: int | None
    bloque_ref: str
    bbox: Bbox | None


class Periodo(_Estricto):
    """El período que se leyó del encabezado; un campo `None` es que no se reconoció."""

    fin: str | None
    meses: int | None
    tipo: PeriodType | None


class CeldaLeida(_Estricto):
    """Una celda de una tabla financiera: el valor de una métrica en un período."""

    tipo: Literal["celda"] = "celda"
    metric: MetricId
    alias: str
    coincidencia: Coincidencia
    tabla: str | None
    rotulo: str
    encabezado: str
    literal: str
    numeros_en_celda: int
    periodo: Periodo
    periodo_reconocido: bool
    periodo_por_convencion: bool = False  # la duración sale de una convención del perfil, no del encabezado
    escala: Scale | None
    moneda: Currency | None
    base: str | None
    procedencia: Procedencia


class Cita(_Estricto):
    """Un fragmento literal del documento con su procedencia."""

    texto: str
    procedencia: Procedencia


class NotaLeida(_Estricto):
    """Una calificación: la nota, su instrumento y lo que la acompaña en el mismo ítem, fila o bloque."""

    tipo: Literal["nota"] = "nota"
    instrumento: str | None
    instrument_type: InstrumentType | None
    currency_scope: CurrencyScope
    escalas: list[str]
    nota: str
    perspectiva: Outlook | None
    accion: RatingAction
    anterior: str | None
    perspectiva_anterior: Outlook | None
    citas: list[Cita]
    senales: list[str] = []  # lo que la lectura ya sabe que la deja pendiente («nota_con_desde»)


class CampoLeido(_Estricto):
    """Un dato del informe (emisor, fecha o tipo) con su literal y su cita."""

    tipo: Literal["campo"] = "campo"
    campo: Literal["issuer_name", "report_date", "report_type"]
    literal: str
    valor: str
    cita: Cita


Crudo = Annotated[CeldaLeida | NotaLeida | CampoLeido, Field(discriminator="tipo")]


class Registro(_Estricto):
    """Un registro crudo y qué pasó al construirlo."""

    crudo: Crudo
    estado: Literal["construido", "pendiente"]
    ruta: str | None = None
    error: str | None = None


class Nulo(_Estricto):
    """Un campo que la regla no encontró, con el fragmento donde se buscó (si se ubicó alguno)."""

    campo: str
    periodo: str | None = None
    fragmento: str | None = None
    bloque_ref: str | None = None
    pagina: int | None = None


class Resultado(_Estricto):
    """Lo que dejan las reglas para un informe."""

    perfil: str | None
    variante: str | None
    extraccion: ReportExtraction | None
    registros: list[Registro]
    nulos: list[Nulo]
    celdas_descartadas: int = 0
    # Los `bloque_ref` de cada tabla que las reglas unieron con su continuación (`ubicar`), como los grupos
    # que guarda la ingesta en el manifest; la primera da el `bloque_ref` de la evidencia.
    unidas: list[list[str]] = []
