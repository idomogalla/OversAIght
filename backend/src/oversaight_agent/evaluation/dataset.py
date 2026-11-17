"""Carga del ground truth y del manifiesto del corpus (con partición fija)."""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from oversaight_agent.schema import Evidence, QualitativeFactor, ReportExtraction

# Único mapa entre columnas editables en español y el contrato Python vigente.
# Tuplas: campo del contrato, columna CSV, tipo escalar (opcional si termina en ?).
INFORME = (
    ("issuer_name", "emisor", "str"), ("agency", "calificadora", "str"),
    ("report_date", "fecha_informe", "str?"), ("report_type", "tipo_informe", "str?"),
)
REVISION = (
    ("estado", "estado_revision", "str"), ("revisor", "verificado_por", "str?"),
    ("revisado_en", "revisado_en", "str?"),
)
RATING = (
    ("instrument", "instrumento", "str"), ("instrument_type", "objeto", "str"),
    ("currency_scope", "ambito_moneda", "str"), ("rating", "rating", "str"),
    ("outlook", "perspectiva", "str?"), ("rating_watch", "rating_watch", "str?"),
    ("action", "accion", "str"), ("previous_rating", "rating_anterior", "str?"),
    ("previous_outlook", "perspectiva_anterior", "str?"),
)
METRICA = (
    ("metric", "indicador", "str"), ("label_original", "etiqueta_original", "str"),
    ("value_raw", "valor_literal", "str"), ("value", "valor", "str?"),
    ("kind", "unidad", "str"), ("currency", "moneda", "str?"),
    ("scale", "escala", "str?"), ("currency_basis", "base_monetaria", "str?"),
    ("period_end", "fecha_cierre", "str"), ("period_months", "meses", "int"),
    ("period_type", "tipo_periodo", "str"), ("anualizado", "anualizado", "bool?"),
    ("origin", "origen", "str"),
)
FACTOR = (
    ("kind", "clase", "str"), ("category", "categoria", "str"),
    ("polarity", "polaridad", "str"), ("statement", "descripcion", "str"),
    ("origin", "origen", "str"),
)
EVIDENCIA = (
    ("page", "pagina", "int"), ("quote", "cita", "str"), ("table", "tabla", "str?"),
    ("row", "fila", "str?"), ("column", "columna", "str?"),
    ("bloque_ref", "bloque_ref", "str?"),
)
EVENTO = (
    ("type", "tipo", "str"), ("metric", "indicador", "str?"),
    ("instrument_type", "objeto", "str?"), ("direction", "direccion", "str?"),
    ("new_outlook", "perspectiva_nueva", "str?"), ("notches", "escalones", "int?"),
)
ENUMS = {
    "kind": {"currency": "monto", "percent": "porcentaje", "times": "veces",
             "rating_driver": "factor_calificacion", "upgrade_trigger": "condicion_suba",
             "downgrade_trigger": "condicion_baja"},
    "instrument_type": {"issuer_long_term": "EMISOR_LP", "issuer_short_term": "EMISOR_CP",
                        "debt_instrument": "INSTRUMENTO_DEUDA", "equity": "ACCIONES", "other": "OTRO"},
    "currency_scope": {"local": "local", "foreign": "extranjera", "unspecified": "no_declarado"},
    "action": {"assigned": "ASIGNA", "affirmed": "MANTIENE", "upgraded": "SUBE",
               "downgraded": "BAJA", "withdrawn": "RETIRA", "not_stated": "INDETERMINADA"},
    "period_type": {"fiscal_year": "ANUAL", "interim": "PARCIAL", "ltm": "LTM"},
    "origin": {"extracted": "extraido", "derived": "derivado", "inferred": "inferido"},
    "polarity": {"positive": "positiva", "negative": "negativa", "mixed": "mixta"},
    "direction": {"upgrade": "suba", "downgrade": "baja"},
}
ENTIDADES = {"rating": ("ratings", "gt_ratings.csv", RATING),
             "observacion": ("metrics", "gt_observaciones.csv", METRICA),
             "factor": ("factors", "gt_factores.csv", FACTOR)}


