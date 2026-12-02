"""Escritura transaccional de decisiones humanas en `decision` (tabla única solo-alta).

No modifica las tablas de extracción ni los módulos de ingesta/reglas. Las decisiones se ligan por
`(doc_id, clave)` natural para sobrevivir a `oversaight extraer --all` y convivir con `monitorear`.

Una decisión sobre un operando recalcula, en la misma transacción, los derivados que lo usan (misma tabla
y columna, `ratios`), salvo los que una persona marcó `no_esta`: les agrega una decisión de la `calculadora`,
sin motivo ni señales, que no cuenta como etiqueta humana. En uno aprobado, el valor recalculado queda
vigente, con estado `operando_sin_revisar` si sale de un operando que sigue en `pendiente` sin decisión
humana; en uno en `pendiente` sin decisión humana es solo la sugerencia que ve la persona
(`0013_calculadora.sql`), y confirmarla se guarda como `corregir`.
"""
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from oversaight import base, ratios
from oversaight.base import claves
from oversaight.base.escribir import CAMPOS_HECHO, RUTA_NULL, cuit_valido
from oversaight.revision import consultas, particion
from oversaight.revision.modelos import (
    CorreccionMetrica,
    ResolucionInforme,
    ResultadoRevision,
    SolicitudRevision,
)
from oversaight.schema import MetricObservation

_BUSCAR_INFORME = """SELECT doc_id, cuit, tipo, fecha_publicacion, fecha_impresa, nombre_impreso,
    estado, senales FROM informe WHERE doc_id = ?"""
_BUSCAR_PENDIENTE = "SELECT * FROM pendiente WHERE doc_id = ? AND clave = ? AND tipo_dato = ? ORDER BY id"
_BUSCAR_HECHO = "SELECT * FROM hecho WHERE doc_id = ? AND clave = ?"
_BUSCAR_NOTA = "SELECT * FROM nota WHERE doc_id = ? AND clave = ?"
_BUSCAR_FACTOR = "SELECT * FROM factor WHERE doc_id = ? AND clave = ?"
_ULTIMA_DEC = (
    "SELECT decision, valor_corregido, campos_corregidos, revisor FROM v_ultima_decision "
    "WHERE doc_id = ? AND clave = ?"
)
_ALTA_DECISION = """INSERT INTO decision
    (doc_id, clave, decision, valor_corregido, campos_corregidos, valor_extraido, snapshot_extraido,
     senales_vistas, motivo, grupo, version, revisor, revisado_en, duracion_seg, notas, ronda)
    VALUES (:doc_id, :clave, :decision, :valor_corregido, :campos_corregidos, :valor_extraido,
            :snapshot_extraido, :senales_vistas, :motivo, :grupo, :version, :revisor, :revisado_en,
            :duracion_seg, :notas, :ronda)"""
_HECHOS_INFORME = "SELECT * FROM hecho WHERE doc_id = ?"
_METRICAS_PENDIENTES = """SELECT clave, dato FROM pendiente
    WHERE doc_id = ? AND tipo_dato = 'metrica' AND ruta NOT LIKE 'null:%'"""
# Última decisión de cada métrica y la última humana de ronda 1 (su acción y sus campos corregidos).
_DECISIONES_METRICAS = """SELECT d.*, h.decision AS humana, h.campos_corregidos AS campos_humanos
    FROM v_ultima_decision d
    LEFT JOIN decision h ON h.id = (SELECT MAX(x.id) FROM decision x WHERE x.doc_id = d.doc_id
        AND x.clave = d.clave AND x.ronda = 1 AND x.revisor != 'calculadora')
    WHERE d.doc_id = ? AND d.clave LIKE 'metrica|%'"""
