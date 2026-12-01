"""Contrato de extracción del sistema, versión 0.2 (Pydantic).

Parte del contrato v0.3 de experimentos, con su propia numeración. Es la ficha que producen las reglas (y
después el LLM o la revisión humana) y que llena la base:

- métricas de un catálogo cerrado (`catalog.py`), con período, unidad y escala;
- calificaciones con perspectiva, acción y nota anterior;
- factores cualitativos;
- evidencia obligatoria (página y cita literal; `bloque_ref` y `bbox` cuando vienen de Docling);
- origen de cada dato (extraído, derivado o inferido) y método (`regla`, `llm`, `humano`).

**Se transcribe, Python normaliza:** `value_raw` es el literal tal como figura y `value` lo calcula
`numbers.parse_value`; un valor distinto de esa lectura exige una revisión confirmada o corregida.

**Todo entra (0.2):** lo que el informe no dice queda `null` (cierre, meses o tipo del período, escala,
instrumento, emisor) y el período también se guarda como figura (`period_raw`). El contrato no rechaza un
dato incompleto o incoherente: quien lo arma lo marca en `revision` (estado `pendiente` y sus `senales`),
para que lo confirme un agente o una persona.
"""
import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from oversaight.catalog import FACTOR_CATEGORIES, METRIC_IDS
from oversaight.numbers import parse_value

SCHEMA_VERSION = "0.2"

Agency = Literal["FIX SCR", "Moody's Local AR", "UNTREF ACR UP", "Otra"]
Origin = Literal["extracted", "derived", "inferred"]
InstrumentType = Literal["issuer_long_term", "issuer_short_term", "debt_instrument", "equity", "other"]
CurrencyScope = Literal["local", "foreign", "unspecified"]
Outlook = Literal["estable", "positiva", "negativa", "en_desarrollo"]
RatingAction = Literal["assigned", "affirmed", "upgraded", "downgraded", "withdrawn", "not_stated"]
ValueKind = Literal["currency", "percent", "times"]
Scale = Literal["unidades", "miles", "millones", "miles_de_millones"]
Currency = Literal["ARS", "USD"]
PeriodType = Literal["fiscal_year", "interim", "ltm"]
FactorKind = Literal["rating_driver", "upgrade_trigger", "downgrade_trigger"]
Polarity = Literal["positive", "negative", "mixed"]
Metodo = Literal["regla", "llm", "humano"]
MetricId = Literal[METRIC_IDS]
FactorCategory = Literal[tuple(FACTOR_CATEGORIES)]

_PERIODO = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Estricto):
    """Dónde se apoya una afirmación: página y cita literal, y el bloque de Docling si existe."""

    page: int = Field(ge=1, description="Página del PDF (1 = primera).")
    quote: str = Field(min_length=3, max_length=400, description="Fragmento literal y contiguo de la página.")
    table: str | None = Field(default=None, description="Título de la tabla, si aplica.")
    row: str | None = Field(default=None, description="Rótulo de fila, si aplica.")
    column: str | None = Field(default=None, description="Encabezado de columna, si aplica.")
    bloque_ref: str | None = Field(default=None, pattern=r"^#/", description="self_ref de Docling.")
    bbox: tuple[float, float, float, float] | None = Field(
        default=None, description="Cuatro coordenadas del bloque en el documento de origen.")


class Revision(_Estricto):
    """Estado de revisión de un dato, sin imponer transiciones entre estados."""

    estado: Literal["automatico", "pendiente", "corregido", "confirmado"] = "automatico"
    senales: list[str] = Field(default_factory=list)
    revisor: str | None = None
    revisado_en: datetime | None = None


class ReportInfo(_Estricto):
    """Datos del informe: emisor, calificadora, fecha y tipo, con su evidencia."""

    issuer_name: str | None = Field(default=None, min_length=1, description="Razón social tal como figura.")
    agency: Agency
    report_date: str | None = Field(default=None, description="Fecha impresa en el informe, ISO YYYY-MM-DD.")
    report_type: str | None = Field(default=None, description="Tipo tal como figura («Informe Integral», …).")
    revision: Revision | None = None
    evidence: list[Evidence] = Field(min_length=1)

    @field_validator("report_date")
    @classmethod
    def _fecha_iso(cls, fecha: str | None) -> str | None:
        if fecha is not None and not _FECHA.fullmatch(fecha):
            raise ValueError("report_date debe ser YYYY-MM-DD")
        return fecha


