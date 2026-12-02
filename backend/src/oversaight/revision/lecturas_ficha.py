"""Lecturas de verificación documental (FTS5 y CSV opcional) y ficha de emisor (sin `holdout`)."""
import csv
import json
import sqlite3
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from oversaight import rutas
from oversaight.base import catalogo, leer
from oversaight.revision.consultas import listar_informes
from oversaight.revision.modelos import ConsultaTextoInforme, FiltroInformes
from oversaight.secciones import TEXTO_FIJO

_FACTORES_ESCALA = {
    "unidades": Decimal("1"),
    "miles": Decimal("1000"),
    "millones": Decimal("1000000"),
    "miles_de_millones": Decimal("1000000000"),
}
_BUSCAR_DOC = """SELECT f.orden, f.doc_id, f.seccion, f.seccion_padre, f.categoria, f.rotulo,
           f.pagina_desde, f.pagina_hasta, f.bloque_refs, f.texto,
           snippet(fragmento_fts, 1, '[', ']', '…', 24) AS extracto
    FROM fragmento_fts JOIN fragmento f ON f.id = fragmento_fts.rowid
    WHERE f.doc_id = :doc_id
      AND f.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND fragmento_fts MATCH :consulta
      AND (:categoria IS NULL OR f.categoria = :categoria)
      AND (:incluir_fijo = 1 OR f.categoria NOT IN (SELECT value FROM json_each(:fijo)))
      AND (:pagina IS NULL OR (f.pagina_desde <= :pagina AND f.pagina_hasta >= :pagina))
    ORDER BY bm25(fragmento_fts, 2.0, 1.0), f.orden LIMIT :limite"""
_LISTAR_DOC = """SELECT orden, doc_id, seccion, seccion_padre, categoria, rotulo,
           pagina_desde, pagina_hasta, bloque_refs, texto, '' AS extracto
    FROM fragmento
    WHERE doc_id = :doc_id
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:categoria IS NULL OR categoria = :categoria)
      AND (:incluir_fijo = 1 OR categoria NOT IN (SELECT value FROM json_each(:fijo)))
      AND (:pagina IS NULL OR (pagina_desde <= :pagina AND pagina_hasta >= :pagina))
    ORDER BY orden LIMIT :limite"""
_EMISOR_DOCS = f"""SELECT c.doc_id, c.cuit, c.calificadora, c.fecha AS fecha_publicacion, c.fecha_impresa,
           COALESCE(em.nombre, c.razon_social) AS nombre, {leer.ESTADO_INFORME} AS estado
    FROM catalogo c LEFT JOIN emisor em ON em.cuit = c.cuit
    WHERE c.cuit = :cuit AND c.extraccion_id IS NOT NULL
      AND c.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:calificadora IS NULL OR c.calificadora = :calificadora)
    ORDER BY c.fecha, c.doc_id"""  # noqa: S608
_NOTAS_EMISOR = """SELECT * FROM v_calificacion_vigente
    WHERE cuit = :cuit AND estado IN ('aprobado', 'revisado') AND nota IS NOT NULL
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:calificadora IS NULL OR calificadora = :calificadora)
    ORDER BY fecha_publicacion, instrumento, ruta"""
_HECHOS_EMISOR = """SELECT * FROM v_metrica_vigente
    WHERE cuit = :cuit AND estado IN ('aprobado', 'revisado') AND valor_literal IS NOT NULL
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND (:calificadora IS NULL OR calificadora = :calificadora)
    ORDER BY fecha_publicacion, concepto, fecha_cierre, ruta"""
_EMISORES_OPC = """SELECT c.cuit, MAX(COALESCE(em.nombre, c.razon_social)) AS nombre, COUNT(*) AS vigentes
    FROM catalogo c LEFT JOIN emisor em ON em.cuit = c.cuit
    WHERE c.cuit IS NOT NULL AND c.extraccion_id IS NOT NULL
      AND c.doc_id NOT IN (SELECT value FROM json_each(:holdout))
    GROUP BY c.cuit ORDER BY COALESCE(MAX(COALESCE(em.nombre, c.razon_social)), c.cuit), c.cuit"""
