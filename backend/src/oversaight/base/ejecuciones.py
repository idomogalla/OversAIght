"""Escritura de una ejecución del monitoreo en la base (`monitoreo` y `monitoreo_causa`) desde el contenido de
su JSON (`runs/<run_id>/alertas/<doc_id>.json`), en una transacción.

Una ejecución nunca se reemplaza: si `(run_id, doc_id)` ya está, se saltea, así que recargar una corrida no la
duplica. Si algo falla, `ROLLBACK`: no quedan filas a medias. Solo se lee el formato del JSON posterior a D0i.
"""
import json
import sqlite3

from oversaight import rutas
from oversaight.base import catalogo

_MONITOREO = """INSERT INTO monitoreo
    (run_id, extraccion_id, ejecutado_en, mlflow_run_id, doc_id, cuit, calificadora, fecha_publicacion,
     doc_id_anterior, fecha_anterior, motivo, comparaciones, resumen, resumen_origen, causas_propuestas,
     rondas_de_control, modelo, version_prompt, versiones_skills, llamadas, tokens_entrada, tokens_salida,
     costo_usd, duracion_ms, duracion_llm_ms)
    VALUES (:run_id, :extraccion_id, :ejecutado_en, :mlflow_run_id, :doc_id, :cuit, :calificadora,
     :fecha_publicacion, :doc_id_anterior, :fecha_anterior, :motivo, :comparaciones, :resumen,
     :resumen_origen, :causas_propuestas, :rondas_de_control, :modelo, :version_prompt, :versiones_skills,
     :llamadas, :tokens_entrada, :tokens_salida, :costo_usd, :duracion_ms, :duracion_llm_ms)"""
_CAUSA = """INSERT INTO monitoreo_causa
    (monitoreo_id, orden, aceptada, enunciado, doc_id, pagina, cita, error, ronda, posicion)
    VALUES (:monitoreo_id, :orden, :aceptada, :enunciado, :doc_id, :pagina, :cita, :error, :ronda,
     :posicion)"""


def _seleccion(conexion: sqlite3.Connection, esperar_previos: int | None, doc_id: str | None,
               monitoreadas: bool) -> list[sqlite3.Row]:
    """Extracciones visibles con o sin monitoreo propio. La tarea espera el completado del nuevo y de sus
    antecedentes."""
    catalogo.exigir(conexion)
    if monitoreadas:
        consulta = """SELECT c.doc_id, u.motivo, u.doc_id_anterior, u.comparaciones FROM catalogo c
            JOIN v_ultimo_monitoreo u ON u.doc_id = c.doc_id AND u.extraccion_id = c.extraccion_id
            WHERE (:produccion OR c.split NOT IN ('test','holdout'))"""
    else:
        consulta = """SELECT c.doc_id FROM catalogo c WHERE c.extraccion_id IS NOT NULL
            AND (:produccion OR c.split NOT IN ('test','holdout'))
            AND NOT EXISTS (SELECT 1 FROM monitoreo m
                            WHERE m.doc_id = c.doc_id AND m.extraccion_id = c.extraccion_id)"""
    parametros = {"produccion": rutas.produccion(), "previos": esperar_previos, "doc": doc_id}
    if esperar_previos is not None:
        consulta += """ AND c.completado_id = c.extraccion_id AND NOT EXISTS (
            SELECT 1 FROM (SELECT p.extraccion_id, p.completado_id FROM catalogo p
                WHERE p.cuit=c.cuit AND p.calificadora=c.calificadora AND p.fecha<c.fecha
                AND (:produccion OR p.split NOT IN ('test','holdout'))
                ORDER BY p.fecha DESC, p.doc_id DESC LIMIT :previos)
            WHERE extraccion_id IS NULL OR completado_id IS NOT extraccion_id)"""
    if doc_id is not None:
        consulta += " AND c.doc_id = :doc"
    consulta += " ORDER BY c.cuit, c.fecha, c.doc_id"
    return conexion.execute(consulta, parametros).fetchall()


def pendientes(conexion: sqlite3.Connection, esperar_previos: int | None,
               doc_id: str | None = None) -> list[str]:
    """Extracciones visibles sin monitoreo."""
    return [fila[0] for fila in _seleccion(conexion, esperar_previos, doc_id, monitoreadas=False)]


def monitoreadas(conexion: sqlite3.Connection, esperar_previos: int | None,
                 doc_id: str | None = None) -> dict[str, tuple[str, str | None, list[dict]]]:
    """Extracciones visibles ya monitoreadas, con el motivo, el anterior y las comparaciones del último
    resultado. Una revisión humana no cambia la extracción: el lote vuelve a detectar con esto."""
    filas = _seleccion(conexion, esperar_previos, doc_id, monitoreadas=True)
    return {doc: (motivo, anterior, json.loads(comparaciones or "[]"))
            for doc, motivo, anterior, comparaciones in filas}


