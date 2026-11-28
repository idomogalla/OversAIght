"""Escritura transaccional de decisiones humanas en `revision_humana` y `decision`.

No modifica las tablas de extracción ni los módulos de ingesta/reglas. Las decisiones se ligan por
`(doc_id, clave)` natural para sobrevivir a `oversaight extraer --all` y convivir con el respaldo LLM.
"""
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from oversaight.base import claves
from oversaight.base.escribir import cuit_valido
from oversaight.revision import esquema
from oversaight.revision.modelos import (
    CorreccionMetrica,
    ResolucionInforme,
    ResultadoRevision,
    SolicitudRevision,
)

_BUSCAR_INFORME = """SELECT doc_id, cuit, fecha_publicacion, fecha_impresa, nombre_impreso, estado, senales
    FROM informe WHERE doc_id = ?"""
_BUSCAR_PENDIENTE = "SELECT * FROM pendiente WHERE doc_id = ? AND clave = ? AND tipo_dato = ? ORDER BY id"
_BUSCAR_HECHO = "SELECT * FROM hecho WHERE doc_id = ? AND clave = ?"
_BUSCAR_NOTA = "SELECT * FROM nota WHERE doc_id = ? AND clave = ?"
_BUSCAR_FACTOR = "SELECT * FROM factor WHERE doc_id = ? AND clave = ?"

_ALTA_REV = """INSERT INTO revision_humana
    (doc_id, clave, tipo_dato, accion, campos_corregidos, snapshot_extraido, senales_vistas,
     revisor, revisado_en, duracion_seg, notas)
    VALUES (:doc_id, :clave, :tipo_dato, :accion, :campos_corregidos, :snapshot_extraido, :senales_vistas,
            :revisor, :revisado_en, :duracion_seg, :notas)"""
_ALTA_DECISION = """INSERT INTO decision
    (doc_id, clave, decision, valor_corregido, valor_extraido, revisor, revisado_en, notas)
    VALUES (:doc_id, :clave, :decision, :valor_corregido, :valor_extraido, :revisor, :revisado_en, :notas)"""
_ALTA_EMISOR = """INSERT INTO emisor (cuit, nombre) VALUES (?, ?)
    ON CONFLICT (cuit) DO UPDATE SET nombre = COALESCE(excluded.nombre, emisor.nombre)"""
_ULTIMA_CORR = """SELECT accion, campos_corregidos FROM v_ultima_revision_humana
    WHERE doc_id = ? AND clave = ?"""


@dataclass(frozen=True)
class _Contexto:
    snapshot: dict
    senales: list[str]
    valor_extraido: str | None
    decision_compat: tuple[str, str | None] | None
    emisor_nuevo: tuple[str, str | None] | None = None


def _combinar_correccion(conexion: sqlite3.Connection, solicitud: SolicitudRevision):
    if solicitud.correccion is None:
        return None, None
    previa = conexion.execute(_ULTIMA_CORR, (solicitud.doc_id, solicitud.clave)).fetchone()
    base_prev = (
        json.loads(previa["campos_corregidos"])
        if previa and previa["accion"] in ("corregir", "resolver_duplicado") and previa["campos_corregidos"]
        else {}
    )
    nuevos = (
        solicitud.correccion.como_json()
        if isinstance(solicitud.correccion, CorreccionMetrica)
        else solicitud.correccion.model_dump(exclude_none=True)
    )
    combinado = type(solicitud.correccion).model_validate(base_prev | nuevos)
    datos = (
        combinado.como_json()
        if isinstance(combinado, CorreccionMetrica)
        else combinado.model_dump(exclude_none=True)
    )
    return combinado, json.dumps(datos, ensure_ascii=False)


