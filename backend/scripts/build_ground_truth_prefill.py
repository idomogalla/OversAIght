"""Pre-anotación del ground truth v0 (9 informes: Camuzzi/FIX y Mercado Pago/Moody's).

NO es un extractor: todo lo que requiere interpretación está escrito a mano
abajo, informe por informe, a partir de la lectura de los PDFs:
  - semántica de cada columna de la tabla (cierre, duración, tipo, base monetaria);
  - calificaciones (instrumento, nota, perspectiva, acción, nota anterior);
  - factores cualitativos (tipo, categoría, polaridad, síntesis, cita de inicio);
  - eventos clave que un analista esperaría ver alertados.
El script solo (a) copia el valor literal de cada celda de las filas del
catálogo, verificando que la fila tenga tantas celdas como columnas
declaradas, (b) ubica la página de cada cita y (c) recorta el párrafo de
cada factor (`factor_regions`) para el matching de la evaluación.

Salida: data/ground_truth/reports/<doc_id>.json con estado
«prefilled_needs_review». Cada archivo debe revisarlo una persona contra
el PDF (ver GUIA_ETIQUETADO.md) y pasar a «reviewed».

Uso: uv run --project backend python backend/scripts/build_ground_truth_prefill.py [--corpus data/corpus/pdf] [--out data/ground_truth/reports]
Requiere pdftotext (poppler-utils).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from oversaight_agent.catalog import BY_ID, FIX, MOODYS
from oversaight_agent.numbers import fold
from oversaight_agent.parsing import parse_pdf
from oversaight_agent.schema import ReportExtraction
from oversaight_agent.validation import locate_quote, validate_extraction

ROOT = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------- column specs
FY = "fiscal_year"
LTM = "ltm"
INT = "interim"


def cols(*spec):
    return [{"period_end": e, "period_months": m, "period_type": t} for e, m, t in spec]


CAMUZZI = "Camuzzi Gas Pampeana S.A."
MP = "Mercado Pago Servicios de Procesamiento S.R.L."

DOCS: dict[str, dict] = {
    "camuzzi_fix_2025-02-13": {
        "file": "30657864281_2025-2-13_CAMUZZI_GAS_PAMPEANA_SA.pdf",
        "issuer": CAMUZZI, "agency": FIX, "date": "2025-02-13", "type": "Informe Integral",
        "table_pages": [7, 8], "basis": "moneda constante septiembre 2024",
        "columns": cols(("2024-09", 12, LTM), ("2024-09", 9, INT), ("2023-12", 12, FY),
                        ("2022-12", 12, FY), ("2021-12", 12, FY), ("2020-12", 12, FY)),
    },
    "camuzzi_fix_2025-04-21": {
        "file": "30657864281_2025-4-21_CAMUZZI_GAS_PAMPEANA_SA.pdf",
        "issuer": CAMUZZI, "agency": FIX, "date": "2025-04-21", "type": "Informe de Actualización",
        "table_pages": [3, 4], "basis": "moneda constante diciembre 2024",
        "columns": cols(("2024-12", 12, FY), ("2023-12", 12, FY), ("2022-12", 12, FY),
                        ("2021-12", 12, FY), ("2020-12", 12, FY)),
    },
    "camuzzi_fix_2025-07-28": {
        "file": "30657864281_2025-7-28_CAMUZZI_GAS_PAMPEANA_SA.pdf",
        "issuer": CAMUZZI, "agency": FIX, "date": "2025-07-28", "type": "Informe de Actualización",
        "table_pages": [3, 4], "basis": "moneda constante marzo 2025",
        "columns": cols(("2025-03", 12, LTM), ("2025-03", 3, INT), ("2024-12", 12, FY),
                        ("2023-12", 12, FY), ("2022-12", 12, FY), ("2021-12", 12, FY),
                        ("2020-12", 12, FY)),
    },
    "camuzzi_fix_2025-10-13": {
        "file": "30657864281_2025-10-13_CAMUZZI_GAS_PAMPEANA_SA.pdf",
        "issuer": CAMUZZI, "agency": FIX, "date": "2025-10-13", "type": "Informe de Actualización",
        "table_pages": [3, 4], "basis": "moneda constante junio 2025",
        "columns": cols(("2025-06", 12, LTM), ("2025-06", 6, INT), ("2024-12", 12, FY),
                        ("2023-12", 12, FY), ("2022-12", 12, FY), ("2021-12", 12, FY)),
    },
    "camuzzi_fix_2026-03-09": {
        "file": "30657864281_2026-3-9_CAMUZZI_GAS_PAMPEANA_SA.pdf",
        "issuer": CAMUZZI, "agency": FIX, "date": "2026-03-09", "type": "Informe de Actualización",
        "table_pages": [3, 4], "basis": "moneda constante septiembre 2025",
        "columns": cols(("2025-09", 12, LTM), ("2025-09", 9, INT), ("2024-12", 12, FY),
                        ("2023-12", 12, FY), ("2022-12", 12, FY), ("2021-12", 12, FY)),
    },
    "mercadopago_moodys_2025-07-10": {
        "file": "30716999498_2025-7-10_MERCADO_PAGO_SERVICIOS_DE_PROCESAMIENTO_SRL.pdf",
        "issuer": MP, "agency": MOODYS, "date": "2025-07-10", "type": "Informe inicial completo",
        "table_pages": [10], "basis": "moneda homogénea al 31 de marzo de 2025",
        "columns": cols(("2025-03", 12, LTM), ("2025-03", 3, INT), ("2024-12", 12, FY),
                        ("2023-12", 12, FY), ("2022-12", 12, FY)),
    },
    "mercadopago_moodys_2025-09-24": {
        "file": "30716999498_2025-9-24_MERCADO_PAGO_SERVICIOS_DE_PROCESAMIENTO_SRL.pdf",
        "issuer": MP, "agency": MOODYS, "date": "2025-09-24", "type": "Informe de revisión completo",
        "table_pages": [8], "basis": "moneda homogénea al 30 de junio de 2025",
        "columns": cols(("2025-06", 12, LTM), ("2025-06", 6, INT), ("2024-12", 12, FY),
                        ("2023-12", 12, FY), ("2022-12", 12, FY)),
    },
    "mercadopago_moodys_2025-10-16": {
        "file": "30716999498_2025-10-16_MERCADO_PAGO_SERVICIOS_DE_PROCESAMIENTO_SRL.pdf",
        "issuer": MP, "agency": MOODYS, "date": "2025-10-16", "type": "Informe de revisión completo",
        "table_pages": [8], "basis": "moneda homogénea al 30 de junio de 2025",
        "columns": cols(("2025-06", 12, LTM), ("2025-06", 6, INT), ("2024-12", 12, FY),
                        ("2023-12", 12, FY), ("2022-12", 12, FY)),
    },
    "mercadopago_moodys_2026-02-13": {
        "file": "30716999498_2026-2-13_MERCADO_PAGO_SERVICIOS_DE_PROCESAMIENTO_SRL.pdf",
        "issuer": MP, "agency": MOODYS, "date": "2026-02-13", "type": "Informe de revisión completo",
        "table_pages": [9], "basis": "moneda homogénea al 30 de septiembre de 2025",
        "columns": cols(("2025-09", 12, LTM), ("2025-09", 9, INT), ("2024-12", 12, FY),
                        ("2023-12", 12, FY), ("2022-12", 12, FY)),
    },
}

# ---------------------------------------------------------------- ratings
# (instrument, type, scope, rating, outlook, action, previous_rating, quote)


def fix_ratings(rating, outlook, action, previous=None, equity_action="affirmed"):
    return [
        ("Emisor de Largo Plazo", "issuer_long_term", "unspecified", rating, outlook, action, previous,
         f"Emisor de Largo Plazo {rating}"),
        ("ON Clase 1", "debt_instrument", "unspecified", rating, outlook, action, previous,
         f"ON Clase 1 {rating}"),
        ("Acciones", "equity", "unspecified", "1", None, equity_action, None, "Acciones 1"),
    ]


RATINGS = {
    "camuzzi_fix_2025-02-13": fix_ratings("A+(arg)", "estable", "assigned", equity_action="assigned"),
    "camuzzi_fix_2025-04-21": fix_ratings("A+(arg)", "estable", "affirmed"),
    "camuzzi_fix_2025-07-28": fix_ratings("A+(arg)", "estable", "affirmed"),
    "camuzzi_fix_2025-10-13": fix_ratings("AA-(arg)", "positiva", "upgraded", previous="A+(arg)"),
    "camuzzi_fix_2026-03-09": fix_ratings("AA-(arg)", "positiva", "affirmed"),
}

_LT_L, _ST_L = "Calificación de emisor en moneda local", "Calificación de emisor en moneda local de corto plazo"
RATINGS["mercadopago_moodys_2025-07-10"] = [
    ("Calificación de emisor en moneda local de largo plazo", "issuer_long_term", "local", "AAA.ar", "estable",
     "assigned", None, "Calificación de emisor en moneda local de largo plazo"),
    (_ST_L, "issuer_short_term", "local", "ML A-1.ar", None, "assigned", None, _ST_L),
    ("Obligaciones Negociables Clase 1 con vencimiento en 2026", "debt_instrument", "unspecified", "ML A-1.ar",
     None, "assigned", None, "Obligaciones Negociables Clase 1 con vencimiento en 2026"),
]
RATINGS["mercadopago_moodys_2025-09-24"] = [
    (_LT_L, "issuer_long_term", "local", "AAA.ar", "estable", "affirmed", "AAA.ar", _LT_L),
    ("Calificación de emisor en moneda extranjera", "issuer_long_term", "foreign", "AAA.ar", "estable",
     "assigned", None, "Calificación de emisor en moneda extranjera"),
    (_ST_L, "issuer_short_term", "local", "ML A-1.ar", None, "affirmed", "ML A-1.ar", _ST_L),
    ("Obligaciones Negociables Clase 1 con vencimiento en 2026", "debt_instrument", "unspecified", "ML A-1.ar",
     None, "affirmed", "ML A-1.ar", "Obligaciones Negociables Clase 1 con vencimiento en 2026"),
    ("Calificación de emisor en moneda extranjera de corto plazo", "issuer_short_term", "foreign", "ML A-1.ar",
     None, "assigned", None, "Calificación de emisor en moneda extranjera de corto plazo"),
    ("Obligaciones Negociables Clase 2 con vencimiento en 2026", "debt_instrument", "unspecified", "ML A-1.ar",
     None, "assigned", None, "Obligaciones Negociables Clase 2 con vencimiento en 2026"),
]
RATINGS["mercadopago_moodys_2025-10-16"] = [
    (_LT_L, "issuer_long_term", "local", "AAA.ar", "estable", "affirmed", "AAA.ar", _LT_L),
    ("Calificación de emisor en moneda extranjera", "issuer_long_term", "foreign", "AAA.ar", "estable",
     "affirmed", "AAA.ar", "Calificación de emisor en moneda extranjera"),
    (_ST_L, "issuer_short_term", "local", "ML A-1.ar", None, "affirmed", "ML A-1.ar", _ST_L),
    ("Obligaciones Negociables Clase 1 con vencimiento en 2026", "debt_instrument", "unspecified", "ML A-1.ar",
     None, "affirmed", "ML A-1.ar", "Obligaciones Negociables Clase 1 con vencimiento en 2026"),
    ("Calificación de emisor en moneda extranjera de corto plazo", "issuer_short_term", "foreign", "ML A-1.ar",
     None, "affirmed", "ML A-1.ar", "Calificación de emisor en moneda extranjera de corto plazo"),
    ("Obligaciones Negociables Clase 2 con vencimiento en 2026", "debt_instrument", "unspecified", "ML A-1.ar",
     None, "affirmed", "ML A-1.ar", "Obligaciones Negociables Clase 2 con vencimiento en 2026"),
    ("Obligaciones Negociables Clase 2 Adicionales con vencimiento en 2026", "debt_instrument", "unspecified",
     "ML A-1.ar", None, "assigned", None, "Obligaciones Negociables Clase 2 Adicionales con vencimiento en"),
]
RATINGS["mercadopago_moodys_2026-02-13"] = [
    ("Calificación de emisor en moneda local a largo plazo", "issuer_long_term", "local", "AAA.ar", "estable",
     "affirmed", "AAA.ar", "Calificación de emisor en moneda local a largo plazo"),
    ("Calificación de emisor en moneda extranjera a largo plazo", "issuer_long_term", "foreign", "AAA.ar",
     "estable", "affirmed", "AAA.ar", "Calificación de emisor en moneda extranjera a largo plazo"),
    ("Calificación de emisor en moneda local a corto plazo", "issuer_short_term", "local", "ML A-1.ar", None,
     "affirmed", "ML A-1.ar", "Calificación de emisor en moneda local a corto plazo"),
    ("Obligaciones Negociables Clase 1 con vencimiento en 2026", "debt_instrument", "unspecified", "ML A-1.ar",
     None, "affirmed", "ML A-1.ar", "Obligaciones Negociables Clase 1 con vencimiento en 2026"),
    ("Obligaciones Negociables Clase 3 con vencimiento en 2027", "debt_instrument", "unspecified", "ML A-1.ar",
     None, "assigned", None, "Obligaciones Negociables Clase 3 con vencimiento en 2027"),
    ("Calificación de emisor en moneda extranjera a corto plazo", "issuer_short_term", "foreign", "ML A-1.ar",
     None, "affirmed", "ML A-1.ar", "Calificación de emisor en moneda extranjera a corto plazo"),
    ("Obligaciones Negociables Clase 2 con vencimiento en 2026", "debt_instrument", "unspecified", "ML A-1.ar",
     None, "affirmed", "ML A-1.ar", "Obligaciones Negociables Clase 2 con vencimiento en 2026"),
    ("Obligaciones Negociables Clase 2 Adicionales con vencimiento en 2026", "debt_instrument", "unspecified",
     "ML A-1.ar", None, "affirmed", "ML A-1.ar", "Obligaciones Negociables Clase 2 Adicionales con vencimiento en"),
]

# ---------------------------------------------------------------- factors
# (kind, category, polarity, start_quote, statement)
D, UP, DOWN = "rating_driver", "upgrade_trigger", "downgrade_trigger"

_VINCULO = (D, "soporte_accionista", "positive", "Vínculo moderado con empresas controlantes",
            "Suma un escalón por el vínculo con las controlantes finales, que proveen soporte financiero indirecto.")
_ESTAB = (D, "posicion_competitiva", "positive", "Estabilidad de demanda",
          "Primera distribuidora en km de red, segunda en m3 y tercera en clientes, con concesión de largo plazo.")
_ENTORNO = (D, "riesgo_regulatorio_sectorial", "mixed", "Mejor entorno operativo, limitado por vencimiento de concesión",
            "Mecanismo de ajuste tarifario mensual da previsibilidad; la extensión de la concesión aún no está definida.")
_FLUJOS = (D, "rentabilidad_flujos", "positive", "Mejora en la generación de flujos",
           "La recomposición del VAD y la RQT sostienen ventas, márgenes EBITDA en torno a 20% y flujos positivos.")
_UP_2025 = (UP, "riesgo_regulatorio_sectorial", "positive",
            "La extensión de la concesión, junto con estabilidad en el cumplimiento regulatorio",
            "Extensión de la concesión, estabilidad regulatoria y baja morosidad implicarían una suba.")
_DOWN_2X = (DOWN, "endeudamiento_liquidez", "negative",
            "un cambio negativo en el entorno regulatorio, la no obtención de la renovación de la licencia",
            "Cambio regulatorio negativo, no renovación de la licencia o deterioro macro con apalancamiento mayor a 2x.")

_MP_COMMON = [
    (D, "soporte_accionista", "positive", "Pertenencia al Grupo MercadoLibre y soporte implícito",
     "Pertenencia al Grupo MercadoLibre y soporte implícito de su último accionista MELI."),
    (D, "soporte_accionista", "positive", "Elevada integración técnica y operativa con MELI Argentina",
     "Elevada integración técnica y operativa con MELI Argentina y vinculadas."),
    (D, "posicion_competitiva", "positive", "Sólida posición competitiva, líder en el sector",
     "Sólida posición competitiva, líder en procesamiento de pagos electrónicos."),
    (D, "endeudamiento_liquidez", "positive", "Elevada flexibilidad financiera sustentada en el perfil de liquidez",
     "Elevada flexibilidad financiera por liquidez y soporte del Grupo."),
    (D, "posicion_competitiva", "negative", "Exposición a la volatilidad de ventas de su único cliente",
     "Exposición a la volatilidad de ventas de su único cliente (MELI Argentina)."),
    (D, "riesgo_regulatorio_sectorial", "negative", "Exposición a riesgo regulatorio.",
     "Exposición a riesgo regulatorio."),
    (DOWN, "soporte_accionista", "negative", "Una baja de la calificación podría generarse por",
     "Menor soporte implícito del Grupo, deterioro de métricas del Grupo/MELI Argentina o cambios regulatorios."),
]

FACTORS = {
    "camuzzi_fix_2025-02-13": [
        (D, "otro", "positive", "Asignación de calificación",
         "Asignación A+(arg) estable: nulo endeudamiento, liquidez, flujos positivos y posición competitiva; "
         "limitada por el marco regulatorio."),
        (D, "rentabilidad_flujos", "positive", "Coyuntura sectorial y generación de fondos",
         "Los aumentos de VAD de 2024 recuperaron el atraso tarifario; EBITDA y flujos positivos."),
        _VINCULO,
        (D, "endeudamiento_liquidez", "positive", "Bajo apalancamiento y adecuada liquidez",
         "Deuda financiera mínima, líneas bancarias disponibles y caja que excede la deuda de corto plazo."),
        (UP, "riesgo_regulatorio_sectorial", "positive", "La confirmación y aplicación de la RQT",
         "Confirmación de la RQT y un marco regulatorio estable podrían llevar a una suba."),
        (DOWN, "rentabilidad_flujos", "negative", "Acontecimiento de situaciones que pudiera detener o erosionar",
         "Hechos que erosionen la recomposición tarifaria con impacto en flujos y liquidez."),
    ],
    "camuzzi_fix_2025-04-21": [
        (D, "riesgo_regulatorio_sectorial", "positive", "Mejora en la coyuntura sectorial",
         "Bajo endeudamiento, liquidez y flujos positivos tras el aumento de VAD; se espera la RQT en 2025."),
        (D, "posicion_competitiva", "mixed", "Condición monopólica",
         "Distribuidora líder con concesión de largo plazo; limitada por un marco regulatorio que no garantizó "
         "actualizaciones tarifarias."),
        (D, "rentabilidad_flujos", "positive", "Mejora en la generación de fondos",
         "EBITDA 2024 de USD 78 millones y estimación de USD 120 millones para 2025."),
        _VINCULO,
        (D, "endeudamiento_liquidez", "positive", "Bajo apalancamiento: Entre 2020 y 2023",
         "Sin deuda bancaria 2020-2023; volvió al mercado con ON por USD 70 millones; deuda baja esperada."),
        (UP, "riesgo_regulatorio_sectorial", "positive", "Una suba de calificación podría darse en caso de la confirmación",
         "Confirmación de la RQT y un marco regulatorio estable podrían llevar a una suba."),
        (DOWN, "rentabilidad_flujos", "negative", "Una baja en las calificaciones podría ocurrir en caso del acontecimiento",
         "Hechos que erosionen la recomposición tarifaria con impacto en flujos y liquidez."),
    ],
    "camuzzi_fix_2025-07-28": [
        (D, "rentabilidad_flujos", "mixed", "Mejora en la generación de flujos",
         "Mejores flujos tras VAD y RQT; la falta de renovación de la licencia restringe la flexibilidad y limita "
         "la calificación."),
        _ENTORNO, _ESTAB, _VINCULO,
        (UP, "riesgo_regulatorio_sectorial", "positive", "Mayor estabilidad en el cumplimiento regulatorio y la extensión",
         "Mayor estabilidad regulatoria y la extensión de la concesión podrían implicar una suba."),
        (DOWN, "riesgo_regulatorio_sectorial", "negative", "FIX contempla que la compañía obtendrá la extensión",
         "Si no se materializa la extensión de la concesión, la calificación se vería afectada."),
        (DOWN, "endeudamiento_liquidez", "negative", "un cambio negativo en el entorno regulatorio, o un cambio en el entorno",
         "Cambio regulatorio negativo o deterioro macro con apalancamiento mayor a 2x."),
    ],
    "camuzzi_fix_2025-10-13": [
        (D, "otro", "positive", "Suba de calificación",
         "Suba a AA-(arg) con perspectiva positiva por mejor entorno operativo, flujos y posición para renovar la licencia."),
        _FLUJOS, _ENTORNO, _ESTAB, _VINCULO, _UP_2025, _DOWN_2X,
    ],
    "camuzzi_fix_2026-03-09": [
        (D, "otro", "positive", "Perspectiva Positiva: La perspectiva positiva refleja",
         "La perspectiva positiva refleja mejor entorno operativo, flujos y posición para renovar la licencia."),
        _FLUJOS, _ENTORNO, _ESTAB, _VINCULO, _UP_2025, _DOWN_2X,
    ],
    "mercadopago_moodys_2025-07-10": _MP_COMMON,
    "mercadopago_moodys_2025-09-24": _MP_COMMON,
    "mercadopago_moodys_2025-10-16": _MP_COMMON,
    "mercadopago_moodys_2026-02-13": _MP_COMMON,
}

STOP_MARKERS = ("sensibilidad de la calificacion", "liquidez y estructura de capital", "perfil de negocio",
                "principales aspectos crediticios", "debilidades crediticias",
                "factores que pueden generar", "informe de calificacion |", "calificaciones emisor de largo plazo",
                "informes relacionados")

# Eventos que un analista esperaría ver señalados (hand-labeled).
KEY_EVENTS = {
    "camuzzi_fix_2025-10-13": [
        {"type": "rating_change", "instrument_type": "issuer_long_term", "direction": "upgrade", "notches": 1},
        {"type": "outlook_change", "instrument_type": "issuer_long_term", "new_outlook": "positiva"},
    ],
    "mercadopago_moodys_2025-09-24": [
        {"type": "metric_change", "metric": "margen_ebitda"},
    ],
    "mercadopago_moodys_2026-02-13": [
        {"type": "metric_threshold", "metric": "deuda_total_ebitda"},
        {"type": "metric_change", "metric": "margen_ebitda"},
    ],
}

# ---------------------------------------------------------------- builders


def raw_text(pdf: Path) -> str:
    out = subprocess.run(["pdftotext", "-l", "4", str(pdf), "-"], capture_output=True, check=True)
    return re.sub(r"\s+", " ", fold(out.stdout.decode("utf-8", "replace")))


def region_for(raw: str, start_quote: str, all_starts: list[str]) -> str:
    q = fold(start_quote)
    i = raw.find(q)
    if i < 0:
        raise ValueError(f"no encuentro el inicio del factor: {start_quote!r}")
    end = len(raw)
    for other in all_starts:
        j = raw.find(fold(other), i + len(q))
        if j > 0:
            end = min(end, j)
    for marker in STOP_MARKERS:
        j = raw.find(marker, i + len(q))
        if j > 0:
            end = min(end, j)
    return raw[i:min(end, i + 1600)].strip()


def read_rows(doc, spec) -> list[dict]:
    agency = spec["agency"]
    alias = {fold(a): m.id for m in BY_ID.values() for a in m.aliases.get(agency, ())}
    n = len(spec["columns"])
    out, seen = [], set()
    for page in spec["table_pages"]:
        for line in doc.pages[page - 1].splitlines():
            segs = re.findall(r"\S+(?: \S+)*", line)
            if not segs or fold(segs[0]) not in alias:
                continue
            metric = alias[fold(segs[0])]
            if metric in seen:
                continue
            values = [s.replace(" ", "") for s in segs[1:]]
            if len(values) != n:
                raise ValueError(f"{spec['file']} p{page} {segs[0]!r}: {len(values)} celdas, esperaba {n}")
            seen.add(metric)
            for col, raw_v in zip(spec["columns"], values):
                kind = BY_ID[metric].kind
                out.append({
                    "metric": metric, "label_original": segs[0], "value_raw": raw_v, "kind": kind,
                    "currency": "ARS", "scale": "millones" if kind == "currency" else None,
                    "currency_basis": spec["basis"], **col, "origin": "extracted",
                    "evidence": [{"page": page, "quote": segs[0], "table": None, "row": segs[0],
                                  "column": f"{col['period_end']} {col['period_months']}m"}],
                })
    missing = set(BY_ID) - seen
    if missing:
        raise ValueError(f"{spec['file']}: faltan filas {sorted(missing)}")
    return out


def first_page(doc, quote: str) -> int:
    pages = locate_quote(doc, quote)
    if not pages:
        raise ValueError(f"{doc.path.name}: cita no encontrada {quote!r}")
    return pages[0]


def build(doc_id: str, spec: dict, corpus: Path) -> dict:
    pdf = corpus / spec["file"]
    doc = parse_pdf(pdf)
    raw = raw_text(pdf)

    ratings = []
    for inst, itype, scope, rating, outlook, action, prev, quote in RATINGS[doc_id]:
        page = first_page(doc, quote)
        ratings.append({
            "instrument": inst, "instrument_type": itype, "currency_scope": scope, "rating": rating,
            "outlook": outlook, "action": action, "previous_rating": prev,
            "previous_outlook": None,
            "evidence": [{"page": page, "quote": quote, "table": None, "row": None, "column": None}],
        })

    factors, regions = [], []
    starts = [f[3] for f in FACTORS[doc_id]]
    for kind, cat, pol, quote, statement in FACTORS[doc_id]:
        factors.append({
            "kind": kind, "category": cat, "polarity": pol, "statement": statement, "origin": "inferred",
            "evidence": [{"page": first_page(doc, quote), "quote": quote,
                          "table": None, "row": None, "column": None}],
        })
        regions.append(region_for(raw, quote, [s for s in starts if s != quote]))

    extraction = ReportExtraction.model_validate({
        "report": {"issuer_name": spec["issuer"], "agency": spec["agency"], "report_date": spec["date"],
                   "report_type": spec["type"],
                   "evidence": [{"page": first_page(doc, spec["type"]), "quote": spec["type"]}]},
        "ratings": ratings,
        "metrics": read_rows(doc, spec),
        "factors": factors,
        "comparability_notes": [f"Cifras en {spec['basis']}."],
    })
    issues = [i for i in validate_extraction(doc, extraction) if i.level == "error"]
    if issues:
        raise ValueError(f"{doc_id}: el GT no pasa la validación: {[i.as_text() for i in issues[:5]]}")

    return {
        "doc_id": doc_id,
        "file_name": spec["file"],
        "sha256": doc.sha256,
        "annotation": {
            "status": "prefilled_needs_review",
            "guide_version": "0.1",
            "annotators": [],
            "reviewed_at": None,
            "notes": [
                "Prefill: columnas, calificaciones y factores especificados a mano; valores copiados por script.",
                "Revisar contra el PDF y completar annotators/reviewed_at; luego status=reviewed.",
            ],
        },
        "scope": {
            "metrics": "tabla resumen financiero principal en ARS, todas las columnas, catálogo v0.2",
            "ratings": "todas las calificaciones vigentes del informe",
            "factors": "factores relevantes / fortalezas y debilidades + sensibilidades",
        },
        "extraction": json.loads(extraction.model_dump_json()),
        "factor_regions": regions,
        "key_events": KEY_EVENTS.get(doc_id, []),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", type=Path, default=ROOT / "data/corpus/pdf")
    ap.add_argument("--out", type=Path, default=ROOT / "data/ground_truth/reports")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for doc_id, spec in DOCS.items():
        record = build(doc_id, spec, args.corpus)
        path = args.out / f"{doc_id}.json"
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        ex = record["extraction"]
        print(f"{doc_id}: {len(ex['metrics'])} métricas, {len(ex['ratings'])} ratings, "
              f"{len(ex['factors'])} factores, {len(record['key_events'])} eventos clave")


if __name__ == "__main__":
    main()
