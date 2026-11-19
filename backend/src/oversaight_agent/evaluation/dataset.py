"""Carga del ground truth (cinco tablas CSV) y del manifiesto del corpus (con partición fija).

Una fila es un dato, con su página y su cita en la misma fila. El formato está en
`backend/GUIA_GROUND_TRUTH.md`. Este módulo solo lee: los CSV se editan a mano.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from oversaight_agent.schema import (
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

    @property
    def factors(self) -> list[QualitativeFactor]:
        return self.extraction.factors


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
            ReportExtraction(report=ficha, comparability_notes=notas), [])

    def rating(fila):
        registros[fila["doc_id"]].extraction.ratings.append(
            RatingObservation.model_validate(_dato(fila, RATING, fila["cita"])))

    def observacion(fila):
        if fila["obs_id"]:
            if fila["obs_id"] in ids_observaciones:
                raise ValueError(f"obs_id duplicado: {fila['obs_id']}")
            ids_observaciones.add(fila["obs_id"])
        etiqueta = fila["etiqueta_original"]
        registro = registros[fila["doc_id"]]
        registro.extraction.metrics.append(MetricObservation.model_validate(
            _dato(fila, METRICA, etiqueta, row=etiqueta, column=fila["periodo_original"] or None)))
        registro.obs_ids.append(fila["obs_id"])

    def factor(fila):
        registro = registros[fila["doc_id"]]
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
        "gt": raiz / "data/ground_truth",
        "review_log": raiz / "data/ground_truth/review_log.csv",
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
