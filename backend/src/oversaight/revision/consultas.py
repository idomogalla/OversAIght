"""Consultas de solo lectura para estado del corpus, bandeja HITL, auditoría y alertas."""
import json
import sqlite3

from oversaight.revision.modelos import AlertaResumen, FiltroAlertas, FiltroInformes, FiltroPendientes

_CONTEOS_INF = """SELECT
    COUNT(*) AS total,
    SUM(estado_efectivo = 'aprobado') AS aprobados,
    SUM(estado_efectivo = 'confirmado') AS confirmados,
    SUM(estado_efectivo = 'corregido') AS corregidos,
    SUM(estado_efectivo = 'pendiente') AS pendientes,
    SUM(estado_efectivo = 'excluido') AS excluidos,
    SUM(conflicto) AS conflictos
    FROM v_hitl_informe"""
_SENALES_INF = """SELECT s.value AS senal, COUNT(*) AS total
    FROM v_hitl_informe i, json_each(i.senales) s
    WHERE i.estado_efectivo = 'pendiente'
    GROUP BY 1 ORDER BY 2 DESC"""
_SENALES_DATOS = """SELECT s.value AS senal, COUNT(*) AS total
    FROM pendiente p
    LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
    LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
    , json_each(p.senales) s
    WHERE p.tipo_dato != 'informe' AND COALESCE(rh.accion, d.decision) IS NULL
    GROUP BY 1 ORDER BY 2 DESC"""
_METODOS = """SELECT COALESCE(metodo_extraccion, 'desconocido') AS metodo, COUNT(*) AS total
    FROM pendiente WHERE tipo_dato != 'informe' GROUP BY 1 ORDER BY 2 DESC"""
_INFORME_FILTRO = """SELECT i.*, (
        SELECT COUNT(*) FROM pendiente p
        LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
        LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
        WHERE p.doc_id = i.doc_id AND p.tipo_dato != 'informe'
          AND COALESCE(rh.accion, d.decision) IS NULL
          AND (COALESCE(p.dato ->> '$.revision.estado', 'automatico') = 'pendiente'
               OR EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida'))
    ) AS datos_pendientes
    FROM v_hitl_informe i
    WHERE (:estado IS NULL OR i.estado_efectivo = :estado)
      AND (:calificadora IS NULL OR i.calificadora = :calificadora)
      AND (:cuit IS NULL OR i.cuit_efectivo = :cuit)
      AND (:solo_conflictos = 0 OR i.conflicto = 1)
      AND (:senal IS NULL OR EXISTS (SELECT 1 FROM json_each(i.senales) WHERE value = :senal))
    ORDER BY COALESCE(i.fecha_efectiva, '') DESC, i.doc_id"""
_PENDIENTES_FILTRO = """SELECT p.id, p.doc_id, p.clave, p.tipo_dato, p.ruta, p.dato, p.senales,
           p.metodo_extraccion, p.pagina, p.bloque_ref, p.run_id,
           i.cuit_efectivo AS cuit, i.nombre_efectivo AS emisor, i.calificadora,
           i.fecha_efectiva AS fecha_publicacion, i.estado_efectivo AS estado_informe,
           i.vigente AS informe_vigente,
           rh.accion AS accion_humana, rh.campos_corregidos, rh.revisor, rh.revisado_en,
           d.decision AS decision_legado,
           CASE
               WHEN rh.id IS NOT NULL
                    AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
               THEN (
                   (p.tipo_dato = 'metrica' AND (
                       (rh.snapshot_extraido ->> '$.valor') IS NOT (p.dato ->> '$.value')
                       OR (rh.snapshot_extraido ->> '$.escala') IS NOT (p.dato ->> '$.scale')
                       OR (rh.snapshot_extraido ->> '$.fecha_cierre') IS NOT (p.dato ->> '$.period_end')
                   ))
                   OR (p.tipo_dato = 'nota' AND (
                       (rh.snapshot_extraido ->> '$.nota') IS NOT (p.dato ->> '$.rating')
                       OR (rh.snapshot_extraido ->> '$.instrumento') IS NOT (p.dato ->> '$.instrument')
                   ))
               )
               WHEN d.id IS NOT NULL THEN (
                   (p.tipo_dato = 'metrica' AND d.valor_extraido IS NOT (p.dato ->> '$.value'))
                   OR (p.tipo_dato = 'nota' AND d.valor_extraido IS NOT (p.dato ->> '$.rating'))
               )
               ELSE 0
           END AS conflicto
    FROM pendiente p
    JOIN v_hitl_informe i ON i.doc_id = p.doc_id
    LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
    LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
    WHERE p.tipo_dato != 'informe'
      AND (:doc_id IS NULL OR p.doc_id = :doc_id)
      AND (:tipo_dato IS NULL OR p.tipo_dato = :tipo_dato)
      AND (:calificadora IS NULL OR i.calificadora = :calificadora)
      AND (:cuit IS NULL OR i.cuit_efectivo = :cuit)
      AND (:senal IS NULL OR EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = :senal))
      AND (
          i.vigente = 0
          OR COALESCE(p.dato ->> '$.revision.estado', 'automatico') = 'pendiente'
          OR EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
          OR rh.id IS NOT NULL OR d.id IS NOT NULL
      )
    ORDER BY p.doc_id, p.clave, p.id"""