_CALS_OPC = """SELECT DISTINCT calificadora FROM catalogo
    WHERE calificadora IS NOT NULL AND extraccion_id IS NOT NULL
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
    ORDER BY calificadora"""
_SENALES_DAT_OPC = """SELECT DISTINCT s.value AS senal FROM v_bandeja b, json_each(b.senales) s
    WHERE b.doc_id NOT IN (SELECT value FROM json_each(:holdout)) ORDER BY 1"""
_MOTIVOS_OPC = """SELECT DISTINCT motivo FROM v_bandeja
    WHERE doc_id NOT IN (SELECT value FROM json_each(:holdout)) ORDER BY 1"""
_DATOS_HISTORIA = """SELECT tipo_dato, dato_id, doc_id, ruta, fecha_publicacion, descripcion, estado FROM (
    SELECT 'nota' AS tipo_dato, calificacion_id AS dato_id, doc_id, ruta, fecha_publicacion,
           COALESCE(nota, 'Sin nota') || ' · ' || COALESCE(instrumento, 'sin instrumento') AS descripcion,
           estado, cuit, calificadora FROM v_calificacion_vigente
    UNION ALL
    SELECT 'metrica', metrica_id, doc_id, ruta, fecha_publicacion,
           concepto || ' ' || COALESCE(fecha_cierre, periodo_original, '') || ' · ' ||
           COALESCE(valor_literal, '—'),
           estado, cuit, calificadora FROM v_metrica_vigente
    UNION ALL
    SELECT 'factor', factor_id, doc_id, ruta, fecha_publicacion, COALESCE(enunciado, 'Sin factor'),
           estado, cuit, calificadora FROM v_factor_vigente)
    WHERE cuit = :cuit AND (:calificadora IS NULL OR calificadora = :calificadora)
      AND doc_id NOT IN (SELECT value FROM json_each(:holdout))
    ORDER BY fecha_publicacion, doc_id, tipo_dato DESC, ruta"""

def _consulta_fts(texto: str) -> str:
    return " ".join('"' + palabra.replace('"', '""') + '"' for palabra in texto.split())


def buscar_en_informe(
    conexion: sqlite3.Connection, consulta: ConsultaTextoInforme,
) -> list[dict]:
    """Busca o recorre fragmentos de un informe (incluido pendiente), excluyendo `holdout`."""
    params = {
        "doc_id": consulta.doc_id, "categoria": consulta.categoria, "pagina": consulta.pagina,
        "incluir_fijo": int(consulta.incluir_texto_fijo), "fijo": json.dumps(TEXTO_FIJO),
        "limite": consulta.limite, "holdout": catalogo.ocultos_json(conexion),
    }
    if consulta.texto.split():
        sql = _BUSCAR_DOC
        params["consulta"] = _consulta_fts(consulta.texto)
    else:
        sql = _LISTAR_DOC
    return [dict(f) | {"bloque_refs": json.loads(f["bloque_refs"])} for f in conexion.execute(sql, params)]


def buscar_en_emisor(
    conexion: sqlite3.Connection, texto: str, cuit: str, fecha_corte: str, categoria: str | None = None,
) -> list[dict]:
    """Búsqueda FTS5 en informes vigentes del emisor hasta `fecha_corte`, excluyendo `holdout`."""
    return leer.buscar(conexion, texto, cuit, fecha_corte, categoria)


def _decimal(texto: str | None) -> Decimal | None:
    if texto is None:
        return None
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def _reexpresiones(montos: list[dict]) -> list[dict]:
    """Detecta diferencias para el mismo concepto, período y moneda entre distintos informes."""
    grupos: dict[tuple, list[dict]] = defaultdict(list)
    for m in montos:
        if m["fecha_cierre"] and m["moneda"]:
            grupos[(m["concepto"], m["fecha_cierre"], m["meses"], m["tipo_periodo"], m["moneda"])].append(m)
    hallazgos = []
    for (concepto, cierre, meses, tipo_p, moneda), filas in grupos.items():
        if len({f["doc_id"] for f in filas}) < 2:
            continue
        comparables = {
            (f["valor"] * _FACTORES_ESCALA[f["escala"]]
             if f["valor"] is not None and f["escala"] in _FACTORES_ESCALA
             else (f["valor"], f["escala"]))
            for f in filas
        }
        if len(comparables) > 1:
            hallazgos.append({
                "concepto": concepto, "fecha_cierre": cierre, "meses": meses,
                "tipo_periodo": tipo_p, "moneda": moneda, "observaciones": filas,
            })
    return hallazgos


