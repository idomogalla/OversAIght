"""Lecturas de la base por emisor y fecha de corte, y por informe, sobre la conexión de solo lectura
(`base.lectura`).

Ninguna lectura ve el futuro: solo cuentan los informes publicados **antes** de la fecha de corte. Los hechos
salen de `v_hecho_vigente` (con las decisiones humanas aplicadas) y los valores vuelven como `Decimal`. Hechos
y búsqueda ven solo informes vigentes (`v_informe_vigente`: aprobados, o pendientes que una persona confirmó).
La búsqueda usa FTS5, y el texto buscado se pasa como frases entre comillas: nunca se interpreta como
sintaxis. Sin categoría, la búsqueda saltea el texto fijo (`secciones.TEXTO_FIJO`: metodología, glosario,
analistas, contactos); con una categoría, devuelve solo fragmentos de esa categoría. Las alertas salen de
`v_alerta`: la última ejecución del monitoreo de cada informe, si alertó; sin CUIT en la ejecución (corridas
anteriores a D0j), el del informe.
"""
import json
import sqlite3
from decimal import Decimal

from oversaight.base import catalogo
from oversaight.secciones import TEXTO_FIJO

LIMITE = 10

_HECHOS = """SELECT h.*, i.cuit, i.calificadora, i.fecha_publicacion
    FROM v_hecho_vigente h JOIN v_informe_vigente i USING (doc_id)
    WHERE i.cuit = :cuit AND i.fecha_publicacion < :corte
      AND (:calificadora IS NULL OR i.calificadora = :calificadora)
    ORDER BY i.fecha_publicacion, h.clave"""
_BUSCAR = """SELECT f.doc_id, f.seccion, f.categoria, f.pagina_desde, f.pagina_hasta, f.bloque_refs, f.texto,
           snippet(fragmento_fts, 1, '[', ']', '…', 24) AS extracto, i.fecha_publicacion
    FROM fragmento_fts JOIN fragmento f ON f.id = fragmento_fts.rowid
    JOIN v_informe_vigente i USING (doc_id)
    WHERE fragmento_fts MATCH :consulta AND i.cuit = :cuit AND i.fecha_publicacion < :corte
      AND f.doc_id NOT IN (SELECT value FROM json_each(:ocultos))
      AND (f.categoria = :categoria
           OR :categoria IS NULL AND f.categoria NOT IN (SELECT value FROM json_each(:fijo)))
    ORDER BY bm25(fragmento_fts, 2.0, 1.0) LIMIT :limite"""


_INFORME = """SELECT doc_id, cuit, calificadora, fecha_publicacion, estado, config_hash
    FROM informe WHERE doc_id = :doc_id"""
_PREVIOS = """SELECT doc_id, cuit, calificadora, fecha_publicacion, estado, config_hash
    FROM informe
    WHERE cuit = :cuit AND calificadora = :calificadora AND fecha_publicacion < :corte
      AND doc_id NOT IN (SELECT value FROM json_each(:ocultos))
    ORDER BY fecha_publicacion DESC, doc_id DESC LIMIT :n"""
_NOTAS = """SELECT n.* FROM v_nota_vigente n JOIN v_informe_vigente i USING (doc_id)
    WHERE n.doc_id = :doc_id ORDER BY n.clave"""
_TIENE_NOTA = """SELECT EXISTS (SELECT 1 FROM nota WHERE doc_id = :doc_id AND tipo_instrumento = :tipo)
    OR EXISTS (SELECT 1 FROM pendiente WHERE doc_id = :doc_id AND tipo_dato = 'nota'
               AND COALESCE(dato ->> '$.instrument_type', :tipo) = :tipo)"""
_ALERTAS = """SELECT a.id, a.run_id, a.ejecutado_en, a.doc_id, COALESCE(a.cuit, i.cuit) AS cuit, e.nombre,
           a.calificadora, a.fecha_publicacion, a.doc_id_anterior, a.fecha_anterior, a.notches_max, a.resumen,
           a.resumen_origen,
           (SELECT json_group_array(json(c.value)) FROM json_each(a.comparaciones) c
            WHERE c.value ->> '$.notches' > 0) AS bajas
    FROM v_alerta a LEFT JOIN informe i ON i.doc_id = a.doc_id
    LEFT JOIN emisor e ON e.cuit = COALESCE(a.cuit, i.cuit)
    WHERE (:cuit IS NULL OR COALESCE(a.cuit, i.cuit) = :cuit)
      AND (:calificadora IS NULL OR a.calificadora = :calificadora)
    ORDER BY a.fecha_publicacion DESC, a.doc_id"""
_CAUSAS = """SELECT orden, enunciado, doc_id, pagina, cita FROM monitoreo_causa
    WHERE monitoreo_id = :monitoreo_id AND aceptada = 1 ORDER BY orden"""
