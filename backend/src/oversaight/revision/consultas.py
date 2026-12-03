"""Consultas de solo lectura de la revisión humana sobre las vistas de lo vigente, sin `holdout`.

La bandeja es `v_bandeja`: los datos cuya versión vigente quedó en revisión (`ruteo` `revisar` o `bloquear`,
sin decisión de una persona), de lo que no tiene puntaje a lo de menor puntaje. Un informe está pendiente
mientras alguno de sus datos espera con `informe_pendiente`; sus señales son las de esos datos que no están
en `confianza.ruteo_sin_informe` (las del informe, no las del dato).
"""
import json
import sqlite3

from oversaight.base import calculos, catalogo, claves, leer
from oversaight.base.escribir import RUTA_NULL
from oversaight.numbers import fold
from oversaight.revision.acciones import TABLAS
from oversaight.revision.modelos import (
    CAMPO_DEL_NULL,
    AlertaResumen,
    FiltroAlertas,
    FiltroInformes,
    FiltroPendientes,
)

_FILTRO_BANDEJA = """FROM v_bandeja b
    WHERE b.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:doc_id IS NULL OR b.doc_id = :doc_id)
      AND (:tipo_dato IS NULL OR b.tipo_dato = :tipo_dato)
      AND (:motivo IS NULL OR b.motivo = :motivo)
      AND (:calificadora IS NULL OR b.calificadora = :calificadora)
      AND (:cuit IS NULL OR b.cuit = :cuit)
      AND (:senal IS NULL OR EXISTS (SELECT 1 FROM json_each(b.senales) WHERE value = :senal))"""
# Las lecturas de una misma cifra (un duplicado) comparten grupo: la clave natural del dato (`base.claves`), y
# cada otro dato, el suyo propio.
_GRUPO = """CASE WHEN b.motivo != 'duplicado' THEN b.dato_id
    WHEN b.tipo_dato = 'metrica' THEN (SELECT json_array(m.concepto,
        COALESCE(m.fecha_cierre, m.periodo_original), m.meses, m.tipo_periodo, m.moneda, m.base_monetaria)
        FROM metrica m WHERE m.metrica_id = b.dato_id AND m.version = b.version)
    WHEN b.tipo_dato = 'nota' THEN (SELECT json_array(CASE WHEN c.tipo_instrumento IN ('issuer_long_term',
        'issuer_short_term') THEN NULL ELSE c.instrumento END, c.tipo_instrumento, c.alcance_moneda)
        FROM calificacion c WHERE c.calificacion_id = b.dato_id AND c.version = b.version)
    ELSE b.dato_id END"""
# De lo que no tiene puntaje a lo de menor puntaje; las lecturas de una cifra, juntas, en el lugar de la
# primera. Se pagina por fila de la bandeja (las lecturas de una cifra, una sola): `n_fila` las numera.
_BANDEJA = """SELECT tipo_dato, dato_id, config_hash FROM (
    SELECT *, DENSE_RANK() OVER (ORDER BY orden_grupo, doc_id, tipo_dato, ruta_grupo, grupo) AS n_fila FROM (
        SELECT *, MIN(orden) OVER grupo AS orden_grupo, MIN(ruta) OVER grupo AS ruta_grupo FROM (
            SELECT b.tipo_dato, b.dato_id, b.doc_id, b.ruta, """ + _GRUPO + """ AS grupo,
                   COALESCE(b.puntaje, -1e9) AS orden,
                   (SELECT e.config_hash FROM catalogo c JOIN ejecucion e ON e.ejecucion_id = c.extraccion_id
                    WHERE c.doc_id = b.doc_id) AS config_hash
            """ + _FILTRO_BANDEJA + """)
        WINDOW grupo AS (PARTITION BY doc_id, tipo_dato, grupo)))
    WHERE n_fila > :offset AND (:limite IS NULL OR n_fila <= :offset + :limite)
    ORDER BY n_fila, orden, ruta"""  # noqa: S608
_LECTURAS = """WITH g AS (SELECT b.dato_id, """ + _GRUPO + """ AS grupo FROM v_bandeja b
        WHERE b.doc_id = :doc_id AND b.tipo_dato = :tipo AND b.motivo = 'duplicado')
    SELECT o.dato_id FROM g o JOIN g yo
        ON yo.dato_id = :dato_id AND o.grupo = yo.grupo AND o.dato_id != yo.dato_id
    ORDER BY o.dato_id"""  # noqa: S608
