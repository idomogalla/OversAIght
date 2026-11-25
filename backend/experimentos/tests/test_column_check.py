"""Controles de columna de período y de rótulo fuera del catálogo (validation.py)."""

from pathlib import Path

from oversaight_experimentos.catalog import FIX
from oversaight_experimentos.parsing import ParsedDocument
from oversaight_experimentos.schema import Evidence, MetricObservation
from oversaight_experimentos.validation import column_mismatch, validate_metrics

# Layout de un anexo de FIX (pdftotext -layout), con el rótulo de la fila
# varias líneas debajo de los encabezados.
PAGE = """\
 Resumen Financiero
 Período                                            sept-25        sept-25         dic-24
                                                  Año móvil        9 meses       12 meses
 Rentabilidad
 EBITDA Operativo                                  101.978         85.293         97.816
 Margen de EBITDA                                    14,74          14,79          15,30
 Balance
 Total Activos                                     900.000        900.000        800.000
"""
DOC = ParsedDocument(Path("x.pdf"), "0", [PAGE], "pdftotext")


def obs(metric, label, value, end, months, ptype, kind="currency"):
    return MetricObservation(
        metric=metric, label_original=label, value_raw=value, kind=kind, currency="ARS",
        scale="millones" if kind == "currency" else None, period_end=end, period_months=months,
        period_type=ptype, origin="extracted",
        evidence=[Evidence(page=1, quote=label, table="Resumen", row=label, column=end)])


def test_right_columns_pass():
    assert column_mismatch(DOC, obs("ebitda", "EBITDA Operativo", "101.978", "2025-09", 12, "ltm")) is None
    assert column_mismatch(DOC, obs("ebitda", "EBITDA Operativo", "85.293", "2025-09", 9, "interim")) is None
    assert column_mismatch(DOC, obs("margen_ebitda", "Margen de EBITDA", "15,30", "2024-12", 12,
                                    "fiscal_year", "percent")) is None


def test_swapped_duration_is_flagged():
    # El valor de año móvil cargado como 9 meses: mismo cierre, otra columna.
    why = column_mismatch(DOC, obs("ebitda", "EBITDA Operativo", "101.978", "2025-09", 9, "interim"))
    assert why and "año móvil" in why


def test_swapped_period_is_flagged():
    why = column_mismatch(DOC, obs("ebitda", "EBITDA Operativo", "97.816", "2025-09", 12, "ltm"))
    assert why and "2024-12" in why


def test_stock_metrics_skip_duration():
    # Un saldo de balance vale lo mismo en «año móvil» y «9 meses»: solo se controla el cierre.
    assert column_mismatch(DOC, obs("total_activos", "Total Activos", "900.000", "2025-09", 9,
                                    "interim")) is None


def test_undecidable_cases_stay_silent():
    assert column_mismatch(DOC, obs("ebitda", "EBITDA Ajustado", "101.978", "2025-09", 9, "interim")) is None


def test_label_outside_catalog_aliases_is_a_warning():
    fgo = obs("flujo_caja_operativo", "Flujo generado por las Operaciones (FGO)", "101.978",
              "2025-09", 12, "ltm")
    issues = validate_metrics(DOC, [fgo], FIX)
    alias = [i for i in issues if i.code == "label_not_alias"]
    assert alias and alias[0].level == "warning"
    assert not [i for i in validate_metrics(DOC, [fgo], None) if i.code == "label_not_alias"]


# Moody's reparte el encabezado en tres líneas y marca el año móvil como «Últ. 12 meses».
MOODYS_PAGE = """\
                                                    Sep-2025         9M 2025
                                                                                  Dic-2024        Dic-2023
                                              (Últ. 12 meses)    (Sep-2025)(2)
INDICADORES       (2)

EBITDA / Ventas netas                                   28,6%           25,4%         52,9%           23,1%
"""
MOODYS_DOC = ParsedDocument(Path("m.pdf"), "0", [MOODYS_PAGE], "pdftotext")


def test_moodys_multiline_header():
    def margin(value, months, ptype):
        return obs("margen_ebitda", "EBITDA / Ventas netas", value, "2025-09", months, ptype, "percent")

    assert column_mismatch(MOODYS_DOC, margin("28,6%", 12, "ltm")) is None
    assert column_mismatch(MOODYS_DOC, margin("25,4%", 9, "interim")) is None
    assert column_mismatch(MOODYS_DOC, margin("28,6%", 9, "interim"))  # año móvil cargado como 9M
