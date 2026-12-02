"""Escritura transaccional de decisiones humanas en `decision` (tabla única solo-alta).

No modifica las tablas de extracción ni los módulos de ingesta/reglas. Las decisiones se ligan por
`(doc_id, clave)` natural para sobrevivir a `oversaight extraer --all` y convivir con `monitorear`.
"""
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from oversaight import base
from oversaight.base import claves
from oversaight.base.escribir import cuit_valido
from oversaight.revision import particion
from oversaight.revision.modelos import (
    CorreccionMetrica,
    ResolucionInforme,
    ResultadoRevision,
    SolicitudRevision,
)

_BUSCAR_INFORME = """SELECT doc_id, cuit, tipo, fecha_publicacion, fecha_impresa, nombre_impreso,
    estado, senales FROM informe WHERE doc_id = ?"""
_BUSCAR_PENDIENTE = "SELECT * FROM pendiente WHERE doc_id = ? AND clave = ? AND tipo_dato = ? ORDER BY id"
_BUSCAR_HECHO = "SELECT * FROM hecho WHERE doc_id = ? AND clave = ?"
_BUSCAR_NOTA = "SELECT * FROM nota WHERE doc_id = ? AND clave = ?"
_BUSCAR_FACTOR = "SELECT * FROM factor WHERE doc_id = ? AND clave = ?"
_ULTIMA_DEC = (
    "SELECT decision, valor_corregido, campos_corregidos FROM v_ultima_decision "
    "WHERE doc_id = ? AND clave = ?"
)
_ALTA_DECISION = """INSERT INTO decision
    (doc_id, clave, decision, valor_corregido, campos_corregidos, valor_extraido, snapshot_extraido,
     senales_vistas, motivo, grupo, version, revisor, revisado_en, duracion_seg, notas)
    VALUES (:doc_id, :clave, :decision, :valor_corregido, :campos_corregidos, :valor_extraido,
            :snapshot_extraido, :senales_vistas, :motivo, :grupo, :version, :revisor, :revisado_en,
            :duracion_seg, :notas)"""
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


def _combinar_correccion(previa: sqlite3.Row | None, solicitud: SolicitudRevision):
    corr = solicitud.correccion
    if corr is None:
        return None, None
    base_prev = (
        json.loads(previa["campos_corregidos"])
        if previa and previa["decision"] in ("corregir", "resolver_duplicado", "confirmar")
        and previa["campos_corregidos"]
        else {}
    )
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
    if solicitud.accion == "no_esta":
        return None, None, None
    if solicitud.accion == "confirmar":
        if previa and previa["decision"] in ("corregir", "resolver_duplicado", "confirmar"):
            campos_json = previa["campos_corregidos"]
            valor_corr = previa["valor_corregido"]
            corr_prev = None
            if solicitud.tipo_dato == "informe" and campos_json:
                corr_prev = ResolucionInforme.model_validate_json(campos_json)
            return corr_prev, campos_json, valor_corr
        return None, None, None
    corr_final, campos_json = _combinar_correccion(previa, solicitud)
    datos = json.loads(campos_json)
    valor_corr = None
    if solicitud.tipo_dato == "metrica":
        valor_corr = datos.get("valor")
    elif solicitud.tipo_dato == "nota":
        valor_corr = datos.get("nota")
    return corr_final, campos_json, valor_corr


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
        snap = {c: fila[c] for c in ("valor", "escala", "moneda", "fecha_cierre", "meses", "tipo_periodo")}
        return snap | {"tipo": fila["tipo"]}, fila["valor"], fila["pagina"], False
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


def _ctx_dato(conexion: sqlite3.Connection, solicitud: SolicitudRevision, corr_final=None) -> _Contexto:
    pendientes = conexion.execute(
        _BUSCAR_PENDIENTE, (solicitud.doc_id, solicitud.clave, solicitud.tipo_dato),
    ).fetchall()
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


def registrar_revision(
    conexion: sqlite3.Connection, solicitud: SolicitudRevision,
) -> ResultadoRevision:
    """Valida, captura snapshot y persiste la decisión humana en `decision` atómicamente."""
    particion.exigir_no_holdout(solicitud.doc_id)
    if base.version(conexion) < 11:
        base.migrar(conexion)
    ahora = datetime.now().isoformat(timespec="seconds")
    conexion.execute("BEGIN IMMEDIATE")
    try:
        previa = conexion.execute(_ULTIMA_DEC, (solicitud.doc_id, solicitud.clave)).fetchone()
        corr_final, campos_json, valor_corr = _resolucion_decision(previa, solicitud)
        ctx = (
            _ctx_informe(conexion, solicitud, corr_final)
            if solicitud.tipo_dato == "informe"
            else _ctx_dato(conexion, solicitud, corr_final)
        )
        _exigir_factor_completo(solicitud, ctx.snapshot, campos_json)
        if ctx.emisor_nuevo is not None:
            conexion.execute(_ALTA_EMISOR, ctx.emisor_nuevo)
        rev_id = conexion.execute(_ALTA_DECISION, {
            "doc_id": solicitud.doc_id, "clave": solicitud.clave, "decision": solicitud.accion,
            "valor_corregido": valor_corr, "campos_corregidos": campos_json,
            "valor_extraido": ctx.valor_extraido,
            "snapshot_extraido": json.dumps(ctx.snapshot, ensure_ascii=False, sort_keys=True),
            "senales_vistas": json.dumps(ctx.senales, ensure_ascii=False),
            "motivo": ctx.motivo, "grupo": ctx.grupo, "version": ctx.version,
            "revisor": solicitud.revisor, "revisado_en": ahora,
            "duracion_seg": solicitud.duracion_seg, "notas": solicitud.notas,
        }).lastrowid
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    return ResultadoRevision(id=rev_id, doc_id=solicitud.doc_id, clave=solicitud.clave,
                             tipo_dato=solicitud.tipo_dato, accion=solicitud.accion, revisado_en=ahora)