_CONTAR = "SELECT COUNT(*) " + _FILTRO_BANDEJA  # noqa: S608
_CONTAR_FILAS = ("SELECT COUNT(DISTINCT json_array(b.doc_id, b.tipo_dato, " + _GRUPO + ")) "  # noqa: S608
                 + _FILTRO_BANDEJA)
# Cuántos datos esperan por cada motivo del router; los de `duda_router`, por cada señal (un dato con dos
# señales cuenta en las dos).
_POR_MOTIVO = ("SELECT b.motivo, NULL AS senal, COUNT(*) AS total " + _FILTRO_BANDEJA  # noqa: S608
               + " AND b.motivo != 'duda_router' GROUP BY b.motivo UNION ALL "
               "SELECT b.motivo, s.value, COUNT(*) "
               + _FILTRO_BANDEJA.replace("FROM v_bandeja b", "FROM v_bandeja b, json_each(b.senales) s", 1)
               + " AND b.motivo = 'duda_router' GROUP BY s.value ORDER BY 3 DESC, 1, 2")
# Cada informe extraído con lo suyo en la bandeja; `filas`, los datos que esperan con `informe_pendiente`.
_INFORMES = f"""SELECT c.doc_id, c.extraccion_id, c.cuit, c.calificadora, c.fecha AS fecha_publicacion,
           c.fecha_impresa, c.razon_social, em.nombre, e.config_hash, COUNT(b.dato_id) AS datos_pendientes,
           {leer.ESTADO_INFORME} AS estado,
           json_group_array(json_object('senales', json(b.senales), 'confianza', json(b.confianza)))
               FILTER (WHERE b.motivo = 'informe_pendiente') AS filas
    FROM catalogo c JOIN ejecucion e ON e.ejecucion_id = c.extraccion_id
    LEFT JOIN v_bandeja b ON b.doc_id = c.doc_id LEFT JOIN emisor em ON em.cuit = c.cuit
    WHERE c.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:doc_id IS NULL OR c.doc_id = :doc_id)
      AND (:calificadora IS NULL OR c.calificadora = :calificadora)
      AND (:cuit IS NULL OR c.cuit = :cuit)
    GROUP BY c.doc_id
    HAVING :estado IS NULL OR :estado = estado
    ORDER BY c.fecha DESC, c.doc_id"""  # noqa: S608
_CONTEOS = f"""SELECT
    (SELECT COUNT(*) FROM catalogo WHERE extraccion_id IS NOT NULL
        AND doc_id NOT IN (SELECT value FROM json_each(:holdout))) AS informes,
    (SELECT COUNT(*) FROM catalogo c WHERE extraccion_id IS NOT NULL AND {leer.ESTADO_INFORME} = 'pendiente'
        AND doc_id NOT IN (SELECT value FROM json_each(:holdout))) AS informes_pendientes,
    (SELECT COUNT(DISTINCT cuit) FROM catalogo WHERE extraccion_id IS NOT NULL AND cuit IS NOT NULL
        AND doc_id NOT IN (SELECT value FROM json_each(:holdout))) AS emisores,
    (SELECT COUNT(valor_literal) FROM v_metrica_vigente WHERE estado IN ('aprobado', 'revisado')
        AND doc_id NOT IN (SELECT value FROM json_each(:holdout))) AS metricas_vigentes,
    (SELECT COUNT(nota) FROM v_calificacion_vigente WHERE estado IN ('aprobado', 'revisado')
        AND doc_id NOT IN (SELECT value FROM json_each(:holdout))) AS notas_vigentes,
    (SELECT COUNT(*) FROM v_bandeja
        WHERE doc_id NOT IN (SELECT value FROM json_each(:holdout))) AS datos_pendientes"""  # noqa: S608
# Las revisiones de personas de lo vigente: las versiones `revision` de la extracción vigente de cada informe.
_REVISIONES = " UNION ALL ".join(
    f"""SELECT '{tipo}' AS tipo_dato, t.doc_id, t.decision, t.autor, t.creado_en, t.duracion_seg
        FROM {tabla} t JOIN catalogo c ON c.doc_id = t.doc_id AND c.extraccion_id = t.extraccion_id
        WHERE t.etapa = 'revision' AND t.doc_id NOT IN (SELECT value FROM json_each(:holdout))"""  # noqa: S608
    for tipo, (tabla, _, _) in TABLAS.items())