def _ctx_informe(
    conexion: sqlite3.Connection, solicitud: SolicitudRevision, corr_final=None,
) -> _Contexto:
    if solicitud.clave != claves.INFORME or solicitud.accion == "resolver_duplicado":
        raise ValueError("un informe usa clave 'informe' y acciones confirmar, corregir o no_esta")
    fila = conexion.execute(_BUSCAR_INFORME, (solicitud.doc_id,)).fetchone()
    if fila is None:
        raise LookupError(f"no existe el informe {solicitud.doc_id}")
    senales = json.loads(fila["senales"])
    snapshot = {c: fila[c] for c in ("cuit", "fecha_publicacion", "fecha_impresa", "nombre_impreso")}
    corr = corr_final if isinstance(corr_final, ResolucionInforme) else None
    cuit_eff = corr.cuit if corr and corr.cuit else fila["cuit"]
    fecha_eff = corr.fecha_publicacion if corr and corr.fecha_publicacion else fila["fecha_publicacion"]
    if solicitud.accion == "confirmar" and (not cuit_eff or not cuit_valido(cuit_eff) or not fecha_eff):
        raise ValueError("el informe requiere corregir CUIT o fecha válidos antes de confirmar")
    emisor_nuevo = (corr.cuit, corr.nombre_impreso or fila["nombre_impreso"]) if corr and corr.cuit else None
    dec = "confirmar" if solicitud.accion == "corregir" else solicitud.accion
    return _Contexto(snapshot, senales, fila["fecha_publicacion"], (dec, None), emisor_nuevo)


def _snapshot_metrica(fila: sqlite3.Row, de_pendiente: bool) -> tuple[dict, str | None]:
    if not de_pendiente:
        snap = {c: fila[c] for c in ("valor", "escala", "moneda", "fecha_cierre", "meses", "tipo_periodo")}
        return snap | {"tipo": fila["tipo"]}, fila["valor"]
    dato = json.loads(fila["dato"])
    snap = {"valor": dato.get("value"), "escala": dato.get("scale"), "moneda": dato.get("currency"),
            "fecha_cierre": dato.get("period_end"), "meses": dato.get("period_months"),
            "tipo_periodo": dato.get("period_type"), "tipo": dato.get("kind")}
    return snap, dato.get("value")


def _snapshot_nota(fila: sqlite3.Row, de_pendiente: bool) -> tuple[dict, str | None]:
    if not de_pendiente:
        cols = ("nota", "instrumento", "tipo_instrumento", "alcance_moneda", "perspectiva", "accion")
        return {c: fila[c] for c in cols}, fila["nota"]
    dato = json.loads(fila["dato"])
    snap = {"nota": dato.get("rating"), "instrumento": dato.get("instrument"),
            "tipo_instrumento": dato.get("instrument_type"), "alcance_moneda": dato.get("currency_scope"),
            "perspectiva": dato.get("outlook"), "accion": dato.get("action")}
    return snap, dato.get("rating")


def _snapshot_factor(fila: sqlite3.Row, de_pendiente: bool) -> tuple[dict, str | None]:
    if not de_pendiente:
        snap = {c: fila[c] for c in ("tipo", "categoria", "polaridad", "enunciado")}
        return snap, fila["enunciado"]
    dato = json.loads(fila["dato"])
    snap = {"tipo": dato.get("kind"), "categoria": dato.get("category"),
            "polaridad": dato.get("polarity"), "enunciado": dato.get("statement")}
    return snap, dato.get("statement")


def _firma_candidato(tipo_dato: str, dato: dict) -> list:
    if tipo_dato == "metrica":
        return [dato.get("value"), dato.get("value_raw"), dato.get("scale"), dato.get("kind")]
    return [dato.get("rating"), dato.get("outlook"), dato.get("rating_watch"), dato.get("action")]


def _compat_dato(solicitud: SolicitudRevision, snapshot: dict, corr_final=None) -> tuple[str, str | None]:
    if solicitud.accion != "corregir":
        return solicitud.accion, None
    corr = corr_final or solicitud.correccion
    if solicitud.tipo_dato == "metrica" and isinstance(corr, CorreccionMetrica):
        corr.validar_tipo(snapshot["tipo"])
        if corr.valor is not None:
            return "corregir", str(corr.valor)
    if solicitud.tipo_dato == "nota" and getattr(corr, "nota", None):
        return "corregir", corr.nota
    return "confirmar", None


