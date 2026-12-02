"""Consultas de solo lectura sobre `decision` y vistas unificadas, excluyendo `holdout`."""
import json
import sqlite3
from collections import Counter, defaultdict
from decimal import Decimal

from oversaight import router
from oversaight.base import catalogo, leer
from oversaight.base.escribir import RUTA_NULL
from oversaight.revision.modelos import (
    AlertaResumen,
    FiltroAlertas,
    FiltroInformes,
    FiltroPendientes,
    FiltroReauditoria,
)

_CONTEOS_INF = """SELECT COUNT(*) AS total,
    SUM(estado_efectivo = 'aprobado') AS aprobados, SUM(estado_efectivo = 'confirmado') AS confirmados,
    SUM(estado_efectivo = 'corregido') AS corregidos, SUM(estado_efectivo = 'pendiente') AS pendientes,
    SUM(estado_efectivo = 'excluido') AS excluidos, SUM(conflicto) AS conflictos
    FROM v_informe_estado WHERE doc_id NOT IN (SELECT value FROM json_each(:holdout))"""
_SENALES_INF = """SELECT s.value AS senal, COUNT(*) AS total FROM v_informe_estado i, json_each(i.senales) s
    WHERE i.estado_efectivo = 'pendiente'
      AND i.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    GROUP BY 1 ORDER BY 2 DESC"""
# Sin resolver: sin decisión humana de ronda 1 (la `calculadora` sola no resuelve en `pendiente`).
_SENALES_DATOS = """SELECT s.value AS senal, COUNT(*) AS total FROM pendiente p, json_each(p.senales) s
    WHERE p.tipo_dato != 'informe' AND NOT EXISTS (SELECT 1 FROM decision h
        WHERE h.doc_id = p.doc_id AND h.clave = p.clave AND h.ronda = 1 AND h.revisor != 'calculadora')
      AND p.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    GROUP BY 1 ORDER BY 2 DESC"""
_METODOS = """SELECT COALESCE(metodo_extraccion, 'desconocido') AS metodo, COUNT(*) AS total
    FROM pendiente WHERE tipo_dato != 'informe'
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
    GROUP BY 1 ORDER BY 2 DESC"""
_INFORME_FILTRO = """SELECT i.*, (
        SELECT COUNT(*) FROM pendiente p
        WHERE p.doc_id = i.doc_id AND p.tipo_dato != 'informe' AND NOT EXISTS (SELECT 1 FROM decision h
            WHERE h.doc_id = p.doc_id AND h.clave = p.clave AND h.ronda = 1 AND h.revisor != 'calculadora')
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
    WHERE doc_id = :doc_id AND clave = :clave AND ronda = 1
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
    WHERE ronda = 1 AND doc_id NOT IN (SELECT value FROM json_each(:holdout))"""

