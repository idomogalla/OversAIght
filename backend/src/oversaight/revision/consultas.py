"""Consultas de solo lectura sobre `decision` y vistas unificadas, excluyendo `holdout`."""
import json
import sqlite3

from oversaight.base import leer
from oversaight.base.escribir import RUTA_NULL
from oversaight.revision import particion
from oversaight.revision.modelos import AlertaResumen, FiltroAlertas, FiltroInformes, FiltroPendientes

_CONTEOS_INF = """SELECT COUNT(*) AS total,
    SUM(estado_efectivo = 'aprobado') AS aprobados, SUM(estado_efectivo = 'confirmado') AS confirmados,
    SUM(estado_efectivo = 'corregido') AS corregidos, SUM(estado_efectivo = 'pendiente') AS pendientes,
    SUM(estado_efectivo = 'excluido') AS excluidos, SUM(conflicto) AS conflictos
    FROM v_informe_estado WHERE doc_id NOT IN (SELECT value FROM json_each(:holdout))"""
_SENALES_INF = """SELECT s.value AS senal, COUNT(*) AS total FROM v_informe_estado i, json_each(i.senales) s
    WHERE i.estado_efectivo = 'pendiente'
      AND i.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    GROUP BY 1 ORDER BY 2 DESC"""
# Sin resolver: sin decisión humana (la de la `calculadora` sola no resuelve un dato en `pendiente`).
_SENALES_DATOS = """SELECT s.value AS senal, COUNT(*) AS total FROM pendiente p, json_each(p.senales) s
    WHERE p.tipo_dato != 'informe' AND NOT EXISTS (SELECT 1 FROM decision h
        WHERE h.doc_id = p.doc_id AND h.clave = p.clave AND h.revisor != 'calculadora')
      AND p.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    GROUP BY 1 ORDER BY 2 DESC"""
_METODOS = """SELECT COALESCE(metodo_extraccion, 'desconocido') AS metodo, COUNT(*) AS total
    FROM pendiente WHERE tipo_dato != 'informe'
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
    GROUP BY 1 ORDER BY 2 DESC"""
_INFORME_FILTRO = """SELECT i.*, (
        SELECT COUNT(*) FROM pendiente p
        WHERE p.doc_id = i.doc_id AND p.tipo_dato != 'informe' AND NOT EXISTS (SELECT 1 FROM decision h
            WHERE h.doc_id = p.doc_id AND h.clave = p.clave AND h.revisor != 'calculadora')
          AND (COALESCE(p.dato ->> '$.revision.estado', 'automatico') = 'pendiente'
               OR COALESCE(p.motivo, 'informe_pendiente') != 'informe_pendiente'
               OR EXISTS (
                   SELECT 1 FROM json_each(COALESCE(p.confianza -> '$.incidencias', '[]'))
                   WHERE value ->> '$.severidad' IN ('bloquea', 'revision')
               )
               OR EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida'))
    ) AS datos_pendientes
    FROM v_informe_estado i
    WHERE i.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:estado IS NULL OR i.estado_efectivo = :estado)
      AND (:calificadora IS NULL OR i.calificadora = :calificadora)
      AND (:cuit IS NULL OR i.cuit_efectivo = :cuit)
      AND (:solo_conflictos = 0 OR i.conflicto = 1)
      AND (:senal IS NULL OR EXISTS (SELECT 1 FROM json_each(i.senales) WHERE value = :senal))
    ORDER BY COALESCE(i.fecha_efectiva, '') DESC, i.doc_id
    LIMIT COALESCE(:limite, -1) OFFSET :offset"""
