"""La ficha del emisor y la búsqueda en el texto de sus informes (sin `holdout`)."""
import sqlite3
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from oversaight.base import catalogo, leer

# Los informes extraídos del emisor; `pendiente`, si alguno de sus datos espera con `informe_pendiente`.
_EMISOR_DOCS = """SELECT c.doc_id, c.cuit, c.calificadora, c.fecha AS fecha_publicacion, c.fecha_impresa,
           COALESCE(em.nombre, c.razon_social) AS nombre,
           CASE WHEN EXISTS (SELECT 1 FROM v_bandeja b WHERE b.doc_id = c.doc_id
                             AND b.motivo = 'informe_pendiente')
                THEN 'pendiente' ELSE 'aprobado' END AS estado
    FROM catalogo c LEFT JOIN emisor em ON em.cuit = c.cuit
    WHERE c.cuit = :cuit AND c.extraccion_id IS NOT NULL
      AND c.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:calificadora IS NULL OR c.calificadora = :calificadora)
    ORDER BY c.fecha, c.doc_id"""
_NOTAS_EMISOR = """SELECT * FROM v_calificacion_vigente
    WHERE cuit = :cuit AND estado IN ('aprobado', 'revisado') AND nota IS NOT NULL
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:calificadora IS NULL OR calificadora = :calificadora)
    ORDER BY fecha_publicacion, instrumento, ruta"""
_HECHOS_EMISOR = """SELECT * FROM v_metrica_vigente
    WHERE cuit = :cuit AND estado IN ('aprobado', 'revisado') AND valor_literal IS NOT NULL
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:calificadora IS NULL OR calificadora = :calificadora)
    ORDER BY fecha_publicacion, concepto, fecha_cierre, ruta"""
def buscar_en_emisor(
    conexion: sqlite3.Connection, texto: str, cuit: str, fecha_corte: str, categoria: str | None = None,
) -> list[dict]:
    """Búsqueda FTS5 en informes vigentes del emisor hasta `fecha_corte`, excluyendo `holdout`."""
    return leer.buscar(conexion, texto, cuit, fecha_corte, categoria)


def _decimal(texto: str | None) -> Decimal | None:
    if texto is None:
        return None
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def ficha_emisor(
    conexion: sqlite3.Connection, cuit: str, calificadora: str | None = None,
) -> dict:
    """Devuelve calificaciones, ratios y montos de cada informe del emisor (sin `holdout`)."""
    params = {"cuit": cuit, "calificadora": calificadora, "holdout": catalogo.ocultos_json(conexion)}
    informes = [dict(r) for r in conexion.execute(_EMISOR_DOCS, params)]
    notas = [dict(r) for r in conexion.execute(_NOTAS_EMISOR, params)]
    hechos = [dict(r) | {"valor": _decimal(r["valor"])} for r in conexion.execute(_HECHOS_EMISOR, params)]
    ratios = [h for h in hechos if h["tipo"] in ("times", "percent")]
    montos = [h for h in hechos if h["tipo"] == "currency"]
    montos_por_informe: dict[str, list[dict]] = defaultdict(list)
    for m in montos:
        montos_por_informe[m["doc_id"]].append(m)
    nombre = next((i["nombre"] for i in reversed(informes) if i["nombre"]), None)
    return {
        "cuit": cuit, "nombre": nombre, "informes": informes, "calificaciones": notas,
        "ratios": ratios, "montos_por_informe": dict(montos_por_informe),
    }