_VIGENTES = "SELECT clave FROM v_hecho_vigente WHERE doc_id = ?"
# Lo que se compara de una métrica al reprocesar (`snapshot_extraido` y el `conflicto` de las vistas).
_SNAPSHOT_METRICA = ("valor", "escala", "moneda", "fecha_cierre", "meses", "tipo_periodo", "tipo")
# Lo que la `calculadora` corrige de un derivado, además del valor, si cambia.
_CAMPOS_DERIVADO = ("moneda", "base_monetaria", "periodo_original", "fecha_cierre", "meses", "tipo_periodo",
                    "escala")
# Marca de la `calculadora` en `campos_corregidos` (la vista la toma como `estado_revision`): el derivado sale
# de un operando en `pendiente` sin decisión humana. No es un campo corregible.
ESTADO_CALCULADORA = "estado_revision"
SIN_REVISAR = "operando_sin_revisar"
_ALTA_EMISOR = """INSERT INTO emisor (cuit, nombre) VALUES (?, ?)
    ON CONFLICT (cuit) DO UPDATE SET nombre = COALESCE(excluded.nombre, emisor.nombre)"""


@dataclass(frozen=True)
class _Contexto:
    snapshot: dict
    senales: list[str]
    valor_extraido: str | None
    emisor_nuevo: tuple[str, str | None] | None = None
    motivo: str | None = None
    grupo: str | None = None
    version: str | None = None


def _campos_previos(previa: sqlite3.Row | None) -> dict:
    """Los campos corregidos de la última decisión, sin la marca de la `calculadora`."""
    if not (previa and previa["decision"] in ("corregir", "resolver_duplicado", "confirmar")
            and previa["campos_corregidos"]):
        return {}
    campos = json.loads(previa["campos_corregidos"])
    campos.pop(ESTADO_CALCULADORA, None)
    return campos


def _combinar_correccion(previa: sqlite3.Row | None, solicitud: SolicitudRevision):
    corr = solicitud.correccion
    if corr is None:
        return None, None
    base_prev = _campos_previos(previa)
    nuevos = corr.como_json() if isinstance(corr, CorreccionMetrica) else corr.model_dump(exclude_none=True)
    if "valor" in nuevos and "valor_literal" not in nuevos:
        base_prev.pop("valor_literal", None)
    combinado = type(corr).model_validate(base_prev | nuevos)
    datos = (
        combinado.como_json()
        if isinstance(combinado, CorreccionMetrica)
        else combinado.model_dump(exclude_none=True)
    )
    return combinado, json.dumps(datos, ensure_ascii=False)


def _exigir_factor_completo(solicitud: SolicitudRevision, snapshot: dict, campos_json: str | None) -> None:
    """Un factor que llegó sin categoría o polaridad (empate entre lecturas del LLM) no se confirma ni se
    corrige sin completarlas: si no, queda vigente sin ellas."""
    if solicitud.tipo_dato != "factor" or solicitud.accion not in ("confirmar", "corregir"):
        return
    vigente = snapshot | json.loads(campos_json or "{}")
    faltan = [campo for campo in ("categoria", "polaridad") if not vigente.get(campo)]
    if faltan:
        raise ValueError(f"el factor no tiene {' ni '.join(faltan)} (las lecturas del LLM empataron): "
                         "completalas con corregir")


def _resolucion_decision(previa: sqlite3.Row | None, solicitud: SolicitudRevision):
    """La acción que se guarda, la corrección final, sus campos en JSON y el valor corregido. Confirmar lo que
    recalculó la `calculadora` es aceptar un valor distinto del extraído: se guarda como `corregir`."""
    if solicitud.accion == "no_esta":
        return solicitud.accion, None, None, None
    if solicitud.accion == "confirmar":
        if previa and previa["decision"] in ("corregir", "resolver_duplicado", "confirmar"):
            campos = _campos_previos(previa)
            campos_json = json.dumps(campos, ensure_ascii=False) if campos else None
            valor_corr = previa["valor_corregido"]
            corr_prev = None
            if solicitud.tipo_dato == "informe" and campos_json:
                corr_prev = ResolucionInforme.model_validate_json(campos_json)
            accion = "corregir" if campos_json and previa["revisor"] == "calculadora" else "confirmar"
            return accion, corr_prev, campos_json, valor_corr
        return solicitud.accion, None, None, None
    corr_final, campos_json = _combinar_correccion(previa, solicitud)
    datos = json.loads(campos_json)
    valor_corr = None
    if solicitud.tipo_dato == "metrica":
        valor_corr = datos.get("valor")
    elif solicitud.tipo_dato == "nota":
        valor_corr = datos.get("nota")
    return solicitud.accion, corr_final, campos_json, valor_corr


