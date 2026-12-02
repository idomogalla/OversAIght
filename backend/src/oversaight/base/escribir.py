"""Escritura de un informe en la base: registro final, staging y fragmentos, en una sola transacción.

Reprocesar reemplaza: se borra el informe (sus hechos, notas, factores, pendientes y fragmentos caen por
cascada) y se vuelve a escribir. `decision` no se toca: las vistas `v_*_vigente` la vuelven a aplicar por la
clave natural. Si algo falla, `ROLLBACK`: la base queda como estaba.

El reparto entre registro final y `pendiente` lo decide `router.decidir`: lo aprobado va a `hecho`/`nota`/
`factor`, y lo revisado o bloqueado a `pendiente` con su motivo, grupo y versión; también cada `null` de un
dato entero que `router.decidir_null` manda a revisar (`ruta` `null:<campo>`). El informe queda pendiente,
con todos sus datos, si falta extracción, CUIT o fecha válidos, o si la fecha impresa no coincide con el
`doc_id`; entonces la publicación es la del `doc_id` (al final, `-AAAAMMDD` o `_AAAA-MM-DD`).
"""
import json
import re
import sqlite3
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from oversaight import router, secciones
from oversaight.base import catalogo, claves, fragmentos
from oversaight.catalog import POR_ID
from oversaight.confianza import ContextoLLM
from oversaight.documento import Documento
from oversaight.numbers import ESCALAS
from oversaight.ratios.derivados import claves_resueltas
from oversaight.schema import MetricObservation, QualitativeFactor, RatingObservation, ReportExtraction


@dataclass(frozen=True)
class Paquete:
    """Lo que se escribe de un informe: extracción, documento ingerido, confianza y contexto del router."""

    extraccion: ReportExtraction | None
    documento: Documento
    confianza: Mapping[str, dict] | None = None
    contextos_llm: Mapping[str, ContextoLLM] | None = None
    nulos_llm: tuple[router.EntradaNull, ...] = ()


Dato = MetricObservation | RatingObservation | QualitativeFactor
# Pedidos `null` de un dato entero: dejan fila en `pendiente` si el router los manda a revisar. Los de
# atributos de una nota y del informe siguen solo en `propuesta_llm` (su clave es la del dato aprobado).
_NULOS_ENTEROS = ("metricas", "notas", "factores")
RUTA_NULL = "null:"  # prefijo de la `ruta` de una fila `null` en `pendiente`
# Los `null` que una persona corrigió (su última decisión humana es `corregir` sobre un valor extraído
# `null`): su fila se reescribe aunque el router ya no los mande a revisar, así la corrección sigue vigente.
_NULOS_CORREGIDOS = """SELECT clave, motivo, grupo, version FROM decision
    WHERE id IN (SELECT MAX(id) FROM decision
                 WHERE doc_id = ? AND ronda = 1 AND revisor != 'calculadora' GROUP BY clave)
      AND decision = 'corregir' AND valor_extraido IS NULL"""
# Columna de `hecho` -> campo de la métrica del contrato (también las claves de `campos_corregidos`).
CAMPOS_HECHO = {"concepto": "metric", "etiqueta_original": "label_original", "valor_literal": "value_raw",
                "valor": "value", "tipo": "kind", "moneda": "currency", "escala": "scale",
                "base_monetaria": "currency_basis", "periodo_original": "period_raw",
                "fecha_cierre": "period_end", "meses": "period_months", "tipo_periodo": "period_type",
                "origen": "origin"}
_FECHA_DOC_ID = re.compile(r"[-_](\d{4})-?(\d{2})-?(\d{2})$")
_PESOS_CUIT = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)

_INFORME = """INSERT INTO informe
    (doc_id, sha256, cuit, calificadora, tipo, nombre_impreso, fecha_publicacion, fecha_impresa,
     incorporado_en, estado, senales, run_id, config_hash, schema_version)
    VALUES (:doc_id, :sha256, :cuit, :calificadora, :tipo, :nombre_impreso, :fecha_publicacion,
     :fecha_impresa, :incorporado_en, :estado, :senales, :run_id, :config_hash, :schema_version)"""
