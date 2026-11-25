"""Corre un sistema sobre el corpus y guarda predicciones + uso + latencia.

    runs/<nombre>/
        meta.json                 sistema, modelo, versiones de prompt/esquema, partición, parser
        predictions/<doc_id>.json extracción + tokens + latencia + traza + parser

Con el parser `docling`, los dos suman el `config_hash` de la ingesta. `score` verifica las citas con el
parser de `meta.json`.

Los informes se procesan en orden cronológico y, para el agente, sobre una
base histórica nueva por corrida: cada informe ve solo los anteriores, como
en operación. B1 y B2 no usan historial.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from oversaight_experimentos.baselines.deterministic import extract_deterministic
from oversaight_experimentos.baselines.zero_shot import extract_zero_shot, extract_zero_shot_pdf
from oversaight_experimentos.evaluation.dataset import load_manifest, select
from oversaight_experimentos.llm import ChatModel, UsageTracker, is_quota_exhausted
from oversaight_experimentos.parsing import available_backends, parse_pdf
from oversaight_experimentos.pipeline import ingest
from oversaight_experimentos.prompts import (
    AGENT_PROMPT_VERSION,
    ZERO_SHOT_PDF_PROMPT_VERSION,
    ZERO_SHOT_PROMPT_VERSION,
)
from oversaight_experimentos.schema import SCHEMA_VERSION
from oversaight_experimentos.store import Store

SYSTEMS = ("agent", "zero_shot", "zero_shot_pdf", "deterministic")
log = logging.getLogger(__name__)


class QuotaExhausted(RuntimeError):
    """Se agotó la cuota del proveedor: la corrida se corta y se retoma con resume."""


class ParserDistinto(RuntimeError):
    """Con resume, la carpeta tiene predicciones hechas con otro parser: se corta antes de gastar."""


def _config_hash_de(hashes: dict[str, str | None]) -> str | list[str] | None:
    """El `config_hash` de los informes de la corrida: uno solo, o la lista ordenada si hay varios."""
    distintos = sorted({h for h in hashes.values() if h})
    return distintos[0] if len(distintos) == 1 else (distintos or None)


def _comprobar_parser(predicciones: Path, efectivo: str | None) -> None:
    """Con resume, falla si alguna predicción no dice su parser (corridas viejas) o dice otro."""
    for p in sorted(predicciones.glob("*.json")):
        registro = json.loads(p.read_text(encoding="utf-8"))
        if "parser" not in registro or registro["parser"] != efectivo:
            encontrado = registro.get("parser", "sin registrar")
            raise ParserDistinto(
                f"{p.parent.parent.name} tiene predicciones con parser {encontrado} ({p.stem}) y esta "
                f"corrida usa {efectivo}. No se procesó nada. Corré sin --resume para empezar de cero, "
                f"con otro --run-name, o con el --parser de esa carpeta.")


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
    """`parser` llega a `parse_pdf(..., backend=parser)`; None deja que lo elija. zero_shot_pdf no parsea.

    Cada predicción y `meta.json` registran el parser efectivo (el pedido o, sin `parser`, el que elige
    `parse_pdf`) y, con `docling`, el `config_hash` de la ingesta. Con `resume`, si la carpeta tiene
    predicciones de otro parser, falla sin procesar nada (`ParserDistinto`).
    """
    if system not in SYSTEMS:
        raise ValueError(f"sistema desconocido: {system}")
    if system != "deterministic" and model is None:
        raise ValueError(f"{system} necesita un modelo")
    rows = load_manifest(manifest_path)
    # Todos los sistemas procesan TODO el corpus en orden cronológico: las
    # alertas de un informe dependen de la extracción del anterior. La partición
    # solo define qué se puntúa (`meta.documents`); score.py la aplica.
    targets = {r.doc_id for r in select(rows, split)}
    efectivo = None if system == "zero_shot_pdf" else (parser or available_backends()[0])
    predicciones = out_dir / "predictions"
    if resume:
        _comprobar_parser(predicciones, efectivo)
    predicciones.mkdir(parents=True, exist_ok=True)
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
        "parser": efectivo,
        "config_hash": None,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "documents": sorted(targets),
    }
    store = Store(out_dir / "history.sqlite") if system == "agent" else None
    # Con resume se conserva el historial: los informes ya hechos siguen siendo
    # el «anterior» de los que faltan.
    if store is not None and not resume:
        store.conn.executescript("DELETE FROM alert; DELETE FROM factor_obs; DELETE FROM metric_obs; "
                                 "DELETE FROM rating_obs; DELETE FROM extraction_run; DELETE FROM report;")

    hashes: dict[str, str | None] = {}  # config_hash por informe de esta corrida, también los salteados
    for row in rows:
        pdf = corpus_dir / row.file_name
        target = out_dir / "predictions" / f"{row.doc_id}.json"
        previo = json.loads(target.read_text(encoding="utf-8")) if resume and target.exists() else None
        if previo and not previo.get("error"):
            hashes[row.doc_id] = previo.get("config_hash")
            print(f"[{system}] {row.doc_id}: ya procesado, se saltea")
            continue
        record: dict[str, Any] = {"doc_id": row.doc_id, "system": system,
                                  "parser": efectivo, "config_hash": None}
        # Si el proceso muere sin traceback, la última línea «empieza» dice en qué informe.
        log.info("[%s] %s: empieza", system, row.doc_id)
        t0 = time.perf_counter()
        if system == "deterministic":
            try:  # un informe que falla queda registrado y la corrida sigue, como en los otros sistemas
                doc = parse_pdf(pdf, backend=efectivo)
                record["config_hash"] = doc.config_hash
                ex = extract_deterministic(doc)
                record |= {"extraction": json.loads(ex.model_dump_json()), "usage": None}
            except Exception as exc:
                log.exception("[%s] %s: falló", system, row.doc_id)
                record |= {"extraction": None, "usage": None, "error": f"{type(exc).__name__}: {exc}"}
        elif system == "zero_shot":
            doc = parse_pdf(pdf, backend=efectivo)
            record["config_hash"] = doc.config_hash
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
            res = ingest(pdf, model=model, store=store, mode=mode, narrative=False, force=True,
                         parser=efectivo)
            record |= {
                "extraction": json.loads(res.extraction.model_dump_json()) if res.extraction else None,
                "usage": res.usage, "status_counts": res.status_counts, "statuses": res.statuses,
                "issues": res.issues,
                "trace": res.trace, "agent_turns": res.agent_turns,
                "agent_finished": res.agent_finished, "error": res.error,
                "alerts": res.alerts, "latency_by_stage": res.latency_s,
                "config_hash": res.config_hash,
            }
        if is_quota_exhausted(record.get("error")):
            # No se guarda una predicción a medias: el informe se reintenta con resume.
            meta["config_hash"] = _config_hash_de(hashes)
            (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
            raise QuotaExhausted(f"cuota agotada en {row.doc_id}; retomar con --resume. "
                                 f"Detalle: {str(record['error'])[:300]}")
        record["latency_s"] = round(time.perf_counter() - t0, 3)
        record["scored"] = row.doc_id in targets
        hashes[row.doc_id] = record["config_hash"]
        (out_dir / "predictions" / f"{row.doc_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        mensaje = (f"[{system}] {row.doc_id}: {record['latency_s']}s"
                   + (f" error={record.get('error')}" if record.get("error") else ""))
        print(mensaje)
        log.log(logging.WARNING if record.get("error") else logging.INFO, mensaje)

    meta["config_hash"] = _config_hash_de(hashes)
    meta["finished_at"] = datetime.now(timezone.utc).isoformat()
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_dir