def _ctx_informe(conexion: sqlite3.Connection, solicitud: SolicitudRevision, corr_final=None) -> _Contexto:
    if solicitud.clave != claves.INFORME or solicitud.accion == "resolver_duplicado":
        raise ValueError("un informe usa clave 'informe' y acciones confirmar, corregir o no_esta")
    fila = conexion.execute(_BUSCAR_INFORME, (solicitud.doc_id,)).fetchone()
    if fila is None:
        raise LookupError(f"no existe el informe {solicitud.doc_id}")
    senales = json.loads(fila["senales"])
    pend = conexion.execute(_BUSCAR_PENDIENTE, (solicitud.doc_id, claves.INFORME, "informe")).fetchone()
    if pend:
        conf_s = json.loads(pend["confianza"] or "{}").get("senales", [])
        senales = list(dict.fromkeys([*senales, *conf_s]))
    snapshot = {c: fila[c] for c in ("cuit", "tipo", "fecha_publicacion", "fecha_impresa", "nombre_impreso")}
    corr = corr_final if isinstance(corr_final, ResolucionInforme) else None
    cuit_eff = corr.cuit if corr and corr.cuit else fila["cuit"]
    fecha_eff = corr.fecha_publicacion if corr and corr.fecha_publicacion else fila["fecha_publicacion"]
    if solicitud.accion == "confirmar" and (not cuit_eff or not cuit_valido(cuit_eff) or not fecha_eff):
        raise ValueError("el informe requiere corregir CUIT o fecha válidos antes de confirmar")
    emisor_nuevo = (corr.cuit, corr.nombre_impreso or fila["nombre_impreso"]) if corr and corr.cuit else None
    motivo = pend["motivo"] if pend else None
    grupo = pend["grupo"] if pend else None
    version = pend["version"] if pend else None
    return _Contexto(snapshot, senales, fila["fecha_publicacion"], emisor_nuevo, motivo, grupo, version)


def _snapshot_metrica(fila: sqlite3.Row, de_pendiente: bool) -> tuple[dict, str | None, int | None, bool]:
    if not de_pendiente:
        return {c: fila[c] for c in _SNAPSHOT_METRICA}, fila["valor"], fila["pagina"], False
    dato = json.loads(fila["dato"])
    snap = {"valor": dato.get("value"), "escala": dato.get("scale"), "moneda": dato.get("currency"),
            "fecha_cierre": dato.get("period_end"), "meses": dato.get("period_months"),
            "tipo_periodo": dato.get("period_type"), "tipo": dato.get("kind")}
    return snap, dato.get("value"), fila["pagina"], False


def _snapshot_nota(fila: sqlite3.Row, de_pendiente: bool) -> tuple[dict, str | None, int | None, bool]:
    if not de_pendiente:
        cols = ("nota", "instrumento", "tipo_instrumento", "alcance_moneda", "perspectiva", "accion")
        narr = str(fila["bloque_ref"] or "").startswith("#/texts/")
        return {c: fila[c] for c in cols}, fila["nota"], fila["pagina"], narr
    dato = json.loads(fila["dato"])
    snap = {"nota": dato.get("rating"), "instrumento": dato.get("instrument"),
            "tipo_instrumento": dato.get("instrument_type"), "alcance_moneda": dato.get("currency_scope"),
            "perspectiva": dato.get("outlook"), "accion": dato.get("action")}
    narr = str(fila["bloque_ref"] or "").startswith("#/texts/")
    return snap, dato.get("rating"), fila["pagina"], narr


