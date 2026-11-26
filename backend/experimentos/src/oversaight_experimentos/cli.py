"""CLI: `oversaight-exp <comando>` (o `python -m oversaight_experimentos <comando>`).

    ingest   procesa uno o más PDFs con el pipeline completo y guarda historial y alertas
    parsear  convierte PDFs del catálogo con Docling (artifacts/experimentos/ingesta/<doc_id>/)
    predict  corre un sistema (agent | zero_shot | zero_shot_pdf | deterministic) sobre el corpus
    score    compara corridas contra el ground truth y escribe el reporte
    eval-ingesta  evalúa la ingesta con Docling contra el ground truth (E1, reports/e1_ingesta.md)
"""

from __future__ import annotations

import json
import logging
import sys
from collections import Counter
from datetime import datetime
from enum import Enum, StrEnum
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated

import typer

from oversaight_experimentos.evaluation.dataset import rutas_evaluacion
from oversaight_experimentos.rutas import RAIZ, carpeta_corridas, carpeta_pdf

ROOT = RAIZ
# Las corridas pueden vivir fuera del repo (p. ej. una carpeta compartida de Drive):
# OVERSAIGHT_RUNS_DIR=<carpeta>. Sin la variable, quedan en runs/ (ignorado por git).
RUNS = carpeta_corridas()
DEFAULTS = {
    "corpus": carpeta_pdf(),
    "manifest": ROOT / "data/experimentos/corpus/manifest.csv",
    **rutas_evaluacion(ROOT),
    "runs": RUNS,
    "db": RUNS / "oversaight.sqlite",
}
PARSERS = ("pdftotext", "docling")
log = logging.getLogger("oversaight_experimentos.cli")


class Modo(StrEnum):
    calibration = "calibration"
    supervised = "supervised"
    autonomous = "autonomous"


class Sistema(StrEnum):
    agent = "agent"
    zero_shot = "zero_shot"
    zero_shot_pdf = "zero_shot_pdf"
    deterministic = "deterministic"


class Parser(StrEnum):
    pdftotext = "pdftotext"
    docling = "docling"


def _texto(valor):
    return valor.value if isinstance(valor, Enum) else valor


def _model(args):
    from oversaight_experimentos.llm import OpenAICompatibleChatModel

    return OpenAICompatibleChatModel(provider=args.provider, model=args.model,
                                     seed=getattr(args, "seed", None))


def cmd_ingest(args) -> int:
    from oversaight_experimentos.pipeline import ingest
    from oversaight_experimentos.store import Store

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
    from oversaight_experimentos import runlog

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
    from oversaight_experimentos.evaluation.run import predict

    model = None if args.system == "deterministic" else _model(args)
    name = args.run_name
    if not name:
        # «/» y «:» (p. ej. `proveedor/modelo:free`) no valen en un nombre de carpeta de Windows.
        name = f"{args.system}" + (f"_{model.model.replace('/', '-').replace(':', '-')}" if model else "")
        if args.parser and args.system != "zero_shot_pdf":
            name += f"_{args.parser}"
        # La semilla va siempre al final: backend/experimentos/scripts/aggregate_repeats.py agrupa por
        # `_s<n>$`.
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
    from oversaight_experimentos import ingesta, runlog
    from oversaight_experimentos.evaluation.dataset import load_manifest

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
    from oversaight_experimentos.evaluation.score import render_markdown, summarize_runs, write_report

    summary = summarize_runs(args.runs_dirs, gt_dir=args.gt, manifest_path=args.manifest,
                             corpus_dir=args.corpus, split=args.split, review_log=args.review_log)
    write_report(summary, args.out)
    print(render_markdown(summary))
    print(f"reporte: {args.out} (+ .json)")
    return 0


def cmd_eval_ingesta(args) -> int:
    from oversaight_experimentos.evaluation.e1_ingesta import evaluar

    for nombre, path in evaluar(carpeta_gt=DEFAULTS["gt"], manifest=DEFAULTS["manifest"]).items():
        print(f"{nombre}: {path}")
    return 0


app = typer.Typer(
    name="oversaight-exp",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode=None,
    pretty_exceptions_enable=False,
)

_AYUDA_MODELO = "openai | openrouter | gemini | ollama"
_AYUDA_SEMILLA = (
    "semilla del modelo (repeticiones de una misma corrida); con gemini solo numera la repetición"
)
_AYUDA_PARSER_INGEST = (
    "backend de parse_pdf (sin la opción, el que elige parse_pdf); docling no convierte: lee "
    "artifacts/experimentos/ingesta/, así que antes hay que correr `oversaight-exp parsear`"
)
_AYUDA_PARSER_PREDICT = (
    "backend de parse_pdf (sin la opción, el que elige parse_pdf). docling no convierte: lee "
    "artifacts/experimentos/ingesta/, así que antes hay que correr `oversaight-exp parsear`; "
    "con --system deterministic es "
    "B2b y, sin --run-name, la carpeta es deterministic_docling. El parser efectivo queda en meta.json y "
    "en cada predicción, y score verifica las citas con ese parser. zero_shot_pdf no parsea"
)


def _ejecutar(funcion, **campos) -> None:
    codigo = funcion(SimpleNamespace(**{clave: _texto(valor) for clave, valor in campos.items()}))
    if codigo:
        raise typer.Exit(code=codigo)


def _exclusivo(todos: bool, doc: str | None) -> None:
    if todos == (doc is not None):
        raise typer.BadParameter("indicá exactamente una de --all o --doc")


