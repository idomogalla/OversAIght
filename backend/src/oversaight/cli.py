"""CLI `oversaight`. Subcomandos: `ingestar`, `extraer` (que también escribe en la base), `cargar` y
`evaluar`."""
import json
import logging
from contextlib import closing
from datetime import datetime
from enum import StrEnum
from typing import Annotated

import typer
from pydantic import ValidationError

from oversaight import base, documento, escalas, evaluacion, ingesta, perfiles, rutas
from oversaight.base import escribir
from oversaight.extraccion import salida
from oversaight.extraccion.reglas import extraer as extraer_reglas
from oversaight.ingesta import Ingesta, cargar_config, hash_config
from oversaight.ingesta.conversion import convertir
from oversaight.registro import Corrida
from oversaight.schema import ReportExtraction

app = typer.Typer(help="Sistema de extracción, historial y alertas para informes de calificación crediticia.",
                  no_args_is_help=True)
log = logging.getLogger(__name__)


@app.callback()
def _principal() -> None:
    """Sin esto, Typer trata al único subcomando como el comando entero."""


DocOpcion = Annotated[str | None, typer.Option(help="doc_id del catálogo (data/corpus/manifest.csv)")]
TodosOpcion = Annotated[bool, typer.Option("--all", help="Todos los documentos del catálogo")]


def _documentos(doc: str | None, todos: bool) -> list[str]:
    """Los `doc_id` pedidos: uno del catálogo o todos."""
    if todos == (doc is not None):
        raise typer.BadParameter("indicá --doc <doc_id> o --all")
    catalogo = rutas.catalogo()
    if doc is not None and doc not in catalogo:
        raise typer.BadParameter(f"{doc} no está en el catálogo")
    return list(catalogo) if todos else [doc]


@app.command()
def ingestar(
    doc: DocOpcion = None,
    todos: TodosOpcion = False,
    force: Annotated[bool, typer.Option(help="Reconvierte y relee la tipografía aunque esté al día")] = False,
) -> None:
    """Convierte PDF del catálogo con Docling y lee su tipografía (artifacts/ingesta/<doc_id>/)."""
    catalogo, doc_ids = rutas.catalogo(), _documentos(doc, todos)
    fallidos = []
    with Corrida("ingesta") as corrida:
        ingesta = Ingesta(cargar_config(), corrida, convertir)
        for posicion, doc_id in enumerate(doc_ids, 1):
            corrida.documento(doc_id, posicion, len(doc_ids))
            try:
                ingesta.documento(doc_id, catalogo[doc_id], force)
            except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                fallidos.append(doc_id)
    typer.echo(f"{len(doc_ids)} documento(s), {len(fallidos)} con error. Log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


@app.command()
def extraer(doc: DocOpcion = None, todos: TodosOpcion = False) -> None:
    """Extrae con las reglas sobre lo ya ingerido y escribe cada informe en la base; log en runs/<run_id>/."""
    doc_ids, inicio = _documentos(doc, todos), datetime.now()
    config_hash, leidos, tabla_escalas = hash_config(cargar_config()), perfiles.cargar(), escalas.cargar()
    perfiles.comprobar_escalas(leidos, set(tabla_escalas))
    fallidos = []
    with Corrida("extraccion") as corrida, closing(base.escritura()) as conexion:
        base.migrar(conexion)
        for posicion, doc_id in enumerate(doc_ids, 1):
            corrida.documento(doc_id, posicion, len(doc_ids))
            try:
                with corrida.etapa(doc_id, "reglas") as fin:
                    carpeta = ingesta.carpeta(doc_id, config_hash)
                    if not (carpeta / "manifest.json").is_file():
                        raise FileNotFoundError(f"sin ingerir con la configuración vigente: {carpeta}")
                    leido = documento.leer(carpeta)
                    resultado = extraer_reglas(leido, leidos, tabla_escalas)
                    salida.documento(corrida, doc_id, resultado, config_hash)
                    fin.update(_conteos(resultado))
                with corrida.etapa(doc_id, "base") as fin:
                    extraccion = resultado.extraccion
                    fin.update(escribir.informe(conexion, corrida.run_id, doc_id, extraccion, leido))
            except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                fallidos.append(doc_id)
        salida.meta(corrida, config_hash, len(doc_ids), inicio)
    typer.echo(f"{len(doc_ids)} documento(s), {len(fallidos)} con error. Salida y log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


@app.command()
def cargar(run: Annotated[str, typer.Option(help="run_id de una corrida de `extraer`")]) -> None:
    """Recarga en la base los informes de una corrida de `extraer`, sin reextraer; log en runs/<run_id>/."""
    carpeta = rutas.ruta_de_entrada(rutas.carpeta_corridas() / run)
    predicciones = sorted((carpeta / "predictions").glob("*.json"))
    if not predicciones:
        raise typer.BadParameter(f"la corrida {run} no tiene predictions/")
    fallidos = []
    with Corrida("carga") as corrida, closing(base.escritura()) as conexion:
        base.migrar(conexion)
        for posicion, ruta in enumerate(predicciones, 1):
            doc_id = ruta.stem
            corrida.documento(doc_id, posicion, len(predicciones))
            try:
                with corrida.etapa(doc_id, "base", origen=run) as fin:
                    prediccion = json.loads(ruta.read_text(encoding="utf-8"))
                    extraccion = _validar(prediccion["extraction"])
                    leido = documento.leer(ingesta.carpeta(doc_id, prediccion["config_hash"]))
                    fin.update(escribir.informe(conexion, run, doc_id, extraccion, leido))
            except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                fallidos.append(doc_id)
    typer.echo(f"{len(predicciones)} documento(s), {len(fallidos)} con error. Log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


class Particion(StrEnum):
    """Informes que entran en la tabla por variable y en la lista de errores."""

    dev = "dev"
    test = "test"
    all = "all"


@app.command()
def evaluar(
    run: Annotated[str, typer.Option(help="run_id de una corrida de `extraer`")],
    split: Annotated[Particion, typer.Option(help="Partición de la tabla por variable")] = Particion.all,
) -> None:
    """Mide la corrida contra el ground truth, sin red ni LLM; reporte en runs/<run_id>/evaluacion/."""
    carpeta = rutas.ruta_de_entrada(rutas.carpeta_corridas() / run)
    if not (carpeta / "predictions").is_dir():
        raise typer.BadParameter(f"la corrida {run} no tiene predictions/")
    salida = evaluacion.evaluar(carpeta, split.value)
    typer.echo(f"Reporte: {salida / 'reporte.md'}")


def _validar(extraccion: dict | None) -> ReportExtraction | None:
    """Valida la extracción guardada; el error dice solo qué campos fallaron, sin el texto del informe."""
    try:
        return extraccion and ReportExtraction.model_validate(extraccion)
    except ValidationError as error:
        campos = [".".join(map(str, detalle["loc"])) for detalle in error.errors()]
        raise ValueError(f"la predicción no cumple el contrato en {campos}") from None


def _conteos(resultado) -> dict:
    """Lo que la etapa deja en su evento de fin: nombres y conteos, sin texto del informe."""
    estados = [registro.estado for registro in resultado.registros]
    return {"perfil": resultado.perfil, "variante": resultado.variante,
            "construidos": estados.count("construido"), "pendientes": estados.count("pendiente"),
            "nulos": len(resultado.nulos), "con_extraccion": resultado.extraccion is not None}


def main() -> None:
    """Punto de entrada del comando `oversaight`."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app()
