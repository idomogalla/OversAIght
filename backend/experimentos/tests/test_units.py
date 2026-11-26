from decimal import Decimal

import pytest

from oversaight_experimentos.evaluation.matching import same_value
from oversaight_experimentos.numbers import parse_period_label, parse_value
from oversaight_experimentos.rutas import RAIZ, carpeta_corridas, carpeta_pdf
from oversaight_experimentos.schema import MetricObservation


@pytest.mark.parametrize("funcion,variable,defecto", [
    (carpeta_corridas, "OVERSAIGHT_RUNS_DIR", "runs"),
    (carpeta_pdf, "OVERSAIGHT_DATA_DIR", "data/experimentos/corpus/pdf"),
])
def test_carpetas_leen_el_entorno_en_cada_llamada(monkeypatch, tmp_path, funcion, variable, defecto):
    monkeypatch.delenv(variable, raising=False)
    assert funcion() == RAIZ / defecto
    monkeypatch.setenv(variable, str(tmp_path))
    assert funcion() == tmp_path


@pytest.mark.parametrize("raw,value,qual,missing", [
    ("49.136", Decimal("49136"), None, False),
    ("(5.904)", Decimal("-5904"), None, False),
    ("11,06", Decimal("11.06"), None, False),
    ("-1,7x", Decimal("-1.7"), None, False),
    (">1.000%", Decimal("1000"), ">", False),
    ("55.958,2", Decimal("55958.2"), None, False),
    ("NA", None, None, True),
    ("--", None, None, True),
    ("-", None, None, True),
])
def test_parse_value(raw, value, qual, missing):
    v = parse_value(raw)
    assert (v.value, v.qualifier, v.missing) == (value, qual, missing)


@pytest.mark.parametrize("label,expected", [
    ("sep-24", "2024-09"), ("sept-25", "2025-09"), ("Dic-2024", "2024-12"),
    ("3M 2025 (Mar-2025)(2)", "2025-03"), ("30/06/2025", "2025-06"), ("Año Móvil", None),
])
def test_parse_period(label, expected):
    assert parse_period_label(label) == expected


def test_same_value_uses_printed_precision():
    assert same_value("11,06", "11,06")
    assert not same_value("11,1", "11,06")
    assert same_value("(5.904)", "(5.904)")
    assert not same_value("5.904", "(5.904)")
    assert same_value(">1000x", ">1.000x")


def test_metric_contract_rules():
    base = dict(metric="ebitda", label_original="EBITDA", value_raw="1", kind="currency",
                currency="ARS", period_end="2024-12", period_months=12, period_type="fiscal_year",
                evidence=[{"page": 1, "quote": "EBITDA"}])
    with pytest.raises(ValueError):
        MetricObservation(**base)  # monto sin escala
    with pytest.raises(ValueError):
        MetricObservation(**(base | {"scale": "millones", "period_type": "ltm", "period_months": 9}))
    assert MetricObservation(**(base | {"scale": "millones"}))
