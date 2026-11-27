"""Carga del ground truth (cinco tablas CSV) y del manifiesto del corpus (con partición fija).

Una fila es un dato, con su página y su cita en la misma fila. El formato está en
`backend/experimentos/GUIA_GROUND_TRUTH.md`. Este módulo solo lee: los CSV se editan a mano.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from oversaight_experimentos.catalog import METRIC_IDS
from oversaight_experimentos.evaluation.matching import rating_en_alcance
from oversaight_experimentos.schema import (
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
)

# Único mapa entre columnas editables en español y el contrato Python vigente.
# Tuplas: campo del contrato, columna CSV, tipo escalar (opcional si termina en ?).
INFORME = (
    ("issuer_name", "emisor", "str"), ("agency", "calificadora", "str"),
    ("report_date", "fecha_informe", "str?"), ("report_type", "tipo_informe", "str?"),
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
)
FACTOR = (
    ("kind", "clase", "str"), ("category", "categoria", "str"),
    ("polarity", "polaridad", "str"), ("statement", "descripcion", "str"),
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
    "polarity": {"positive": "positiva", "negative": "negativa", "mixed": "mixta"},
    "direction": {"upgrade": "suba", "downgrade": "baja"},
}
SEPARADOR = " | "  # entre las notas de una misma celda
TODO = "*"  # alcance completo (ver §8 de la guía)


def _columnas(campos):
    return [columna for _, columna, _ in campos]


_REVISION = ["estado_revision", "verificado_por"]
TABLAS = {
    "gt_informes.csv": ["doc_id", "archivo", "sha256", *_columnas(INFORME), "pagina", "cita",
                        "estado_anotacion", "anotadores", "version_guia", "revisado_en",
                        "alcance_metricas", "alcance_ratings", "alcance_factores",
                        "comparabilidad", "notas"],
    "gt_ratings.csv": ["doc_id", *_columnas(RATING), "pagina", "cita", *_REVISION],
    "gt_observaciones.csv": ["doc_id", "obs_id", *_columnas(METRICA), "pagina", "periodo_original",
                             *_REVISION, "notas"],
    "gt_factores.csv": ["doc_id", *_columnas(FACTOR), "pagina", "cita", "region", *_REVISION],
    "gt_eventos.csv": ["doc_id", *_columnas(EVENTO)],
}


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


def _filas(directorio: Path, nombre: str):
    """Filas de una tabla con su número de línea; exige el encabezado exacto."""
    with (directorio / nombre).open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        if sorted(lector.fieldnames or []) != sorted(TABLAS[nombre]):
            raise ValueError(f"{nombre}: encabezado inválido; columnas esperadas: {TABLAS[nombre]}")
        for numero, fila in enumerate(lector, 2):
            if None in fila or None in fila.values():
                raise ValueError(f"{nombre}:{numero}: cantidad incorrecta de columnas")
            yield numero, fila


def _dato(fila, campos, cita, **evidencia):
    """Campos del contrato de una fila, con su única evidencia y su revisión."""
    if fila["verificado_por"] and not fila["estado_revision"]:
        raise ValueError("verificado_por sin estado_revision")
    revision = {"estado": fila["estado_revision"], "revisor": fila["verificado_por"] or None}
    return _decodificar(fila, campos) | {
        "evidence": [{"page": int(fila["pagina"]), "quote": cita, **evidencia}],
        "revision": revision if fila["estado_revision"] else None,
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
    obs_ids: list[str] = field(default_factory=list)  # paralela a extraction.metrics; "" si la fila no tiene
    # Qué anota el ground truth de este informe (`alcance_*` de gt_informes.csv); None = todo («*»).
    alcance_metricas: frozenset[str] | None = None
    alcance_ratings: frozenset[tuple[str, str | None]] | None = None  # (instrument_type, currency_scope|None)
    alcance_factores: bool = True

    @property
    def factors(self) -> list[QualitativeFactor]:
        return self.extraction.factors


def _alcance_metricas(texto: str) -> frozenset[str] | None:
    if texto == TODO:
        return None
    ids = frozenset(x.strip() for x in texto.split(";") if x.strip())
    if desconocidos := sorted(ids - set(METRIC_IDS)):
        raise ValueError(f"alcance_metricas: indicador desconocido {desconocidos[0]!r}")
    return ids


def _alcance_ratings(texto: str) -> frozenset[tuple[str, str | None]] | None:
    if texto == TODO:
        return None
    salida = set()
    for elemento in (x.strip() for x in texto.split(";") if x.strip()):
        objeto, _, ambito = elemento.partition(":")
        try:
            tipo = _decodificar({"objeto": objeto}, [("instrument_type", "objeto", "str")])["instrument_type"]
            moneda = _decodificar({"ambito_moneda": ambito}, [("currency_scope", "ambito_moneda", "str?")])
        except ValueError as error:
            raise ValueError(f"alcance_ratings: {error}") from error
        salida.add((tipo, moneda["currency_scope"]))
    return frozenset(salida)


def _alcance_factores(texto: str) -> bool:
    if texto not in {TODO, ""}:
        raise ValueError(f"alcance_factores: se esperaba «{TODO}» o vacío, no {texto!r}")
    return texto == TODO


def load_ground_truth(directory: str | Path) -> dict[str, GTRecord]:
    """Lee las cinco tablas; cada error indica archivo y línea."""
    directorio = Path(directory)
    registros: dict[str, GTRecord] = {}
    ids_observaciones: set[str] = set()

    def informe(fila):
        if not fila["doc_id"] or fila["doc_id"] in registros:
            raise ValueError("doc_id vacío o duplicado")
        if not fila["archivo"] or not fila["sha256"] or not fila["estado_anotacion"]:
            raise ValueError("archivo, sha256 y estado_anotacion son obligatorios")
        ficha = ReportInfo.model_validate(_decodificar(fila, INFORME) | {
            "evidence": [{"page": int(fila["pagina"]), "quote": fila["cita"]}]})
        notas = fila["comparabilidad"].split(SEPARADOR) if fila["comparabilidad"] else []
        registros[fila["doc_id"]] = GTRecord(
            fila["doc_id"], fila["archivo"], fila["sha256"], fila["estado_anotacion"],
            ReportExtraction(report=ficha, comparability_notes=notas), [],
            alcance_metricas=_alcance_metricas(fila["alcance_metricas"].strip()),
            alcance_ratings=_alcance_ratings(fila["alcance_ratings"].strip()),
            alcance_factores=_alcance_factores(fila["alcance_factores"].strip()))

    def rating(fila):
        registro = registros[fila["doc_id"]]
        nota = RatingObservation.model_validate(_dato(fila, RATING, fila["cita"]))
        alcance = registro.alcance_ratings
        if alcance is not None and not rating_en_alcance(nota, alcance):
            raise ValueError(f"alcance_ratings: {fila['objeto']}:{fila['ambito_moneda']} fuera del alcance")
        registro.extraction.ratings.append(nota)

    def observacion(fila):
        if fila["obs_id"]:
            if fila["obs_id"] in ids_observaciones:
                raise ValueError(f"obs_id duplicado: {fila['obs_id']}")
            ids_observaciones.add(fila["obs_id"])
        etiqueta = fila["etiqueta_original"]
        registro = registros[fila["doc_id"]]
        alcance = registro.alcance_metricas
        if alcance is not None and fila["indicador"] not in alcance:
            raise ValueError(f"alcance_metricas: indicador {fila['indicador']!r} fuera del alcance")
        registro.extraction.metrics.append(MetricObservation.model_validate(
            _dato(fila, METRICA, etiqueta, row=etiqueta, column=fila["periodo_original"] or None)))
        registro.obs_ids.append(fila["obs_id"])

    def factor(fila):
        registro = registros[fila["doc_id"]]
        if not registro.alcance_factores:
            raise ValueError("alcance_factores: factor fuera del alcance")
        registro.extraction.factors.append(
            QualitativeFactor.model_validate(_dato(fila, FACTOR, fila["cita"])))
        registro.factor_regions.append(fila["region"])

    def evento(fila):
        registros[fila["doc_id"]].key_events.append(
            {k: v for k, v in _decodificar(fila, EVENTO).items() if v is not None})

    for nombre, construir in zip(TABLAS, (informe, rating, observacion, factor, evento), strict=True):
        for numero, fila in _filas(directorio, nombre):
            try:
                if nombre != "gt_informes.csv" and fila["doc_id"] not in registros:
                    raise ValueError(f"doc_id ausente de gt_informes.csv: {fila['doc_id']!r}")
                construir(fila)
            except ValueError as error:
                raise ValueError(f"{nombre}:{numero}: {error}") from error
    for doc_id, registro in registros.items():
        if not any(registro.factor_regions):
            registro.factor_regions = []
        elif not all(registro.factor_regions):
            raise ValueError(f"gt_factores.csv: doc_id={doc_id}: region incompleta (todas o ninguna)")
    return registros


def rutas_evaluacion(raiz: Path) -> dict[str, Path]:
    """Rutas predeterminadas de las anotaciones y del registro de revisión."""
    return {
        "gt": raiz / "data/experimentos/ground_truth",
        "review_log": raiz / "data/experimentos/ground_truth/review_log.csv",
    }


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
