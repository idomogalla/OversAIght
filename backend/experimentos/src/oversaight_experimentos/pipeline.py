"""Orquestador del pipeline (secciones 4-5 del documento de arquitectura).

    registro (hash) → parseo → agente de extracción (tool calling + validación)
    → router (aprobar / revisar / bloquear) → persistencia → historial
    → alertas determinísticas → justificación con grounding

Es código Python lineal: la autonomía está acotada al paso de extracción.
Reingestar el mismo PDF (mismo hash) no lo reprocesa salvo `force=True`.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from oversaight_experimentos.agent import AgentConfig, ExtractionAgent
from oversaight_experimentos.alerts import AlertConfig, evaluate_alerts
from oversaight_experimentos.llm import ChatModel, UsageTracker
from oversaight_experimentos.narrative import write_narratives
from oversaight_experimentos.parsing import parse_pdf, sha256_file
from oversaight_experimentos.router import Mode, route_extraction, status_counts
from oversaight_experimentos.schema import ReportExtraction
from oversaight_experimentos.store import Store, issuer_key_for


@dataclass
class PipelineResult:
    file_name: str
    report_id: str | None
    duplicate: bool = False
    extraction: ReportExtraction | None = None
    issues: list[str] = field(default_factory=list)
    status_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    statuses: dict[str, list[str]] = field(default_factory=dict)
    alerts: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    latency_s: dict[str, float] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)
    agent_turns: int = 0
    agent_finished: bool = False
    error: str | None = None
    parser: str | None = None  # backend de parse_pdf; None si no se parseó (duplicado)
    config_hash: str | None = None  # el de la ingesta, con el parser docling

    def summary(self) -> dict[str, Any]:
        return {
            "file_name": self.file_name, "report_id": self.report_id,
            "duplicate": self.duplicate, "error": self.error,
            "parser": self.parser, "config_hash": self.config_hash,
            "agent_turns": self.agent_turns, "agent_finished": self.agent_finished,
            "status_counts": self.status_counts,
            "n_issues": len(self.issues),
            "alerts": [{"type": a["type"], "severity": a["severity"], "title": a["title"]}
                       for a in self.alerts],
            "latency_s": self.latency_s,
            "usage_total": self.usage.get("total"),
        }


def ingest(
    pdf_path: str | Path,
    *,
    model: ChatModel,
    store: Store,
    mode: Mode = "supervised",
    narrative: bool = True,
    agent_config: AgentConfig | None = None,
    alert_config: AlertConfig | None = None,
    force: bool = False,
    output_dir: str | Path | None = None,
    parser: str | None = None,
) -> PipelineResult:
    """`parser` llega a `parse_pdf(..., backend=parser)`; None deja que lo elija."""
    path = Path(pdf_path)
    timings: dict[str, float] = {}
    t_all = time.perf_counter()

    sha = sha256_file(path)
    existing = store.find_by_hash(sha)
    if existing and not force:
        return PipelineResult(path.name, existing.id, duplicate=True,
                              alerts=store.alerts(existing.id))

    t = time.perf_counter()
    doc = parse_pdf(path, backend=parser)
    timings["parse"] = time.perf_counter() - t

    tracker = UsageTracker(model.provider, model.model)
    t = time.perf_counter()
    agent = ExtractionAgent(model, store, agent_config)
    result = agent.run(doc, tracker)
    timings["extraction"] = time.perf_counter() - t

    out = PipelineResult(path.name, None, trace=result.trace, agent_turns=result.turns,
                         agent_finished=result.finished, error=result.error,
                         parser=doc.backend, config_hash=doc.config_hash)
    if result.extraction is None:
        timings["total"] = time.perf_counter() - t_all
        out.latency_s = {k: round(v, 3) for k, v in timings.items()}
        out.usage = tracker.as_dict()
        return out

    t = time.perf_counter()
    statuses, item_issues = route_extraction(result.extraction, result.issues, mode)
    report_id, _ = store.save(
        sha256=sha, file_name=path.name, extraction=result.extraction, statuses=statuses,
        issues_by_item=item_issues, system="agent", model=model.model,
        prompt_version=result.prompt_version, usage=tracker.as_dict(),
        run_issues=[i.as_text() for i in result.issues],
    )
    timings["validate_persist"] = time.perf_counter() - t

    t = time.perf_counter()
    alerts = evaluate_alerts(store, report_id, alert_config)
    write_narratives(alerts, model if narrative else None, tracker)
    alert_dicts = [a.as_dict() for a in alerts]
    issuer_key = issuer_key_for(path.name, result.extraction.report.issuer_name)
    store.save_alerts(report_id, issuer_key, alert_dicts)
    timings["alerts"] = time.perf_counter() - t
    timings["total"] = time.perf_counter() - t_all

    out.report_id = report_id
    out.extraction = result.extraction
    out.issues = [i.as_text() for i in result.issues]
    out.status_counts = status_counts(statuses)
    out.statuses = {k: list(v) for k, v in statuses.items()}
    out.alerts = alert_dicts
    out.usage = tracker.as_dict()
    out.latency_s = {k: round(v, 3) for k, v in timings.items()}

    if output_dir:
        write_outputs(out, Path(output_dir))
    return out


def write_outputs(result: PipelineResult, output_dir: Path) -> Path:
    target = output_dir / Path(result.file_name).stem
    target.mkdir(parents=True, exist_ok=True)
    if result.extraction is not None:
        (target / "extraction.json").write_text(result.extraction.model_dump_json(indent=2),
                                               encoding="utf-8")
    (target / "alerts.json").write_text(json.dumps(result.alerts, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
    (target / "run.json").write_text(json.dumps(
        {**result.summary(), "issues": result.issues, "trace": result.trace, "usage": result.usage},
        ensure_ascii=False, indent=2), encoding="utf-8")
    return target