# Re-auditables: la última decisión humana de ronda 1, con motivo del gate, sin segunda ronda, con el dato
# todavía en `pendiente` o en su tabla final y sin una decisión humana justo antes (esa ronda 1 vio la
# corrección anterior precargada, que la ronda 2 no puede ver a ciegas; la de la `calculadora` sí se muestra
# a las dos) ni con conflicto (se reextrajo y el dato ya no es el que vio la ronda 1).
_REAUDITORIA_CANDS = """SELECT d.doc_id, d.clave, d.revisor AS revisor_r1, d.motivo, d.grupo, d.version,
           i.cuit_efectivo AS cuit, i.nombre_efectivo AS emisor, i.calificadora,
           i.fecha_efectiva AS fecha_publicacion, i.estado_efectivo AS estado_informe,
           i.vigente AS informe_vigente, i.config_hash
    FROM decision d
    JOIN v_informe_estado i ON i.doc_id = d.doc_id
    WHERE d.ronda = 1
      AND d.revisor != 'calculadora'
      AND d.clave != 'informe'
      AND d.id = (
          SELECT MAX(x.id) FROM decision x
          WHERE x.doc_id = d.doc_id AND x.clave = d.clave
            AND x.ronda = 1 AND x.revisor != 'calculadora'
      )
      AND d.motivo IN ('auditoria_azar', 'candidato_en_calibracion')
      AND d.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND NOT EXISTS (
          SELECT 1 FROM decision r2
          WHERE r2.doc_id = d.doc_id AND r2.clave = d.clave AND r2.ronda = 2
      )
      AND NOT EXISTS (
          SELECT 1 FROM decision a
          WHERE a.id = (SELECT MAX(b.id) FROM decision b
                        WHERE b.doc_id = d.doc_id AND b.clave = d.clave AND b.ronda = 1 AND b.id < d.id)
            AND a.revisor != 'calculadora'
      )
      AND (EXISTS (SELECT 1 FROM pendiente p WHERE p.doc_id = d.doc_id AND p.clave = d.clave)
           OR EXISTS (SELECT 1 FROM hecho h WHERE h.doc_id = d.doc_id AND h.clave = d.clave)
           OR EXISTS (SELECT 1 FROM nota n WHERE n.doc_id = d.doc_id AND n.clave = d.clave)
           OR EXISTS (SELECT 1 FROM factor f WHERE f.doc_id = d.doc_id AND f.clave = d.clave))
      AND NOT EXISTS (SELECT 1 FROM v_pendiente_estado v
                      WHERE v.doc_id = d.doc_id AND v.clave = d.clave AND v.conflicto = 1)
      AND NOT EXISTS (SELECT 1 FROM v_hecho_vigente v
                      WHERE v.doc_id = d.doc_id AND v.clave = d.clave AND v.conflicto = 1)
      AND NOT EXISTS (SELECT 1 FROM v_nota_vigente v
                      WHERE v.doc_id = d.doc_id AND v.clave = d.clave AND v.conflicto = 1)
      AND NOT EXISTS (SELECT 1 FROM v_factor_vigente v
                      WHERE v.doc_id = d.doc_id AND v.clave = d.clave AND v.conflicto = 1)
      AND (:doc_id IS NULL OR d.doc_id = :doc_id)
      AND (:clave IS NULL OR d.clave = :clave)
      AND (:calificadora IS NULL OR i.calificadora = :calificadora)
    ORDER BY d.doc_id, d.clave"""
# Lo que la ronda 1 vio precargado de la `calculadora`: la decisión justo anterior a la última humana de
# ronda 1, si es de la `calculadora` (mismas columnas que la `previa` de `registrar_revision`).
_SUGERENCIA_CALCULADORA = """SELECT decision, valor_corregido, campos_corregidos, revisor FROM decision
    WHERE id = (SELECT MAX(b.id) FROM decision b
                WHERE b.doc_id = :doc_id AND b.clave = :clave AND b.ronda = 1
                  AND b.id < (SELECT MAX(h.id) FROM decision h
                              WHERE h.doc_id = :doc_id AND h.clave = :clave
                                AND h.ronda = 1 AND h.revisor != 'calculadora'))
      AND revisor = 'calculadora'"""

# Cada ronda 2 contra la ronda 1 que auditó: la última humana de ronda 1 anterior a ella (una decisión de
# ronda 1 posterior, p. ej. tras un conflicto, la ronda 2 no la vio).
_PARES_REAUDITORIA = """SELECT d1.doc_id, d1.clave, d1.motivo,
           d1.decision AS accion_1, d1.valor_corregido AS vc_1, d1.campos_corregidos AS cc_1,
           d1.revisor AS revisor_1,
           d2.decision AS accion_2, d2.valor_corregido AS vc_2, d2.campos_corregidos AS cc_2,
           d2.revisor AS revisor_2
    FROM decision d1
    JOIN decision d2 ON d2.doc_id = d1.doc_id AND d2.clave = d1.clave
    WHERE d1.ronda = 1 AND d1.revisor != 'calculadora'
      AND d1.id = (SELECT MAX(x.id) FROM decision x
                   WHERE x.doc_id = d1.doc_id AND x.clave = d1.clave
                     AND x.ronda = 1 AND x.revisor != 'calculadora' AND x.id < d2.id)
      AND d2.ronda = 2 AND d2.revisor != 'calculadora'
      AND d2.id = (SELECT MAX(y.id) FROM decision y
                   WHERE y.doc_id = d2.doc_id AND y.clave = d2.clave
                     AND y.ronda = 2 AND y.revisor != 'calculadora')
      AND d1.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    ORDER BY d1.doc_id, d1.clave"""