def ficha_emisor(
    conexion: sqlite3.Connection, cuit: str, calificadora: str | None = None,
) -> dict:
    """Devuelve calificaciones, ratios, montos intra-informe y reexpresiones del emisor (sin `holdout`)."""
    params = {"cuit": cuit, "calificadora": calificadora, "holdout": catalogo.ocultos_json(conexion)}
    informes = [dict(r) for r in conexion.execute(_EMISOR_DOCS, params)]
    notas = [dict(r) for r in conexion.execute(_NOTAS_EMISOR, params)]
    hechos = [dict(r) | {"valor": _decimal(r["valor"])} for r in conexion.execute(_HECHOS_EMISOR, params)]
    ratios = [h for h in hechos if h["tipo"] in ("times", "percent")]
    montos = [h for h in hechos if h["tipo"] == "currency"]
    montos_por_informe: dict[str, list[dict]] = defaultdict(list)
    for m in montos:
        montos_por_informe[m["doc_id"]].append(m)
    nombre = next((i["nombre"] for i in reversed(informes) if i["nombre"]), None)
    return {
        "cuit": cuit, "nombre": nombre, "informes": informes, "calificaciones": notas,
        "datos_historia": [{"tipo_dato": f["tipo_dato"], "dato_id": f["dato_id"], "estado": f["estado"],
                            "etiqueta": f"{f['descripcion']} · {f['doc_id']} · {f['ruta']} · {f['estado']}"}
                           for f in conexion.execute(_DATOS_HISTORIA, params)],
        "ratios": ratios, "montos_por_informe": dict(montos_por_informe),
        "reexpresiones": _reexpresiones(montos),
    }


def tablas_ingesta_locales(
    doc_id: str, config_hash: str, conexion: sqlite3.Connection,
) -> list[dict]:
    """Lee tablas CSV locales de `artifacts/ingesta/<doc_id>/<config_hash[:12]>/tablas/` (sin `holdout`)."""
    catalogo.exigir(conexion)
    if doc_id in catalogo.ocultos(conexion) or not conexion.execute(
            "SELECT 1 FROM catalogo WHERE doc_id = ?", (doc_id,)).fetchone():
        return []
    carpeta = rutas.carpeta_ingesta() / doc_id / config_hash[:12] / "tablas"
    if not carpeta.is_dir():
        return []
    carpeta = rutas.ruta_de_entrada(carpeta)
    tablas = []
    for archivo in sorted(carpeta.glob("*.csv")):
        with Path(archivo).open(encoding="utf-8", newline="") as f:
            filas = list(csv.reader(f))
        tablas.append({"archivo": archivo.name, "filas": filas})
    return tablas


def opciones_filtros(conexion: sqlite3.Connection) -> dict:
    """Devuelve listas acotadas de calificadoras, emisores, señales y motivos (excluyendo `holdout`)."""
    param = {"holdout": catalogo.ocultos_json(conexion)}
    return {
        "calificadoras": [r["calificadora"] for r in conexion.execute(_CALS_OPC, param)],
        "emisores": [
            {"cuit": r["cuit"], "nombre": r["nombre"], "vigentes": r["vigentes"] or 0}
            for r in conexion.execute(_EMISORES_OPC, param)
        ],
        "senales_informe": sorted({s for i in listar_informes(conexion, FiltroInformes(estado="pendiente"))
                                   for s in i["senales"]}),
        "senales_datos": [r["senal"] for r in conexion.execute(_SENALES_DAT_OPC, param)],
        "motivos": [r["motivo"] for r in conexion.execute(_MOTIVOS_OPC, param)],
    }