class RatingObservation(_Estricto):
    """Una calificación: instrumento, nota, perspectiva, acción y lo anterior si el informe lo menciona."""

    instrument: str | None = Field(default=None, min_length=1, description="Instrumento tal como figura.")
    instrument_type: InstrumentType | None = None
    currency_scope: CurrencyScope = "unspecified"
    rating: str = Field(min_length=1, description="Nota tal como figura: «AA-(arg)», «AAA.ar».")
    outlook: Outlook | None = Field(default=None, description="Perspectiva vigente; null si no aplica.")
    rating_watch: Literal["positiva", "negativa", "en_desarrollo"] | None = Field(
        default=None, description="Revisión especial de la nota, distinta de la perspectiva.")
    action: RatingAction = "not_stated"
    previous_rating: str | None = Field(default=None, description="Solo si este informe la menciona.")
    previous_outlook: Outlook | None = None
    revision: Revision | None = None
    metodo_extraccion: Metodo | None = Field(default=None, description="Método; null si se desconoce.")
    evidence: list[Evidence] = Field(min_length=1)


class MetricObservation(_Estricto):
    """Un valor de una métrica del catálogo para un período, con unidad, escala y evidencia."""

    metric: MetricId
    label_original: str = Field(min_length=1, description="Rótulo de fila tal como figura.")
    value_raw: str = Field(min_length=1, description="Valor literal: «(5.904)», «11,06», «-1,7x».")
    value: Decimal | None = Field(default=None, allow_inf_nan=False,
                                  description="Número normalizado por Python o confirmado en revisión.")
    kind: ValueKind
    currency: Currency | None = Field(default=None, description="Moneda de la tabla de origen.")
    scale: Scale | None = Field(default=None, description="Escala de los montos; null para % y múltiplos.")
    currency_basis: str | None = Field(default=None, description="Base monetaria declarada.")
    period_raw: str | None = Field(default=None, min_length=1,
                                   description="Encabezado del período tal como figura: «2T 2022».")
    period_end: str | None = Field(default=None, description="Mes de cierre del período, YYYY-MM, si figura.")
    period_months: int | None = Field(default=None, ge=1, le=12)
    period_type: PeriodType | None = None
    anualizado: bool | None = None
    origin: Origin = "extracted"
    revision: Revision | None = None
    metodo_extraccion: Metodo | None = Field(default=None, description="Método; null si se desconoce.")
    evidence: list[Evidence] = Field(min_length=1)

    @field_validator("period_end")
    @classmethod
    def _periodo(cls, periodo: str | None) -> str | None:
        if periodo is not None and not _PERIODO.fullmatch(periodo):
            raise ValueError("period_end debe ser YYYY-MM")
        return periodo

    @model_validator(mode="after")
    def _coherencia(self) -> "MetricObservation":
        if self.kind != "currency" and self.scale is not None:
            raise ValueError("scale solo aplica a montos (kind=currency)")
        lectura = parse_value(self.value_raw)
        revisado = self.revision is not None and self.revision.estado in {"confirmado", "corregido"}
        if self.value is None:
            self.value = lectura.value
        elif lectura.missing:
            raise ValueError("un dato ausente no puede tener value normalizado")
        elif self.value != lectura.value and not revisado:
            raise ValueError("value distinto de la lectura automática requiere revisión "
                             "confirmada o corregida")
        return self


class QualitativeFactor(_Estricto):
    """Un factor cualitativo de la calificación, con su categoría y polaridad."""

    kind: FactorKind
    category: FactorCategory | None = None
    polarity: Polarity | None = None
    statement: str = Field(min_length=5, max_length=300, description="Síntesis breve y fiel del factor.")
    origin: Origin = "inferred"
    revision: Revision | None = None
    metodo_extraccion: Metodo | None = Field(default=None, description="Método; null si se desconoce.")
    evidence: list[Evidence] = Field(min_length=1)

    @model_validator(mode="after")
    def _polaridad(self) -> "QualitativeFactor":
        if self.kind == "upgrade_trigger" and self.polarity not in (None, "positive"):
            raise ValueError("upgrade_trigger debe tener polarity=positive")
        if self.kind == "downgrade_trigger" and self.polarity not in (None, "negative"):
            raise ValueError("downgrade_trigger debe tener polarity=negative")
        return self


class ReportExtraction(_Estricto):
    """Ficha estructurada de un informe de calificación."""

    schema_version: Literal["0.2"] = SCHEMA_VERSION
    report: ReportInfo
    ratings: list[RatingObservation] = Field(default_factory=list)
    metrics: list[MetricObservation] = Field(default_factory=list)
    factors: list[QualitativeFactor] = Field(default_factory=list)
    comparability_notes: list[str] = Field(
        default_factory=list, description="Advertencias del informe sobre comparabilidad.")
