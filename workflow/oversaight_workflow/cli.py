"""Command-line entry point for the OversAIght PDF workflows."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from oversaight_workflow.alerts import run_alerts
from oversaight_workflow.extraction import run_extraction
from oversaight_workflow.llm import JsonModel, default_model
from oversaight_workflow.pdf import extract_pdf_text
from oversaight_workflow.runner import run_parallel


def _write_output(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(value, "model_dump_json"):
        content = value.model_dump_json(indent=2)
    else:
        content = json.dumps(value, ensure_ascii=False, indent=2)
    path.write_text(f"{content}\n", encoding="utf-8")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oversaight-workflow",
        description=(
            "Ejecuta en paralelo extracción de EBITDA/ratings y detección "
            "determinística de cambios de rating desde un PDF."
        ),
    )
    parser.add_argument("pdf", type=Path, help="Ruta al informe PDF.")
    parser.add_argument(
        "--workflow",
        choices=("both", "extraction", "alerts"),
        default="both",
        help="Ejecutar ambos workflows o uno solo (default: both).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help=(
            "Directorio para guardar los JSON. En modo both, por defecto se "
            "crea <nombre-del-PDF>_oversaight junto al directorio actual."
        ),
    )
    parser.add_argument(
        "--model",
        default=None,
        help=(
            "Modelo; default: OPENAI_MODEL, gpt-5-mini en OpenAI "
            "u openai/gpt-5-mini en OpenRouter."
        ),
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    model: JsonModel | None = None,
) -> int:
    args = _build_parser().parse_args(argv)

    try:
        if args.workflow == "both":
            output = run_parallel(args.pdf, model or default_model_for(args.model))
            output_dir = args.output_dir or Path(
                f"{args.pdf.stem}_oversaight_outputs"
            )
            extraction_path = output_dir / "extraction.json"
            alerts_path = output_dir / "alert.json"
            _write_output(extraction_path, output.extraction)
            _write_output(alerts_path, output.alerts)
            print(
                json.dumps(
                    {
                        "extraction_output": str(extraction_path),
                        "alert_output": str(alerts_path),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        text = extract_pdf_text(args.pdf)
        llm = model or default_model_for(args.model)
        result = (
            run_extraction(text, llm)
            if args.workflow == "extraction"
            else run_alerts(text, llm)
        )

        if args.output_dir:
            output_name = (
                "extraction.json"
                if args.workflow == "extraction"
                else "alert.json"
            )
            output_path = args.output_dir / output_name
            _write_output(output_path, result)
            print(str(output_path))
        else:
            print(result.model_dump_json(indent=2))
        return 0
    except Exception as exc:
        print(f"Error en workflow: {exc}", file=sys.stderr)
        return 1


def default_model_for(model_name: str | None) -> JsonModel:
    if model_name is None:
        return default_model()
    from oversaight_workflow.llm import OpenAIJsonModel

    return OpenAIJsonModel(model=model_name)
