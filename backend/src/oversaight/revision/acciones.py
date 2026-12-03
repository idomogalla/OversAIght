"""Revisión humana sobre los datos versionados: cada acción es una versión nueva, nunca un `UPDATE` del dato.

- Revisar un dato (`confirmar`, `corregir` o `no_esta`) le agrega una versión `revision`: copia la vigente,
  aplica lo corregido y suma `decision`, `autor`, `duracion_seg` y `notas`; las señales que vio la persona son
  las de esa versión. Cambiar de opinión es otra versión más.
- Corregir o descartar una métrica recalcula, en la misma transacción, los derivados del informe que salen de
  ella (`ratios`, misma tabla y columna), salvo los descartados o revisados por una persona: a cada uno que
  cambia le agrega una versión
  `calculo` con autor `calculadora`, que no es una revisión humana (el derivado conserva su ruteo: uno
  aprobado queda vigente con el valor nuevo; uno en la bandeja lo muestra).
- Resolver el informe (CUIT, fecha o razón social que no coinciden con lo impreso) corrige `catalogo` y
  `emisor`, y a cada dato que esperaba con `informe_pendiente` le agrega una versión `ruteo` con lo que el
  router decidió sin el problema del informe (`confianza.ruteo_sin_informe`), con el autor de la resolución.
"""
import json
import sqlite3
from datetime import datetime

from oversaight import base
from oversaight.base import calculos, catalogo, leer, retiros
from oversaight.base.escribir import RUTA_NULL, alta_version, cuit_valido, fecha_iso, recalcular_derivados
from oversaight.revision import particion
from oversaight.revision.modelos import (
    CAMPO_DEL_NULL,
    CorreccionMetrica,
    ResultadoRevision,
    SolicitudRevision,
)
from oversaight.schema import QualitativeFactor

# tipo de dato -> (tabla, columna del UUID, vista de lo vigente)
TABLAS = {"metrica": ("metrica", "metrica_id", "v_metrica_vigente"),
          "nota": ("calificacion", "calificacion_id", "v_calificacion_vigente"),
          "factor": ("factor", "factor_id", "v_factor_vigente")}
_ALTA_EMISOR = """INSERT INTO emisor (cuit, nombre, nombre_corregido)
    VALUES (:cuit, :nombre, :nombre IS NOT NULL)
    ON CONFLICT (cuit) DO UPDATE SET nombre = excluded.nombre, nombre_corregido = 1
    WHERE excluded.nombre IS NOT NULL"""
_CORREGIR_CATALOGO = """UPDATE catalogo SET cuit = COALESCE(:cuit, cuit), fecha = COALESCE(:fecha, fecha)
    WHERE doc_id = :doc_id"""
_FRAGMENTOS = "SELECT pagina_desde, pagina_hasta, texto FROM fragmento WHERE doc_id = ?"


def _vigente(conexion: sqlite3.Connection, tipo: str, dato_id: str) -> dict:
    """La versión vigente del dato en la extracción actual de su informe."""
    _, columna, vista = TABLAS[tipo]
    fila = conexion.execute(f"SELECT * FROM {vista} WHERE {columna} = ?", (dato_id,)).fetchone()  # noqa: S608
    if fila is None:
        raise LookupError(f"no hay {tipo} vigente con id {dato_id}")
    return dict(fila)


def _corregidos(solicitud: SolicitudRevision, vigente: dict) -> dict:
    """Las columnas que cambia la corrección (`valor` como texto; sin literal, el valor)."""
    corr = solicitud.correccion
    if corr is None:
        return {}
    if isinstance(corr, CorreccionMetrica):
        corr.validar_tipo(vigente["tipo"])
        campos = corr.como_json()
    else:
        campos = corr.model_dump(exclude_unset=True)
    obligatorios = {"valor", "valor_literal", "nota", "accion", "alcance_moneda",
                    "tipo", "enunciado", "pagina", "cita"}
    if any(campos[c] is None for c in obligatorios.intersection(campos)):
        raise ValueError("un valor, su evidencia o un campo obligatorio no se pueden borrar")
    return campos


def _exigir_valor(solicitud: SolicitudRevision, vigente: dict, nuevo: dict) -> None:
    """Para aprobar algo que llegó sin valor tiene que haber un dato que respaldar."""
    if nuevo.get("origen") == "derived" and nuevo.get("valor") is None:
        raise ValueError("un derivado sin valor necesita corregir el valor o sus operandos")
    campo = CAMPO_DEL_NULL[solicitud.tipo_dato]
    if vigente["ruta"].startswith(RUTA_NULL) and vigente[campo] in (None, ""):
        if solicitud.accion == "confirmar":
            raise ValueError("un null no tiene valor que confirmar: corregilo con página y cita o marcá "
                             "no_esta")
        if solicitud.accion == "corregir" and (nuevo.get(campo) in (None, "") or not nuevo.get("pagina")
                                               or not (solicitud.correccion and solicitud.correccion.cita)):
            raise ValueError(f"corregir un null exige {campo}, página y cita")


