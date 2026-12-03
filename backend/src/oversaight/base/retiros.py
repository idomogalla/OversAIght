"""Conciliación de los UUID de una extracción, dentro de la transacción de completado o revisión."""
import json
import sqlite3
from collections import defaultdict
from datetime import datetime

from oversaight.base import claves, leer, propuestas

_TABLAS = {"metrica": "metrica", "nota": "calificacion", "factor": "factor"}
_VISTA = {"cuit", "calificadora", "fecha_publicacion", "estado"}
_TEMPORALES = {"repetido", "conflicto_humano"}


def _ruteo(conexion, tabla, fila, cambio, ejecucion_id):
    """Agrega un ruteo. La versión siguiente incluye las reauditorías aunque no sean vigentes."""
    if fila["etapa"] == "ruteo" and all(fila[k] == v for k, v in cambio.items()):
        return 0
    columna = f"{tabla}_id"
    ultima = conexion.execute(f"SELECT MAX(version) FROM {tabla} WHERE {columna} = ?",  # noqa: S608
                              (fila[columna],)).fetchone()[0]
    nueva = {k: v for k, v in fila.items() if k not in _VISTA} | cambio | {
        "etapa": "ruteo", "version": ultima + 1, "ejecucion_id": ejecucion_id,
        "creado_en": datetime.now().isoformat(timespec="seconds"), "autor": None,
        "notas": None, "duracion_seg": None}
    conexion.execute(f"INSERT INTO {tabla} ({', '.join(nueva)}) VALUES "  # noqa: S608
                     f"({', '.join(':' + k for k in nueva)})", nueva)
    return 1


def _decision(ruteo, motivo, confianza):
    return {"ruteo": ruteo, "motivo": motivo, "confianza": json.dumps(confianza, ensure_ascii=False),
            "cerrado_candidato": None, "puntaje": None}


def _respondidas(conexion, doc_id, pedidos):
    """Comprueba bajo el bloqueo que las respuestas aplicadas siguen siendo las de estas huellas."""
    if not pedidos:
        return {}
    vigentes = propuestas.vigentes(conexion, doc_id, {clave: h for clave, (h, _) in pedidos.items()})
    if any(vigentes.get(clave, {}).get("id") != prop_id for clave, (_, prop_id) in pedidos.items()):
        raise ValueError(f"las propuestas de {doc_id} cambiaron al escribir: volvé a completar")
    return {clave: p["id"] for clave, p in vigentes.items() if p["respondida"]}


def _ausentes(conexion, tabla, doc_id, presentes, respondidas):
    """UUID del LLM cuya respuesta vigente dejó de traerlos. Conserva los que revisó una persona."""
    filas = conexion.execute(
        f"SELECT v.*, p.clave FROM v_{tabla}_vigente v JOIN propuesta_llm p "  # noqa: S608
        "ON p.id = v.propuesta_id WHERE v.doc_id = ? AND v.decision IS NULL AND (v.ruta GLOB 'metrics+*' "
        "OR v.ruta GLOB 'ratings+*' OR v.ruta GLOB 'factors+*' OR v.ruta GLOB 'null:*')", (doc_id,))
    for fila in map(dict, filas):
        propuesta = respondidas.get(fila.pop("clave"))
        if propuesta and fila[f"{tabla}_id"] not in presentes:
            yield fila, propuesta


def _reemplazos(conexion, tabla, doc_id, presentes):
    """UUID que finalmente representa cada valor de la respuesta, después de conciliar repetidos."""
    enlaces = defaultdict(set)
    for fila in conexion.execute(
        f"SELECT * FROM v_{tabla}_vigente WHERE doc_id = ? AND ruta NOT GLOB 'null:*'", (doc_id,)):  # noqa: S608
        identidad = fila[f"{tabla}_id"]
        propuesta = presentes.get(identidad)
        if propuesta and fila["estado"] != "descartado":
            repetida = fila["estado"] == "retirado" and fila["motivo"] == "repetido"
            ganador = json.loads(fila["confianza"])["igual_a"] if repetida else identidad
            enlaces[propuesta].add(ganador)
    return enlaces


def conciliar_completado(conexion, comun, items, pedidos):
    """Retira agregados ausentes antes de elegir los ganadores y vincula cada null al ganador final."""
    doc_id, run_id = comun["doc_id"], comun["ejecucion_id"]
    respondidas = _respondidas(conexion, doc_id, pedidos)
    versiones = 0
    retiro = _decision("retirar", "sin_propuesta", {})
    for tipo, tabla in _TABLAS.items():
        presentes = {i["dato_id"]: i["propuesta_id"] for i in items if i["tipo"] == tipo}
        nulos = []
        for fila, propuesta in list(_ausentes(conexion, tabla, doc_id, presentes, respondidas)):
            if fila["ruta"].startswith("null:"):
                nulos.append((fila, propuesta))
            else:
                versiones += _ruteo(conexion, tabla, fila, retiro, run_id)
        versiones += conciliar(conexion, doc_id, tipo, run_id)
        if nulos:
            enlaces = _reemplazos(conexion, tabla, doc_id, presentes)
            for fila, propuesta in nulos:
                candidatos = enlaces[propuesta]
                confianza = {"reemplazado_por": next(iter(candidatos))} if len(candidatos) == 1 else {}
                cambio = _decision("retirar", "sin_propuesta", confianza)
                versiones += _ruteo(conexion, tabla, fila, cambio, run_id)
    return versiones