_REVISADOS = f"SELECT COUNT(*) FROM ({_REVISIONES})"  # noqa: S608
_ACTIVIDAD = f"""SELECT * FROM ({_REVISIONES}) WHERE autor = :autor ORDER BY creado_en DESC"""  # noqa: S608
_EVENTOS_NOTAS = """SELECT doc_id, cuit, calificadora, fecha_publicacion, instrumento, nota, perspectiva,
           rating_watch, accion, nota_anterior
    FROM v_calificacion_vigente
    WHERE estado IN ('aprobado', 'revisado') AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (accion IN ('upgraded', 'downgraded', 'withdrawn') OR rating_watch IS NOT NULL)
      AND (:cuit IS NULL OR cuit = :cuit)
      AND (:calificadora IS NULL OR calificadora = :calificadora)
    ORDER BY fecha_publicacion DESC, doc_id LIMIT 200"""
# El índice del buscador: los emisores y los informes extraídos, sin `holdout`.
_EMISORES = """SELECT c.cuit, MAX(COALESCE(em.nombre, c.razon_social)) AS nombre FROM catalogo c
    LEFT JOIN emisor em ON em.cuit = c.cuit
    WHERE c.cuit IS NOT NULL AND c.extraccion_id IS NOT NULL
      AND c.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    GROUP BY c.cuit ORDER BY 2, 1"""
_INFORMES_BUSCADOS = """SELECT c.doc_id, c.cuit, COALESCE(em.nombre, c.razon_social) AS nombre FROM catalogo c
    LEFT JOIN emisor em ON em.cuit = c.cuit
    WHERE c.extraccion_id IS NOT NULL AND c.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND instr(lower(c.doc_id), :aguja) > 0
    ORDER BY c.fecha DESC, c.doc_id LIMIT :limite"""
_ULTIMOS = """SELECT c.doc_id, c.cuit, COALESCE(em.nombre, c.razon_social) AS nombre, c.calificadora,
           c.fecha AS fecha_publicacion, e.inicio AS procesado
    FROM catalogo c JOIN ejecucion e ON e.ejecucion_id = c.extraccion_id
    LEFT JOIN emisor em ON em.cuit = c.cuit
    WHERE c.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    ORDER BY e.inicio DESC, c.fecha DESC, c.doc_id LIMIT :limite"""
_SIN_PROCESAR = """SELECT c.doc_id, c.cuit, COALESCE(em.nombre, c.razon_social) AS nombre, c.calificadora,
           c.fecha AS fecha_publicacion
    FROM catalogo c LEFT JOIN emisor em ON em.cuit = c.cuit
    WHERE c.extraccion_id IS NULL AND c.fecha >= date('now', :dias)
      AND c.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    ORDER BY c.fecha DESC, c.doc_id"""


def _params(f: FiltroPendientes, holdout: str) -> dict:
    return f.model_dump() | {"holdout": holdout}


def por_motivo(conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None) -> list[dict]:
    """Cuántos datos de la bandeja esperan por cada motivo (`motivo`, y `senal` si es `duda_router`), con los
    filtros de emisor o informe; para filtrar, el par va a `FiltroPendientes`."""
    params = _params(filtro or FiltroPendientes(), catalogo.ocultos_json(conexion))
    return [dict(r) for r in conexion.execute(_POR_MOTIVO, params)]


def contar_pendientes(conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None) -> int:
    """Cuántos datos hay en la bandeja con esos filtros."""
    params = _params(filtro or FiltroPendientes(), catalogo.ocultos_json(conexion))
    return conexion.execute(_CONTAR, params).fetchone()[0]


def contar_filas(conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None) -> int:
    """Cuántas filas muestra la bandeja con esos filtros (las lecturas de una cifra son una): para paginar."""
    params = _params(filtro or FiltroPendientes(), catalogo.ocultos_json(conexion))
    return conexion.execute(_CONTAR_FILAS, params).fetchone()[0]