def _exigir(conexion: sqlite3.Connection, solicitud: SolicitudRevision, vigente: dict, nuevo: dict) -> None:
    """Valida el dato con las correcciones aplicadas y la cita en su página final."""
    if solicitud.accion == "no_esta":
        return
    _exigir_valor(solicitud, vigente, nuevo)
    if nuevo.get("tipo_periodo") == "ltm" and nuevo.get("meses") not in (None, 12):
        raise ValueError("un período ltm debe durar 12 meses")
    if solicitud.tipo_dato == "factor":
        faltan = [campo for campo in ("tipo", "categoria", "polaridad") if not nuevo.get(campo)]
        if faltan:
            raise ValueError(f"el factor no tiene {' ni '.join(faltan)} (las lecturas del LLM empataron): "
                             "completalas con corregir")
        QualitativeFactor(kind=nuevo["tipo"], category=nuevo["categoria"], polarity=nuevo["polaridad"],
                          statement=nuevo["enunciado"],
                          evidence=[{"page": nuevo["pagina"], "quote": nuevo["cita"]}])
    narrativo = solicitud.tipo_dato == "factor" or str(vigente["bloque_ref"] or "").startswith("#/texts/")
    if narrativo and solicitud.correccion and {"pagina", "cita"} & solicitud.correccion.model_fields_set:
        if not nuevo["cita"]:
            raise ValueError("indicá la cita que respalda el dato en la página indicada")
        _validar_cita(conexion, solicitud.doc_id, nuevo["pagina"], nuevo["cita"])


def _validar_cita(conexion: sqlite3.Connection, doc_id: str, pagina: int | None, cita: str) -> None:
    fragmentos = conexion.execute(_FRAGMENTOS, (doc_id,)).fetchall()
    if not fragmentos:
        return
    candidatos = [f for f in fragmentos if pagina is None or f["pagina_desde"] <= pagina <= f["pagina_hasta"]]
    aguja = " ".join(cita.split()).casefold()
    if not any(aguja in " ".join(f["texto"].split()).casefold() for f in candidatos):
        raise ValueError(f"la cita indicada no figura literal en el texto del informe (página {pagina})")


def _revisar_dato(conexion: sqlite3.Connection, solicitud: SolicitudRevision) -> int:
    vigente = _vigente(conexion, solicitud.tipo_dato, solicitud.dato_id)
    if solicitud.version_vista is not None and solicitud.version_vista != vigente["version"]:
        raise ValueError("la versión del dato cambió; actualizá la bandeja y revisá la nueva versión")
    if vigente["doc_id"] != solicitud.doc_id:
        raise LookupError(f"el dato {solicitud.dato_id} no es del informe {solicitud.doc_id}")
    if leer.informe(conexion, solicitud.doc_id)["estado"] == "pendiente":
        raise ValueError("resolvé primero el informe antes de revisar sus datos")
    cambios = _corregidos(solicitud, vigente)
    _exigir(conexion, solicitud, vigente, vigente | cambios)
    if "pagina" in cambios or "cita" in cambios:  # la evidencia nueva va primero
        evidencia = json.loads(vigente["evidencia"]) or [{}]
        evidencia[0] = evidencia[0] | {"page": cambios.get("pagina", vigente["pagina"]),
                                       "quote": cambios.get("cita", vigente["cita"])}
        cambios["evidencia"] = json.dumps(evidencia, ensure_ascii=False)
    if solicitud.accion == "corregir":
        cambios["metodo_extraccion"] = "humano"
    suspendido = vigente["motivo"] == "conflicto_humano"
    if suspendido:  # v18 y v19 suspendían dos revisiones que discrepan: vuelve el ruteo de su última revisión
        cambios |= _ruteo_revisado(conexion, solicitud.tipo_dato, solicitud.dato_id)
    altas =(calculos.altas_por_periodo(conexion, solicitud.doc_id, solicitud.dato_id)
             if cambios.keys() & {"fecha_cierre", "meses", "tipo_periodo"} else ())
    version = alta_version(conexion, solicitud.tipo_dato, vigente, cambios | {
        "etapa": "revision", "decision": solicitud.accion, "autor": solicitud.revisor,
        "duracion_seg": solicitud.duracion_seg, "notas": solicitud.notas})
    # Una revisión alcanza: si contradice otra de la misma cifra, la más reciente queda y la otra se retira.
    retiros.conciliar(conexion, solicitud.doc_id, solicitud.tipo_dato)
    # Una fila `null` no está en ninguna tabla ni columna: no es operando de un derivado.
    es_null = vigente["ruta"].startswith(RUTA_NULL)
    if (solicitud.tipo_dato == "metrica" and not es_null and vigente["origen"] != "derived"
            and (solicitud.accion != "confirmar" or suspendido
                 or vigente["estado"] in ("descartado", "retirado"))):
        recalcular_derivados(conexion, {"doc_id": solicitud.doc_id}, {solicitud.dato_id}, altas)
    return version