def _columnas(campos):
    return [columna for _, columna, _ in campos]


TABLAS = {
    "gt_informes.csv": ["doc_id", "archivo", "sha256", "version_contrato", "estado_anotacion",
                        "version_guia", "revisado_en", "tiene_alcance", "alcance_metricas",
                        "alcance_ratings", "alcance_factores", *_columnas(INFORME)],
    **{archivo: ["doc_id", "dato_id", "orden", *_columnas(campos), "tiene_revision",
                 *_columnas(REVISION), "metodo_extraccion"]
       for _, archivo, campos in ENTIDADES.values()},
    "gt_evidencias.csv": ["doc_id", "entidad", "dato_id", "orden", *_columnas(EVIDENCIA),
                          "bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1"],
    "gt_eventos.csv": ["doc_id", "orden", *_columnas(EVENTO)],
    "gt_textos.csv": ["doc_id", "entidad", "dato_id", "campo", "orden", "texto"],
}
TABLAS["gt_observaciones.csv"] += ["periodo_original", "fecha_cierre_original", "notas_locales"]


def _codificar(dato, campos):
    salida = {}
    for campo, columna, _ in campos:
        valor = dato.get(campo)
        if valor is not None:
            valor = ENUMS.get(campo, {}).get(valor, valor)
        salida[columna] = "" if valor is None else (
            str(valor).lower() if isinstance(valor, bool) else str(valor))
    return salida


def _decodificar(fila, campos):
    salida = {}
    for campo, columna, tipo in campos:
        valor = fila[columna]
        if not valor and tipo.endswith("?"):
            salida[campo] = None
            continue
        if tipo.startswith("int"):
            valor = int(valor)
        elif tipo.startswith("bool"):
            if valor not in {"true", "false"}:
                raise ValueError(f"{columna}: se esperaba true/false")
            valor = valor == "true"
        if campo in ENUMS:
            inversa = {v: k for k, v in ENUMS[campo].items()}
            if valor not in inversa:
                raise ValueError(f"{columna}: valor desconocido {valor!r}")
            valor = inversa[valor]
        salida[campo] = valor
    return salida


def _solo_campos(dato, permitidos, contexto):
    extras = set(dato) - set(permitidos)
    if extras:
        raise ValueError(f"{contexto}: campos desconocidos {sorted(extras)}")


