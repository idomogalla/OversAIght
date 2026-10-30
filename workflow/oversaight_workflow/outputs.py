"""Salidas que el workflow debe producir.

`ExtractionOutput` es el JSON que se le pide al modelo de extracción.
En esta primera versión solo pide EBITDA y ratings.

`AlertOutput` es la alerta que emite el workflow: un upgrade o un downgrade,
con el rating anterior, el nuevo y la cantidad de notches. Python cuenta
los notches; el modelo no decide si hay alerta.

Ejemplos: `workflow/examples/extraction.example.json` y
`workflow/examples/alert.example.json`.

No es el schema `Alert` de `lib/api-spec/openapi.yaml`: ese describe
la alerta que muestra la cola de revisión.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "0.1"

Direction = Literal["upgrade", "downgrade"]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ebitda(_Contract):
    name: str = Field(min_length=1, description="Nombre del EBITDA tal como figura.")
    value: str = Field(min_length=1, description="Valor tal como aparece.")
    unit: str = Field(min_length=1, description="Unidad de medida, por ejemplo miles.")
    currency: str = Field(min_length=1, description="Moneda, por ejemplo ARS.")
    period: str = Field(min_length=1, description="Período al que corresponde el valor.")
    duration_months: int = Field(ge=1, description="Duración de ese período, en meses.")


class Rating(_Contract):
    rating: str = Field(min_length=1)
    currency: str = Field(min_length=1, description="Moneda del rating.")
    description: str = Field(min_length=1, description="Descripción del rating.")


class ExtractionOutput(_Contract):
    """Ficha inicial: empresa, agencia, EBITDA y ratings."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    company: str = Field(min_length=1)
    agency: str = Field(min_length=1)
    metrics: list[Ebitda]
    ratings: list[Rating]


class RatingChange(_Contract):
    direction: Direction
    previous_rating: str = Field(min_length=1)
    new_rating: str = Field(min_length=1)
    notches: int = Field(ge=1, description="Cantidad de notches que varió el rating.")


class AlertOutput(_Contract):
    """Cambios de calificación. `changes` queda vacío si el rating no subió ni bajó."""

    schema_version: Literal["0.1"] = SCHEMA_VERSION
    changes: list[RatingChange]