def _periodo(op) -> str:
    meses = f"{op.period_months} meses" if op.period_months else "duración desconocida"
    cierre = op.period_end or "cierre desconocido"
    if op.period_end:
        anio, mes = op.period_end.split("-")
        nombres = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
        abreviatura = nombres[int(mes) - 1]
        cierre = f"{abreviatura}-{anio}"
    return f"{op.metric} ({meses} a {cierre}, {op.period_type or 'tipo desconocido'})"


def avisos_periodo(conexion: sqlite3.Connection, doc_id: str) -> list[dict]:
    """Fórmulas incompatibles en la extracción vigente, con los UUID de sus operandos para la bandeja."""
    if doc_id in catalogo.ocultos(conexion):
        return []
    avisos = []
    for formula in calculos.formulas(conexion, doc_id):
        if ops := formula.discrepancia():
            lista = [_periodo(op) for op in ops]
            detalle = ", ".join(lista[:-1]) + " y " + lista[-1]
            mensaje = f"{formula.definicion.metric} sin calcular: {detalle} tienen períodos distintos."
            if formula.fila and formula.fila["estado"] in ("revisado", "descartado"):
                mensaje += " Se conserva la decisión de la revisión humana."
            avisos.append({"mensaje": mensaje, "operandos": formula.operandos})
    return avisos


def _item(conexion: sqlite3.Connection, tipo: str, dato_id: str, ocultos: str,
          config_hash: str | None = None) -> dict | None:
    """Un dato vigente como lo muestra la bandeja."""
    _, columna, vista = TABLAS[tipo]
    sql = f"SELECT * FROM {vista} WHERE {columna} = ? AND doc_id NOT IN (SELECT value FROM json_each(?))"  # noqa: S608
    actual = conexion.execute(sql, (dato_id, ocultos)).fetchone()
    if actual is None:
        return None
    fila = dict(actual)
    es_null = fila["ruta"].startswith(RUTA_NULL) and fila[CAMPO_DEL_NULL[tipo]] in (None, "")
    dato = claves.dato_de_fila(fila, tipo)
    if es_null:
        dato["campo"] = fila["ruta"].removeprefix(RUTA_NULL)
    candidato = fila["cerrado_candidato"]
    return {
        "doc_id": fila["doc_id"], "tipo_dato": tipo, "dato_id": dato_id, "version": fila["version"],
        "ruta": fila["ruta"], "etapa": fila["etapa"], "ruteo": fila["ruteo"], "motivo": fila["motivo"],
        "estado": fila["estado"], "senales": json.loads(fila["senales"]),
        "confianza": json.loads(fila["confianza"]),
        "cerrado_candidato": None if candidato is None else bool(candidato), "puntaje": fila["puntaje"],
        "metodo_extraccion": fila["metodo_extraccion"], "pagina": fila["pagina"],
        "bloque_ref": fila["bloque_ref"], "cuit": fila["cuit"], "calificadora": fila["calificadora"],
        "fecha_publicacion": fila["fecha_publicacion"], "config_hash": config_hash, "es_null": es_null,
        "autor": fila["autor"], "dato": dato}


def item(conexion: sqlite3.Connection, tipo: str, dato_id: str,
         config_hash: str | None = None) -> dict | None:
    """El dato vigente con su versión para editarlo, si el informe está visible en este entorno."""
    return _item(conexion, tipo, dato_id, catalogo.ocultos_json(conexion), config_hash)


def listar_pendientes(conexion: sqlite3.Connection, filtro: FiltroPendientes | None = None) -> list[dict]:
    """Los datos de la bandeja, paginados, de lo que no tiene puntaje a lo de menor puntaje; las lecturas de
    una misma cifra, juntas, y cada una con las demás en `otras`."""
    params = _params(filtro or FiltroPendientes(), catalogo.ocultos_json(conexion))
    datos = [dato for f in conexion.execute(_BANDEJA, params).fetchall()
             if (dato := _item(conexion, f["tipo_dato"], f["dato_id"], params["holdout"], f["config_hash"]))]
    return [d | {"otras": _otras_lecturas(conexion, d) if d["motivo"] == "duplicado" else []} for d in datos]


def _otras_lecturas(conexion: sqlite3.Connection, dato: dict) -> list[dict]:
    """Las demás lecturas de la misma cifra del informe que siguen en la bandeja."""
    params = {"doc_id": dato["doc_id"], "tipo": dato["tipo_dato"], "dato_id": dato["dato_id"]}
    return [otra for r in conexion.execute(_LECTURAS, params)
            if (otra := item(conexion, dato["tipo_dato"], r["dato_id"]))]