_SQL_FINAL = {
    "metrica": "SELECT * FROM hecho WHERE doc_id = ? AND clave = ?",
    "nota": "SELECT * FROM nota WHERE doc_id = ? AND clave = ?",
    "factor": "SELECT * FROM factor WHERE doc_id = ? AND clave = ?",
}
_CAMPOS_EVIDENCIA = {"pagina", "cita", "valor_literal", "estado_revision"}


def _params_pend(f: FiltroPendientes, holdout: str) -> dict:
    return {"doc_id": f.doc_id, "tipo_dato": f.tipo_dato, "senal": f.senal,
            "calificadora": f.calificadora, "cuit": f.cuit,
            "solo_sin_resolver": int(f.solo_sin_resolver), "solo_conflictos": int(f.solo_conflictos),
            "limite": f.limite, "offset": f.offset, "holdout": holdout}


def contar_pendientes(
    conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None,
) -> int:
    """Cuenta ítems lógicos pendientes (agrupando `clave_repetida` por `(doc_id, clave)`)."""
    holdout = catalogo.ocultos_json(conexion)
    sql_p = _params_pend(filtro or FiltroPendientes(), holdout)
    return conexion.execute(_PENDIENTES_CONTAR, sql_p).fetchone()[0]


def resumen_corpus(conexion: sqlite3.Connection) -> dict:
    """Totales del corpus (sin `holdout`), señales pendientes, duración y conflictos."""
    param = {"holdout": catalogo.ocultos_json(conexion)}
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
              "limite": f.limite, "offset": f.offset, "holdout": catalogo.ocultos_json(conexion)}
    return [dict(fila) | {"senales": json.loads(fila["senales"])}
            for fila in conexion.execute(_INFORME_FILTRO, params)]


def _cand_pendiente(fila: sqlite3.Row, *, con_puntaje: bool = True) -> dict:
    dato = json.loads(fila["dato"])
    cols = set(fila.keys())
    conf = json.loads(fila["confianza"] or "{}") if "confianza" in cols else {}
    cand_cerr = fila["cerrado_candidato"] if "cerrado_candidato" in cols else None
    puntaje = fila["puntaje"] if con_puntaje and "puntaje" in cols else None
    return {
        "pendiente_id": fila["id"], "ruta": fila["ruta"], "dato": dato,
        "pagina": fila["pagina"], "bloque_ref": fila["bloque_ref"],
        "metodo_extraccion": fila["metodo_extraccion"], "confianza": conf,
        "cerrado_candidato": None if cand_cerr is None else bool(cand_cerr), "puntaje": puntaje,
    }


