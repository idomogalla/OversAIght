"""Justificación de alertas: plantilla determinística + redacción LLM opcional.

La redacción del LLM se acepta solo si pasa un control de grounding: toda
cifra del texto debe figurar en el JSON de la alerta y toda página citada
debe estar en su evidencia. Si falla, queda la plantilla.
"""

from __future__ import annotations

import json
import re

from oversaight_experimentos.alerts import Alert
from oversaight_experimentos.llm import ChatModel, UsageTracker
from oversaight_experimentos.prompts import NARRATIVE_SYSTEM


def template_narrative(alert: Alert) -> str:
    pages = sorted({e["page"] for e in alert.evidence if e.get("report_date") == alert.evidence[0].get("report_date")}) if alert.evidence else []
    cite = f" [p. {', '.join(map(str, pages))}]" if pages else ""
    flag = " Incluye datos pendientes de revisión humana." if alert.unvalidated else ""
    return f"{alert.title}.{cite}{flag}"


_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def grounded(text: str, alert: Alert) -> bool:
    payload = json.dumps(alert.as_dict(), ensure_ascii=False)
    haystack = payload.replace(".", "").replace(",", "")
    for n in _NUM.findall(text):
        if n.replace(".", "").replace(",", "") not in haystack:
            return False
    pages = {str(e["page"]) for e in alert.evidence}
    for cited in re.findall(r"\[p\.\s*([\d,\s]+)\]", text):
        if not set(re.findall(r"\d+", cited)) <= pages:
            return False
    return True


def write_narratives(alerts: list[Alert], model: ChatModel | None = None,
                     tracker: UsageTracker | None = None) -> None:
    for alert in alerts:
        alert.narrative = template_narrative(alert)
        if model is None or alert.severity == "info":
            continue
        try:
            resp = model.chat(
                [{"role": "system", "content": NARRATIVE_SYSTEM},
                 {"role": "user", "content": json.dumps(alert.as_dict(), ensure_ascii=False)}],
                max_tokens=2000,
            )
        except Exception:  # noqa: BLE001 - template stays
            continue
        if tracker:
            tracker.record("narrative", resp)
        text = (resp.content or "").strip()
        if text and grounded(text, alert):
            alert.narrative = text