def _senales_informe(filas: list[dict]) -> list[str]:
    """Las señales del informe: las de sus datos que no son del dato (`ruteo_sin_informe`)."""
    senales = []
    for fila in filas:
        del_dato = set((fila["confianza"].get("ruteo_sin_informe") or {}).get("senales") or [])
        senales += [s for s in fila["senales"] if s not in del_dato and s not in senales]
    return senales


def listar_informes(conexion: sqlite3.Connection, filtro: FiltroInformes | None = None) -> list[dict]:
    """Informes extraídos con el estado de `leer.informe`, sus señales y cuántos datos esperan revisión."""
    f = filtro or FiltroInformes()
    params = f.model_dump() | {"holdout": catalogo.ocultos_json(conexion)}
    informes = []
    for fila in conexion.execute(_INFORMES, params):
        senales = _senales_informe(json.loads(fila["filas"] or "[]"))
        if f.senal is None or f.senal in senales:
            informes.append({k: v for k, v in dict(fila).items() if k != "filas"} | {"senales": senales})
    fin = None if f.limite is None else f.offset + f.limite
    return informes[f.offset:fin]


def resumen_corpus(conexion: sqlite3.Connection) -> dict:
    """Totales del corpus (sin `holdout`): informes, emisores, lo vigente, la bandeja y las revisiones."""
    param = {"holdout": catalogo.ocultos_json(conexion)}
    return dict(conexion.execute(_CONTEOS, param).fetchone()) | {
        "revisiones": conexion.execute(_REVISADOS, param).fetchone()[0]}


def historial(conexion: sqlite3.Connection, tipo: str, dato_id: str) -> list[dict]:
    """Las versiones de un dato, de las reglas a la última, con quién y por qué (sin `holdout`)."""
    versiones = leer.historia(conexion, tipo, dato_id)
    if versiones and versiones[0]["doc_id"] in catalogo.ocultos(conexion):
        return []
    for version in versiones:
        # La persona audita las señales y faltantes que vio, sin exponer el puntaje interno de la cola.
        confianza = json.loads(version.pop("confianza"))
        version.pop("puntaje")
        version["senales_confianza"] = confianza.get("senales", [])
        version["faltantes"] = confianza.get("faltantes", [])
    return versiones


def listar_alertas(conexion: sqlite3.Connection, filtro: FiltroAlertas | None = None) -> dict:
    """Las alertas del monitoreo (`v_alerta`, una por informe, con sus causas aceptadas en orden) y los
    eventos observables de las notas vigentes (subas, bajas, retiros y rating watch), sin `holdout`. En una
    base sin `v_alerta` (copiada encima con la web abierta), sin alertas y `monitoreo` en `False`."""
    f = filtro or FiltroAlertas()
    holdout = catalogo.ocultos(conexion)
    monitoreo = conexion.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'view' AND name = 'v_alerta'").fetchone() is not None
    alertas = []
    for alerta in leer.alertas(conexion, f.cuit, f.calificadora) if monitoreo else ():
        if alerta["doc_id"] in holdout or alerta["doc_id_anterior"] in holdout:
            continue
        causas = leer.causas(conexion, alerta["id"])
        if all(c["doc_id"] not in holdout for c in causas):
            alertas.append(alerta | {"causas": causas})
    eventos = []
    params = {"cuit": f.cuit, "calificadora": f.calificadora, "holdout": json.dumps(sorted(holdout))}
    for r in conexion.execute(_EVENTOS_NOTAS, params):
        tipo = f"watch_{r['rating_watch']}" if r["rating_watch"] else r["accion"]
        eventos.append(AlertaResumen(
            doc_id=r["doc_id"], cuit=r["cuit"], calificadora=r["calificadora"],
            fecha_publicacion=r["fecha_publicacion"], tipo=tipo,
            severidad="alta" if r["accion"] == "downgraded" else "media", titulo=f"{tipo} · {r['nota']}",
            detalle=f"{r['instrumento'] or 'Emisor'}: {r['nota']} ({r['accion']})",
            origen="observacion_vigente").model_dump())
    return {"monitoreo": monitoreo, "alertas": alertas, "eventos_observables": eventos}



