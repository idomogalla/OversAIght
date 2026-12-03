"""El recorte de la página del PDF donde está la cita de un dato, como imagen PNG, para la bandeja.

El recorte es el bloque de la cita: la tabla entera de esa página (su caja sale de `docling.json`, por
`documento.leer`) o el párrafo (la caja de la evidencia). El renglón de la evidencia va resaltado: en una
tabla, una franja a lo ancho de la tabla a la altura de la celda y un borde en la celda; en un párrafo, el
párrafo. Sin caja (un dato del LLM), la página entera. Las cajas de la ingesta tienen el origen abajo
a la izquierda, como el PDF.
"""
import sqlite3
from functools import lru_cache
from pathlib import Path

import pymupdf

from oversaight import documento, ingesta, rutas
from oversaight.base import catalogo
from oversaight.revision import particion
from oversaight.revision.consultas import item

ZOOM = 2.0  # píxeles por punto del recorte
ZOOM_PAGINA = 2.0  # y de la página entera (la web la estira a lo ancho de su columna: menos, se ve borrosa)
MARGEN = 12  # puntos alrededor del bloque
_RESALTADO = (1.0, 0.85, 0.2)
_BORDE = (0.85, 0.45, 0.0)
_CONFIG = """SELECT e.config_hash FROM catalogo c JOIN ejecucion e ON e.ejecucion_id = c.extraccion_id
    WHERE c.doc_id = ?"""


def ruta_pdf(conexion: sqlite3.Connection, doc_id: str) -> Path | None:
    """El PDF del informe en `rutas.carpeta_pdf()`; `None` si no está. Rechaza el `holdout` fuera de
    producción."""
    particion.exigir_no_holdout(doc_id, conexion)
    ruta = rutas.carpeta_pdf() / catalogo.fila(conexion, doc_id)["archivo"]
    return ruta if ruta.is_file() else None


@lru_cache(maxsize=16)
def _cajas_de_tablas(carpeta: Path) -> dict[str, dict[int, tuple]]:
    """La caja de cada tabla del artefacto de la ingesta, por página (la unión de sus fragmentos en esa
    página): se lee una vez por informe."""
    cajas = {}
    for tabla in documento.leer(carpeta).tablas:
        por_pagina = cajas.setdefault(tabla.bloque_ref, {})
        for pagina, (izq, arriba, der, abajo) in tabla.procedencia:
            i, a, d, b = por_pagina.get(pagina, (izq, arriba, der, abajo))
            por_pagina[pagina] = (min(i, izq), max(a, arriba), max(d, der), min(b, abajo))
    return cajas


def _caja_de_tabla(conexion: sqlite3.Connection, doc_id: str, ref: str, pagina: int) -> tuple | None:
    """La caja de la tabla `ref` en esa página, de lo que dejó la ingesta; `None` si no está en disco."""
    config = conexion.execute(_CONFIG, (doc_id,)).fetchone()
    carpeta = ingesta.carpeta(doc_id, config[0]) if config and config[0] else None
    if carpeta is None or not (carpeta / "docling.json").is_file():
        return None
    return _cajas_de_tablas(carpeta).get(ref, {}).get(pagina)


def recorte(conexion: sqlite3.Connection, tipo: str, dato_id: str) -> bytes | None:
    """El PNG del bloque de la cita del dato vigente, con su renglón resaltado; `None` sin PDF o página."""
    dato = item(conexion, tipo, dato_id)
    if dato is None:  # no existe o es del holdout fuera de producción
        raise ValueError(f"no hay {tipo} vigente visible con id {dato_id} (puede ser del holdout)")
    pdf = ruta_pdf(conexion, dato["doc_id"])
    evidencia = (dato["dato"]["evidence"] or [{}])[0]
    pagina = evidencia.get("page") or dato["pagina"]
    if pdf is None or not pagina:
        return None
    with pymupdf.open(pdf) as abierto:
        if pagina > abierto.page_count:
            return None
        hoja = abierto[pagina - 1]
        alto = hoja.rect.height

        def rect(caja: tuple) -> pymupdf.Rect:
            izq, arriba, der, abajo = caja
            return pymupdf.Rect(izq, alto - arriba, der, alto - abajo)

        if not evidencia.get("bbox"):
            return hoja.get_pixmap(matrix=pymupdf.Matrix(ZOOM_PAGINA, ZOOM_PAGINA)).tobytes("png")
        renglon = rect(evidencia["bbox"])
        ref = evidencia.get("bloque_ref") or ""
        tabla = _caja_de_tabla(conexion, dato["doc_id"], ref, pagina) if ref.startswith("#/tables/") else None
        bloque = rect(tabla) | renglon if tabla else renglon  # el renglón, siempre dentro del recorte
        hoja.draw_rect(pymupdf.Rect(bloque.x0, renglon.y0, bloque.x1, renglon.y1), color=None,
                       fill=_RESALTADO, fill_opacity=0.4)
        if renglon != bloque:  # en una tabla, además, la celda de la cita
            hoja.draw_rect(renglon + (-2, -2, 2, 2), color=_BORDE, width=1.5)
        zona = pymupdf.Rect(bloque.x0 - MARGEN, bloque.y0 - MARGEN, bloque.x1 + MARGEN, bloque.y1 + MARGEN)
        return hoja.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), clip=zona & hoja.rect).tobytes("png")


def pagina_pdf(conexion: sqlite3.Connection, doc_id: str, numero: int) -> tuple[bytes, int] | None:
    """La página `numero` del PDF del informe como PNG, con el total de páginas; `None` sin PDF o fuera de él.
    Rechaza el `holdout` fuera de producción."""
    pdf = ruta_pdf(conexion, doc_id)
    if pdf is None:
        return None
    with pymupdf.open(pdf) as abierto:
        if not 1 <= numero <= abierto.page_count:
            return None
        imagen = abierto[numero - 1].get_pixmap(matrix=pymupdf.Matrix(ZOOM_PAGINA, ZOOM_PAGINA))
        return imagen.tobytes("png"), abierto.page_count
