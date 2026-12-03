"""Lecturas de la base por emisor y fecha de corte, y por informe, sobre la conexión de solo lectura
(`base.lectura`).

Ninguna lectura ve el futuro: solo cuentan los informes publicados **antes** de la fecha de corte. Fecha,
CUIT y calificadora salen del catálogo. Métricas y notas salen de las vistas de lo vigente
(`v_metrica_vigente`, `v_calificacion_vigente`: la última versión de cada dato de la extracción vigente) y
solo cuentan las aprobadas por el router o revisadas por una persona; los valores vuelven como `Decimal`. La
búsqueda usa FTS5, y el texto buscado se pasa como frases entre comillas: nunca se interpreta como sintaxis.
Sin categoría, la búsqueda saltea el texto fijo (`secciones.TEXTO_FIJO`: metodología, glosario, analistas,
contactos); con una categoría, devuelve solo fragmentos de esa categoría. Las alertas salen de `v_alerta`: la
última ejecución del monitoreo de cada informe, si alertó; sin CUIT en la ejecución (corridas anteriores a
D0j), el del catálogo.
`historia` devuelve todas las versiones de un dato, de las reglas a la última.
"""
import json
import sqlite3
from decimal import Decimal

from oversaight import rutas
from oversaight.base import catalogo
from oversaight.secciones import TEXTO_FIJO

LIMITE = 10
_RESUELTO = " UNION ALL ".join(
    f"""SELECT 1 FROM {tabla} m JOIN catalogo c ON c.doc_id = m.doc_id AND c.extraccion_id = m.extraccion_id
        WHERE m.doc_id = :doc_id AND m.etapa = 'ruteo' AND m.autor IS NOT NULL
          AND m.decision IS NULL AND m.ruteo != 'retirar'"""  # noqa: S608
    for tabla in ("metrica", "calificacion", "factor"))
# Lo vigente que cuenta para las lecturas: `estado IN ('aprobado', 'revisado')`.
_HECHOS = """SELECT * FROM v_metrica_vigente
    WHERE cuit = :cuit AND fecha_publicacion < :corte AND estado IN ('aprobado', 'revisado')
      AND valor_literal IS NOT NULL
      AND (:calificadora IS NULL OR calificadora = :calificadora)
    ORDER BY fecha_publicacion, concepto, fecha_cierre, metrica_id"""
_BUSCAR = """SELECT f.doc_id, f.seccion, f.categoria, f.pagina_desde, f.pagina_hasta, f.bloque_refs, f.texto,
           snippet(fragmento_fts, 1, '[', ']', '…', 24) AS extracto, c.fecha AS fecha_publicacion
    FROM fragmento_fts JOIN fragmento f ON f.id = fragmento_fts.rowid
    JOIN catalogo c USING (doc_id)
    WHERE fragmento_fts MATCH :consulta AND c.cuit = :cuit AND c.fecha < :corte
      AND f.doc_id NOT IN (SELECT value FROM json_each(:ocultos))
      AND (f.categoria = :categoria
           OR :categoria IS NULL AND f.categoria NOT IN (SELECT value FROM json_each(:fijo)))
    ORDER BY bm25(fragmento_fts, 2.0, 1.0) LIMIT :limite"""
# `estado`: `pendiente` si el informe quedó pendiente (sus datos van a revisión con `informe_pendiente`) o si
# su extracción no dejó ningún dato (sin extracción, o una calificadora que las reglas no leen)
ESTADO_INFORME = """CASE WHEN EXISTS (SELECT 1 FROM v_bandeja v WHERE v.doc_id = c.doc_id
                             AND v.motivo = 'informe_pendiente')
                  OR NOT EXISTS (SELECT 1 FROM v_metrica_vigente v WHERE v.doc_id = c.doc_id
                                   AND v.estado != 'retirado')
                     AND NOT EXISTS (SELECT 1 FROM v_calificacion_vigente v WHERE v.doc_id = c.doc_id
                                       AND v.estado != 'retirado')
                     AND NOT EXISTS (SELECT 1 FROM v_factor_vigente v WHERE v.doc_id = c.doc_id
                                       AND v.estado != 'retirado')
                THEN 'pendiente' ELSE 'aprobado' END"""
_CABECERA = f"""SELECT c.doc_id, c.cuit, c.calificadora, c.fecha AS fecha_publicacion,
           c.extraccion_id, e.config_hash, {ESTADO_INFORME} AS estado
    FROM catalogo c JOIN ejecucion e ON e.ejecucion_id = c.extraccion_id"""  # noqa: S608
_INFORME = _CABECERA + " WHERE c.doc_id = :doc_id"  # noqa: S608
_PREVIOS = _CABECERA + (  # noqa: S608
    """ WHERE c.cuit = :cuit AND c.calificadora = :calificadora AND c.fecha < :corte
      AND (:produccion OR c.split NOT IN ('holdout','test'))
    ORDER BY c.fecha DESC, c.doc_id DESC LIMIT :n""")
_NOTAS = """SELECT * FROM v_calificacion_vigente
    WHERE doc_id = :doc_id AND estado IN ('aprobado', 'revisado') AND nota IS NOT NULL
    ORDER BY tipo_instrumento, instrumento, ruta"""
_TIENE_NOTA = """SELECT EXISTS (SELECT 1 FROM v_calificacion_vigente
    WHERE doc_id = :doc_id AND estado NOT IN ('descartado', 'retirado') AND nota IS NOT NULL
      AND COALESCE(tipo_instrumento, :tipo) = :tipo)"""