def _a_tablas(documentos):
    tablas = {nombre: [] for nombre in TABLAS}

    def textos(doc_id, entidad, dato_id, campo, valores):
        if not isinstance(valores, list) or not all(isinstance(v, str) for v in valores):
            raise ValueError(f"{doc_id}: {campo} debe ser una lista de textos")
        for orden, texto in enumerate(valores, 1):
            tablas["gt_textos.csv"].append(dict(doc_id=doc_id, entidad=entidad, dato_id=dato_id,
                                               campo=campo, orden=orden, texto=texto))

    def evidencias(doc_id, entidad, dato_id, valores):
        for orden, evidencia in enumerate(valores, 1):
            bbox = evidencia.get("bbox") or [None] * 4
            tablas["gt_evidencias.csv"].append({
                "doc_id": doc_id, "entidad": entidad, "dato_id": dato_id, "orden": orden,
                **_codificar(evidencia, EVIDENCIA),
                **dict(zip(("bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1"),
                           ("" if n is None else str(n) for n in bbox), strict=True)),
            })

    for doc_id, documento in sorted(documentos.items()):
        _solo_campos(documento, {"doc_id", "file_name", "sha256", "annotation", "scope",
                                "extraction", "factor_regions", "key_events", "identificadores",
                                "datos_locales"}, doc_id)
        if documento["doc_id"] != doc_id:
            raise ValueError(f"doc_id inconsistente: {doc_id}")
        ex = ReportExtraction.model_validate(documento["extraction"]).model_dump(mode="json")
        anotacion = documento["annotation"]
        _solo_campos(anotacion, {"status", "guide_version", "annotators", "reviewed_at", "notes"}, doc_id)
        alcance = documento.get("scope", {})
        _solo_campos(alcance, {"metrics", "ratings", "factors"}, doc_id)
        _solo_campos(documento.get("identificadores", {}), {"ratings", "metrics", "factors"}, doc_id)
        _solo_campos(documento.get("datos_locales", {}), {"metrics"}, doc_id)
        locales = documento.get("datos_locales", {}).get("metrics", [])
        if locales and len(locales) != len(ex["metrics"]):
            raise ValueError(f"{doc_id}: datos locales de métricas incompletos")
        tablas["gt_informes.csv"].append({
            "doc_id": doc_id, "archivo": documento["file_name"], "sha256": documento["sha256"],
            "version_contrato": ex["schema_version"], "estado_anotacion": anotacion["status"],
            "version_guia": anotacion.get("guide_version") or "",
            "revisado_en": anotacion.get("reviewed_at") or "",
            "tiene_alcance": str("scope" in documento).lower(),
            "alcance_metricas": alcance.get("metrics", ""),
            "alcance_ratings": alcance.get("ratings", ""),
            "alcance_factores": alcance.get("factors", ""), **_codificar(ex["report"], INFORME),
        })
        evidencias(doc_id, "informe", doc_id, ex["report"]["evidence"])
        for campo, valores in (("anotadores", anotacion.get("annotators", [])),
                               ("notas", anotacion.get("notes", [])),
                               ("comparabilidad", ex["comparability_notes"]),
                               ("region_factor", documento["factor_regions"])):
            textos(doc_id, "informe", doc_id, campo, valores)
        for entidad, (seccion, archivo, campos) in ENTIDADES.items():
            ids = documento.get("identificadores", {}).get(seccion, [])
            if not isinstance(ids, list) or (ids and len(ids) != len(ex[seccion])):
                raise ValueError(f"{doc_id}: identificadores de {seccion} incompletos")
            for orden, dato in enumerate(ex[seccion], 1):
                dato_id = ids[orden - 1] if ids else f"{doc_id}-{entidad}-{orden:04d}"
                revision = dato.get("revision")
                tablas[archivo].append({
                    "doc_id": doc_id, "dato_id": dato_id, "orden": orden,
                    **_codificar(dato, campos), "tiene_revision": str(revision is not None).lower(),
                    **_codificar(revision or {}, REVISION),
                    "metodo_extraccion": dato.get("metodo_extraccion") or "",
                })
                if entidad == "observacion":
                    locales = documento.get("datos_locales", {}).get(seccion, [])
                    extra = locales[orden - 1] if locales else {}
                    _solo_campos(extra, {"periodo_original", "fecha_cierre_original", "notas_locales"},
                                 doc_id)
                    tablas[archivo][-1].update({c: extra.get(c, "") for c in (
                        "periodo_original", "fecha_cierre_original", "notas_locales")})
                if revision:
                    textos(doc_id, entidad, dato_id, "senales", revision["senales"])
                evidencias(doc_id, entidad, dato_id, dato["evidence"])
        for orden, evento in enumerate(documento.get("key_events", []), 1):
            _solo_campos(evento, {c for c, _, _ in EVENTO}, f"{doc_id}: evento")
            if any(v is None for v in evento.values()):
                raise ValueError(f"{doc_id}: evento con condición null no representable")
            tablas["gt_eventos.csv"].append({"doc_id": doc_id, "orden": orden,
                                            **_codificar(evento, EVENTO)})
    return tablas


