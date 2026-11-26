"""CLI `oversaight`. Subcomandos: `ingestar` y `extraer`."""
import logging
from datetime import datetime
from typing import Annotated

import typer

from oversaight import documento, escalas, ingesta, perfiles, rutas
from oversaight.extraccion import salida
from oversaight.extraccion.reglas import extraer as extraer_reglas
from oversaight.ingesta import Ingesta, cargar_config, hash_config
from oversaight.ingesta.conversion import convertir
from oversaight.registro import Corrida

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
    force: Annotated[bool, typer.Option(help="Reconvierte aunque el artefacto esté al día")] = False,
) -> None:
    """Convierte PDF del catálogo con Docling (artifacts/ingesta/<doc_id>/); log en runs/<run_id>/."""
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
    """Extrae con las reglas de los perfiles sobre lo ya ingerido; salida y log en runs/<run_id>/."""
    doc_ids, inicio = _documentos(doc, todos), datetime.now()
    config_hash, leidos, tabla_escalas = hash_config(cargar_config()), perfiles.cargar(), escalas.cargar()
    perfiles.comprobar_escalas(leidos, set(tabla_escalas))
    fallidos = []
    with Corrida("extraccion") as corrida:
        for posicion, doc_id in enumerate(doc_ids, 1):
            corrida.documento(doc_id, posicion, len(doc_ids))
            try:
                with corrida.etapa(doc_id, "reglas") as fin:
                    carpeta = ingesta.carpeta(doc_id, config_hash)
                    if not (carpeta / "manifest.json").is_file():
                        raise FileNotFoundError(f"sin ingerir con la configuración vigente: {carpeta}")
                    resultado = extraer_reglas(documento.leer(carpeta), leidos, tabla_escalas)
                    salida.documento(corrida, doc_id, resultado, config_hash)
                    fin.update(_conteos(resultado))
            except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                fallidos.append(doc_id)
        salida.meta(corrida, config_hash, len(doc_ids), inicio)
    typer.echo(f"{len(doc_ids)} documento(s), {len(fallidos)} con error. Salida y log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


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
