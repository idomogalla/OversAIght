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
from oversaight_agent.baselines.zero_shot import extract_zero_shot
from oversaight_agent.evaluation.dataset import load_manifest, select
from oversaight_agent.llm import ChatModel, UsageTracker
from oversaight_agent.parsing import parse_pdf
from oversaight_agent.pipeline import ingest
from oversaight_agent.prompts import AGENT_PROMPT_VERSION, ZERO_SHOT_PROMPT_VERSION
from oversaight_agent.schema import SCHEMA_VERSION
from oversaight_agent.store import Store

SYSTEMS = ("agent", "zero_shot", "deterministic")


def predict(
    system: str,
    *,
    corpus_dir: Path,
    manifest_path: Path,
    out_dir: Path,
    split: str = "all",
    model: ChatModel | None = None,
    mode: str = "supervised",
) -> Path:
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
        "schema_version": SCHEMA_VERSION,
        "prompt_version": {"agent": AGENT_PROMPT_VERSION, "zero_shot": ZERO_SHOT_PROMPT_VERSION,
                           "deterministic": None}[system],
        "split": split,
        "mode": mode if system == "agent" else None,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "documents": sorted(targets),
    }
    store = Store(out_dir / "history.sqlite") if system == "agent" else None
    if store is not None:
        store.conn.executescript("DELETE FROM alert; DELETE FROM factor_obs; DELETE FROM metric_obs; "
                                 "DELETE FROM rating_obs; DELETE FROM extraction_run; DELETE FROM report;")

    for row in rows:
        pdf = corpus_dir / row.file_name
        record: dict[str, Any] = {"doc_id": row.doc_id, "system": system}
        t0 = time.perf_counter()
        if system == "deterministic":
            doc = parse_pdf(pdf)
            ex = extract_deterministic(doc)
            record |= {"extraction": json.loads(ex.model_dump_json()), "usage": None}
        elif system == "zero_shot":
            doc = parse_pdf(pdf)
            tracker = UsageTracker(model.provider, model.model)
            res = extract_zero_shot(doc, model, tracker)
            record |= {"extraction": json.loads(res.extraction.model_dump_json()),
                       "usage": tracker.as_dict(), "salvage": res.salvage, "error": res.error,
                       "raw_output": res.raw}
        else:
            res = ingest(pdf, model=model, store=store, mode=mode, narrative=False, force=True)
            record |= {
                "extraction": json.loads(res.extraction.model_dump_json()) if res.extraction else None,
                "usage": res.usage, "status_counts": res.status_counts, "statuses": res.statuses,
                "issues": res.issues,
                "trace": res.trace, "agent_turns": res.agent_turns,
                "agent_finished": res.agent_finished, "error": res.error,
                "alerts": res.alerts, "latency_by_stage": res.latency_s,
            }
        record["latency_s"] = round(time.perf_counter() - t0, 3)
        record["scored"] = row.doc_id in targets
        (out_dir / "predictions" / f"{row.doc_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{system}] {row.doc_id}: {record['latency_s']}s"
              + (f" error={record.get('error')}" if record.get("error") else ""))

    meta["finished_at"] = datetime.now(timezone.utc).isoformat()
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_dir