_PENDIENTES_PAG = """WITH filtrados AS (
    SELECT * FROM v_pendiente_estado
    WHERE doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:doc_id IS NULL OR doc_id = :doc_id)
      AND (:tipo_dato IS NULL OR tipo_dato = :tipo_dato)
      AND (:calificadora IS NULL OR calificadora = :calificadora)
      AND (:cuit IS NULL OR cuit = :cuit)
      AND (:senal IS NULL OR EXISTS (SELECT 1 FROM json_each(senales) WHERE value = :senal))
      AND (:solo_conflictos = 0 OR conflicto = 1)
      AND (:solo_sin_resolver = 0 OR accion_humana IS NULL OR conflicto = 1)
      AND (es_rep = 1 OR informe_vigente = 0
           OR COALESCE(dato ->> '$.revision.estado', 'automatico') = 'pendiente'
           OR COALESCE(motivo, 'informe_pendiente') != 'informe_pendiente'
           OR EXISTS (
               SELECT 1 FROM json_each(COALESCE(confianza -> '$.incidencias', '[]'))
               WHERE value ->> '$.severidad' IN ('bloquea', 'revision')
           )
           OR conflicto = 1)
),
claves_pag AS (
    SELECT doc_id, clave, MAX(puntaje IS NULL) AS sin_puntaje, MIN(puntaje) AS puntaje_min
    FROM filtrados GROUP BY doc_id, clave
    ORDER BY sin_puntaje DESC, puntaje_min, doc_id, clave LIMIT COALESCE(:limite, -1) OFFSET :offset
)
SELECT f.* FROM filtrados f JOIN claves_pag cp USING (doc_id, clave)
ORDER BY cp.sin_puntaje DESC, cp.puntaje_min, f.doc_id, f.clave, f.id"""
_PENDIENTES_CONTAR = """SELECT COUNT(*) FROM (
    SELECT 1 FROM v_pendiente_estado
    WHERE doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:doc_id IS NULL OR doc_id = :doc_id)
      AND (:tipo_dato IS NULL OR tipo_dato = :tipo_dato)
      AND (:calificadora IS NULL OR calificadora = :calificadora)
      AND (:cuit IS NULL OR cuit = :cuit)
      AND (:senal IS NULL OR EXISTS (SELECT 1 FROM json_each(senales) WHERE value = :senal))
      AND (:solo_conflictos = 0 OR conflicto = 1)
      AND (:solo_sin_resolver = 0 OR accion_humana IS NULL OR conflicto = 1)
      AND (es_rep = 1 OR informe_vigente = 0
           OR COALESCE(dato ->> '$.revision.estado', 'automatico') = 'pendiente'
           OR COALESCE(motivo, 'informe_pendiente') != 'informe_pendiente'
           OR EXISTS (
               SELECT 1 FROM json_each(COALESCE(confianza -> '$.incidencias', '[]'))
               WHERE value ->> '$.severidad' IN ('bloquea', 'revision')
           )
           OR conflicto = 1)
    GROUP BY doc_id, clave
)"""
_CUENTA_CONFLICTOS_FINAL = """SELECT
    (SELECT COUNT(*) FROM v_hecho_vigente
     WHERE conflicto = 1 AND doc_id NOT IN (SELECT value FROM json_each(:holdout)))
    + (SELECT COUNT(*) FROM v_nota_vigente
       WHERE conflicto = 1 AND doc_id NOT IN (SELECT value FROM json_each(:holdout)))
    + (SELECT COUNT(*) FROM v_factor_vigente
       WHERE conflicto = 1 AND doc_id NOT IN (SELECT value FROM json_each(:holdout)))"""
# A ciegas: sin `motivo`, `grupo` ni `version`, que dirían si el dato se auditó al azar o está en calibración.
_HISTORIAL = """SELECT id, doc_id, clave, decision AS accion, valor_corregido, campos_corregidos,
           valor_extraido, snapshot_extraido, senales_vistas, revisor, revisado_en, duracion_seg, notas
    FROM decision
    WHERE doc_id = :doc_id AND clave = :clave
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
    ORDER BY id DESC"""
_EVENTOS_NOTAS = """SELECT n.doc_id, i.cuit_efectivo AS cuit, i.calificadora,
           i.fecha_efectiva AS fecha_publicacion, n.instrumento, n.nota, n.perspectiva,
           n.rating_watch, n.accion, n.nota_anterior, n.conflicto
    FROM v_nota_vigente n JOIN v_informe_estado i USING (doc_id)
    WHERE i.vigente = 1
      AND i.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (n.accion IN ('upgraded', 'downgraded', 'withdrawn')
           OR n.rating_watch IS NOT NULL OR n.conflicto = 1)
      AND (:cuit IS NULL OR i.cuit_efectivo = :cuit)
      AND (:calificadora IS NULL OR i.calificadora = :calificadora)
    ORDER BY i.fecha_efectiva DESC, n.doc_id LIMIT 200"""
