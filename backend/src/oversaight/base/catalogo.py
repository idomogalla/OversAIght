"""El catálogo de informes en la base: su fila, el PDF de cada uno, las URL ya vistas y los informes que se
ocultan según el entorno.

Está aparte de `base.leer` porque decide qué `doc_id` toma la extracción y el CUIT que se escribe en
`informe`, no qué consulta la interfaz.
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal

from oversaight import base, rutas


def exigir(conexion: sqlite3.Connection) -> None:
    """La lectura nunca crea ni migra una base incompleta."""
    if base.version(conexion) < base.VERSION_CATALOGO:
        raise base.CatalogoError("base sin migrar: ejecutá oversaight cargar --catalogo")
    if not conexion.execute("SELECT 1 FROM catalogo LIMIT 1").fetchone():
        raise base.CatalogoError(base.FALTA_CATALOGO)


def filas() -> list[dict]:
    """Informes descargados con sus fuentes, en orden de incorporación."""
    with closing(base.lectura()) as con:
        exigir(con)
        return [dict(fila) | {"fuentes": json.loads(fila["fuentes"])}
                for fila in con.execute("SELECT * FROM catalogo ORDER BY rowid")]


def fila(conexion: sqlite3.Connection, doc_id: str) -> dict:
    """La fila que identifica el informe en la misma base en que se procesa."""
    exigir(conexion)
    encontrada = conexion.execute("SELECT * FROM catalogo WHERE doc_id = ?", (doc_id,)).fetchone()
    if not encontrada:
        raise base.CatalogoError(f"{doc_id} no está en el catálogo")
    return dict(encontrada) | {"fuentes": json.loads(encontrada["fuentes"])}


def pdfs(pendientes: Literal["extraccion", "completado"] | None = None) -> dict[str, Path]:
    """PDF del catálogo en orden de incorporación, con filtro opcional por etapa pendiente."""
    with closing(base.lectura()) as con:
        exigir(con)
        carpeta = rutas.carpeta_pdf()
        sql = "SELECT doc_id, archivo FROM catalogo"
        if pendientes == "extraccion":
            sql += " WHERE extraccion_id IS NULL"
        elif pendientes == "completado":
            sql += " WHERE extraccion_id IS NOT NULL AND completado_id IS NOT extraccion_id"
        return {doc: carpeta / archivo for doc, archivo in con.execute(sql + " ORDER BY rowid")}


def ocultos(conexion: sqlite3.Connection) -> set[str]:
    """Holdout en desarrollo; en producción todos los informes son visibles."""
    exigir(conexion)
    if getattr(conexion, "produccion", rutas.produccion()):
        return set()
    return {f[0] for f in conexion.execute("SELECT doc_id FROM catalogo WHERE split = 'holdout'")}


def ocultos_json(conexion: sqlite3.Connection) -> str:
    """Identificadores ocultos para los parámetros json_each de las consultas SQL."""
    return json.dumps(sorted(ocultos(conexion)))


def fuentes_vistas(ruta: Path | None = None) -> set[str]:
    """URLs de presentaciones ya incorporadas o salteadas (de `ruta` o de la base del sistema)."""
    with closing(base.lectura(ruta)) as con:
        exigir(con)
        return {f[0] for f in con.execute(
            "SELECT value FROM catalogo, json_each(fuentes) UNION SELECT url FROM cnv_salteada")}