_EMISOR = """INSERT INTO emisor (cuit, nombre) VALUES (?, ?)
    ON CONFLICT (cuit) DO UPDATE SET nombre = COALESCE(excluded.nombre, emisor.nombre)"""
_HECHO = """INSERT INTO hecho
    (doc_id, clave, concepto, etiqueta_original, valor_literal, valor, tipo, moneda, escala, base_monetaria,
     periodo_original, fecha_cierre, meses, tipo_periodo, anualizado, origen, metodo_extraccion,
     estado_revision, pagina, cita, bloque_ref, evidencia)
    VALUES (:doc_id, :clave, :concepto, :etiqueta_original, :valor_literal, :valor, :tipo, :moneda, :escala,
     :base_monetaria, :periodo_original, :fecha_cierre, :meses, :tipo_periodo, :anualizado, :origen,
     :metodo_extraccion, :estado_revision, :pagina, :cita, :bloque_ref, :evidencia)"""
_NOTA = """INSERT INTO nota
    (doc_id, clave, instrumento, tipo_instrumento, alcance_moneda, nota, perspectiva, rating_watch, accion,
     nota_anterior, perspectiva_anterior, metodo_extraccion, estado_revision, pagina, cita, bloque_ref,
     evidencia)
    VALUES (:doc_id, :clave, :instrumento, :tipo_instrumento, :alcance_moneda, :nota, :perspectiva,
     :rating_watch, :accion, :nota_anterior, :perspectiva_anterior, :metodo_extraccion, :estado_revision,
     :pagina, :cita, :bloque_ref, :evidencia)"""
_FACTOR = """INSERT INTO factor
    (doc_id, clave, tipo, categoria, polaridad, enunciado, origen, metodo_extraccion, estado_revision, pagina,
     cita, bloque_ref, evidencia)
    VALUES (:doc_id, :clave, :tipo, :categoria, :polaridad, :enunciado, :origen, :metodo_extraccion,
     :estado_revision, :pagina, :cita, :bloque_ref, :evidencia)"""
_PENDIENTE = """INSERT INTO pendiente
    (doc_id, clave, tipo_dato, ruta, dato, senales, metodo_extraccion, pagina, bloque_ref, run_id,
     confianza, cerrado_candidato, puntaje, motivo, grupo, version)
    VALUES (:doc_id, :clave, :tipo_dato, :ruta, :dato, :senales, :metodo_extraccion, :pagina, :bloque_ref,
     :run_id, :confianza, :cerrado_candidato, :puntaje, :motivo, :grupo, :version)"""