def informes(conexion: sqlite3.Connection, doc_ids: list[str]) -> list[dict]:
    """Los informes del catálogo con esos `doc_id` (sin `holdout`), en ese orden: emisor, calificadora,
    fecha y cuántos datos esperan en la bandeja."""
    holdout = catalogo.ocultos(conexion)
    filas = {r["doc_id"]: dict(r) for r in conexion.execute(
        """SELECT c.doc_id, c.cuit, COALESCE(em.nombre, c.razon_social) AS nombre, c.calificadora, c.fecha,
                  (SELECT COUNT(*) FROM v_bandeja b WHERE b.doc_id = c.doc_id) AS pendientes
           FROM catalogo c LEFT JOIN emisor em ON em.cuit = c.cuit
           WHERE c.doc_id IN (SELECT value FROM json_each(?))""", (json.dumps(doc_ids),))}
    return [filas[d] for d in doc_ids if d in filas and d not in holdout]


def ultimo_monitoreo(conexion: sqlite3.Connection, doc_id: str) -> dict | None:
    """La última ejecución del monitoreo de un informe (`v_ultimo_monitoreo`) con sus causas aceptadas
    (`causas`) y las descartadas por el control de citas (`descartadas`), o `None` si no se monitoreó o es
    del `holdout` oculto."""
    if doc_id in catalogo.ocultos(conexion):
        return None
    fila = conexion.execute("SELECT * FROM v_ultimo_monitoreo WHERE doc_id = ?", (doc_id,)).fetchone()
    return dict(fila) | {"causas": leer.causas(conexion, fila["id"]),
                         "descartadas": leer.descartadas(conexion, fila["id"])} if fila else None


def listar_emisores(conexion: sqlite3.Connection) -> list[dict]:
    """Los emisores con informes extraídos (`cuit` y `nombre`), sin `holdout`."""
    return [dict(r) for r in conexion.execute(_EMISORES, {"holdout": catalogo.ocultos_json(conexion)})]


def buscar(conexion: sqlite3.Connection, texto: str, limite: int = 10) -> list[dict]:
    """Emisores e informes que coinciden con `texto` (sin `holdout`), primero los emisores. Solo dígitos y
    guiones es un CUIT; si no, parte del nombre del emisor (sin tildes) o del `doc_id` de un informe."""
    aguja = fold(texto)
    digitos = aguja.replace("-", "")
    es_cuit = digitos.isdigit()
    if not aguja:
        return []
    emisores = [{"tipo": "emisor"} | e for e in listar_emisores(conexion)
                if (digitos in e["cuit"] if es_cuit else aguja in fold(e["nombre"] or ""))]
    informes = [] if es_cuit else [{"tipo": "informe"} | dict(r) for r in conexion.execute(
        _INFORMES_BUSCADOS, {"holdout": catalogo.ocultos_json(conexion), "aguja": aguja, "limite": limite})]
    return (emisores + informes)[:limite]


def actividad(conexion: sqlite3.Connection, autor: str, desde: str, limite: int = 8) -> dict:
    """Lo que revisó una persona (sin `holdout`): cuántas revisiones desde `desde` (ISO) y las últimas."""
    revisiones = [dict(r) for r in conexion.execute(
        _ACTIVIDAD, {"autor": autor, "holdout": catalogo.ocultos_json(conexion)})]
    return {"desde": sum(r["creado_en"] >= desde for r in revisiones), "ultimas": revisiones[:limite]}


def ultimos_informes(conexion: sqlite3.Connection, limite: int = 9) -> list[dict]:
    """Los últimos informes extraídos (por la hora de su extracción vigente), sin `holdout`."""
    params = {"holdout": catalogo.ocultos_json(conexion), "limite": limite}
    return [dict(r) for r in conexion.execute(_ULTIMOS, params)]


def sin_procesar(conexion: sqlite3.Connection, dias: int = 30) -> list[dict]:
    """Los informes publicados en los últimos `dias` que están en el catálogo pero sin extraer (los bajó
    `descargar` y no se procesaron), sin `holdout`."""
    params = {"holdout": catalogo.ocultos_json(conexion), "dias": f"-{dias} days"}
    return [dict(r) for r in conexion.execute(_SIN_PROCESAR, params)]