@app.command()
def ingest(
    pdfs: Annotated[list[Path], typer.Argument(help="PDFs a procesar")],
    db: Annotated[Path, typer.Option(help="Base SQLite del historial")] = DEFAULTS["db"],
    out: Annotated[Path, typer.Option(help="Directorio de salida")] = RUNS / "ingest",
    mode: Annotated[Modo, typer.Option(help="Modo del router")] = Modo.supervised,
    no_narrative: Annotated[bool, typer.Option("--no-narrative", help="No redactar la justificación")] = (
        False
    ),
    force: Annotated[bool, typer.Option("--force", help="Reprocesar aunque el hash ya exista")] = False,
    parser: Annotated[Parser | None, typer.Option(help=_AYUDA_PARSER_INGEST)] = None,
    provider: Annotated[str | None, typer.Option(help=_AYUDA_MODELO)] = None,
    model: Annotated[str | None, typer.Option(help="Id del modelo")] = None,
    seed: Annotated[int | None, typer.Option(help=_AYUDA_SEMILLA)] = None,
) -> None:
    """Procesar PDFs con el pipeline completo."""
    _ejecutar(cmd_ingest, pdfs=pdfs, db=db, out=out, mode=mode, no_narrative=no_narrative, force=force,
              parser=parser, provider=provider, model=model, seed=seed)


@app.command()
def parsear(
    all_: Annotated[bool, typer.Option("--all", help="Todos los documentos del catálogo")] = False,
    doc: Annotated[
        str | None, typer.Option("--doc", metavar="DOC_ID", help="Un documento del catálogo")
    ] = None,
    force: Annotated[
        bool, typer.Option("--force", help="Reconvertir aunque el manifest esté al día")
    ] = False,
) -> None:
    """Convertir PDFs del catálogo con Docling."""
    _exclusivo(all_, doc)
    _ejecutar(cmd_parsear, all=all_, doc=doc, force=force)


@app.command()
def predict(
    system: Annotated[Sistema, typer.Option(help="Sistema a correr")],
    resume: Annotated[bool, typer.Option("--resume", help="Saltear informes ya procesados sin error")] = (
        False
    ),
    split: Annotated[str, typer.Option(help="dev | test | all")] = "test",
    run_name: Annotated[str | None, typer.Option("--run-name")] = None,
    corpus: Annotated[Path, typer.Option()] = DEFAULTS["corpus"],
    manifest: Annotated[Path, typer.Option()] = DEFAULTS["manifest"],
    runs: Annotated[Path, typer.Option()] = DEFAULTS["runs"],
    mode: Annotated[Modo, typer.Option(help="Modo del router; solo aplica al agente")] = Modo.supervised,
    parser: Annotated[Parser | None, typer.Option(help=_AYUDA_PARSER_PREDICT)] = None,
    provider: Annotated[str | None, typer.Option(help=_AYUDA_MODELO)] = None,
    model: Annotated[str | None, typer.Option(help="Id del modelo")] = None,
    seed: Annotated[int | None, typer.Option(help=_AYUDA_SEMILLA)] = None,
) -> None:
    """Correr un sistema sobre el corpus."""
    _ejecutar(
        cmd_predict, system=system, resume=resume, split=split, run_name=run_name, corpus=corpus,
        manifest=manifest, runs=runs, mode=mode, parser=parser, provider=provider, model=model, seed=seed,
    )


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
    _ejecutar(cmd_score, runs_dirs=runs_dirs, split=split, gt=gt, manifest=manifest, corpus=corpus,
              review_log=review_log, out=out)


@app.command("eval-ingesta")
def eval_ingesta() -> None:
    """Evaluar la ingesta con Docling contra el ground truth (E1)."""
    _ejecutar(cmd_eval_ingesta)


def analizar(argv: list[str] | None = None) -> SimpleNamespace:
    """Parsea argv sin correr el comando. Los enums quedan como texto, igual que antes."""
    from typer.main import get_command
    from typer.models import TyperPath

    grupo = get_command(app)
    with grupo.make_context("oversaight-exp", list(argv or [])) as ctx:
        nombre, *resto = [*ctx._protected_args, *ctx.args]
        sub = grupo.get_command(ctx, nombre)
        with sub.make_context(nombre, resto, parent=ctx) as subctx:
            tipos = {param.name: param.type for param in sub.params}
            campos = {}
            for clave, valor in subctx.params.items():
                valor = _texto(valor)
                if isinstance(tipos.get(clave), TyperPath) and valor is not None:
                    if isinstance(valor, (list, tuple)):
                        valor = [Path(item) for item in valor]
                    else:
                        valor = Path(valor)
                campos[clave] = valor
    return SimpleNamespace(**campos)


def _interrupcion(exc: BaseException) -> KeyboardInterrupt | None:
    visto: set[int] = set()
    actual: BaseException | None = exc
    while actual is not None and id(actual) not in visto:
        visto.add(id(actual))
        if isinstance(actual, KeyboardInterrupt):
            return actual
        actual = actual.__cause__ or actual.__context__
    return None


def main(argv: list[str] | None = None) -> int:
    try:
        app(args=argv)
    except SystemExit as exc:
        if interrumpido := _interrupcion(exc):
            raise interrumpido from None
        code = exc.code
        if code is None or code == 0:
            return 0
        return int(code) if isinstance(code, int) else 1
    except typer.Exit as exc:
        if interrumpido := _interrupcion(exc):
            raise interrumpido from None
        return exc.exit_code
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
