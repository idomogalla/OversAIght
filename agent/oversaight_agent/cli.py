"""CLI: `oversaight <comando>` (o `python -m oversaight_agent <comando>`).

    ingest   procesa uno o más PDFs con el pipeline completo y guarda historial y alertas
    predict  corre un sistema (agent | zero_shot | zero_shot_pdf | deterministic) sobre el corpus
    score    compara corridas contra el ground truth y escribe el reporte
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Annotated, Iterator, Optional

import typer

ROOT = Path(__file__).resolve().parents[2]
# Las corridas pueden vivir fuera del repo (p. ej. una carpeta compartida de Drive):
# OVERSAIGHT_RUNS_DIR=<carpeta>. Sin la variable, quedan en runs/ (ignorado por git).
RUNS = Path(os.getenv("OVERSAIGHT_RUNS_DIR") or ROOT / "runs")
DEFAULTS = {
    "corpus": ROOT / "data/corpus/pdf",
    "manifest": ROOT / "data/corpus/manifest.csv",
    "gt": ROOT / "data/ground_truth/reports",
    "review_log": ROOT / "data/ground_truth/review_log.csv",
    "runs": RUNS,
    "db": RUNS / "oversaight.sqlite",
}


class Mode(str, Enum):
    calibration = "calibration"
    supervised = "supervised"
    autonomous = "autonomous"


class System(str, Enum):
    agent = "agent"
    zero_shot = "zero_shot"
    zero_shot_pdf = "zero_shot_pdf"
    deterministic = "deterministic"


def _model(provider: str | None, model: str | None, seed: int | None):
    from oversaight_agent.llm import OpenAICompatibleChatModel

    return OpenAICompatibleChatModel(provider=provider, model=model, seed=seed)


app = typer.Typer(
    name="oversaight",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode=None,
    pretty_exceptions_enable=False,
)


@contextmanager
def _errors() -> Iterator[None]:
    """Los errores de uso los muestra Typer. El resto queda en una línea, como antes."""
    try:
        yield
    except (typer.Exit, typer.TyperException):
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise typer.Exit(code=1) from None


@app.command()
def ingest(
    pdfs: Annotated[list[Path], typer.Argument(help="PDFs a procesar")],
    db: Annotated[Path, typer.Option(help="Base SQLite del historial")] = DEFAULTS["db"],
    out: Annotated[Path, typer.Option(help="Directorio de salida")] = RUNS / "ingest",
    mode: Annotated[Mode, typer.Option(help="Modo del router")] = Mode.supervised,
    no_narrative: Annotated[bool, typer.Option("--no-narrative", help="No redactar la justificación")] = False,
    force: Annotated[bool, typer.Option("--force", help="Reprocesar aunque el hash ya exista")] = False,
    provider: Annotated[Optional[str], typer.Option(help="openai | openrouter | gemini | ollama")] = None,
    model: Annotated[Optional[str], typer.Option(help="Id del modelo")] = None,
    seed: Annotated[Optional[int], typer.Option(help="Semilla del modelo (repeticiones de una misma corrida); con gemini solo numera la repetición")] = None,
) -> None:
    """Procesar PDFs con el pipeline completo."""
    with _errors():
        from oversaight_agent.pipeline import ingest as ingest_pdf
        from oversaight_agent.store import Store

        store = Store(db)
        chat = _model(provider, model, seed)
        for pdf in sorted(pdfs, key=lambda p: p.name):
            res = ingest_pdf(pdf, model=chat, store=store, mode=mode.value,
                             narrative=not no_narrative, force=force, output_dir=out)
            print(json.dumps(res.summary(), ensure_ascii=False, indent=2))
            for alert in res.alerts:
                print(f"  [{alert['severity']}] {alert['narrative'] or alert['title']}")


@app.command()
def predict(
    system: Annotated[System, typer.Option(help="Sistema a correr")],
    resume: Annotated[bool, typer.Option("--resume", help="Saltear informes ya procesados sin error (p. ej. tras agotar la cuota)")] = False,
    split: Annotated[str, typer.Option(help="dev | test | all")] = "test",
    run_name: Annotated[Optional[str], typer.Option("--run-name")] = None,
    corpus: Annotated[Path, typer.Option()] = DEFAULTS["corpus"],
    manifest: Annotated[Path, typer.Option()] = DEFAULTS["manifest"],
    runs: Annotated[Path, typer.Option()] = DEFAULTS["runs"],
    mode: Annotated[Mode, typer.Option(help="Modo del router; solo aplica al agente")] = Mode.supervised,
    provider: Annotated[Optional[str], typer.Option(help="openai | openrouter | gemini | ollama")] = None,
    model: Annotated[Optional[str], typer.Option(help="Id del modelo")] = None,
    seed: Annotated[Optional[int], typer.Option(help="Semilla del modelo (repeticiones de una misma corrida); con gemini solo numera la repetición")] = None,
) -> None:
    """Correr un sistema sobre el corpus."""
    with _errors():
        from oversaight_agent.evaluation.run import predict as predict_corpus

        chat = None if system is System.deterministic else _model(provider, model, seed)
        name = run_name or f"{system.value}" + (f"_{chat.model.replace('/', '-')}" if chat else "")
        out = predict_corpus(system.value, corpus_dir=corpus, manifest_path=manifest,
                             out_dir=runs / name, split=split, model=chat, mode=mode.value,
                             resume=resume)
        print(f"predicciones en {out}")


@app.command()
def score(
    runs_dirs: Annotated[list[Path], typer.Argument(help="Directorios de corridas a puntuar")],
    split: Annotated[str, typer.Option(help="dev | test | all")] = "test",
    gt: Annotated[Path, typer.Option()] = DEFAULTS["gt"],
    manifest: Annotated[Path, typer.Option()] = DEFAULTS["manifest"],
    corpus: Annotated[Path, typer.Option()] = DEFAULTS["corpus"],
    review_log: Annotated[Path, typer.Option("--review-log")] = DEFAULTS["review_log"],
    out: Annotated[Path, typer.Option()] = ROOT / "reports/evaluacion.md",
) -> None:
    """Puntuar corridas contra el ground truth."""
    with _errors():
        from oversaight_agent.evaluation.score import render_markdown, summarize_runs, write_report

        summary = summarize_runs(runs_dirs, gt_dir=gt, manifest_path=manifest,
                                 corpus_dir=corpus, split=split, review_log=review_log)
        write_report(summary, out)
        print(render_markdown(summary))
        print(f"reporte: {out} (+ .json)")


def main(argv: list[str] | None = None) -> int:
    try:
        app(args=argv)
    except SystemExit as exc:
        code = exc.code
        if code is None or code == 0:
            return 0
        return code if isinstance(code, int) else 1
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