def _ruteo_revisado(conexion: sqlite3.Connection, tipo: str, dato_id: str) -> dict:
    """`ruteo`, `motivo` y `confianza` de la última revisión del dato antes de suspenderlo."""
    tabla, columna, _ = TABLAS[tipo]
    previa = conexion.execute(
        f"SELECT ruteo, motivo, confianza FROM {tabla} WHERE {columna} = ? AND etapa = 'revision' "  # noqa: S608
        "AND motivo IS NOT 'conflicto_humano' ORDER BY version DESC LIMIT 1", (dato_id,)).fetchone()
    return dict(previa) if previa else {"motivo": None, "confianza": "{}"}


def _exigir_cabecera(conexion: sqlite3.Connection, solicitud: SolicitudRevision) -> None:
    """La cabecera sigue como la vio la persona, y el CUIT o la fecha se cambian solo si hay datos que
    esperan por ellos."""
    if solicitud.cabecera_vista is not None:
        actual = conexion.execute(
            "SELECT c.extraccion_id, c.cuit, c.fecha, e.nombre FROM catalogo c LEFT JOIN emisor e "
            "ON e.cuit = c.cuit WHERE c.doc_id = ?", (solicitud.doc_id,)).fetchone()
        if actual is None or tuple(actual) != solicitud.cabecera_vista:
            raise ValueError("la cabecera cambió; volvé a abrir el informe antes de resolverlo")
    # Sin datos que esperen, nada se volvería a rutear: el ruteo quedaría con la cabecera anterior.
    corr = solicitud.correccion
    if (corr is not None and (corr.cuit or corr.fecha_publicacion)
            and leer.informe(conexion, solicitud.doc_id)["estado"] != "pendiente"):
        raise ValueError("el CUIT y la fecha se corrigen solo en un informe pendiente")


def _resolver_informe(conexion: sqlite3.Connection, solicitud: SolicitudRevision) -> None:
    """Corrige el catálogo y `emisor` y le aplica a cada dato que esperaba por el informe su
    `ruteo_sin_informe`."""
    corr, doc_id = solicitud.correccion, solicitud.doc_id
    _exigir_cabecera(conexion, solicitud)
    if corr is not None:
        conexion.execute(_CORREGIR_CATALOGO, {"cuit": corr.cuit, "fecha": corr.fecha_publicacion,
                                              "doc_id": doc_id})
    fila = catalogo.fila(conexion, doc_id)
    if (not fila["cuit"] or not cuit_valido(fila["cuit"])
            or not fila["fecha"] or fecha_iso(fila["fecha"]) != fila["fecha"]):
        raise ValueError("el informe requiere un CUIT y una fecha válidos en el catálogo: corregilos")
    if corr is not None and (corr.cuit or corr.nombre_impreso):
        conexion.execute(_ALTA_EMISOR, {"cuit": fila["cuit"], "nombre": corr.nombre_impreso})
    esperan = 0
    for tipo, (_, _, vista) in TABLAS.items():
        for vigente in [dict(f) for f in conexion.execute(
                f"SELECT * FROM {vista} WHERE doc_id = ? AND motivo = 'informe_pendiente' "  # noqa: S608
                "AND estado = 'pendiente'", (doc_id,))]:
            confianza = json.loads(vigente["confianza"])
            sin = confianza.pop("ruteo_sin_informe", None)
            if sin is None:
                raise ValueError(f"falta el ruteo sin el problema del informe para {vigente['ruta']}")
            esperan += 1
            alta_version(conexion, tipo, dict(vigente), {
                "etapa": "ruteo", "ruteo": sin["ruteo"], "motivo": sin["motivo"],
                "confianza": json.dumps(confianza, ensure_ascii=False),
                "senales": json.dumps(sin["senales"], ensure_ascii=False), "autor": solicitud.revisor,
                "notas": solicitud.notas or f"informe {'corregido' if corr else 'confirmado'}"})
    if not esperan and corr is None:
        raise LookupError(f"ningún dato de {doc_id} espera por el informe")


def registrar_revision(conexion: sqlite3.Connection, solicitud: SolicitudRevision,
                       *otras: SolicitudRevision) -> ResultadoRevision:
    """Valida y guarda la revisión de una persona en una transacción (ver el módulo). `otras`, las de las
    demás lecturas de la misma cifra, van en la misma transacción: si una falla, no queda ninguna."""
    for cada in (solicitud, *otras):
        particion.exigir_no_holdout(cada.doc_id, conexion)
    base.migrar(conexion)
    ahora = datetime.now().isoformat(timespec="seconds")
    conexion.execute("BEGIN IMMEDIATE")
    try:
        version = None
        if solicitud.tipo_dato == "informe":
            _resolver_informe(conexion, solicitud)
        else:
            version = _revisar_dato(conexion, solicitud)
        for otra in otras:
            _revisar_dato(conexion, otra)
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    return ResultadoRevision(doc_id=solicitud.doc_id, tipo_dato=solicitud.tipo_dato,
                             dato_id=solicitud.dato_id, accion=solicitud.accion, version=version,
                             revisado_en=ahora)