def _ms(segundos: float | None) -> int | None:
    return None if segundos is None else round(segundos * 1000)


def _comparaciones(datos: dict) -> list[dict]:
    """Las notas que comparó la detección: cada nota de `nuevo` cuyo tipo y alcance están también en el
    anterior (`previos[0]`), con las dos notas y sus notches."""
    if "notas" not in datos["nuevo"]:
        raise ValueError("el JSON tiene el formato anterior a D0i (sin `nuevo.notas`): no se carga")
    anteriores = {(n["tipo_instrumento"], n["alcance_moneda"]): n
                  for n in (datos["previos"][0]["notas"] if datos["previos"] else [])}
    return [{"tipo": "nota", "tipo_instrumento": n["tipo_instrumento"], "alcance_moneda": n["alcance_moneda"],
             "instrumento": n["instrumento"],
             "anterior": {c: anterior[c] for c in ("nota", "perspectiva")},
             "nueva": {c: n[c] for c in ("nota", "perspectiva")}, "notches": n["notches"]}
            for n in datos["nuevo"]["notas"]
            if (anterior := anteriores.get((n["tipo_instrumento"], n["alcance_moneda"]))) is not None]


def _fila_monitoreo(run_id: str, datos: dict) -> dict:
    """La fila de `monitoreo` desde el contenido del JSON."""
    comparadas = _comparaciones(datos)
    nuevo, anterior = datos["nuevo"], (datos["previos"] or [{}])[0]
    resumen, uso, versiones = datos.get("resumen") or {}, datos.get("uso") or {}, datos["versiones"]
    return {"run_id": run_id, "ejecutado_en": datos.get("ejecutado_en"),
            "extraccion_id": datos.get("extraccion_id"),
            "mlflow_run_id": datos.get("mlflow_run_id"), "doc_id": datos["doc_id"], "cuit": nuevo.get("cuit"),
            "calificadora": nuevo["calificadora"], "fecha_publicacion": nuevo["fecha_publicacion"],
            "doc_id_anterior": anterior.get("doc_id"), "fecha_anterior": anterior.get("fecha_publicacion"),
            "motivo": datos["motivo"], "comparaciones": json.dumps(comparadas, ensure_ascii=False),
            "resumen": resumen.get("texto"), "resumen_origen": resumen.get("origen"),
            "causas_propuestas": datos.get("causas_propuestas"),
            "rondas_de_control": datos.get("rondas_de_control"), "modelo": datos["modelo"]["modelo"],
            "version_prompt": versiones.get("prompt"),
            "versiones_skills": json.dumps(versiones["skills"]) if "skills" in versiones else None,
            "llamadas": uso.get("llamadas"), "tokens_entrada": uso.get("tokens_entrada"),
            "tokens_salida": uso.get("tokens_salida"), "costo_usd": uso.get("costo_usd"),
            "duracion_ms": _ms(datos.get("duracion_s")), "duracion_llm_ms": _ms(uso.get("duracion_llm_s"))}


def _causas(datos: dict) -> list[dict]:
    """Las filas de `monitoreo_causa`: las aceptadas y las descartadas, cada una con su posición en su lista;
    la ronda y la posición de un descarte salen de su `id` «ronda-posición»."""
    filas = []
    for aceptada, lista in ((1, "causas"), (0, "causas_descartadas")):
        for orden, causa in enumerate(datos.get(lista, []), start=1):
            ronda, posicion = map(int, causa["id"].split("-")) if not aceptada else (None, None)
            filas.append({"orden": orden, "aceptada": aceptada, "enunciado": causa["enunciado"],
                          "doc_id": causa["doc_id"], "pagina": causa["pagina"], "cita": causa["cita"],
                          "error": causa.get("error"), "ronda": ronda, "posicion": posicion})
    return filas


def escribir(conexion: sqlite3.Connection, run_id: str, datos: dict) -> dict:
    """Escribe una ejecución del monitoreo (el contenido de su JSON) y sus causas, en una transacción. Si
    `(run_id, doc_id)` ya está, no escribe nada. Devuelve si la escribió y cuántas causas."""
    fila, causas = _fila_monitoreo(run_id, datos), _causas(datos)
    conexion.execute("BEGIN IMMEDIATE")
    try:
        if conexion.execute("SELECT 1 FROM monitoreo WHERE run_id = ? AND doc_id = ?",
                            (run_id, datos["doc_id"])).fetchone():
            conexion.execute("ROLLBACK")
            return {"escrito": False, "causas": 0}
        monitoreo_id = conexion.execute(_MONITOREO, fila).lastrowid
        conexion.executemany(_CAUSA, [c | {"monitoreo_id": monitoreo_id} for c in causas])
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    return {"escrito": True, "causas": len(causas)}
