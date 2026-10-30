"""Zero-shot identification plus deterministic rating-change calculation."""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ConfigDict, Field

from oversaight_workflow.llm import JsonModel
from oversaight_workflow.outputs import AlertOutput, RatingChange

_ARGENTINA_LONG_TERM_NOTCHES = (
    "AAA",
    "AA+",
    "AA",
    "AA-",
    "A+",
    "A",
    "A-",
    "BBB+",
    "BBB",
    "BBB-",
    "BB+",
    "BB",
    "BB-",
    "B+",
    "B",
    "B-",
    "CCC+",
    "CCC",
    "CCC-",
    "CC",
    "C",
    "D",
)


class _RatingTransitionCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    previous_rating: str = Field(min_length=1)
    new_rating: str = Field(min_length=1)


class _RatingTransitionCandidates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: list[_RatingTransitionCandidate]


class UnsupportedRatingScaleError(ValueError):
    """Raised instead of guessing a notch count on an unknown scale."""


SYSTEM_PROMPT = """\
Identifica cambios explícitos de calificación crediticia dentro de este informe. \
Devuelve un candidato solo cuando el mismo informe indique claramente rating \
anterior y rating nuevo. No infieras el rating anterior desde otros informes.

Excluye perspectivas, confirmaciones sin cambio, retiros de calificación, \
calificaciones preliminares sin rating anterior y ratings de bonos verdes o de \
uso de fondos que el informe diga que no son una calificación de riesgo \
crediticio. No determines dirección ni cantidad de notches: eso lo calcula \
Python con una escala configurada.

Devuelve solo JSON con esta forma exacta: \
{"changes":[{"previous_rating":"...","new_rating":"..."}]}. \
Usa changes vacío si no hay una transición explícita. No agregues campos ni \
markdown.
"""


def _argentina_rating_index(rating: str) -> int:
    compact = re.sub(r"\s+", "", rating).upper()
    if not compact.endswith("(ARG)"):
        raise UnsupportedRatingScaleError(
            f"No se puede contar notches sin escala nacional explícita '(arg)': "
            f"{rating!r}."
        )
    category = compact[: -len("(ARG)")]
    try:
        return _ARGENTINA_LONG_TERM_NOTCHES.index(category)
    except ValueError as exc:
        raise UnsupportedRatingScaleError(
            f"Rating fuera de la escala argentina de largo plazo configurada: "
            f"{rating!r}."
        ) from exc


def calculate_alerts(
    candidates: list[tuple[str, str]],
) -> AlertOutput:
    """Calculate direction and notch distance without asking the model to decide."""

    changes: list[RatingChange] = []
    seen: set[tuple[str, str]] = set()

    for previous_rating, new_rating in candidates:
        pair = (previous_rating.strip(), new_rating.strip())
        if pair in seen:
            continue
        seen.add(pair)

        previous_index = _argentina_rating_index(previous_rating)
        new_index = _argentina_rating_index(new_rating)
        if previous_index == new_index:
            continue

        changes.append(
            RatingChange(
                direction="upgrade" if new_index < previous_index else "downgrade",
                previous_rating=previous_rating,
                new_rating=new_rating,
                notches=abs(new_index - previous_index),
            )
        )

    return AlertOutput(changes=changes)


def run_alerts(text: str, model: JsonModel) -> AlertOutput:
    """Identify explicit rating transitions and calculate their alert direction."""

    schema = json.dumps(
        _RatingTransitionCandidates.model_json_schema(),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    user_prompt = (
        "Esquema de candidatos requerido:\n"
        f"{schema}\n\n"
        "Texto del informe, con páginas marcadas:\n"
        "<documento>\n"
        f"{text}\n"
        "</documento>"
    )
    raw_json = model.complete_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
    )
    candidates = _RatingTransitionCandidates.model_validate_json(raw_json)
    return calculate_alerts(
        [
            (candidate.previous_rating, candidate.new_rating)
            for candidate in candidates.changes
        ]
    )
