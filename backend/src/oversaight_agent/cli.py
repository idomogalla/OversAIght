"""CLI: `oversaight <comando>` (o `python -m oversaight_agent <comando>`).

    ingest   procesa uno o más PDFs con el pipeline completo y guarda historial y alertas
    predict  corre un sistema (agent | zero_shot | zero_shot_pdf | deterministic) sobre el corpus
    score    compara corridas contra el ground truth y escribe el reporte
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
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


def _model(args):
    from oversaight_agent.llm import OpenAICompatibleChatModel

    return OpenAICompatibleChatModel(provider=args.provider, model=args.model,
                                     seed=getattr(args, "seed", None))


def cmd_ingest(args) -> int:
    from oversaight_agent.pipeline import ingest
    from oversaight_agent.store import Store

    store = Store(args.db)
    model = _model(args)
    for pdf in sorted(args.pdfs, key=lambda p: p.name):
        res = ingest(pdf, model=model, store=store, mode=args.mode, narrative=not args.no_narrative,
                     force=args.force, output_dir=args.out)
        print(json.dumps(res.summary(), ensure_ascii=False, indent=2))
        for a in res.alerts:
            print(f"  [{a['severity']}] {a['narrative'] or a['title']}")
    return 0


def cmd_predict(args) -> int:
    from oversaight_agent.evaluation.run import predict

    model = None if args.system == "deterministic" else _model(args)
    name = args.run_name or f"{args.system}" + (f"_{model.model.replace('/', '-')}" if model else "")
    out = predict(args.system, corpus_dir=args.corpus, manifest_path=args.manifest,
                  out_dir=args.runs / name, split=args.split, model=model, mode=args.mode,
                  resume=args.resume)
    print(f"predicciones en {out}")
    return 0


def cmd_score(args) -> int:
    from oversaight_agent.evaluation.score import render_markdown, summarize_runs, write_report

    summary = summarize_runs(args.runs_dirs, gt_dir=args.gt, manifest_path=args.manifest,
                             corpus_dir=args.corpus, split=args.split, review_log=args.review_log)
    write_report(summary, args.out)
    print(render_markdown(summary))
    print(f"reporte: {args.out} (+ .json)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="oversaight")
    sub = p.add_subparsers(dest="command", required=True)

    def llm_args(sp):
        sp.add_argument("--provider", default=None, help="openai | openrouter | gemini | ollama")
        sp.add_argument("--model", default=None)
        sp.add_argument("--seed", type=int, default=None,
                        help="semilla del modelo (repeticiones de una misma corrida); "
                             "con gemini solo numera la repetición")

    sp = sub.add_parser("ingest", help="procesar PDFs con el pipeline completo")
    sp.add_argument("pdfs", nargs="+", type=Path)
    sp.add_argument("--db", type=Path, default=DEFAULTS["db"])
    sp.add_argument("--out", type=Path, default=RUNS / "ingest")
    sp.add_argument("--mode", choices=("calibration", "supervised", "autonomous"), default="supervised")
    sp.add_argument("--no-narrative", action="store_true")
    sp.add_argument("--force", action="store_true", help="reprocesar aunque el hash ya exista")
    llm_args(sp)
    sp.set_defaults(func=cmd_ingest)

    sp = sub.add_parser("predict", help="correr un sistema sobre el corpus")
    sp.add_argument("--system", choices=("agent", "zero_shot", "zero_shot_pdf", "deterministic"),
                    required=True)
    sp.add_argument("--resume", action="store_true",
                    help="saltear informes ya procesados sin error (p. ej. tras agotar la cuota)")
    sp.add_argument("--split", default="test", help="dev | test | all")
    sp.add_argument("--run-name", default=None)
    sp.add_argument("--corpus", type=Path, default=DEFAULTS["corpus"])
    sp.add_argument("--manifest", type=Path, default=DEFAULTS["manifest"])
    sp.add_argument("--runs", type=Path, default=DEFAULTS["runs"])
    sp.add_argument("--mode", choices=("calibration", "supervised", "autonomous"), default="supervised")
    llm_args(sp)
    sp.set_defaults(func=cmd_predict)

    sp = sub.add_parser("score", help="puntuar corridas contra el ground truth")
    sp.add_argument("runs_dirs", nargs="+", type=Path)
    sp.add_argument("--split", default="test")
    sp.add_argument("--gt", type=Path, default=DEFAULTS["gt"])
    sp.add_argument("--manifest", type=Path, default=DEFAULTS["manifest"])
    sp.add_argument("--corpus", type=Path, default=DEFAULTS["corpus"])
    sp.add_argument("--review-log", type=Path, default=DEFAULTS["review_log"])
    sp.add_argument("--out", type=Path, default=ROOT / "reports/evaluacion.md")
    sp.set_defaults(func=cmd_score)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