_CUENTA_CONFLICTOS_FINAL = """SELECT
    (SELECT COUNT(*) FROM v_hitl_hecho_vigente WHERE conflicto = 1)
    + (SELECT COUNT(*) FROM v_hitl_nota_vigente WHERE conflicto = 1)"""
_HISTORIAL = """SELECT id, doc_id, clave, tipo_dato, accion, campos_corregidos, snapshot_extraido,
           senales_vistas, revisor, revisado_en, duracion_seg, notas, 'revision_humana' AS origen
    FROM revision_humana WHERE doc_id = ? AND clave = ?
    ORDER BY id DESC"""
_HISTORIAL_DEC = """SELECT id, doc_id, clave, decision AS accion, valor_corregido, valor_extraido,
           revisor, revisado_en, notas, 'decision' AS origen
    FROM decision WHERE doc_id = ? AND clave = ?
    ORDER BY id DESC"""
_EVENTOS_NOTAS = """SELECT n.doc_id, i.cuit_efectivo AS cuit, i.calificadora,
           i.fecha_efectiva AS fecha_publicacion, n.instrumento, n.nota, n.perspectiva,
           n.rating_watch, n.accion, n.nota_anterior, n.conflicto
    FROM v_hitl_nota_vigente n JOIN v_hitl_informe i USING (doc_id)
    WHERE i.vigente = 1
      AND (
          n.accion IN ('upgraded', 'downgraded', 'withdrawn')
          OR n.rating_watch IS NOT NULL
          OR n.conflicto = 1
      )
      AND (:cuit IS NULL OR i.cuit_efectivo = :cuit)
      AND (:calificadora IS NULL OR i.calificadora = :calificadora)
    ORDER BY i.fecha_efectiva DESC, n.doc_id"""


def resumen_corpus(conexion: sqlite3.Connection) -> dict:
    """Totales del corpus, distribución de señales pendientes y conflictos tras reproceso."""
    totales = dict(conexion.execute(_CONTEOS_INF).fetchone())
    emisores = conexion.execute(
        "SELECT COUNT(DISTINCT cuit_efectivo) FROM v_hitl_informe WHERE cuit_efectivo IS NOT NULL",
    ).fetchone()[0]
    hechos = conexion.execute(
        "SELECT COUNT(*) FROM v_hitl_hecho_vigente h JOIN v_hitl_informe i USING (doc_id) WHERE i.vigente = 1"
    ).fetchone()[0]
    notas = conexion.execute(
        "SELECT COUNT(*) FROM v_hitl_nota_vigente n JOIN v_hitl_informe i USING (doc_id) WHERE i.vigente = 1"
    ).fetchone()[0]
    pend = listar_pendientes(conexion, FiltroPendientes(solo_sin_resolver=True))
    conflictos_datos = conexion.execute(_CUENTA_CONFLICTOS_FINAL).fetchone()[0]
    return {
        "informes": {k: (v or 0) for k, v in totales.items()},
        "emisores": emisores,
        "hechos_vigentes": hechos,
        "notas_vigentes": notas,
        "datos_pendientes": len(pend),
        "conflictos_datos": conflictos_datos,
        "senales_informes": [(r["senal"], r["total"]) for r in conexion.execute(_SENALES_INF)],
        "senales_datos": [(r["senal"], r["total"]) for r in conexion.execute(_SENALES_DATOS)],
        "metodos_pendientes": [(r["metodo"], r["total"]) for r in conexion.execute(_METODOS)],
    }


def listar_informes(conexion: sqlite3.Connection, filtro: FiltroInformes | None = None) -> list[dict]:
    """Lista los informes desde `v_hitl_informe` con filtros opcionales y sus señales."""
    f = filtro or FiltroInformes()
    params = {"estado": f.estado_efectivo, "calificadora": f.calificadora, "cuit": f.cuit,
              "senal": f.senal, "solo_conflictos": int(f.solo_conflictos)}
    filas = []
    for fila in conexion.execute(_INFORME_FILTRO, params):
        item = dict(fila) | {"senales": json.loads(fila["senales"])}
        filas.append(item)
    return filas