def listar_pendientes(
    conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None,
) -> list[dict]:
    """Devuelve los ítems de staging paginados (sin `holdout`) agrupando `clave_repetida`."""
    agrupados: dict[tuple[str, str], dict] = {}
    params = _params_pend(filtro or FiltroPendientes(), catalogo.ocultos_json(conexion))
    for fila in conexion.execute(_PENDIENTES_PAG, params):
        clave_g = (fila["doc_id"], fila["clave"])
        senales = json.loads(fila["senales"])
        cand = _cand_pendiente(fila, con_puntaje=True)
        if clave_g not in agrupados:
            campos = fila["campos_corregidos"]
            agrupados[clave_g] = dict(fila) | {
                "dato": cand["dato"], "senales": senales, "es_repetida": bool(fila["es_rep"]),
                "es_null": fila["ruta"].startswith(RUTA_NULL),
                "campos_corregidos": json.loads(campos) if campos else None, "candidatos": [cand],
                "confianza": cand["confianza"], "cerrado_candidato": cand["cerrado_candidato"],
                "puntaje": cand["puntaje"],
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
    params = {"doc_id": doc_id, "clave": clave, "holdout": catalogo.ocultos_json(conexion)}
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
    holdout_set = catalogo.ocultos(conexion)
    holdout = json.dumps(sorted(holdout_set))
    monitoreo = conexion.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'view' AND name = 'v_alerta'").fetchone() is not None
    alertas = []
    for alerta in leer.alertas(conexion, f.cuit, f.calificadora) if monitoreo else ():
        if alerta["doc_id"] in holdout_set or alerta["doc_id_anterior"] in holdout_set:
            continue
        causas = leer.causas(conexion, alerta["id"])
        if all(c["doc_id"] not in holdout_set for c in causas):
            alertas.append(alerta | {"causas": causas})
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


def _tipo_dato_clave(clave: str) -> str | None:
    if clave == "informe":
        return "informe"
    for pref, tipo in (("metrica|", "metrica"), ("null|metricas|", "metrica"),
                       ("nota|", "nota"), ("null|notas|", "nota"),
                       ("factor|", "factor"), ("null|factores|", "factor")):
        if clave.startswith(pref):
            return tipo
    return None


def _item_desde_pendiente(conexion: sqlite3.Connection, meta: dict, tipo_dato: str) -> dict | None:
    filas = conexion.execute(
        "SELECT * FROM pendiente WHERE doc_id = ? AND clave = ? AND tipo_dato = ? ORDER BY id",
        (meta["doc_id"], meta["clave"], tipo_dato),
    ).fetchall()
    if not filas:
        return None
    prim = filas[0]
    senales = json.loads(prim["senales"])
    cands = [_cand_pendiente(f, con_puntaje=False) for f in filas]
    return meta | {
        "id": prim["id"], "tipo_dato": tipo_dato, "ruta": prim["ruta"], "dato": cands[0]["dato"],
        "senales": senales, "metodo_extraccion": prim["metodo_extraccion"],
        "pagina": prim["pagina"], "bloque_ref": prim["bloque_ref"], "run_id": prim["run_id"],
        "es_repetida": len(filas) > 1 or "clave_repetida" in senales,
        "es_null": prim["ruta"].startswith(RUTA_NULL), "campos_corregidos": None,
        "candidatos": cands, "confianza": cands[0]["confianza"],
        "cerrado_candidato": cands[0]["cerrado_candidato"], "conflicto": 0,
    }


def _dato_desde_final(fila: sqlite3.Row, tipo_dato: str) -> dict:
    evidencia = json.loads(fila["evidencia"])
    if tipo_dato == "metrica":
        return {
            "metric": fila["concepto"], "label_original": fila["etiqueta_original"],
            "value_raw": fila["valor_literal"], "value": fila["valor"], "kind": fila["tipo"],
            "currency": fila["moneda"], "scale": fila["escala"], "currency_basis": fila["base_monetaria"],
            "period_raw": fila["periodo_original"], "period_end": fila["fecha_cierre"],
            "period_months": fila["meses"], "period_type": fila["tipo_periodo"],
            "origin": fila["origen"], "evidence": evidencia,
        }
    if tipo_dato == "nota":
        return {
            "instrument": fila["instrumento"], "instrument_type": fila["tipo_instrumento"],
            "currency_scope": fila["alcance_moneda"], "rating": fila["nota"],
            "outlook": fila["perspectiva"], "rating_watch": fila["rating_watch"],
            "action": fila["accion"], "evidence": evidencia,
        }
    return {
        "kind": fila["tipo"], "category": fila["categoria"], "polarity": fila["polaridad"],
        "statement": fila["enunciado"], "origin": fila["origen"], "evidence": evidencia,
    }


def _item_desde_final(conexion: sqlite3.Connection, meta: dict, tipo_dato: str) -> dict | None:
    fila = conexion.execute(_SQL_FINAL[tipo_dato], (meta["doc_id"], meta["clave"])).fetchone()
    if fila is None:
        return None
    return meta | {
        "id": fila["id"], "tipo_dato": tipo_dato, "ruta": tipo_dato,
        "dato": _dato_desde_final(fila, tipo_dato), "senales": [],
        "metodo_extraccion": fila["metodo_extraccion"], "pagina": fila["pagina"],
        "bloque_ref": fila["bloque_ref"], "run_id": None, "es_repetida": False,
        "es_null": False, "campos_corregidos": None, "candidatos": [], "confianza": {},
        "cerrado_candidato": None, "conflicto": 0,
    }


def sugerencia_calculadora(conexion: sqlite3.Connection, doc_id: str, clave: str) -> sqlite3.Row | None:
    """El valor de la `calculadora` que la ronda 1 vio precargado, o `None`: la ronda 2 parte de lo mismo."""
    return conexion.execute(_SUGERENCIA_CALCULADORA, {"doc_id": doc_id, "clave": clave}).fetchone()


def _armar_item_reauditoria(
    conexion: sqlite3.Connection, fila: sqlite3.Row, revisor_actual: str | None,
) -> dict:
    tipo_dato = _tipo_dato_clave(fila["clave"])
    revisor_act = (revisor_actual or "").strip().casefold()
    meta = {
        "doc_id": fila["doc_id"], "clave": fila["clave"], "cuit": fila["cuit"],
        "emisor": fila["emisor"], "calificadora": fila["calificadora"],
        "fecha_publicacion": fila["fecha_publicacion"], "estado_informe": fila["estado_informe"],
        "informe_vigente": fila["informe_vigente"], "config_hash": fila["config_hash"],
        "mismo_revisor": bool(revisor_act and fila["revisor_r1"].strip().casefold() == revisor_act),
    }
    item = _item_desde_pendiente(conexion, meta, tipo_dato) or _item_desde_final(conexion, meta, tipo_dato)
    if sugerencia := sugerencia_calculadora(conexion, fila["doc_id"], fila["clave"]):
        campos = sugerencia["campos_corregidos"]
        item |= {"revisor": "calculadora", "campos_corregidos": json.loads(campos) if campos else None}
    return item


def _filas_reauditoria(
    conexion: sqlite3.Connection, f: FiltroReauditoria, config: router.ConfigAutonomia | None,
    clave: str | None = None,
) -> list[sqlite3.Row]:
    cfg = config or router.cargar_config()
    params = {"doc_id": f.doc_id, "clave": clave, "calificadora": f.calificadora,
              "holdout": catalogo.ocultos_json(conexion)}
    return [
        fila for fila in conexion.execute(_REAUDITORIA_CANDS, params)
        if (tipo := _tipo_dato_clave(fila["clave"])) not in (None, "informe")
        and (f.tipo_dato is None or tipo == f.tipo_dato)
        and router.sorteado(cfg.semilla_reauditoria, fila["doc_id"], fila["clave"], cfg.tasa_reauditoria)
    ]


def candidato_reauditoria(
    conexion: sqlite3.Connection, doc_id: str, clave: str, config: router.ConfigAutonomia | None = None,
) -> sqlite3.Row | None:
    """La decisión de ronda 1 que se re-audita, si el dato está hoy en la cola de re-auditoría."""
    filas = _filas_reauditoria(conexion, FiltroReauditoria(doc_id=doc_id), config, clave)
    return filas[0] if filas else None


def contar_reauditoria(
    conexion: sqlite3.Connection, filtro: FiltroReauditoria | None = None,
    config: router.ConfigAutonomia | None = None,
) -> int:
    """Cuenta ítems sorteados para segunda ronda a ciegas (sin `holdout`)."""
    return len(_filas_reauditoria(conexion, filtro or FiltroReauditoria(), config))


def listar_reauditoria(
    conexion: sqlite3.Connection, filtro: FiltroReauditoria | None = None,
    config: router.ConfigAutonomia | None = None,
) -> list[dict]:
    """Lista ítems sorteados de ronda 1 para re-auditoría a ciegas, sin decisión ni revisor previos (solo la
    sugerencia de la `calculadora`, si la ronda 1 también la vio)."""
    f = filtro or FiltroReauditoria()
    fin = None if f.limite is None else f.offset + f.limite
    filas = _filas_reauditoria(conexion, f, config)[f.offset:fin]
    return [_armar_item_reauditoria(conexion, fila, f.revisor_actual) for fila in filas]


def _campos_comparables(
    accion: str, valor_corr: str | None, campos_json: str | None, tipo: str | None,
) -> dict:
    if accion in ("confirmar", "no_esta"):
        return {}
    campos = json.loads(campos_json or "{}")
    if valor_corr is not None:
        clave_val = "valor" if tipo == "metrica" else ("nota" if tipo == "nota" else None)
        if clave_val and clave_val not in campos:
            campos[clave_val] = valor_corr
    limpio = {}
    for k, v in campos.items():
        if k in _CAMPOS_EVIDENCIA or v is None:
            continue
        limpio[k] = Decimal(str(v)) if k == "valor" else (v.strip() if isinstance(v, str) else v)
    return limpio


def _kappa_accion(acciones: list[tuple[str, str]]) -> float | None:
    n = len(acciones)
    if n == 0:
        return None
    po = sum(a1 == a2 for a1, a2 in acciones) / n
    c1, c2 = Counter(a1 for a1, _ in acciones), Counter(a2 for _, a2 in acciones)
    pe = sum((c1[k] / n) * (c2[k] / n) for k in set(c1) | set(c2))
    return None if 1.0 - pe <= 1e-12 else (po - pe) / (1.0 - pe)


def _resumen_pares(pares: list[tuple[str, str, bool, bool]]) -> dict:
    n = len(pares)
    if n == 0:
        return {"n": 0, "coinciden_accion": 0, "acuerdo_accion": None, "kappa_accion": None,
                "coinciden_exacto": 0, "acuerdo_exacto": None, "mismo_revisor": 0}
    coinc_acc = sum(a1 == a2 for a1, a2, _, _ in pares)
    coinc_ex = sum(ex for _, _, ex, _ in pares)
    mismo = sum(m for _, _, _, m in pares)
    return {
        "n": n, "coinciden_accion": coinc_acc, "acuerdo_accion": coinc_acc / n,
        "kappa_accion": _kappa_accion([(a1, a2) for a1, a2, _, _ in pares]),
        "coinciden_exacto": coinc_ex, "acuerdo_exacto": coinc_ex / n, "mismo_revisor": mismo,
    }


def acuerdo_revisores(conexion: sqlite3.Connection) -> dict:
    """Mide el acuerdo entre primera y segunda ronda (acción, kappa de Cohen y exacto), sin `holdout`."""
    total, por_tipo, por_motivo = [], defaultdict(list), defaultdict(list)
    for r in conexion.execute(_PARES_REAUDITORIA, {"holdout": catalogo.ocultos_json(conexion)}):
        tipo = _tipo_dato_clave(r["clave"]) or "desconocido"
        c1 = _campos_comparables(r["accion_1"], r["vc_1"], r["cc_1"], tipo)
        c2 = _campos_comparables(r["accion_2"], r["vc_2"], r["cc_2"], tipo)
        exacto = r["accion_1"] == r["accion_2"] and c1 == c2
        mismo = r["revisor_1"].strip().casefold() == r["revisor_2"].strip().casefold()
        par = (r["accion_1"], r["accion_2"], exacto, mismo)
        total.append(par)
        por_tipo[tipo].append(par)
        por_motivo[r["motivo"] or "sin_motivo"].append(par)
    return {
        "total": _resumen_pares(total),
        "por_tipo_dato": {k: _resumen_pares(v) for k, v in sorted(por_tipo.items())},
        "por_motivo": {k: _resumen_pares(v) for k, v in sorted(por_motivo.items())},
    }


def _linea_acuerdo(etiqueta: str, datos: dict) -> str:
    kappa = "—" if datos["kappa_accion"] is None else f"{datos['kappa_accion']:.2f}"
    return (f"{etiqueta} (n={datos['n']}): acción={datos['acuerdo_accion']:.1%} | "
            f"exacto={datos['acuerdo_exacto']:.1%} | kappa={kappa}")


def formatear_acuerdo(acuerdo: dict) -> list[str]:
    """Líneas legibles de acuerdo entre revisores para `oversaight autonomia`."""
    if acuerdo["total"]["n"] == 0:
        return []
    lineas = [_linea_acuerdo("Re-auditoría", acuerdo["total"])]
    lineas += [_linea_acuerdo(f"  tipo {k}", v) for k, v in acuerdo["por_tipo_dato"].items()]
    lineas += [_linea_acuerdo(f"  motivo {k}", v) for k, v in acuerdo["por_motivo"].items()]
    return lineas