_CONTEO_EMISORES = """SELECT COUNT(DISTINCT cuit_efectivo) FROM v_informe_estado
    WHERE cuit_efectivo IS NOT NULL AND doc_id NOT IN (SELECT value FROM json_each(:holdout))"""
_CONTEO_HECHOS = """SELECT COUNT(*) FROM v_hecho_vigente h JOIN v_informe_vigente i USING (doc_id)
    WHERE i.doc_id NOT IN (SELECT value FROM json_each(:holdout))"""
_CONTEO_NOTAS = """SELECT COUNT(*) FROM v_nota_vigente n JOIN v_informe_vigente i USING (doc_id)
    WHERE i.doc_id NOT IN (SELECT value FROM json_each(:holdout))"""
_SUMA_DURACION = """SELECT COALESCE(SUM(duracion_seg), 0) FROM decision
    WHERE doc_id NOT IN (SELECT value FROM json_each(:holdout))"""


def _params_pend(f: FiltroPendientes, holdout: str) -> dict:
    return {"doc_id": f.doc_id, "tipo_dato": f.tipo_dato, "senal": f.senal,
            "calificadora": f.calificadora, "cuit": f.cuit,
            "solo_sin_resolver": int(f.solo_sin_resolver), "solo_conflictos": int(f.solo_conflictos),
            "limite": f.limite, "offset": f.offset, "holdout": holdout}


def contar_pendientes(
    conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None,
) -> int:
    """Cuenta ítems lógicos pendientes (agrupando `clave_repetida` por `(doc_id, clave)`)."""
    holdout = particion.holdout_json()
    sql_p = _params_pend(filtro or FiltroPendientes(), holdout)
    return conexion.execute(_PENDIENTES_CONTAR, sql_p).fetchone()[0]


def resumen_corpus(conexion: sqlite3.Connection) -> dict:
    """Totales del corpus (sin `holdout`), señales pendientes, duración y conflictos."""
    param = {"holdout": particion.holdout_json()}
    totales = dict(conexion.execute(_CONTEOS_INF, param).fetchone())
    pend_total = contar_pendientes(conexion, FiltroPendientes(solo_sin_resolver=True))
    return {
        "informes": {k: (v or 0) for k, v in totales.items()},
        "emisores": conexion.execute(_CONTEO_EMISORES, param).fetchone()[0],
        "hechos_vigentes": conexion.execute(_CONTEO_HECHOS, param).fetchone()[0],
        "notas_vigentes": conexion.execute(_CONTEO_NOTAS, param).fetchone()[0],
        "datos_pendientes": pend_total,
        "conflictos_datos": conexion.execute(_CUENTA_CONFLICTOS_FINAL, param).fetchone()[0],
        "duracion_revision_seg": conexion.execute(_SUMA_DURACION, param).fetchone()[0],
        "senales_informes": [(r["senal"], r["total"]) for r in conexion.execute(_SENALES_INF, param)],
        "senales_datos": [(r["senal"], r["total"]) for r in conexion.execute(_SENALES_DATOS, param)],
        "metodos_pendientes": [(r["metodo"], r["total"]) for r in conexion.execute(_METODOS, param)],
    }


def listar_informes(
    conexion: sqlite3.Connection, filtro: FiltroInformes | None = None,
) -> list[dict]:
    """Lista los informes desde `v_informe_estado` excluyendo `holdout`."""
    f = filtro or FiltroInformes()
    params = {"estado": f.estado_efectivo, "calificadora": f.calificadora, "cuit": f.cuit,
              "senal": f.senal, "solo_conflictos": int(f.solo_conflictos),
              "limite": f.limite, "offset": f.offset, "holdout": particion.holdout_json()}
    return [dict(fila) | {"senales": json.loads(fila["senales"])}
            for fila in conexion.execute(_INFORME_FILTRO, params)]