def _snapshot_factor(fila: sqlite3.Row, de_pendiente: bool) -> tuple[dict, str | None, int | None, bool]:
    if not de_pendiente:
        snap = {c: fila[c] for c in ("tipo", "categoria", "polaridad", "enunciado")}
        return snap, fila["enunciado"], fila["pagina"], True
    dato = json.loads(fila["dato"])
    snap = {"tipo": dato.get("kind"), "categoria": dato.get("category"),
            "polaridad": dato.get("polarity"), "enunciado": dato.get("statement")}
    return snap, dato.get("statement"), fila["pagina"], True


def _firma_candidato(tipo_dato: str, dato: dict) -> list:
    if tipo_dato == "metrica":
        return [dato.get("value"), dato.get("value_raw"), dato.get("scale"), dato.get("kind")]
    if tipo_dato == "nota":
        return [dato.get("rating"), dato.get("outlook"), dato.get("rating_watch"), dato.get("action")]
    return [dato.get("polarity"), dato.get("statement")]


def _validar_evidencia_narrativa(
    conexion: sqlite3.Connection, doc_id: str, pag_origen: int | None, corr_final,
) -> None:
    cita = getattr(corr_final, "cita", None)
    if not cita:
        return
    frags = conexion.execute(
        "SELECT pagina_desde, pagina_hasta, texto FROM fragmento WHERE doc_id = ?", (doc_id,),
    ).fetchall()
    if not frags:
        return
    pag = getattr(corr_final, "pagina", None) or pag_origen
    cands = [f for f in frags if pag is None or f["pagina_desde"] <= pag <= f["pagina_hasta"]]
    aguja = " ".join(cita.split()).casefold()
    if not any(aguja in " ".join(f["texto"].split()).casefold() for f in cands):
        raise ValueError(f"la cita indicada no figura literal en fragmento (página {pag})")


def _exigir_null(solicitud: SolicitudRevision, corr_final) -> None:
    """Una fila `null` no tiene valor que confirmar, y corregirla pide página y cita: no hay evidencia
    extraída."""
    if solicitud.accion == "confirmar":
        raise ValueError("un null no tiene valor que confirmar: corregilo con página y cita o marcá no_esta")
    campo = {"metrica": "valor", "nota": "nota", "factor": "enunciado"}[solicitud.tipo_dato]
    if solicitud.accion == "corregir" and (getattr(corr_final, campo) in (None, "") or not corr_final.pagina
                                           or not corr_final.cita):
        raise ValueError(f"corregir un null exige {campo}, página y cita")


def _ctx_dato(conexion: sqlite3.Connection, solicitud: SolicitudRevision, corr_final=None) -> _Contexto:
    pendientes = conexion.execute(
        _BUSCAR_PENDIENTE, (solicitud.doc_id, solicitud.clave, solicitud.tipo_dato),
    ).fetchall()
    if pendientes and pendientes[0]["ruta"].startswith(RUTA_NULL):
        _exigir_null(solicitud, corr_final)
    consulta = {"metrica": _BUSCAR_HECHO, "nota": _BUSCAR_NOTA, "factor": _BUSCAR_FACTOR}[solicitud.tipo_dato]
    final = conexion.execute(consulta, (solicitud.doc_id, solicitud.clave)).fetchone()
    if not pendientes and final is None:
        raise LookupError(f"no existe {solicitud.tipo_dato} para ({solicitud.doc_id}, {solicitud.clave})")
    senales = sorted({s for p in pendientes for s in json.loads(p["senales"])})
    conf_s = [s for p in pendientes for s in json.loads(p["confianza"] or "{}").get("senales", [])]
    senales = list(dict.fromkeys([*senales, *conf_s]))
    es_dup = "clave_repetida" in senales
    if es_dup and solicitud.accion not in ("resolver_duplicado", "no_esta"):
        raise ValueError("una clave repetida solo admite 'resolver_duplicado' o 'no_esta'")
    if not es_dup and solicitud.accion == "resolver_duplicado":
        raise ValueError("resolver_duplicado aplica solo a datos con señal 'clave_repetida'")
    extractores = {"metrica": _snapshot_metrica, "nota": _snapshot_nota, "factor": _snapshot_factor}
    snap, val_ext, pag_orig, narr = extractores[solicitud.tipo_dato](
        pendientes[0] if pendientes else final, bool(pendientes),
    )
    if solicitud.tipo_dato == "metrica" and isinstance(corr_final, CorreccionMetrica):
        corr_final.validar_tipo(snap["tipo"])
    if narr and corr_final is not None:
        _validar_evidencia_narrativa(conexion, solicitud.doc_id, pag_orig, corr_final)
    motivo = pendientes[0]["motivo"] if pendientes else None
    grupo = pendientes[0]["grupo"] if pendientes else None
    version = pendientes[0]["version"] if pendientes else None
    if es_dup:
        candidatos = sorted(_firma_candidato(solicitud.tipo_dato, json.loads(p["dato"])) for p in pendientes)
        return _Contexto({"candidatos": candidatos, "tipo": snap.get("tipo")}, senales, None,
                         motivo=motivo, grupo=grupo, version=version)
    return _Contexto(snap, senales, val_ext, motivo=motivo, grupo=grupo, version=version)