def _ctx_dato(conexion: sqlite3.Connection, solicitud: SolicitudRevision, corr_final=None) -> _Contexto:
    pendientes = conexion.execute(
        _BUSCAR_PENDIENTE, (solicitud.doc_id, solicitud.clave, solicitud.tipo_dato),
    ).fetchall()
    consulta = {"metrica": _BUSCAR_HECHO, "nota": _BUSCAR_NOTA, "factor": _BUSCAR_FACTOR}[
        solicitud.tipo_dato
    ]
    final = conexion.execute(consulta, (solicitud.doc_id, solicitud.clave)).fetchone()
    if not pendientes and final is None:
        raise LookupError(f"no existe {solicitud.tipo_dato} para ({solicitud.doc_id}, {solicitud.clave})")
    senales = sorted({s for p in pendientes for s in json.loads(p["senales"])})
    es_dup = "clave_repetida" in senales
    if es_dup and solicitud.accion not in ("resolver_duplicado", "no_esta"):
        raise ValueError("una clave repetida solo admite 'resolver_duplicado' o 'no_esta'")
    if not es_dup and solicitud.accion == "resolver_duplicado":
        raise ValueError("resolver_duplicado aplica solo a datos con señal 'clave_repetida'")
    extractores = {"metrica": _snapshot_metrica, "nota": _snapshot_nota, "factor": _snapshot_factor}
    snap, valor_ext = extractores[solicitud.tipo_dato](
        pendientes[0] if pendientes else final, bool(pendientes),
    )
    if es_dup:
        candidatos = sorted(
            _firma_candidato(solicitud.tipo_dato, json.loads(p["dato"])) for p in pendientes
        )
        if solicitud.tipo_dato == "metrica" and isinstance(corr_final, CorreccionMetrica):
            corr_final.validar_tipo(snap["tipo"])
        return _Contexto({"candidatos": candidatos, "tipo": snap.get("tipo")}, senales, None, None)
    return _Contexto(snap, senales, valor_ext, _compat_dato(solicitud, snap, corr_final))


def registrar_revision(conexion: sqlite3.Connection, solicitud: SolicitudRevision) -> ResultadoRevision:
    """Valida, captura el snapshot extraído y persiste la decisión humana en una transacción atómica."""
    esquema.asegurar(conexion)
    corr_final, campos_json = _combinar_correccion(conexion, solicitud)
    ctx = (
        _ctx_informe(conexion, solicitud, corr_final)
        if solicitud.tipo_dato == "informe"
        else _ctx_dato(conexion, solicitud, corr_final)
    )
    ahora = datetime.now().isoformat(timespec="seconds")
    fila_rev = {
        "doc_id": solicitud.doc_id, "clave": solicitud.clave, "tipo_dato": solicitud.tipo_dato,
        "accion": solicitud.accion, "campos_corregidos": campos_json,
        "snapshot_extraido": json.dumps(ctx.snapshot, ensure_ascii=False, sort_keys=True),
        "senales_vistas": json.dumps(ctx.senales, ensure_ascii=False),
        "revisor": solicitud.revisor, "revisado_en": ahora,
        "duracion_seg": solicitud.duracion_seg, "notas": solicitud.notas,
    }
    conexion.execute("BEGIN IMMEDIATE")
    try:
        if ctx.emisor_nuevo is not None:
            conexion.execute(_ALTA_EMISOR, ctx.emisor_nuevo)
        rev_id = conexion.execute(_ALTA_REV, fila_rev).lastrowid
        if ctx.decision_compat is not None:
            dec, val_corr = ctx.decision_compat
            conexion.execute(_ALTA_DECISION, {
                "doc_id": solicitud.doc_id, "clave": solicitud.clave, "decision": dec,
                "valor_corregido": val_corr, "valor_extraido": ctx.valor_extraido,
                "revisor": solicitud.revisor, "revisado_en": ahora, "notas": solicitud.notas,
            })
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    return ResultadoRevision(id=rev_id, doc_id=solicitud.doc_id, clave=solicitud.clave,
                             tipo_dato=solicitud.tipo_dato, accion=solicitud.accion,
                             revisado_en=ahora, sincronizado_decision=ctx.decision_compat is not None)