def _prioridad(f):
    ruta = f["ruta"]
    indice = int(ruta.split("[")[1][:-1]) if ruta.endswith("]") and "[" in ruta else float("inf")
    limpia = f["metodo_extraccion"] == "regla" and f["propuesta_id"] is None and f["marca"] is None
    return (f["decision"] is None, not (f["decision"] or limpia), indice)


def _decisiones(grupo, columna, revisado_en):
    """Decisiones automáticas para los UUID repetidos y los revisados que se contradicen. Una revisión humana
    alcanza: si dos discrepan, queda la más reciente y las demás se retiran con `conflicto_resuelto`."""
    revisados = [f for copias in grupo.values() for f in copias if f["decision"]]
    conflicto = sum(any(f["decision"] for f in copias) for copias in grupo.values()) > 1
    ultima = max(revisados, key=lambda f: revisado_en[f[columna]])[columna] if conflicto else None
    # Cada UUID, con la copia que queda de su contenido: `reemplazado_por` apunta a la que no se retira.
    ganador_de = {f[columna]: min(copias, key=_prioridad)[columna]
                  for copias in grupo.values() for f in copias}
    decisiones = {}
    for copias in grupo.values():
        ganador = ganador_de[copias[0][columna]]
        gana = any(f[columna] == ultima for f in copias)
        for f in copias:
            identidad = f[columna]
            if conflicto and f["decision"] and not gana:
                decisiones[identidad] = _decision("retirar", "conflicto_resuelto",
                                                  {"reemplazado_por": ganador_de[ultima]})
            elif identidad != ganador:
                decisiones[identidad] = _decision("retirar", "repetido", {"igual_a": ganador})
    return decisiones


def _revisado_en(conexion, tabla, grupo):
    """El orden en que revisó una persona cada UUID revisado del grupo: el `rowid` de su última versión
    `revision` (dos revisiones del mismo segundo también quedan ordenadas)."""
    columna = f"{tabla}_id"
    return {f[columna]: conexion.execute(
        f"SELECT COALESCE(MAX(rowid), 0) FROM {tabla} "  # noqa: S608
        f"WHERE {columna} = ? AND etapa = 'revision'", (f[columna],)).fetchone()[0]
        for copias in grupo.values() for f in copias if f["decision"]}


def _restaurar(conexion, tabla, fila):
    """Ruteo que tenía el UUID antes de retirarlo o suspenderlo por una coincidencia transitoria."""
    columna = f"{tabla}_id"
    previa = conexion.execute(
        f"SELECT * FROM {tabla} WHERE {columna} = ? AND (etapa = 'revision' OR "  # noqa: S608
        "(etapa = 'ruteo' AND COALESCE(motivo, '') NOT IN ('repetido','conflicto_humano','sin_propuesta'))) "
        "ORDER BY version DESC LIMIT 1", (fila[columna],)).fetchone()
    if previa["decision"]:
        return _decision("revisar", None, {})
    if previa["motivo"] == "informe_pendiente" and leer.informe_resuelto(conexion, fila["doc_id"]):
        confianza = json.loads(previa["confianza"])
        sin = confianza.pop("ruteo_sin_informe")
        return {"ruteo": sin["ruteo"], "motivo": sin["motivo"], "senales": json.dumps(sin["senales"]),
                "confianza": json.dumps(confianza, ensure_ascii=False),
                "cerrado_candidato": previa["cerrado_candidato"], "puntaje": previa["puntaje"]}
    return {k: previa[k] for k in ("ruteo", "motivo", "confianza", "cerrado_candidato", "puntaje")}


def _grupos(conexion, doc_id, tipo):
    """Agrupa las lecturas que pueden competir, incluidas las copias retiradas por igualdad."""
    tabla = _TABLAS[tipo]
    columna = f"{tabla}_id"
    filas = conexion.execute(
        f"SELECT v.* FROM v_{tabla}_vigente v JOIN {tabla} primera "  # noqa: S608
        f"ON primera.{columna} = v.{columna} AND primera.version = 1 "
        "WHERE v.doc_id = ? ORDER BY primera.rowid",
        (doc_id,))
    grupos = defaultdict(lambda: defaultdict(list))
    for fila in map(dict, filas):
        if fila["estado"] == "descartado" or (fila["estado"] == "retirado" and fila["motivo"] != "repetido"):
            continue
        if fila["ruta"].startswith("null:") and not fila["decision"]:
            continue
        dato = claves.dato_de_fila(fila, tipo)
        clave, contenido = claves.clave_dict(tipo, dato), claves.contenido_dict(tipo, dato)
        grupos[clave][contenido].append(fila)
    return grupos.values()


def conciliar(conexion: sqlite3.Connection, doc_id: str, tipo: str, ejecucion_id: str | None = None) -> int:
    """Compara hechos del mismo informe y tipo. Solo agrega versiones si cambia el resultado."""
    tabla = _TABLAS[tipo]
    columna = f"{tabla}_id"
    versiones = 0
    for grupo in _grupos(conexion, doc_id, tipo):
        decisiones = _decisiones(grupo, columna, _revisado_en(conexion, tabla, grupo))
        for copias in grupo.values():
            for fila in copias:
                cambio = decisiones.get(fila[columna])
                if cambio is None and fila["etapa"] == "ruteo" and fila["motivo"] in _TEMPORALES:
                    cambio = _restaurar(conexion, tabla, fila)
                if cambio:
                    versiones += _ruteo(conexion, tabla, fila, cambio, ejecucion_id)
    return versiones