def _metricas_del_informe(conexion: sqlite3.Connection, doc_id: str) -> list[tuple[str, MetricObservation]]:
    """Las métricas extraídas del informe (sin las filas `null`), con su clave."""
    salida = []
    for fila in conexion.execute(_HECHOS_INFORME, (doc_id,)):
        datos = {campo: fila[columna] for columna, campo in CAMPOS_HECHO.items()} | {
            "metodo_extraccion": fila["metodo_extraccion"], "evidence": json.loads(fila["evidencia"]),
            "anualizado": None if fila["anualizado"] is None else bool(fila["anualizado"])}
        salida.append((fila["clave"], MetricObservation.model_validate(datos)))
    salida += [(f["clave"], MetricObservation.model_validate_json(f["dato"]))
               for f in conexion.execute(_METRICAS_PENDIENTES, (doc_id,))]
    return salida


def _vigente(dato: MetricObservation, decision: sqlite3.Row | None) -> MetricObservation | None:
    """La métrica con su última decisión aplicada, o `None` si quedó `no_esta`."""
    if decision is None:
        return dato
    if decision["decision"] == "no_esta":
        return None
    campos = json.loads(decision["campos_corregidos"] or "{}")
    if decision["valor_corregido"] is not None:
        campos.setdefault("valor", decision["valor_corregido"])
    cambios = {CAMPOS_HECHO[c]: v for c, v in campos.items() if c in CAMPOS_HECHO}
    if not cambios:
        return dato
    return MetricObservation.model_validate(
        dato.model_dump() | cambios | {"revision": {"estado": "corregido"}})


def _campos(dato: MetricObservation | None, columnas: tuple[str, ...]) -> dict | None:
    """Columnas de `hecho` de una métrica (`valor` como texto), o `None` si no hay métrica."""
    if dato is None:
        return None
    return {c: str(dato.value) if c == "valor" else getattr(dato, CAMPOS_HECHO[c]) for c in columnas}


def _decision_calculadora(extraido: MetricObservation, nuevo: MetricObservation | None,
                          campos_humanos: str | None, sin_revisar: bool) -> dict:
    """La decisión de la `calculadora`: `corregir` con el valor recalculado (y moneda, período o escala si
    cambian, la página y la cita que haya corregido una persona, y la marca si un operando sigue sin
    revisar), o `no_esta` si no se puede calcular."""
    if nuevo is None:
        return {"decision": "no_esta", "valor_corregido": None, "campos_corregidos": None}
    antes = _campos(extraido, _CAMPOS_DERIVADO)
    humanos = json.loads(campos_humanos or "{}")
    campos = {c: humanos[c] for c in ("pagina", "cita") if c in humanos} | {
        "valor": str(nuevo.value), "valor_literal": nuevo.value_raw} | {
        c: v for c, v in _campos(nuevo, _CAMPOS_DERIVADO).items() if v != antes[c]}
    if sin_revisar:
        campos[ESTADO_CALCULADORA] = SIN_REVISAR
    return {"decision": "corregir", "valor_corregido": campos["valor"],
            "campos_corregidos": json.dumps(campos, ensure_ascii=False, sort_keys=True)}


