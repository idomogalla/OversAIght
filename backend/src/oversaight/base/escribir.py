"""Escritura de un informe en la base: registro final, staging y fragmentos, en una sola transacción.

Reprocesar reemplaza: se borra el informe (sus hechos, notas, factores, pendientes y fragmentos caen por
cascada) y se vuelve a escribir. `decision` no se toca: las vistas `v_*_vigente` la vuelven a aplicar por la
clave natural. Si algo falla, `ROLLBACK`: la base queda como estaba.

Reparto (mientras no exista el router de D03): un dato entra al registro final si su `revision.estado` no
es `pendiente` y el informe está aprobado; lo demás va a `pendiente`. El informe queda pendiente, con todos
sus datos, si no tiene extracción, si el CUIT del catálogo falta o tiene mal el dígito verificador, si no hay
fecha o alguna no existe, o si la fecha impresa no coincide con la del `doc_id`; entonces la publicación es la
del `doc_id` (al final, `-AAAAMMDD` o `_AAAA-MM-DD`).
"""
import json
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from oversaight import rutas, secciones
from oversaight.base import claves, fragmentos
from oversaight.documento import Documento
from oversaight.numbers import ESCALAS
from oversaight.ratios.derivados import claves_resueltas
from oversaight.schema import MetricObservation, QualitativeFactor, RatingObservation, ReportExtraction


@dataclass(frozen=True)
class Paquete:
    """Lo que se escribe de un informe: extracción, documento ingerido y confianza de cada dato por ruta (de
    `confianza.serializar`; sin ella, las columnas de confianza de `pendiente` quedan vacías)."""

    extraccion: ReportExtraction | None
    documento: Documento
    confianza: Mapping[str, dict] | None = None


Dato = MetricObservation | RatingObservation | QualitativeFactor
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
     confianza, cerrado_candidato, puntaje)
    VALUES (:doc_id, :clave, :tipo_dato, :ruta, :dato, :senales, :metodo_extraccion, :pagina, :bloque_ref,
     :run_id, :confianza, :cerrado_candidato, :puntaje)"""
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


def _cabecera(doc_id: str, extraccion: ReportExtraction | None, documento: Documento) -> dict:
    """La fila del informe, con su estado y sus señales."""
    reporte = extraccion.report if extraccion else None
    fecha, senales = fecha_publicacion(doc_id, reporte.report_date if reporte else None)
    cuit = rutas.cuit(doc_id)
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
    return {"doc_id": doc_id, "clave": clave, "metodo_extraccion": dato.metodo_extraccion,
            "estado_revision": dato.revision.estado if dato.revision else "automatico",
            "pagina": evidencia.page, "cita": evidencia.quote, "bloque_ref": evidencia.bloque_ref,
            "evidencia": json.dumps([e.model_dump(mode="json") for e in dato.evidence], ensure_ascii=False)}


def _hecho(m: MetricObservation) -> dict:
    return {"concepto": m.metric, "etiqueta_original": m.label_original, "valor_literal": m.value_raw,
            "valor": None if m.value is None else str(m.value), "tipo": m.kind, "moneda": m.currency,
            "escala": m.scale, "base_monetaria": m.currency_basis, "periodo_original": m.period_raw,
            "fecha_cierre": m.period_end, "meses": m.period_months, "tipo_periodo": m.period_type,
            "anualizado": None if m.anualizado is None else int(m.anualizado), "origen": m.origin}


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
            "confianza": "{}", "cerrado_candidato": None, "puntaje": None}


def _filas(
    cabecera: dict, extraccion: ReportExtraction, confianza: Mapping[str, dict] | None,
) -> list[tuple[str, dict]]:
    """Cada dato como (INSERT, fila): al registro final si está aprobado, si no a staging. Un factor sin
    categoría o polaridad (empate entre lecturas del LLM) va siempre a staging: la tabla `factor` las
    exige."""
    filas = []
    for tipo, (lista, clave_de, propias, insert) in _TIPOS.items():
        datos = [(clave_de(dato), dato) for dato in getattr(extraccion, lista)]
        repetidas, sobrantes = _repetidas(datos)
        if tipo == "metrica" and repetidas:
            repetidas, sobrantes = _resolver_consistentes(extraccion.metrics, datos, repetidas, sobrantes)
        for posicion, (clave, dato) in enumerate(datos):
            if posicion in sobrantes:
                continue
            pendiente = dato.revision is not None and dato.revision.estado == "pendiente"
            incompleto = tipo == "factor" and (dato.category is None or dato.polarity is None)
            if cabecera["estado"] == "aprobado" and not (pendiente or incompleto) and clave not in repetidas:
                filas.append((insert, _comun(cabecera["doc_id"], clave, dato) | propias(dato)))
                continue
            duplicada = clave in repetidas
            senales = (dato.revision.senales if dato.revision else []) + (
                ["clave_repetida"] if duplicada else [])
            ruta = f"{lista}[{posicion}]"
            fila = _pendiente(cabecera, clave, tipo, ruta, dato) | {"senales": json.dumps(senales)}
            filas.append((_PENDIENTE, fila | _campos_confianza(confianza, ruta, duplicada=duplicada)))
    return filas


def _informe_pendiente(
    cabecera: dict, extraccion: ReportExtraction | None, confianza: Mapping[str, dict] | None,
) -> dict:
    """La fila de staging del informe mismo, con sus señales."""
    fila = _pendiente(cabecera, claves.INFORME, "informe", "report", None) | {
        "senales": cabecera["senales"], **_campos_confianza(confianza, "report"),
    }
    if extraccion:
        evidencia = extraccion.report.evidence[0]
        fila |= {"dato": extraccion.report.model_dump_json(), "pagina": evidencia.page,
                 "bloque_ref": evidencia.bloque_ref}
    return fila


def guardar(conexion: sqlite3.Connection, run_id: str, doc_id: str, paquete: Paquete) -> dict:
    """Reemplaza el informe en la base, en una transacción, y devuelve cuántas filas escribió por tabla. La
    base tiene que estar migrada: la confianza de cada dato va a sus columnas de `pendiente`."""
    extraccion, documento, confianza = paquete.extraccion, paquete.documento, paquete.confianza
    cabecera = _cabecera(doc_id, extraccion, documento) | {"run_id": run_id}
    filas = _filas(cabecera, extraccion, confianza) if extraccion else []
    if cabecera["estado"] == "pendiente":
        filas.insert(0, (_PENDIENTE, _informe_pendiente(cabecera, extraccion, confianza)))
    trozos = fragmentos.armar(documento, secciones.cargar(), cabecera["calificadora"])
    conexion.execute("BEGIN IMMEDIATE")
    try:
        conexion.execute("DELETE FROM informe WHERE doc_id = ?", (doc_id,))
        if cabecera["cuit"]:
            conexion.execute(_EMISOR, (cabecera["cuit"], cabecera["nombre_impreso"]))
        conexion.execute(_INFORME, cabecera)
        for insert, fila in filas:
            conexion.execute(insert, fila)
        conexion.executemany(_FRAGMENTO, [
            (doc_id, orden, t.seccion, t.seccion_padre, t.categoria, t.rotulo, *t.paginas, t.texto,
             json.dumps(t.bloque_refs))
            for orden, t in enumerate(trozos)])
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    return {"estado": cabecera["estado"], "registro": sum(insert is not _PENDIENTE for insert, _ in filas),
            "pendientes": sum(insert is _PENDIENTE for insert, _ in filas), "fragmentos": len(trozos)}
