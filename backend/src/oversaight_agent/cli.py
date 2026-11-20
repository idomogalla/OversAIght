"""CLI: `oversaight <comando>` (o `python -m oversaight_agent <comando>`).

    ingest   procesa uno o más PDFs con el pipeline completo y guarda historial y alertas
    parsear  convierte PDFs del catálogo con Docling (artifacts/ingesta/<doc_id>/)
    predict  corre un sistema (agent | zero_shot | zero_shot_pdf | deterministic) sobre el corpus
    score    compara corridas contra el ground truth y escribe el reporte
    eval-ingesta  evalúa la ingesta con Docling contra el ground truth (E1, reports/e1_ingesta.md)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from oversaight_agent.evaluation.dataset import rutas_evaluacion
from oversaight_agent.rutas import RAIZ, carpeta_corridas, carpeta_pdf

ROOT = RAIZ
# Las corridas pueden vivir fuera del repo (p. ej. una carpeta compartida de Drive):
# OVERSAIGHT_RUNS_DIR=<carpeta>. Sin la variable, quedan en runs/ (ignorado por git).
RUNS = carpeta_corridas()
DEFAULTS = {
    "corpus": carpeta_pdf(),
    "manifest": ROOT / "data/corpus/manifest.csv",
    **rutas_evaluacion(ROOT),
    "runs": RUNS,
    "db": RUNS / "oversaight.sqlite",
}
PARSERS = ("pdftotext", "docling")
log = logging.getLogger("oversaight_agent.cli")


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
                     force=args.force, output_dir=args.out, parser=args.parser)
        print(json.dumps(res.summary(), ensure_ascii=False, indent=2))
        for a in res.alerts:
            print(f"  [{a['severity']}] {a['narrative'] or a['title']}")
    return 0


def cmd_predict(args) -> int:
    from oversaight_agent import runlog

    with runlog.log_de_corrida("predict", args.runs) as log_path:
        _informar(f"Log de la corrida: {log_path}")
        try:
            return _predict(args)
        except BaseException:
            # Lo que corta la corrida (ParsingError, cuota, Ctrl+C) deja el traceback; el último
            # «empieza» del log dice en qué informe fue.
            log.exception("La corrida se cortó")
            raise


def _predict(args) -> int:
    from oversaight_agent.evaluation.run import predict

    model = None if args.system == "deterministic" else _model(args)
    name = args.run_name
    if not name:
        # «/» y «:» (p. ej. `proveedor/modelo:free`) no valen en un nombre de carpeta de Windows.
        name = f"{args.system}" + (f"_{model.model.replace('/', '-').replace(':', '-')}" if model else "")
        if args.parser and args.system != "zero_shot_pdf":
            name += f"_{args.parser}"
        # La semilla va siempre al final: backend/scripts/aggregate_repeats.py agrupa por `_s<n>$`.
        if args.seed is not None:
            name += f"_s{args.seed}"
    out = predict(args.system, corpus_dir=args.corpus, manifest_path=args.manifest,
                  out_dir=args.runs / name, split=args.split, model=model, mode=args.mode,
                  resume=args.resume, parser=args.parser)
    print(f"predicciones en {out}")
    return 0


def _informar(mensaje: str, nivel: int = logging.INFO) -> None:
    """Muestra el mensaje en consola (stderr desde WARNING) y lo deja en el log de la corrida."""
    print(mensaje, file=sys.stderr if nivel >= logging.WARNING else sys.stdout)
    log.log(nivel, mensaje)


def _mtime(path: Path) -> int | None:
    return path.stat().st_mtime_ns if path.exists() else None


def cmd_parsear(args) -> int:
    from oversaight_agent import ingesta, runlog
    from oversaight_agent.evaluation.dataset import load_manifest

    catalogo = {r.doc_id: r.file_name for r in load_manifest(DEFAULTS["manifest"])}
    if args.doc is not None and args.doc not in catalogo:
        raise ValueError(f"{args.doc} no está en el catálogo {DEFAULTS['manifest']}")
    artefactos = ingesta.CARPETA_ARTEFACTOS
    doc_ids = list(catalogo) if args.all else [args.doc]
    conteo = Counter()
    with runlog.log_de_corrida("ingesta") as log_path:
        _informar(f"Log de la corrida: {log_path}")
        _informar(f"Ingesta de {len(doc_ids)} documento(s){' con --force' if args.force else ''}")
        cortados = ingesta.interrumpidos(doc_ids, artefactos)
        if cortados:
            _informar(f"AVISO: {len(cortados)} documento(s) quedaron a medio convertir en una corrida "
                      f"anterior (el proceso se cortó sin traceback); se reprocesan: {', '.join(cortados)}",
                      nivel=logging.WARNING)
        for n, doc_id in enumerate(doc_ids, start=1):
            manifest_path = Path(artefactos) / doc_id / "manifest.json"
            antes, inicio = _mtime(manifest_path), datetime.now()
            carpeta = ingesta.ingestar(doc_id, catalogo[doc_id], args.force, carpeta_artefactos=artefactos)
            manifest = ingesta.leer_manifest(carpeta)
            reutilizado = _mtime(manifest_path) == antes
            error = (manifest["errores"][-1].strip().splitlines()[-1]
                     if manifest["estado"] != ingesta.OK else None)
            unidas = manifest.get("tablas_unidas") or 0   # None en un manifest con ERROR
            union_fallida = ingesta.UNION_FALLIDA in manifest["advertencias"]
            runlog.registrar("ingesta", inicio=inicio, error=error, doc_id=doc_id, estado=manifest["estado"],
                             reutilizado=reutilizado, ocr_aplicado=manifest["ocr_aplicado"],
                             segundos=manifest["segundos"], config_hash=manifest["config_hash"],
                             tablas=manifest.get("tablas"), tablas_unidas=manifest.get("tablas_unidas"),
                             advertencias=manifest["advertencias"], corrida=log_path.stem)
            estado = "REUTILIZADO" if reutilizado else manifest["estado"]
            conteo[estado] += 1
            conteo["OCR"] += bool(manifest["ocr_aplicado"])
            conteo["TABLAS_UNIDAS"] += unidas
            conteo["DOCS_CON_UNIDAS"] += unidas > 0
            conteo[ingesta.UNION_FALLIDA] += union_fallida
            detalle = f" - {error}" if error else ""
            ocr = " - OCR" if manifest["ocr_aplicado"] else ""
            tablas = f" - {unidas} tablas unidas" if unidas else ""
            fallida = f" - {ingesta.UNION_FALLIDA}" if union_fallida else ""
            # Un reutilizado tardó lo que tarda leer su manifest: los segundos son los de su conversión.
            segundos = f"{'convertido en ' if reutilizado else ''}{manifest['segundos']} s"
            _informar(f"[{n}/{len(doc_ids)}] {doc_id}: {estado} ({segundos}){ocr}{tablas}{fallida}{detalle}",
                      nivel=logging.WARNING if union_fallida else logging.INFO)
            if (error or union_fallida) and not reutilizado:
                log.error("Traceback de %s:\n%s", doc_id, "\n".join(manifest["errores"]))
        _informar(f"Listo: {conteo[ingesta.OK]} OK, {conteo['REUTILIZADO']} reutilizados, "
                  f"{conteo[ingesta.ERROR]} con error, {conteo['OCR']} con OCR, "
                  f"{conteo['TABLAS_UNIDAS']} tablas unidas en {conteo['DOCS_CON_UNIDAS']} documento(s), "
                  f"{conteo[ingesta.UNION_FALLIDA]} con la unión fallida. Log: {log_path}")
    # Un ERROR nunca se reutiliza (esta_al_dia exige OK): el conteo cubre todos los documentos con falla.
    return 1 if conteo[ingesta.ERROR] else 0


def cmd_score(args) -> int:
    from oversaight_agent.evaluation.score import render_markdown, summarize_runs, write_report

    summary = summarize_runs(args.runs_dirs, gt_dir=args.gt, manifest_path=args.manifest,
                             corpus_dir=args.corpus, split=args.split, review_log=args.review_log)
    write_report(summary, args.out)
    print(render_markdown(summary))
    print(f"reporte: {args.out} (+ .json)")
    return 0


def cmd_eval_ingesta(args) -> int:
    from oversaight_agent.evaluation.e1_ingesta import evaluar

    for nombre, path in evaluar(carpeta_gt=DEFAULTS["gt"], manifest=DEFAULTS["manifest"]).items():
        print(f"{nombre}: {path}")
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
    sp.add_argument("--parser", choices=PARSERS, default=None,
                    help="backend de parse_pdf (sin la opción, el que elige parse_pdf); docling no "
                         "convierte: lee artifacts/ingesta/, así que antes hay que correr "
                         "`oversaight parsear`")
    llm_args(sp)
    sp.set_defaults(func=cmd_ingest)

    sp = sub.add_parser("parsear", help="convertir PDFs del catálogo con Docling")
    cuales = sp.add_mutually_exclusive_group(required=True)
    cuales.add_argument("--all", action="store_true", help="todos los documentos del catálogo")
    cuales.add_argument("--doc", default=None, metavar="DOC_ID", help="un documento del catálogo")
    sp.add_argument("--force", action="store_true", help="reconvertir aunque el manifest esté al día")
    sp.set_defaults(func=cmd_parsear)

    sp = sub.add_parser("predict", help="correr un sistema sobre el corpus")
    sp.add_argument("--system", choices=("agent", "zero_shot", "zero_shot_pdf", "deterministic"),
                    required=True)
    sp.add_argument("--resume", action="store_true",
                    help="saltear informes ya procesados sin error (p. ej. tras agotar la cuota); "
                         "falla si la carpeta tiene predicciones de otro parser")
    sp.add_argument("--split", default="test", help="dev | test | all")
    sp.add_argument("--run-name", default=None)
    sp.add_argument("--corpus", type=Path, default=DEFAULTS["corpus"])
    sp.add_argument("--manifest", type=Path, default=DEFAULTS["manifest"])
    sp.add_argument("--runs", type=Path, default=DEFAULTS["runs"])
    sp.add_argument("--mode", choices=("calibration", "supervised", "autonomous"), default="supervised")
    sp.add_argument("--parser", choices=PARSERS, default=None,
                    help="backend de parse_pdf (sin la opción, el que elige parse_pdf). docling no "
                         "convierte: lee artifacts/ingesta/, así que antes hay que correr "
                         "`oversaight parsear`; con --system deterministic es B2b y, sin --run-name, la "
                         "carpeta es deterministic_docling. El parser efectivo queda en meta.json y en cada "
                         "predicción, y score verifica las citas con ese parser. zero_shot_pdf no parsea")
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

    sp = sub.add_parser("eval-ingesta", help="evaluar la ingesta con Docling contra el ground truth (E1)")
    sp.set_defaults(func=cmd_eval_ingesta)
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
