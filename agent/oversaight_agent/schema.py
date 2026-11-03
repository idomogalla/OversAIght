"""Contrato de extracción v0.2 (Pydantic).

Amplía el contrato v0.1 de `workflow/oversaight_workflow/outputs.py`
(EBITDA + ratings) con lo que pide el Proyecto IAA:

- métricas de un catálogo cerrado (`catalog.py`), no solo EBITDA;
- perspectiva, acción y rating anterior en cada calificación;
- factores cualitativos (drivers y sensibilidades de la calificación);
- evidencia obligatoria (página + cita literal) en cada afirmación;
- origen de cada dato: extraído, derivado o inferido.

Regla de diseño heredada de v0.1: **el LLM transcribe, Python normaliza**.
`value_raw` se copia tal como figura («(5.904)», «11,06», «>1000x») y el
número lo calcula `numbers.parse_value`. El LLM no hace aritmética.

`ReportExtraction` es lo que produce cualquier sistema (agente, B1, B2) y lo
que se anota en el ground truth, para que la evaluación compare lo mismo.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from oversaight_agent.catalog import FACTOR_CATEGORIES, METRIC_IDS

SCHEMA_VERSION = "0.2"

Agency = Literal["FIX SCR", "Moody's Local AR", "Otra"]
Origin = Literal["extracted", "derived", "inferred"]
InstrumentType = Literal[
    "issuer_long_term", "issuer_short_term", "debt_instrument", "equity", "other"
]
CurrencyScope = Literal["local", "foreign", "unspecified"]
Outlook = Literal["estable", "positiva", "negativa", "en_desarrollo"]
RatingAction = Literal[
    "assigned", "affirmed", "upgraded", "downgraded", "withdrawn", "not_stated"
]
ValueKind = Literal["currency", "percent", "times"]
Scale = Literal["unidades", "miles", "millones", "miles_de_millones"]
Currency = Literal["ARS", "USD"]
PeriodType = Literal["fiscal_year", "interim", "ltm"]
FactorKind = Literal["rating_driver", "upgrade_trigger", "downgrade_trigger"]
Polarity = Literal["positive", "negative", "mixed"]

MetricId = Literal[METRIC_IDS]  # type: ignore[valid-type]
FactorCategory = Literal[tuple(FACTOR_CATEGORIES)]  # type: ignore[valid-type]

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Strict):
    """Dónde se apoya una afirmación. La cita se verifica contra la página."""

    page: int = Field(ge=1, description="Página del PDF (1 = primera).")
    quote: str = Field(
        min_length=3,
        max_length=400,
        description="Fragmento literal y contiguo de esa página (sin parafrasear).",
    )
    table: str | None = Field(default=None, description="Título de la tabla, si aplica.")
    row: str | None = Field(default=None, description="Rótulo de fila, si aplica.")
    column: str | None = Field(default=None, description="Encabezado de columna, si aplica.")


class ReportInfo(_Strict):
    issuer_name: str = Field(min_length=1, description="Razón social tal como figura.")
    agency: Agency
    report_date: str | None = Field(
        default=None, description="Fecha impresa en el informe, ISO YYYY-MM-DD."
    )
    report_type: str | None = Field(
        default=None,
        description="Tipo tal como figura: «Informe Integral», «Informe de Actualización», "
        "«Informe inicial completo», «Informe de revisión completo», etc.",
    )
    evidence: list[Evidence] = Field(min_length=1)

    @field_validator("report_date")
    @classmethod
    def _iso_date(cls, v: str | None) -> str | None:
        if v is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise ValueError("report_date debe ser YYYY-MM-DD")
        return v


class RatingObservation(_Strict):
    instrument: str = Field(
        min_length=1,
        description="Instrumento tal como figura («Emisor de Largo Plazo», «ON Clase 1», "
        "«Calificación de emisor en moneda local de largo plazo»).",
    )
    instrument_type: InstrumentType
    currency_scope: CurrencyScope = "unspecified"
    rating: str = Field(min_length=1, description="Nota tal como figura: «AA-(arg)», «AAA.ar».")
    outlook: Outlook | None = Field(
        default=None, description="Perspectiva vigente; null si no aplica (corto plazo)."
    )
    action: RatingAction = "not_stated"
    previous_rating: str | None = Field(
        default=None, description="Solo si ESTE informe la menciona explícitamente."
    )
    previous_outlook: Outlook | None = None
    evidence: list[Evidence] = Field(min_length=1)


class MetricObservation(_Strict):
    metric: MetricId
    label_original: str = Field(min_length=1, description="Rótulo de fila tal como figura.")
    value_raw: str = Field(min_length=1, description="Valor literal: «(5.904)», «11,06», «-1,7x».")
    kind: ValueKind
    currency: Currency | None = Field(
        default=None,
        description="Moneda de la tabla de origen (también para ratios de esa tabla).",
    )
    scale: Scale | None = Field(
        default=None, description="Escala de los montos; null para % y múltiplos."
    )
    currency_basis: str | None = Field(
        default=None,
        description="Base monetaria declarada: «moneda constante sep-2024», "
        "«moneda homogénea 30/06/2025», «nominal».",
    )
    period_end: str = Field(description="Mes de cierre del período, YYYY-MM.")
    period_months: int = Field(ge=1, le=12)
    period_type: PeriodType
    origin: Origin = "extracted"
    evidence: list[Evidence] = Field(min_length=1)

    @field_validator("period_end")
    @classmethod
    def _period(cls, v: str) -> str:
        if not _PERIOD_RE.match(v):
            raise ValueError("period_end debe ser YYYY-MM")
        return v

    @model_validator(mode="after")
    def _kind_consistency(self) -> "MetricObservation":
        if self.kind == "currency" and self.scale is None:
            raise ValueError("un monto (kind=currency) requiere scale")
        if self.kind != "currency" and self.scale is not None:
            raise ValueError("scale solo aplica a montos (kind=currency)")
        if self.period_type == "ltm" and self.period_months != 12:
            raise ValueError("un período ltm (año móvil) dura 12 meses")
        return self


class QualitativeFactor(_Strict):
    kind: FactorKind
    category: FactorCategory
    polarity: Polarity
    statement: str = Field(
        min_length=5, max_length=300, description="Síntesis breve y fiel del factor."
    )
    origin: Origin = "inferred"
    evidence: list[Evidence] = Field(min_length=1)

    @model_validator(mode="after")
    def _trigger_polarity(self) -> "QualitativeFactor":
        if self.kind == "upgrade_trigger" and self.polarity != "positive":
            raise ValueError("upgrade_trigger debe tener polarity=positive")
        if self.kind == "downgrade_trigger" and self.polarity != "negative":
            raise ValueError("downgrade_trigger debe tener polarity=negative")
        return self


class ReportExtraction(_Strict):
    """Ficha estructurada de un informe de calificación."""

    schema_version: Literal["0.2"] = SCHEMA_VERSION
    report: ReportInfo
    ratings: list[RatingObservation] = Field(default_factory=list)
    metrics: list[MetricObservation] = Field(default_factory=list)
    factors: list[QualitativeFactor] = Field(default_factory=list)
    comparability_notes: list[str] = Field(
        default_factory=list,
        description="Advertencias del propio informe sobre comparabilidad "
        "(reexpresión, moneda constante, cambio de cierre, ajustes de la agencia).",
    )


def llm_json_schema() -> dict:
    """JSON Schema of the full contract (used by baseline B1)."""

    return ReportExtraction.model_json_schema()
