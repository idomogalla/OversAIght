"""Corre un sistema sobre el corpus y guarda predicciones + uso + latencia.

    runs/<nombre>/
        meta.json                 sistema, modelo, versiones de prompt/esquema, partición
        predictions/<doc_id>.json extracción + tokens + latencia + traza

Los informes se procesan en orden cronológico y, para el agente, sobre una
base histórica nueva por corrida: cada informe ve solo los anteriores, como
en operación. B1 y B2 no usan historial.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from oversaight_agent.baselines.deterministic import extract_deterministic
from oversaight_agent.baselines.zero_shot import extract_zero_shot, extract_zero_shot_pdf
from oversaight_agent.evaluation.dataset import load_manifest, select
from oversaight_agent.llm import ChatModel, UsageTracker, is_quota_exhausted
from oversaight_agent.parsing import parse_pdf
from oversaight_agent.pipeline import ingest
from oversaight_agent.prompts import (
    AGENT_PROMPT_VERSION,
    ZERO_SHOT_PDF_PROMPT_VERSION,
    ZERO_SHOT_PROMPT_VERSION,
)
from oversaight_agent.schema import SCHEMA_VERSION
from oversaight_agent.store import Store

SYSTEMS = ("agent", "zero_shot", "zero_shot_pdf", "deterministic")


class QuotaExhausted(RuntimeError):
    """Se agotó la cuota del proveedor: la corrida se corta y se retoma con resume."""


def predict(
    system: str,
    *,
    corpus_dir: Path,
    manifest_path: Path,
    out_dir: Path,
    split: str = "all",
    model: ChatModel | None = None,
    mode: str = "supervised",
    resume: bool = False,
    parser: str | None = None,
) -> Path:
    """`parser` llega a `parse_pdf(..., backend=parser)`; None deja que lo elija. zero_shot_pdf no parsea."""
    if system not in SYSTEMS:
        raise ValueError(f"sistema desconocido: {system}")
    if system != "deterministic" and model is None:
        raise ValueError(f"{system} necesita un modelo")
    rows = load_manifest(manifest_path)
    # Todos los sistemas procesan TODO el corpus en orden cronológico: las
    # alertas de un informe dependen de la extracción del anterior. La partición
    # solo define qué se puntúa (`meta.documents`); score.py la aplica.
    targets = {r.doc_id for r in select(rows, split)}
    (out_dir / "predictions").mkdir(parents=True, exist_ok=True)
    meta = {
        "system": system,
        "provider": getattr(model, "provider", None),
        "model": getattr(model, "model", None),
        "seed": getattr(model, "seed", None),
        "schema_version": SCHEMA_VERSION,
        "prompt_version": {"agent": AGENT_PROMPT_VERSION, "zero_shot": ZERO_SHOT_PROMPT_VERSION,
                           "zero_shot_pdf": ZERO_SHOT_PDF_PROMPT_VERSION,
                           "deterministic": None}[system],
        "split": split,
        "mode": mode if system == "agent" else None,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "documents": sorted(targets),
    }
    store = Store(out_dir / "history.sqlite") if system == "agent" else None
    # Con resume se conserva el historial: los informes ya hechos siguen siendo
    # el «anterior» de los que faltan.
    if store is not None and not resume:
        store.conn.executescript("DELETE FROM alert; DELETE FROM factor_obs; DELETE FROM metric_obs; "
                                 "DELETE FROM rating_obs; DELETE FROM extraction_run; DELETE FROM report;")

    for row in rows:
        pdf = corpus_dir / row.file_name
        target = out_dir / "predictions" / f"{row.doc_id}.json"
        if resume and target.exists() and not json.loads(target.read_text(encoding="utf-8")).get("error"):
            print(f"[{system}] {row.doc_id}: ya procesado, se saltea")
            continue
        record: dict[str, Any] = {"doc_id": row.doc_id, "system": system}
        t0 = time.perf_counter()
        if system == "deterministic":
            try:  # un informe que falla queda registrado y la corrida sigue, como en los otros sistemas
                ex = extract_deterministic(parse_pdf(pdf, backend=parser))
                record |= {"extraction": json.loads(ex.model_dump_json()), "usage": None}
            except Exception as exc:
                record |= {"extraction": None, "usage": None, "error": f"{type(exc).__name__}: {exc}"}
        elif system == "zero_shot":
            doc = parse_pdf(pdf, backend=parser)
            tracker = UsageTracker(model.provider, model.model)
            res = extract_zero_shot(doc, model, tracker)
            record |= {"extraction": json.loads(res.extraction.model_dump_json()),
                       "usage": tracker.as_dict(), "salvage": res.salvage, "error": res.error,
                       "raw_output": res.raw}
        elif system == "zero_shot_pdf":
            tracker = UsageTracker(model.provider, model.model)
            res = extract_zero_shot_pdf(pdf, model, tracker)
            record |= {"extraction": json.loads(res.extraction.model_dump_json()),
                       "usage": tracker.as_dict(), "salvage": res.salvage, "error": res.error,
                       "raw_output": res.raw}
        else:
            res = ingest(pdf, model=model, store=store, mode=mode, narrative=False, force=True, parser=parser)
            record |= {
                "extraction": json.loads(res.extraction.model_dump_json()) if res.extraction else None,
                "usage": res.usage, "status_counts": res.status_counts, "statuses": res.statuses,
                "issues": res.issues,
                "trace": res.trace, "agent_turns": res.agent_turns,
                "agent_finished": res.agent_finished, "error": res.error,
                "alerts": res.alerts, "latency_by_stage": res.latency_s,
            }
        if is_quota_exhausted(record.get("error")):
            # No se guarda una predicción a medias: el informe se reintenta con resume.
            (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
            raise QuotaExhausted(f"cuota agotada en {row.doc_id}; retomar con --resume. "
                                 f"Detalle: {str(record['error'])[:300]}")
        record["latency_s"] = round(time.perf_counter() - t0, 3)
        record["scored"] = row.doc_id in targets
        (out_dir / "predictions" / f"{row.doc_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{system}] {row.doc_id}: {record['latency_s']}s"
              + (f" error={record.get('error')}" if record.get("error") else ""))

    meta["finished_at"] = datetime.now(timezone.utc).isoformat()
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_dir