def listar_pendientes(
    conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None,
) -> list[dict]:
    """Devuelve los ítems de staging paginados (sin `holdout`) agrupando `clave_repetida`."""
    agrupados: dict[tuple[str, str], dict] = {}
    params = _params_pend(filtro or FiltroPendientes(), particion.holdout_json())
    for fila in conexion.execute(_PENDIENTES_PAG, params):
        clave_g = (fila["doc_id"], fila["clave"])
        dato, senales = json.loads(fila["dato"]), json.loads(fila["senales"])
        cols = set(fila.keys())
        conf = json.loads(fila["confianza"] or "{}") if "confianza" in cols else {}
        cand_cerr = fila["cerrado_candidato"] if "cerrado_candidato" in cols else None
        puntaje = fila["puntaje"] if "puntaje" in cols else None
        cand = {"pendiente_id": fila["id"], "ruta": fila["ruta"], "dato": dato,
                "pagina": fila["pagina"], "bloque_ref": fila["bloque_ref"],
                "metodo_extraccion": fila["metodo_extraccion"], "confianza": conf,
                "cerrado_candidato": None if cand_cerr is None else bool(cand_cerr), "puntaje": puntaje}
        if clave_g not in agrupados:
            campos = fila["campos_corregidos"]
            agrupados[clave_g] = dict(fila) | {
                "dato": dato, "senales": senales, "es_repetida": bool(fila["es_rep"]),
                "es_null": fila["ruta"].startswith(RUTA_NULL),
                "campos_corregidos": json.loads(campos) if campos else None, "candidatos": [cand],
                "confianza": conf, "cerrado_candidato": cand["cerrado_candidato"], "puntaje": puntaje,
            }
        else:
            agrupados[clave_g]["candidatos"].append(cand)
            agrupados[clave_g]["es_repetida"] = True
    return list(agrupados.values())


def historial_decisiones(
    conexion: sqlite3.Connection, doc_id: str, clave: str,
) -> list[dict]:
    """Devuelve el historial append-only en `decision` para `(doc_id, clave)` (sin `holdout`), a ciegas: sin
    motivo, grupo ni versión."""
    params = {"doc_id": doc_id, "clave": clave, "holdout": particion.holdout_json()}
    return [
        dict(r) | {
            "campos_corregidos": json.loads(r["campos_corregidos"]) if r["campos_corregidos"] else None,
            "snapshot_extraido": json.loads(r["snapshot_extraido"]) if r["snapshot_extraido"] else None,
            "senales_vistas": json.loads(r["senales_vistas"]),
        }
        for r in conexion.execute(_HISTORIAL, params)
    ]


def listar_alertas(
    conexion: sqlite3.Connection, filtro: FiltroAlertas | None = None,
) -> dict:
    """Las alertas del monitoreo (`v_alerta`, una por informe, con sus causas aceptadas en orden) y los
    eventos observables vigentes, sin `holdout`. En una base sin migrar al monitoreo (sin `v_alerta`), sin
    alertas y `monitoreo` en `False`."""
    f = filtro or FiltroAlertas()
    holdout_set = particion.holdout_ids()
    holdout = json.dumps(sorted(holdout_set))
    monitoreo = conexion.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'view' AND name = 'v_alerta'").fetchone() is not None
    alertas = [a | {"causas": leer.causas(conexion, a["id"])}
               for a in (leer.alertas(conexion, f.cuit, f.calificadora) if monitoreo else [])
               if a["doc_id"] not in holdout_set]
    eventos = []
    q_ev = {"cuit": f.cuit, "calificadora": f.calificadora, "holdout": holdout}
    for r in conexion.execute(_EVENTOS_NOTAS, q_ev):
        watch = f"watch_{r['rating_watch']}" if r["rating_watch"] else r["accion"]
        tipo = "conflicto_reproceso" if r["conflicto"] else watch
        sev = "alta" if r["conflicto"] or r["accion"] == "downgraded" else "media"
        eventos.append(AlertaResumen(
            doc_id=r["doc_id"], cuit=r["cuit"], calificadora=r["calificadora"],
            fecha_publicacion=r["fecha_publicacion"], tipo=tipo, severidad=sev,
            titulo=f"{tipo} · {r['nota']}",
            detalle=f"{r['instrumento'] or 'Emisor'}: {r['nota']} ({r['accion']})",
            origen="observacion_vigente",
        ).model_dump())
    return {"monitoreo": monitoreo, "alertas": alertas, "eventos_observables": eventos}