def _desde_tablas(tablas):
    documentos, destinos, secuencias, ubicaciones = {}, {}, {}, {}

    def orden(fila, clave):
        esperado = secuencias.get(clave, 0) + 1
        if int(fila["orden"]) != esperado:
            raise ValueError(f"orden: se esperaba {esperado}")
        secuencias[clave] = esperado

    def destino(fila):
        clave = fila["doc_id"], fila["entidad"], fila["dato_id"]
        if clave not in destinos:
            raise ValueError(f"referencia inexistente: {clave}")
        return clave, destinos[clave]

    for nombre, filas in tablas.items():
        enumeradas = list(enumerate(filas, 2))
        if "orden" in TABLAS[nombre]:
            for numero, fila in enumeradas:
                if nombre == "gt_textos.csv":
                    permitidos = ({"anotadores", "notas", "comparabilidad", "region_factor"}
                                  if fila["entidad"] == "informe" else {"senales"})
                    if fila["campo"] not in permitidos:
                        raise ValueError(f"{nombre}:{numero}: campo de texto inválido: {fila['campo']}")
                try:
                    if int(fila["orden"]) < 1:
                        raise ValueError("debe ser positivo")
                except ValueError as error:
                    raise ValueError(f"{nombre}:{numero}: orden inválido: {fila['orden']!r}") from error
            enumeradas.sort(key=lambda par: (
                par[1]["doc_id"], par[1].get("entidad", ""),
                par[1].get("dato_id", "") if nombre in {"gt_textos.csv", "gt_evidencias.csv"} else "",
                par[1].get("campo", ""), int(par[1]["orden"])))
        for numero, fila in enumeradas:
            try:
                doc_id = fila["doc_id"]
                if not doc_id:
                    raise ValueError("doc_id vacío")
                if nombre == "gt_informes.csv":
                    if doc_id in documentos:
                        raise ValueError("doc_id duplicado")
                    if not fila["archivo"] or not fila["sha256"] or not fila["estado_anotacion"]:
                        raise ValueError("metadatos de informe incompletos")
                    anotacion = {"status": fila["estado_anotacion"], "annotators": [], "notes": [],
                                 "reviewed_at": fila["revisado_en"] or None}
                    if fila["version_guia"]:
                        anotacion["guide_version"] = fila["version_guia"]
                    documento = {"doc_id": doc_id, "file_name": fila["archivo"],
                                 "sha256": fila["sha256"], "annotation": anotacion,
                                 "extraction": {"schema_version": fila["version_contrato"],
                                                "report": _decodificar(fila, INFORME) | {"evidence": []},
                                                "ratings": [], "metrics": [], "factors": [],
                                                "comparability_notes": []},
                                 "factor_regions": [], "key_events": [], "identificadores": {},
                                 "datos_locales": {"metrics": []}}
                    tiene_alcance = _decodificar(fila, (("scope", "tiene_alcance", "bool"),))["scope"]
                    if tiene_alcance:
                        documento["scope"] = {k: fila[c] for k, c in (
                            ("metrics", "alcance_metricas"), ("ratings", "alcance_ratings"),
                            ("factors", "alcance_factores")) if fila[c]}
                    elif any(fila[c] for c in ("alcance_metricas", "alcance_ratings", "alcance_factores")):
                        raise ValueError("alcance sin tiene_alcance=true")
                    documentos[doc_id] = documento
                    ubicaciones[doc_id, "report", 0] = (nombre, numero)
                    destinos[doc_id, "informe", doc_id] = documento["extraction"]["report"]
                elif doc_id not in documentos:
                    raise ValueError("doc_id ausente de gt_informes.csv")
                elif nombre in {e[1] for e in ENTIDADES.values()}:
                    entidad, (seccion, _, campos) = next(
                        (k, v) for k, v in ENTIDADES.items() if v[1] == nombre)
                    clave = doc_id, entidad, fila["dato_id"]
                    if not fila["dato_id"] or clave in destinos:
                        raise ValueError("dato_id vacío o duplicado")
                    orden(fila, (doc_id, entidad))
                    dato = _decodificar(fila, campos) | {"evidence": []}
                    revisado = _decodificar(fila, (("presente", "tiene_revision", "bool"),))["presente"]
                    dato["revision"] = (_decodificar(fila, REVISION) | {"senales": []}) if revisado else None
                    if not revisado and any(fila[c] for c in _columnas(REVISION)):
                        raise ValueError("revisión sin tiene_revision=true")
                    dato["metodo_extraccion"] = fila["metodo_extraccion"] or None
                    documentos[doc_id]["extraction"][seccion].append(dato)
                    ubicaciones[doc_id, seccion, len(documentos[doc_id]["extraction"][seccion]) - 1] = (
                        nombre, numero)
                    documentos[doc_id]["identificadores"].setdefault(seccion, []).append(fila["dato_id"])
                    if entidad == "observacion":
                        documentos[doc_id]["datos_locales"]["metrics"].append({c: fila[c] for c in (
                            "periodo_original", "fecha_cierre_original", "notas_locales")})
                    destinos[clave] = dato
                elif nombre == "gt_evidencias.csv":
                    clave, dato = destino(fila)
                    orden(fila, ("evidencia", *clave))
                    evidencia = _decodificar(fila, EVIDENCIA)
                    bbox = [fila[c] for c in ("bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1")]
                    if any(bbox):
                        bbox = [float(n) for n in bbox]
                        if not all(math.isfinite(n) for n in bbox):
                            raise ValueError("bbox: coordenadas no finitas")
                        evidencia["bbox"] = bbox
                    dato["evidence"].append(Evidence.model_validate(evidencia).model_dump(mode="json"))
                elif nombre == "gt_eventos.csv":
                    orden(fila, ("evento", doc_id))
                    evento = _decodificar(fila, EVENTO)
                    documentos[doc_id]["key_events"].append(
                        {k: v for k, v in evento.items() if v is not None})
                elif nombre == "gt_textos.csv":
                    clave, dato = destino(fila)
                    campo = fila["campo"]
                    orden(fila, ("texto", *clave, campo))
                    documento = documentos[doc_id]
                    listas = ({"anotadores": documento["annotation"]["annotators"],
                               "notas": documento["annotation"]["notes"],
                               "comparabilidad": documento["extraction"]["comparability_notes"],
                               "region_factor": documento["factor_regions"]}
                              if fila["entidad"] == "informe" else
                              {"senales": dato["revision"]["senales"]} if dato["revision"] else {})
                    if campo not in listas:
                        raise ValueError(f"campo de texto inválido: {campo}")
                    listas[campo].append(fila["texto"])
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError(f"{nombre}:{numero}: {error}") from error
    for doc_id, documento in documentos.items():
        try:
            documento["extraction"] = ReportExtraction.model_validate(
                documento["extraction"]).model_dump(mode="json")
            regiones = documento["factor_regions"]
            if regiones and len(regiones) != len(documento["extraction"]["factors"]):
                raise ValueError("regiones de factores incompletas")
        except ValueError as error:
            ubicacion = ubicaciones[doc_id, "report", 0]
            if hasattr(error, "errors"):
                loc = error.errors()[0]["loc"]
                if len(loc) >= 2 and isinstance(loc[1], int):
                    ubicacion = ubicaciones.get((doc_id, loc[0], loc[1]), ubicacion)
            raise ValueError(f"{ubicacion[0]}:{ubicacion[1]}: doc_id={doc_id}: {error}") from error
    return documentos