def _hace_falta(derivado: MetricObservation, ultima: sqlite3.Row | None, nueva: dict) -> bool:
    """Si la decisión de la `calculadora` cambia algo: contra la suya anterior, la decisión entera (también la
    marca); si no, el valor y los campos vigentes, o la marca."""
    if ultima is not None and ultima["revisor"] == "calculadora":
        anteriores = json.loads(ultima["campos_corregidos"] or "null")
        return (ultima["decision"], anteriores) != (nueva["decision"],
                                                    json.loads(nueva["campos_corregidos"] or "null"))
    if nueva["decision"] == "no_esta":
        return True
    vigente = _vigente(derivado, ultima)
    campos = json.loads(nueva["campos_corregidos"])
    columnas = ("valor", *_CAMPOS_DERIVADO)
    recalculado = {c: campos.get(c, valor) for c, valor in _campos(derivado, columnas).items()}
    return ESTADO_CALCULADORA in campos or recalculado != _campos(vigente, columnas)


def _recalcular_derivados(conexion: sqlite3.Connection, doc_id: str, clave: str, ahora: str) -> None:
    """Recalcula los derivados que usan la métrica decidida, sobre los operandos tal como quedan (lo extraído,
    con las decisiones aplicadas), salvo los que una persona marcó `no_esta`."""
    metricas = _metricas_del_informe(conexion, doc_id)
    decisiones = {f["clave"]: f for f in conexion.execute(_DECISIONES_METRICAS, (doc_id,))}
    tocadas = [m for c, m in metricas if c == clave and m.origin != "derived"]
    afectados = [(c, m) for c, m in metricas
                 if m.origin == "derived" and (c not in decisiones or decisiones[c]["humana"] != "no_esta")
                 and any(ratios.deriva_de(m, t) for t in tocadas)]
    if not afectados:
        return
    operandos = [(c, v) for c, m in metricas
                 if m.origin != "derived" and (v := _vigente(m, decisiones.get(c))) is not None]
    columnas = ratios.agrupar_columnas([v for _, v in operandos])
    vigentes = {f["clave"] for f in conexion.execute(_VIGENTES, (doc_id,))}
    contexto = {"doc_id": doc_id, "revisado_en": ahora, "notas": f"recalculado al decidir {clave}"}
    for clave_d, derivado in afectados:
        ev = derivado.evidence[0]
        nuevo = ratios.recalcular(derivado.metric, columnas.get((ev.bloque_ref, ev.column), {}))
        sin_revisar = nuevo is not None and any(
            c not in vigentes for c, v in operandos if ratios.deriva_de(derivado, v))
        ultima = decisiones.get(clave_d)
        humanos = ultima["campos_humanos"] if ultima else None
        nueva = _decision_calculadora(derivado, nuevo, humanos, sin_revisar)
        if _hace_falta(derivado, ultima, nueva):
            conexion.execute(_ALTA_DECISION, contexto | nueva | {
                "clave": clave_d, "valor_extraido": str(derivado.value),
                "snapshot_extraido": json.dumps(_campos(derivado, _SNAPSHOT_METRICA), sort_keys=True),
                "senales_vistas": "[]", "motivo": None, "grupo": None, "version": None,
                "revisor": "calculadora", "duracion_seg": None, "ronda": 1})


