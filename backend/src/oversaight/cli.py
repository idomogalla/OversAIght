"""CLI `oversaight`. Subcomandos: `ingestar`."""
import logging
from typing import Annotated

import typer

from oversaight import rutas
from oversaight.ingesta import Ingesta, cargar_config
from oversaight.ingesta.conversion import convertir
from oversaight.registro import Corrida

app = typer.Typer(help="Sistema de extracción, historial y alertas para informes de calificación crediticia.",
                  no_args_is_help=True)
log = logging.getLogger(__name__)


@app.callback()
def _principal() -> None:
    """Sin esto, Typer trata al único subcomando como el comando entero."""


@app.command()
def ingestar(
    doc: Annotated[str | None, typer.Option(help="doc_id del catálogo (data/corpus/manifest.csv)")] = None,
    todos: Annotated[bool, typer.Option("--all", help="Todos los documentos del catálogo")] = False,
    force: Annotated[bool, typer.Option(help="Reconvierte aunque el artefacto esté al día")] = False,
) -> None:
    """Convierte PDF del catálogo con Docling (artifacts/sistema/ingesta/); log en runs/<run_id>/."""
    if todos == (doc is not None):
        raise typer.BadParameter("indicá --doc <doc_id> o --all")
    catalogo = rutas.catalogo()
    if doc is not None and doc not in catalogo:
        raise typer.BadParameter(f"{doc} no está en el catálogo")
    doc_ids = list(catalogo) if todos else [doc]
    fallidos = []
    with Corrida("ingesta") as corrida:
        ingesta = Ingesta(cargar_config(), corrida, convertir)
        for doc_id in doc_ids:
            try:
                ingesta.documento(doc_id, catalogo[doc_id], force)
            except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                fallidos.append(doc_id)
    typer.echo(f"{len(doc_ids)} documento(s), {len(fallidos)} con error. Log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


def main() -> None:
    """Punto de entrada del comando `oversaight`."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app()
