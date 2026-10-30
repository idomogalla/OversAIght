"""Run both independent report workflows concurrently."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from oversaight_workflow.alerts import run_alerts
from oversaight_workflow.extraction import run_extraction
from oversaight_workflow.llm import JsonModel, default_model
from oversaight_workflow.outputs import AlertOutput, ExtractionOutput
from oversaight_workflow.pdf import extract_pdf_text


@dataclass(frozen=True)
class ParallelWorkflowOutput:
    extraction: ExtractionOutput
    alerts: AlertOutput


def run_parallel_text(
    text: str,
    model: JsonModel | None = None,
) -> ParallelWorkflowOutput:
    """Execute extraction and alert workflows concurrently against the same text."""

    llm = model or default_model()
    with ThreadPoolExecutor(
        max_workers=2,
        thread_name_prefix="oversaight-workflow",
    ) as executor:
        extraction_future = executor.submit(run_extraction, text, llm)
        alerts_future = executor.submit(run_alerts, text, llm)
        return ParallelWorkflowOutput(
            extraction=extraction_future.result(),
            alerts=alerts_future.result(),
        )


def run_parallel(
    pdf_path: str | Path,
    model: JsonModel | None = None,
) -> ParallelWorkflowOutput:
    """Extract a searchable PDF once, then run both workflows concurrently."""

    text = extract_pdf_text(pdf_path)
    return run_parallel_text(text, model)