def leer_documentos(directory: str | Path) -> dict[str, dict]:
    """Lee exclusivamente las siete tablas canónicas; nunca busca JSON alternativos."""
    tablas = {}
    for nombre, columnas in TABLAS.items():
        ruta = Path(directory) / nombre
        with ruta.open(encoding="utf-8", newline="") as archivo:
            lector = csv.DictReader(archivo, strict=True)
            if lector.fieldnames is None or len(lector.fieldnames) != len(set(lector.fieldnames)) or (
                set(lector.fieldnames) != set(columnas)
            ):
                raise ValueError(f"{nombre}: encabezado inválido; columnas esperadas: {columnas}")
            filas = []
            try:
                for numero, fila in enumerate(lector, 2):
                    if None in fila or None in fila.values():
                        raise ValueError(f"{nombre}:{numero}: cantidad incorrecta de columnas")
                    filas.append(fila)
            except csv.Error as error:
                raise ValueError(f"{nombre}:{lector.line_num}: {error}") from error
            tablas[nombre] = filas
    return _desde_tablas(tablas)


def preparar_escritura(documentos: dict[str, dict], destino: Path) -> dict[str, bytes]:
    """Valida todo en memoria y rechaza conflictos con anotaciones ya existentes."""
    if any((destino / nombre).exists() for nombre in TABLAS):
        existentes = leer_documentos(destino)
    else:
        existentes = {}
    nuevos = _desde_tablas(_tablas_como_texto(_a_tablas(documentos)))
    for doc_id, documento in nuevos.items():
        if doc_id in existentes and documento != existentes[doc_id]:
            raise ValueError(f"{doc_id}: conflicto con anotación existente; no se sobrescribe")
    tablas = _a_tablas(existentes | nuevos)
    return _serializar_tablas(tablas)


