"""Baselines B1 y B1.5: el mismo modelo, un único prompt, sin herramientas.

B1.5 (`extract_zero_shot_pdf`) es B1 sin parser: el PDF va adjunto tal cual,
como haría alguien que le tira el informe a un LLM. Responde si el sistema le
gana a esa alternativa, no solo a un LLM con el mismo texto parseado.

B1:

Mismo documento, mismas reglas de extracción (`prompts.EXTRACTION_RULES`) y
mismo esquema de salida que el agente. Lo que NO tiene: tool calling,
validación con reintento, historial del emisor ni router.

Para no castigar a B1 por un único ítem mal formado, la salida se rescata
ítem por ítem: se conserva todo lo que valida contra el esquema y se cuenta
lo descartado (`salvage`).
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from oversaight_experimentos.llm import ChatModel, UsageTracker
from oversaight_experimentos.parsing import ParsedDocument
from oversaight_experimentos.prompts import (
    ZERO_SHOT_PDF_PROMPT_VERSION,
    ZERO_SHOT_PDF_USER,
    ZERO_SHOT_PROMPT_VERSION,
    ZERO_SHOT_SYSTEM,
    ZERO_SHOT_USER,
)
from oversaight_experimentos.schema import (
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    llm_json_schema,
)


@dataclass
class ZeroShotResult:
    extraction: ReportExtraction
    raw: str
    salvage: dict[str, Any] = field(default_factory=dict)
    prompt_version: str = ZERO_SHOT_PROMPT_VERSION
    error: str | None = None


_PLACEHOLDER = ReportInfo(issuer_name="No identificado", agency="Otra",
                          evidence=[Evidence(page=1, quote="(sin evidencia)")])


def salvage_extraction(raw: str) -> tuple[ReportExtraction, dict[str, Any]]:
    stats: dict[str, Any] = {"json_valid": True, "whole_valid": True, "dropped": {}}
    try:
        return ReportExtraction.model_validate_json(raw), stats
    except ValidationError:
        stats["whole_valid"] = False
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        stats["json_valid"] = False
        return ReportExtraction(report=_PLACEHOLDER), stats
    if not isinstance(data, dict):
        stats["json_valid"] = False
        return ReportExtraction(report=_PLACEHOLDER), stats

    try:
        report = ReportInfo.model_validate(data.get("report"))
    except ValidationError:
        report = _PLACEHOLDER
        stats["dropped"]["report"] = 1

    def keep(key: str, model):
        items, dropped = [], 0
        for item in data.get(key) or []:
            try:
                items.append(model.model_validate(item))
            except ValidationError:
                dropped += 1
        if dropped:
            stats["dropped"][key] = dropped
        return items

    notes = [n for n in data.get("comparability_notes") or [] if isinstance(n, str)]
    return ReportExtraction(
        report=report,
        ratings=keep("ratings", RatingObservation),
        metrics=keep("metrics", MetricObservation),
        factors=keep("factors", QualitativeFactor),
        comparability_notes=notes,
    ), stats


def extract_zero_shot(doc: ParsedDocument, model: ChatModel,
                      tracker: UsageTracker | None = None, max_tokens: int = 32000) -> ZeroShotResult:
    user = ZERO_SHOT_USER.format(
        schema=json.dumps(llm_json_schema(), ensure_ascii=False, separators=(",", ":")),
        file_name=doc.path.name,
        document=doc.text_with_markers(),
    )
    try:
        resp = model.chat([{"role": "system", "content": ZERO_SHOT_SYSTEM},
                           {"role": "user", "content": user}],
                          json_mode=True, max_tokens=max_tokens)
    except Exception as exc:  # noqa: BLE001
        return ZeroShotResult(ReportExtraction(report=_PLACEHOLDER), "", {}, error=str(exc))
    if tracker:
        tracker.record("zero_shot", resp)
    raw = resp.content or ""
    extraction, stats = salvage_extraction(raw)
    stats["finish_reason"] = resp.finish_reason
    return ZeroShotResult(extraction, raw, stats)


def pdf_content_part(provider: str, pdf: Path) -> dict[str, Any]:
    """PDF as a chat content part. Gemini's OpenAI-compatible endpoint rejects the
    standard `file` part and takes the PDF as a data URL in `image_url`."""

    data_url = "data:application/pdf;base64," + base64.b64encode(pdf.read_bytes()).decode()
    if provider == "gemini":
        return {"type": "image_url", "image_url": {"url": data_url}}
    if provider == "ollama":
        raise ValueError("B1.5 necesita un modelo que lea PDF; ollama no lo soporta.")
    return {"type": "file", "file": {"filename": pdf.name, "file_data": data_url}}


def extract_zero_shot_pdf(pdf: Path, model: ChatModel, tracker: UsageTracker | None = None,
                          max_tokens: int = 32000) -> ZeroShotResult:
    user = ZERO_SHOT_PDF_USER.format(
        schema=json.dumps(llm_json_schema(), ensure_ascii=False, separators=(",", ":")),
        file_name=pdf.name,
    )
    try:
        resp = model.chat([{"role": "system", "content": ZERO_SHOT_SYSTEM},
                           {"role": "user", "content": [pdf_content_part(model.provider, pdf),
                                                        {"type": "text", "text": user}]}],
                          json_mode=True, max_tokens=max_tokens)
    except Exception as exc:  # noqa: BLE001
        return ZeroShotResult(ReportExtraction(report=_PLACEHOLDER), "", {},
                              ZERO_SHOT_PDF_PROMPT_VERSION, error=str(exc))
    if tracker:
        tracker.record("zero_shot_pdf", resp)
    raw = resp.content or ""
    extraction, stats = salvage_extraction(raw)
    stats["finish_reason"] = resp.finish_reason
    return ZeroShotResult(extraction, raw, stats, ZERO_SHOT_PDF_PROMPT_VERSION)