def _ctx_segunda_ronda(
    conexion: sqlite3.Connection, solicitud: SolicitudRevision, corr_final,
) -> _Contexto:
    """Exige que el dato esté hoy en la cola de re-auditoría (sorteado y sin segunda ronda); guarda el motivo,
    el grupo y la versión de la ronda 1 que re-audita."""
    r1 = consultas.candidato_reauditoria(conexion, solicitud.doc_id, solicitud.clave)
    if r1 is None:
        raise LookupError(
            f"({solicitud.doc_id}, {solicitud.clave}) no está en la re-auditoría: sin decisión humana de "
            "ronda 1 sorteada, ya re-auditado o el dato ya no existe",
        )
    ctx = _ctx_dato(conexion, solicitud, corr_final)
    return _Contexto(ctx.snapshot, ctx.senales, ctx.valor_extraido,
                     motivo=r1["motivo"], grupo=r1["grupo"], version=r1["version"])


def _contexto_revision(conexion: sqlite3.Connection, solicitud: SolicitudRevision, corr_final) -> _Contexto:
    if solicitud.ronda == 2:
        return _ctx_segunda_ronda(conexion, solicitud, corr_final)
    if solicitud.tipo_dato == "informe":
        return _ctx_informe(conexion, solicitud, corr_final)
    return _ctx_dato(conexion, solicitud, corr_final)


def _previa(conexion: sqlite3.Connection, solicitud: SolicitudRevision) -> sqlite3.Row | None:
    """La decisión de la que parte esta. La ronda 2 no arrastra la decisión humana anterior: parte solo de la
    sugerencia de la `calculadora` que vio la ronda 1, así las dos deciden sobre lo mismo."""
    if solicitud.ronda == 2:
        return consultas.sugerencia_calculadora(conexion, solicitud.doc_id, solicitud.clave)
    return conexion.execute(_ULTIMA_DEC, (solicitud.doc_id, solicitud.clave)).fetchone()


def registrar_revision(
    conexion: sqlite3.Connection, solicitud: SolicitudRevision,
) -> ResultadoRevision:
    """Valida, captura snapshot y persiste la decisión humana en `decision` atómicamente."""
    particion.exigir_no_holdout(solicitud.doc_id, conexion)
    base.migrar(conexion)
    ahora = datetime.now().isoformat(timespec="seconds")
    conexion.execute("BEGIN IMMEDIATE")
    try:
        previa = _previa(conexion, solicitud)
        accion, corr_final, campos_json, valor_corr = _resolucion_decision(previa, solicitud)
        ctx = _contexto_revision(conexion, solicitud, corr_final)
        _exigir_factor_completo(solicitud, ctx.snapshot, campos_json)
        if solicitud.ronda == 1 and ctx.emisor_nuevo is not None:
            conexion.execute(_ALTA_EMISOR, ctx.emisor_nuevo)
        rev_id = conexion.execute(_ALTA_DECISION, {
            "doc_id": solicitud.doc_id, "clave": solicitud.clave, "decision": accion,
            "valor_corregido": valor_corr, "campos_corregidos": campos_json,
            "valor_extraido": ctx.valor_extraido,
            "snapshot_extraido": json.dumps(ctx.snapshot, ensure_ascii=False, sort_keys=True),
            "senales_vistas": json.dumps(ctx.senales, ensure_ascii=False),
            "motivo": ctx.motivo, "grupo": ctx.grupo, "version": ctx.version,
            "revisor": solicitud.revisor, "revisado_en": ahora,
            "duracion_seg": solicitud.duracion_seg, "notas": solicitud.notas, "ronda": solicitud.ronda,
        }).lastrowid
        if solicitud.ronda == 1 and solicitud.tipo_dato == "metrica":
            _recalcular_derivados(conexion, solicitud.doc_id, solicitud.clave, ahora)
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    return ResultadoRevision(id=rev_id, doc_id=solicitud.doc_id, clave=solicitud.clave,
                             tipo_dato=solicitud.tipo_dato, accion=accion, revisado_en=ahora,
                             ronda=solicitud.ronda)