def _tablas_como_texto(tablas):
    return {nombre: [{c: str(fila.get(c, "")) for c in TABLAS[nombre]} for fila in filas]
            for nombre, filas in tablas.items()}


def _serializar_tablas(tablas):
    salida = {}
    for nombre, columnas in TABLAS.items():
        archivo = io.StringIO(newline="")
        escritor = csv.DictWriter(archivo, fieldnames=columnas, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(tablas[nombre])
        salida[nombre] = archivo.getvalue().encode("utf-8")
    return salida


def escribir_documentos(documentos: dict[str, dict], destino: str | Path, *, check: bool = False) -> None:
    """Publica tablas validadas. No modifica archivos ajenos ni escrituras idénticas."""
    destino = Path(destino)
    contenidos = preparar_escritura(documentos, destino)
    if check:
        return
    destino.mkdir(parents=True, exist_ok=True)
    temporales = []
    try:
        for nombre, contenido in contenidos.items():
            ruta = destino / nombre
            if ruta.exists() and ruta.read_bytes() == contenido:
                continue
            temporal = ruta.with_suffix(".csv.tmp")
            temporal.write_bytes(contenido)
            temporales.append((temporal, ruta))
        for temporal, ruta in temporales:
            temporal.replace(ruta)
    finally:
        for temporal, _ in temporales:
            temporal.unlink(missing_ok=True)


def rutas_evaluacion(raiz: Path) -> dict[str, Path]:
    """Rutas predeterminadas de las anotaciones y del registro de revisión."""
    return {
        "gt": raiz / "data/ground_truth",
        "review_log": raiz / "data/ground_truth/review_log.csv",
    }


@dataclass
class GTRecord:
    doc_id: str
    file_name: str
    sha256: str
    status: str
    extraction: ReportExtraction
    factor_regions: list[str]
    key_events: list[dict[str, Any]] = field(default_factory=list)

    @property
    def factors(self) -> list[QualitativeFactor]:
        return self.extraction.factors


@dataclass
class ManifestRow:
    doc_id: str
    file_name: str
    sha256: str
    issuer: str
    agency: str
    report_date: str
    split: str
    lote: str = ""
    paginas: int | None = None
    capa_texto: str | None = None


def load_ground_truth(directory: str | Path) -> dict[str, GTRecord]:
    return {
        doc_id: GTRecord(
            doc_id=data["doc_id"],
            file_name=data["file_name"],
            sha256=data["sha256"],
            status=data["annotation"]["status"],
            extraction=ReportExtraction.model_validate(data["extraction"]),
            factor_regions=data["factor_regions"],
            key_events=data.get("key_events", []),
        ) for doc_id, data in leer_documentos(directory).items()
    }


def load_manifest(path: str | Path) -> list[ManifestRow]:
    with open(path, encoding="utf-8") as fh:
        rows = []
        for r in csv.DictReader(fh):
            campos = {k: r[k] for k in ManifestRow.__dataclass_fields__
                      if k not in {"lote", "paginas", "capa_texto"}}
            rows.append(ManifestRow(
                **campos,
                lote=r.get("lote") or "",
                paginas=int(r["paginas"]) if r.get("paginas") else None,
                capa_texto=r.get("capa_texto") or None,
            ))
    return sorted(rows, key=lambda r: (r.report_date, r.doc_id))


def select(manifest: list[ManifestRow], split: str) -> list[ManifestRow]:
    return manifest if split == "all" else [r for r in manifest if r.split == split]