# el origen (`extracted`, `derived`) no está en la vista: sale del hecho o del pendiente con la misma clave
_HECHOS_DE = """SELECT h.*, COALESCE(
        (SELECT r.origen FROM hecho r WHERE r.doc_id = h.doc_id AND r.clave = h.clave),
        (SELECT p.dato ->> '$.origin' FROM pendiente p
         WHERE p.doc_id = h.doc_id AND p.clave = h.clave AND p.tipo_dato = 'metrica' LIMIT 1)) AS origen
    FROM v_hecho_vigente h JOIN v_informe_vigente i USING (doc_id)
    WHERE h.doc_id = :doc_id ORDER BY h.clave"""


def informe(conexion: sqlite3.Connection, doc_id: str) -> dict | None:
    """El informe `doc_id` (cualquier estado) con CUIT, calificadora, fecha y `config_hash`, o `None`."""
    fila = conexion.execute(_INFORME, {"doc_id": doc_id}).fetchone()
    return dict(fila) if fila else None


def informes_previos(conexion: sqlite3.Connection, cuit: str, calificadora: str, fecha_corte: str,
                     n: int) -> list[dict]:
    """Los `n` últimos informes del emisor y la calificadora publicados antes del corte, del más nuevo al más
    viejo, de cualquier estado: su texto parseado vale aunque sus datos estén pendientes."""
    parametros = {"cuit": cuit, "calificadora": calificadora, "corte": fecha_corte, "n": n}
    parametros["ocultos"] = catalogo.ocultos_json(conexion)
    return [dict(fila) for fila in conexion.execute(_PREVIOS, parametros)]


def notas(conexion: sqlite3.Connection, doc_id: str) -> list[dict]:
    """Las notas vigentes del informe; vacío si el informe no está vigente."""
    return [dict(fila) for fila in conexion.execute(_NOTAS, {"doc_id": doc_id})]


def tiene_nota(conexion: sqlite3.Connection, doc_id: str, tipo: str) -> bool:
    """Si el informe trae alguna nota del tipo de instrumento, en cualquier estado (una pendiente sin tipo
    cuenta: podría ser de ese tipo)."""
    return bool(conexion.execute(_TIENE_NOTA, {"doc_id": doc_id, "tipo": tipo}).fetchone()[0])


def hechos_de(conexion: sqlite3.Connection, doc_id: str) -> list[dict]:
    """Las métricas vigentes del informe, con `valor` en `Decimal`; vacío si el informe no está vigente."""
    return [dict(fila) | {"valor": None if fila["valor"] is None else Decimal(fila["valor"])}
            for fila in conexion.execute(_HECHOS_DE, {"doc_id": doc_id})]


def alertas(conexion: sqlite3.Connection, cuit: str | None = None,
            calificadora: str | None = None) -> list[dict]:
    """Las alertas vigentes, una por informe, con las comparaciones que bajaron (`bajas`)."""
    filas = conexion.execute(_ALERTAS, {"cuit": cuit, "calificadora": calificadora})
    return [dict(fila) | {"bajas": json.loads(fila["bajas"])} for fila in filas]


def causas(conexion: sqlite3.Connection, monitoreo_id: int) -> list[dict]:
    """Las causas aceptadas de una ejecución del monitoreo, en su orden."""
    return [dict(fila) for fila in conexion.execute(_CAUSAS, {"monitoreo_id": monitoreo_id})]


def escrito(conexion: sqlite3.Connection, doc_id: str) -> bool:
    """Si el informe `doc_id` ya está en la base, aprobado o pendiente."""
    return conexion.execute("SELECT 1 FROM informe WHERE doc_id = ?", (doc_id,)).fetchone() is not None


def hechos(conexion: sqlite3.Connection, cuit: str, fecha_corte: str,
           calificadora: str | None = None) -> list[dict]:
    """Las métricas vigentes del emisor publicadas antes de `fecha_corte` (ISO), con `valor` en `Decimal`."""
    filas = conexion.execute(_HECHOS, {"cuit": cuit, "corte": fecha_corte, "calificadora": calificadora})
    return [dict(fila) | {"valor": None if fila["valor"] is None else Decimal(fila["valor"])}
            for fila in filas]


def _consulta(texto: str) -> str:
    """Cada palabra como frase FTS5 entre comillas (las internas, duplicadas): tienen que estar todas."""
    return " ".join('"' + palabra.replace('"', '""') + '"' for palabra in texto.split())


def buscar(conexion: sqlite3.Connection, texto: str, cuit: str, fecha_corte: str,
           categoria: str | None = None) -> list[dict]:
    """Los fragmentos del emisor publicados antes de `fecha_corte` con todas las palabras de `texto`."""
    if not texto.split():
        return []
    parametros = {"consulta": _consulta(texto), "cuit": cuit, "corte": fecha_corte, "limite": LIMITE,
                  "categoria": categoria, "fijo": json.dumps(TEXTO_FIJO),
                  "ocultos": catalogo.ocultos_json(conexion)}
    return [dict(fila) | {"bloque_refs": json.loads(fila["bloque_refs"])}
            for fila in conexion.execute(_BUSCAR, parametros)]