_FRAGMENTO = """INSERT INTO fragmento
    (doc_id, orden, seccion, seccion_padre, categoria, rotulo, pagina_desde, pagina_hasta, texto, bloque_refs)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""


def _fecha(texto: str | None) -> str | None:
    """La fecha ISO si existe en el calendario («2024-02-31» no), si no `None`."""
    try:
        return date.fromisoformat(texto).isoformat() if texto else None
    except ValueError:
        return None


def fecha_publicacion(doc_id: str, impresa: str | None) -> tuple[str | None, list[str]]:
    """La fecha de publicación validada y las señales: la impresa solo si coincide con la del `doc_id`."""
    partes = _FECHA_DOC_ID.search(doc_id)
    del_doc_id, valida = _fecha("-".join(partes.groups()) if partes else None), _fecha(impresa)
    senales = ["fecha_invalida"] if (impresa and not valida) or (partes and not del_doc_id) else []
    if del_doc_id is None and valida is None:
        return None, [*senales, "sin_fecha"]
    if valida == del_doc_id:
        return valida, senales
    return del_doc_id or valida, [*senales, "fecha_no_coincide"]


def cuit_valido(cuit: str) -> bool:
    """Once dígitos con el dígito verificador correcto (módulo 11; un resto de 10 da 9)."""
    if len(cuit) != 11 or not cuit.isdigit():
        return False
    resto = 11 - sum(int(d) * peso for d, peso in zip(cuit, _PESOS_CUIT, strict=False)) % 11
    return {11: 0, 10: 9}.get(resto, resto) == int(cuit[10])


def _cabecera(doc_id: str, cuit: str | None, extraccion: ReportExtraction | None,
              documento: Documento) -> dict:
    """La fila del informe, con su estado y sus señales."""
    reporte = extraccion.report if extraccion else None
    fecha, senales = fecha_publicacion(doc_id, reporte.report_date if reporte else None)
    senales += ["sin_cuit"] if not cuit else [] if cuit_valido(cuit) else ["cuit_invalido"]
    senales += [] if extraccion else ["sin_extraccion"]
    senales += reporte.revision.senales if reporte and reporte.revision else []
    return {"doc_id": doc_id, "sha256": documento.sha256, "cuit": cuit,
            "calificadora": reporte.agency if reporte else None,
            "tipo": reporte.report_type if reporte else None,
            "nombre_impreso": reporte.issuer_name if reporte else None, "fecha_publicacion": fecha,
            "fecha_impresa": reporte.report_date if reporte else None,
            "incorporado_en": datetime.now().isoformat(timespec="seconds"),
            "estado": "pendiente" if senales else "aprobado", "senales": json.dumps(senales),
            "config_hash": documento.config_hash,
            "schema_version": extraccion.schema_version if extraccion else None}


def _comun(doc_id: str, clave: str, dato: Dato) -> dict:
    """Las columnas que comparten hechos, notas y factores: clave, método, estado y la primera evidencia."""
    evidencia = dato.evidence[0]
    estado_rev = dato.revision.estado if dato.revision else "automatico"
    if estado_rev == "pendiente":
        estado_rev = "automatico"
    return {"doc_id": doc_id, "clave": clave, "metodo_extraccion": dato.metodo_extraccion,
            "estado_revision": estado_rev,
            "pagina": evidencia.page, "cita": evidencia.quote, "bloque_ref": evidencia.bloque_ref,
            "evidencia": json.dumps([e.model_dump(mode="json") for e in dato.evidence], ensure_ascii=False)}


def _hecho(m: MetricObservation) -> dict:
    return {columna: getattr(m, campo) for columna, campo in CAMPOS_HECHO.items()} | {
        "valor": None if m.value is None else str(m.value),
        "anualizado": None if m.anualizado is None else int(m.anualizado)}


def _nota(r: RatingObservation) -> dict:
    return {"instrumento": r.instrument, "tipo_instrumento": r.instrument_type,
            "alcance_moneda": r.currency_scope,
            "nota": r.rating, "perspectiva": r.outlook, "rating_watch": r.rating_watch, "accion": r.action,
            "nota_anterior": r.previous_rating, "perspectiva_anterior": r.previous_outlook}


def _factor(f: QualitativeFactor) -> dict:
    return {"tipo": f.kind, "categoria": f.category, "polaridad": f.polarity, "enunciado": f.statement,
            "origen": f.origin}


# tipo de dato: (lista del contrato, clave, columnas propias, INSERT del registro final)
_TIPOS = {"metrica": ("metrics", claves.metrica, _hecho, _HECHO),
          "nota": ("ratings", claves.nota, _nota, _NOTA),
          "factor": ("factors", claves.factor, _factor, _FACTOR)}


def _repetidas(datos: list[tuple[str, Dato]]) -> tuple[set[str], set[int]]:
    """Claves con datos que dicen otra cosa, y las posiciones de los que repiten uno anterior (sobran)."""
    vistos: dict[str, set[tuple]] = {}
    sobrantes = set()
    for posicion, (clave, dato) in enumerate(datos):
        contenido = claves.contenido(dato)
        if contenido in vistos.setdefault(clave, set()):
            sobrantes.add(posicion)
        vistos[clave].add(contenido)
    return {clave for clave, contenidos in vistos.items() if len(contenidos) > 1}, sobrantes


def _campos_confianza(confianza: Mapping[str, dict] | None, ruta: str, *, duplicada: bool = False) -> dict:
    """Columnas `confianza`, `cerrado_candidato` y `puntaje` para una fila de `pendiente`."""
    info = (confianza or {}).get(ruta)
    if not info:
        return {"confianza": "{}", "cerrado_candidato": 0 if duplicada else None, "puntaje": None}
    datos = dict(info)
    candidato = datos.get("cerrado_candidato")
    if duplicada:
        candidato = False
        faltantes = list(datos.get("faltantes") or [])
        if "clave_repetida" not in faltantes:
            faltantes.append("clave_repetida")
        datos["faltantes"] = faltantes
    return {
        "confianza": json.dumps(datos, ensure_ascii=False),
        "cerrado_candidato": None if candidato is None else int(bool(candidato)),
        "puntaje": datos.get("puntaje"),
    }


def _precision_base(m: MetricObservation) -> Decimal:
    """Unidad del último dígito en escala base (menor = mayor precisión)."""
    factor = ESCALAS[m.scale] if m.kind == "currency" and m.scale else Decimal(1)
    exp = min(0, m.value.as_tuple().exponent) if m.value is not None else 0
    return Decimal(1).scaleb(exp) * factor


def _resolver_consistentes(
    metricas: list[MetricObservation],
    datos: list[tuple[str, Dato]],
    repetidas: set[str],
    sobrantes: set[int],
) -> tuple[set[str], set[int]]:
    """Si dos tablas son consistentes en D10 para una clave, guarda solo la de más precisión."""
    for clave in repetidas & claves_resueltas(metricas):
        posiciones = [i for i, (c, _) in enumerate(datos) if c == clave and i not in sobrantes]
        if len({datos[i][1].evidence[0].bloque_ref for i in posiciones}) != len(posiciones):
            continue
        elegida = min(
            posiciones,
            key=lambda i: (
                _precision_base(datos[i][1]),
                1 if (datos[i][1].revision and datos[i][1].revision.estado == "pendiente") else 0,
                i,
            ),
        )
        sobrantes.update(i for i in posiciones if i != elegida)
        repetidas.discard(clave)
    return repetidas, sobrantes


def _pendiente(cabecera: dict, clave: str, tipo: str, ruta: str, dato: Dato | None) -> dict:
    """La fila de staging de un dato (o del informe, si `dato` es `None`), con el objeto del contrato."""
    evidencia = dato.evidence[0] if dato else None
    return {"doc_id": cabecera["doc_id"], "clave": clave, "tipo_dato": tipo, "ruta": ruta,
            "dato": dato.model_dump_json() if dato else "null", "senales": "[]", "run_id": cabecera["run_id"],
            "metodo_extraccion": dato.metodo_extraccion if dato else None,
            "pagina": evidencia.page if evidencia else None,
            "bloque_ref": evidencia.bloque_ref if evidencia else None,
            "confianza": "{}", "cerrado_candidato": None, "puntaje": None,
            "motivo": None, "grupo": None, "version": None}


def _entrada_router(
    cabecera: dict, info_dato: tuple[str, str, str, Dato], paquete: Paquete, duplicada: bool,
) -> router.EntradaDato:
    clave, tipo, ruta, dato = info_dato
    conf = (paquete.confianza or {}).get(ruta) or {}
    ctx_llm = (paquete.contextos_llm or {}).get(ruta)
    incidencias = tuple(inc["severidad"] for inc in (conf.get("incidencias") or ()) if "severidad" in inc)
    pend_ext = dato.revision is not None and dato.revision.estado == "pendiente"
    incompleto = tipo == "factor" and (dato.category is None or dato.polarity is None)
    return router.EntradaDato(
        doc_id=cabecera["doc_id"], clave=clave, tipo_dato=tipo,
        calificadora=cabecera["calificadora"], metodo=dato.metodo_extraccion,
        origen_llm=ctx_llm.origen if ctx_llm else None,
        version=ctx_llm.version if ctx_llm else None,
        pendiente_extraccion=pend_ext, incompleto=incompleto, duplicado=duplicada,
        incidencias_severidad=incidencias,
        cerrado_candidato=bool(conf.get("cerrado_candidato")) and not duplicada,
    )


def _senales_router(paquete: Paquete, ruta: str, dato: Dato, duplicada: bool) -> dict[str, bool]:
    conf = (paquete.confianza or {}).get(ruta) or {}
    senales = set(conf.get("senales") or ())
    rev = set(dato.revision.senales) if dato.revision else set()
    return {
        "cerrado_candidato": bool(conf.get("cerrado_candidato")) and not duplicada,
        "difiere_reglas_llm": "difiere_reglas_llm" in senales or "difiere_reglas_llm" in rev,
        "lecturas_unanimes": "lecturas_unanimes" in senales,
        "llm_agotado": "llm_agotado" in rev,
    }


def _filas(
    cabecera: dict, extraccion: ReportExtraction, paquete: Paquete,
    config: router.ConfigAutonomia, bajas: Mapping[tuple[str, str], str] | None = None,
) -> tuple[list[tuple[str, dict]], list[dict]]:
    """Reparte cada dato con el router: registro final si aprueba, si no staging con su motivo."""
    filas, detalle = [], []
    for tipo, (lista, clave_de, propias, insert) in _TIPOS.items():
        datos = [(clave_de(dato), dato) for dato in getattr(extraccion, lista)]
        repetidas, sobrantes = _repetidas(datos)
        if tipo == "metrica" and repetidas:
            repetidas, sobrantes = _resolver_consistentes(extraccion.metrics, datos, repetidas, sobrantes)
        for posicion, (clave, dato) in enumerate(datos):
            if posicion in sobrantes:
                continue
            ruta = f"{lista}[{posicion}]"
            duplicada = clave in repetidas
            res = router.decidir(_entrada_router(cabecera, (clave, tipo, ruta, dato), paquete, duplicada),
                                 cabecera["estado"], config, bajas)
            detalle.append({"clave": clave, "tipo_dato": tipo, "ruta": ruta, "decision": res.decision,
                            "motivo": res.motivo, "grupo": res.grupo, "version": res.version,
                            **_senales_router(paquete, ruta, dato, duplicada)})
            if res.decision == "aprobar":
                filas.append((insert, _comun(cabecera["doc_id"], clave, dato) | propias(dato)))
                continue
            extras = ["clave_repetida"] if duplicada else []
            senales = (dato.revision.senales if dato.revision else []) + extras
            fila = (_pendiente(cabecera, clave, tipo, ruta, dato)
                    | {"senales": json.dumps(senales), "motivo": res.motivo,
                       "grupo": res.grupo, "version": res.version}
                    | _campos_confianza(paquete.confianza, ruta, duplicada=duplicada))
            filas.append((_PENDIENTE, fila))
    return filas, detalle


def _informe_pendiente(
    cabecera: dict, extraccion: ReportExtraction | None, confianza: Mapping[str, dict] | None,
) -> dict:
    """La fila de staging del informe mismo, con sus señales y motivo `informe_pendiente`."""
    fila = _pendiente(cabecera, claves.INFORME, "informe", "report", None) | {
        "senales": cabecera["senales"],
        "motivo": "informe_pendiente",
        "grupo": router.nombre_grupo(cabecera["calificadora"], "informe", None),
        "version": None,
        **_campos_confianza(confianza, "report"),
    }
    if extraccion:
        evidencia = extraccion.report.evidence[0]
        fila |= {"dato": extraccion.report.model_dump_json(), "pagina": evidencia.page,
                 "bloque_ref": evidencia.bloque_ref}
    return fila


def _rutear_nulos(
    doc_id: str, nulos: tuple[router.EntradaNull, ...], config: router.ConfigAutonomia,
) -> list[dict]:
    salida = []
    for nulo in nulos:
        res = router.decidir_null(nulo, doc_id, config)
        salida.append({"clave": nulo.clave, "tipo": nulo.tipo, "tipo_dato": nulo.tipo_dato,
                       "campo": nulo.campo, "marca": nulo.marca, "decision": res.decision,
                       "motivo": res.motivo, "grupo": res.grupo, "version": res.version})
    return salida


def _pendiente_null(cabecera: dict, nulo: dict) -> dict:
    """La fila de staging de un `null` en revisión: `ruta` `null:<campo>` y `dato` con lo pedido y `value`
    `null` (una métrica suma `metric` y `kind` del catálogo, para que la vista tenga concepto y tipo)."""
    dato = {"clave": nulo["clave"], "tipo": nulo["tipo"], "campo": nulo["campo"], "value": None}
    if nulo["tipo"] == "metricas":
        metrica = nulo["campo"].removeprefix("metrics.")
        dato |= {"metric": metrica, "kind": POR_ID[metrica].kind}
    return _pendiente(cabecera, nulo["clave"], nulo["tipo_dato"], f"{RUTA_NULL}{nulo['campo']}", None) | {
        "dato": json.dumps(dato, ensure_ascii=False),
        "motivo": nulo["motivo"], "grupo": nulo["grupo"], "version": nulo["version"]}


def _filas_null(conexion: sqlite3.Connection, cabecera: dict, nulos: list[dict]) -> list[tuple[str, dict]]:
    """Las filas `null` de datos enteros: las que el router manda a revisar y las que una persona corrigió
    (con el motivo, grupo y versión de su decisión)."""
    nulos = [nulo for nulo in nulos if nulo["tipo"] in _NULOS_ENTEROS]
    corregidos = {f["clave"]: dict(f) for f in conexion.execute(_NULOS_CORREGIDOS, (cabecera["doc_id"],))
                  } if any(nulo["decision"] != "revisar" for nulo in nulos) else {}
    return [(_PENDIENTE, _pendiente_null(cabecera, nulo if nulo["decision"] == "revisar"
                                         else nulo | corregidos[nulo["clave"]]))
            for nulo in nulos if nulo["decision"] == "revisar" or nulo["clave"] in corregidos]


def _conteos_router(datos: list[dict], nulos: list[dict]) -> dict[str, dict[str, int]]:
    items = [*datos, *nulos]
    por_decision = Counter(item["decision"] for item in items)
    por_motivo = Counter(item["motivo"] for item in items if item["motivo"] is not None)
    return {"por_decision": dict(por_decision), "por_motivo": dict(por_motivo)}


@dataclass
class FilasInforme:
    """Filas preparadas antes de tomar el bloqueo y detalle del router para la corrida."""

    cabecera: dict
    filas: list[tuple[str, dict]]
    fragmentos: list[tuple]
    router: dict

    def publicar_router(self, ruta: Path) -> None:
        """Publica las decisiones del router después de confirmar las filas."""
        ruta.parent.mkdir(parents=True, exist_ok=True)
        contenido = {"doc_id": self.cabecera["doc_id"], "estado_informe": self.cabecera["estado"],
                     **self.router}
        ruta.write_text(json.dumps(contenido, ensure_ascii=False, indent=2), encoding="utf-8")


def preparar(conexion: sqlite3.Connection, run_id: str, doc_id: str, paquete: Paquete) -> FilasInforme:
    """Arma el informe, con lecturas de catálogo y autonomía, sin modificar la base."""
    extraccion, documento, confianza = paquete.extraccion, paquete.documento, paquete.confianza
    config, bajas = router.cargar_config(), router.fechas_baja(conexion)
    cabecera = _cabecera(doc_id, catalogo.fila(conexion, doc_id)["cuit"], extraccion, documento)
    cabecera["run_id"] = run_id
    filas, detalle_datos = _filas(cabecera, extraccion, paquete, config, bajas) if extraccion else ([], [])
    if cabecera["estado"] == "pendiente":
        filas.insert(0, (_PENDIENTE, _informe_pendiente(cabecera, extraccion, confianza)))
    detalle_nulos = _rutear_nulos(doc_id, paquete.nulos_llm, config)
    conteos = _conteos_router(detalle_datos, detalle_nulos)
    trozos = fragmentos.armar(documento, secciones.cargar(), cabecera["calificadora"])
    fragmentos_sql = [(doc_id, orden, t.seccion, t.seccion_padre, t.categoria, t.rotulo, *t.paginas,
                       t.texto, json.dumps(t.bloque_refs)) for orden, t in enumerate(trozos)]
    detalle = {"conteos": conteos, "datos": detalle_datos, "nulos": detalle_nulos}
    return FilasInforme(cabecera, filas, fragmentos_sql, detalle)


def guardar_filas(conexion: sqlite3.Connection, informe: FilasInforme, *,
                  actualizar_nombre: bool = True) -> dict:
    """Reemplaza las filas y recupera las correcciones humanas con el bloqueo ya tomado."""
    cabecera, detalle = informe.cabecera, informe.router
    doc_id = cabecera["doc_id"]
    conexion.execute("BEGIN IMMEDIATE")
    try:
        filas = informe.filas + _filas_null(conexion, cabecera, detalle["nulos"])
        conexion.execute("DELETE FROM informe WHERE doc_id = ?", (doc_id,))
        if cabecera["cuit"]:
            nombre = cabecera["nombre_impreso"] if actualizar_nombre else None
            conexion.execute(_EMISOR, (cabecera["cuit"], nombre))
        conexion.execute(_INFORME, cabecera)
        for insert, fila in filas:
            conexion.execute(insert, fila)
        conexion.executemany(_FRAGMENTO, informe.fragmentos)
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    pendientes = sum(insert == _PENDIENTE for insert, _ in filas)
    return {"estado": cabecera["estado"], "registro": len(filas) - pendientes,
            "pendientes": pendientes, "fragmentos": len(informe.fragmentos),
            "router_decisiones": detalle["conteos"]["por_decision"],
            "router_motivos": detalle["conteos"]["por_motivo"]}


def guardar(conexion: sqlite3.Connection, run_id: str, doc_id: str, paquete: Paquete, *,
            salida_router: Path | None = None) -> dict:
    """Prepara y escribe un informe en el proceso principal."""
    informe = preparar(conexion, run_id, doc_id, paquete)
    conteos = guardar_filas(conexion, informe)
    if salida_router is not None:
        informe.publicar_router(salida_router)
    return conteos


def alta_catalogo(conexion: sqlite3.Connection, fila: dict) -> None:
    """Incorpora un informe descargado y sus fuentes."""
    conexion.execute(
        """INSERT INTO catalogo
           (doc_id, archivo, sha256, razon_social, cuit, calificadora, fecha, split, fuentes)
           VALUES (:doc_id, :archivo, :sha256, :razon_social, :cuit,
                   :calificadora, :fecha, :split, :fuentes)""",
        {campo: None for campo in ("razon_social", "cuit", "calificadora", "fecha")} | fila
        | {"fuentes": json.dumps(fila.get("fuentes", []), ensure_ascii=False)})


def sumar_fuente(conexion: sqlite3.Connection, doc_id: str, url: str) -> None:
    """Si la URL es nueva para este informe, la agrega sin perder las demás."""
    conexion.execute(
        """UPDATE catalogo SET fuentes = json_insert(fuentes, '$[#]', ?)
           WHERE doc_id = ? AND NOT EXISTS (SELECT 1 FROM json_each(fuentes) WHERE value = ?)""",
        (url, doc_id, url))


def salteada(conexion: sqlite3.Connection, url: str, motivo: str, fecha: str) -> None:
    """Registra una presentación de la CNV que no produjo un informe; si otra descarga ya la registró, no
    hace nada."""
    conexion.execute("""INSERT INTO cnv_salteada (url, motivo, fecha) VALUES (?, ?, ?)
                        ON CONFLICT (url) DO NOTHING""", (url, motivo, fecha))