_ALERTAS = """SELECT a.id, a.run_id, a.ejecutado_en, a.doc_id, COALESCE(a.cuit, c.cuit) AS cuit, e.nombre,
           a.calificadora, a.fecha_publicacion, a.doc_id_anterior, a.fecha_anterior, a.notches_max, a.resumen,
           a.resumen_origen,
           (SELECT json_group_array(json(x.value)) FROM json_each(a.comparaciones) x
            WHERE x.value ->> '$.notches' > 0) AS bajas
    FROM v_alerta a LEFT JOIN catalogo c ON c.doc_id = a.doc_id
    LEFT JOIN emisor e ON e.cuit = COALESCE(a.cuit, c.cuit)
    WHERE (:cuit IS NULL OR COALESCE(a.cuit, c.cuit) = :cuit)
      AND (:calificadora IS NULL OR a.calificadora = :calificadora)
    ORDER BY a.fecha_publicacion DESC, a.doc_id"""
_CAUSAS = """SELECT orden, enunciado, doc_id, pagina, cita FROM monitoreo_causa
    WHERE monitoreo_id = :monitoreo_id AND aceptada = 1 ORDER BY orden"""
_DESCARTADAS = """SELECT orden, enunciado, doc_id, pagina, cita, error FROM monitoreo_causa
    WHERE monitoreo_id = :monitoreo_id AND aceptada = 0 ORDER BY ronda, posicion, orden"""
_HECHOS_DE = """SELECT * FROM v_metrica_vigente
    WHERE doc_id = :doc_id AND estado IN ('aprobado', 'revisado') AND valor_literal IS NOT NULL
    ORDER BY concepto, fecha_cierre, ruta"""
# tipo de dato -> (tabla, columna del UUID)
_TABLAS = {"metrica": ("metrica", "metrica_id"), "nota": ("calificacion", "calificacion_id"),
           "factor": ("factor", "factor_id")}


def informe(conexion: sqlite3.Connection, doc_id: str) -> dict | None:
    """El informe `doc_id` extraído (cualquier estado) con CUIT, calificadora, fecha, `config_hash` de su
    extracción y `estado`, o `None`."""
    fila = conexion.execute(_INFORME, {"doc_id": doc_id}).fetchone()
    return dict(fila) if fila else None


def informes_previos(conexion: sqlite3.Connection, cuit: str, calificadora: str, fecha_corte: str,
                     n: int) -> list[dict]:
    """Los `n` últimos informes del emisor y la calificadora publicados antes del corte, del más nuevo al más
    viejo, de cualquier estado: su texto parseado vale aunque sus datos estén pendientes."""
    parametros = {"cuit": cuit, "calificadora": calificadora, "corte": fecha_corte, "n": n,
                  "produccion": getattr(conexion, "produccion", rutas.produccion())}
    return [dict(fila) for fila in conexion.execute(_PREVIOS, parametros)]


def notas(conexion: sqlite3.Connection, doc_id: str) -> list[dict]:
    """Las notas vigentes del informe (aprobadas o revisadas)."""
    return [dict(fila) for fila in conexion.execute(_NOTAS, {"doc_id": doc_id})]


def tiene_nota(conexion: sqlite3.Connection, doc_id: str, tipo: str) -> bool:
    """Si el informe trae alguna nota del tipo de instrumento, en cualquier estado (una pendiente sin tipo
    cuenta: podría ser de ese tipo)."""
    return bool(conexion.execute(_TIENE_NOTA, {"doc_id": doc_id, "tipo": tipo}).fetchone()[0])


def hechos_de(conexion: sqlite3.Connection, doc_id: str) -> list[dict]:
    """Las métricas vigentes del informe (aprobadas o revisadas), con `valor` en `Decimal`."""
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


def descartadas(conexion: sqlite3.Connection, monitoreo_id: int) -> list[dict]:
    """Las causas que el control de citas descartó en una ejecución del monitoreo, con su `error`, por
    ronda."""
    return [dict(fila) for fila in conexion.execute(_DESCARTADAS, {"monitoreo_id": monitoreo_id})]


def escrito(conexion: sqlite3.Connection, doc_id: str) -> bool:
    """Si el informe `doc_id` ya tiene una extracción en la base."""
    fila = conexion.execute("SELECT extraccion_id FROM catalogo WHERE doc_id = ?", (doc_id,)).fetchone()
    return fila is not None and fila[0] is not None


def informe_resuelto(conexion: sqlite3.Connection, doc_id: str) -> bool:
    """Si una persona firmó el ruteo de la cabecera en la extracción vigente."""
    return conexion.execute(_RESUELTO, {"doc_id": doc_id}).fetchone() is not None


def historia(conexion: sqlite3.Connection, tipo: str, dato_id: str) -> list[dict]:
    """Todas las versiones de un dato (`metrica`, `nota` o `factor`), de la primera a la última."""
    tabla, columna = _TABLAS[tipo]
    return [dict(fila) for fila in conexion.execute(
        f"""SELECT *, CASE WHEN etapa = 'ruteo' AND ruteo = 'retirar' THEN confianza ->> '$.igual_a' END
                      AS igual_a,
                   CASE WHEN etapa = 'ruteo' AND ruteo = 'retirar' THEN confianza ->> '$.reemplazado_por' END
                      AS reemplazado_por
            FROM {tabla} WHERE {columna} = ? ORDER BY version""", (dato_id,))]  # noqa: S608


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
