"""Partición de los informes en la base que se está revisando."""
import sqlite3

from oversaight.base import catalogo


def exigir_no_holdout(doc_id: str, conexion: sqlite3.Connection) -> None:
    """Rechaza con error claro cualquier operación HITL sobre un informe oculto en este entorno."""
    if doc_id in catalogo.ocultos(conexion):
        raise ValueError(f"el informe {doc_id} pertenece al split holdout y está excluido de revisión HITL")