def _agrupar_pendiente(filas: list[sqlite3.Row]) -> list[dict]:
    agrupados: dict[tuple[str, str], dict] = {}
    for fila in filas:
        clave_g = (fila["doc_id"], fila["clave"])
        dato = json.loads(fila["dato"])
        senales = json.loads(fila["senales"])
        candidato = {"pendiente_id": fila["id"], "ruta": fila["ruta"], "dato": dato,
                     "pagina": fila["pagina"], "bloque_ref": fila["bloque_ref"],
                     "metodo_extraccion": fila["metodo_extraccion"]}
        if clave_g not in agrupados:
            campos = fila["campos_corregidos"]
            agrupados[clave_g] = dict(fila) | {
                "dato": dato, "senales": senales, "es_repetida": "clave_repetida" in senales,
                "campos_corregidos": json.loads(campos) if campos else None,
                "candidatos": [candidato],
            }
        else:
            agrupados[clave_g]["candidatos"].append(candidato)
            agrupados[clave_g]["es_repetida"] = True
    return list(agrupados.values())


def listar_pendientes(conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None) -> list[dict]:
    """Devuelve los ítems de staging agrupando `clave_repetida` por `(doc_id, clave)`."""
    f = filtro or FiltroPendientes()
    params = {"doc_id": f.doc_id, "tipo_dato": f.tipo_dato, "senal": f.senal,
              "calificadora": f.calificadora, "cuit": f.cuit}
    items = _agrupar_pendiente(conexion.execute(_PENDIENTES_FILTRO, params).fetchall())
    resultado = []
    for item in items:
        resuelto = item["accion_humana"] is not None or item["decision_legado"] is not None
        if f.solo_conflictos and not item["conflicto"]:
            continue
        if f.solo_sin_resolver and resuelto and not item["conflicto"]:
            continue
        if not item["es_repetida"] and item["informe_vigente"] and (
            (item["dato"].get("revision") or {}).get("estado", "automatico") != "pendiente"
        ) and not item["conflicto"]:
            continue
        resultado.append(item)
    return resultado


def historial_decisiones(conexion: sqlite3.Connection, doc_id: str, clave: str) -> list[dict]:
    """Devuelve el historial append-only de revisiones sobre `(doc_id, clave)` (más reciente primero)."""
    revs = [
        dict(r) | {
            "campos_corregidos": json.loads(r["campos_corregidos"]) if r["campos_corregidos"] else None,
            "snapshot_extraido": json.loads(r["snapshot_extraido"]),
            "senales_vistas": json.loads(r["senales_vistas"]),
        }
        for r in conexion.execute(_HISTORIAL, (doc_id, clave))
    ]
    if revs:
        return revs
    return [dict(r) for r in conexion.execute(_HISTORIAL_DEC, (doc_id, clave))]


def listar_alertas(conexion: sqlite3.Connection, filtro: FiltroAlertas | None = None) -> dict:
    """Lee alertas si existe la tabla `alerta` (D12) y eventos de monitoreo observables hoy."""
    f = filtro or FiltroAlertas()
    tiene_tabla = bool(conexion.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alerta'"
    ).fetchone())
    alertas: list[dict] = []
    if tiene_tabla:
        alertas = [dict(r) for r in conexion.execute("SELECT * FROM alerta ORDER BY rowid DESC LIMIT 200")]
    eventos = []
    for r in conexion.execute(_EVENTOS_NOTAS, {"cuit": f.cuit, "calificadora": f.calificadora}):
        watch = f"watch_{r['rating_watch']}" if r["rating_watch"] else r["accion"]
        tipo = "conflicto_reproceso" if r["conflicto"] else watch
        sev = "alta" if r["conflicto"] or r["accion"] == "downgraded" else "media"
        detalle = f"{r['instrumento'] or 'Emisor'}: {r['nota']} ({r['accion']})"
        eventos.append(AlertaResumen(
            doc_id=r["doc_id"], cuit=r["cuit"], calificadora=r["calificadora"],
            fecha_publicacion=r["fecha_publicacion"], tipo=tipo, severidad=sev,
            titulo=f"{tipo} · {r['nota']}", detalle=detalle, origen="observacion_vigente",
        ).model_dump())
    return {"motor_conectado": tiene_tabla, "alertas": alertas, "eventos_observables": eventos}
