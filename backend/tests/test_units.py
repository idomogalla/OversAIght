from decimal import Decimal

import pytest

from oversaight_agent.evaluation.matching import same_value
from oversaight_agent.numbers import parse_period_label, parse_value
from oversaight_agent.ratings import notch_change, parse_rating
from oversaight_agent.rutas import RAIZ, carpeta_corridas, carpeta_pdf
from oversaight_agent.schema import MetricObservation


def test_carpeta_corridas_lee_entorno_en_cada_llamada(monkeypatch, tmp_path):
    monkeypatch.delenv("OVERSAIGHT_RUNS_DIR", raising=False)
    assert carpeta_corridas() == RAIZ / "runs"

    carpeta = tmp_path / "corridas"
    monkeypatch.setenv("OVERSAIGHT_RUNS_DIR", str(carpeta))
    assert carpeta_corridas() == carpeta

    monkeypatch.setenv("OVERSAIGHT_RUNS_DIR", "")
    assert carpeta_corridas() == RAIZ / "runs"


def test_carpeta_pdf_lee_entorno_en_cada_llamada(monkeypatch, tmp_path):
    monkeypatch.delenv("OVERSAIGHT_DATA_DIR", raising=False)
    assert carpeta_pdf() == RAIZ / "data/corpus/pdf"
    for nombre in ("pdfs", "otros_pdfs"):
        carpeta = tmp_path / nombre
        monkeypatch.setenv("OVERSAIGHT_DATA_DIR", str(carpeta))
        assert carpeta_pdf() == carpeta
    monkeypatch.setenv("OVERSAIGHT_DATA_DIR", "")
    assert carpeta_pdf() == RAIZ / "data/corpus/pdf"


@pytest.mark.parametrize("raw,value,qual,missing", [
    ("49.136", Decimal("49136"), None, False),
    ("(5.904)", Decimal("-5904"), None, False),
    ("11,06", Decimal("11.06"), None, False),
    ("-1,7x", Decimal("-1.7"), None, False),
    (">1.000%", Decimal("1000"), ">", False),
    ("55.958,2", Decimal("55958.2"), None, False),
    ("NA", None, None, True),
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


def test_ratings_scales():
    assert parse_rating("AA-(arg)").scale == "fix_lt"
    assert parse_rating("ML A-1.ar").scale == "moodys_st"
    assert parse_rating("1").scale == "equity"
    assert parse_rating("Ba1") is None  # escala global: no soportada, no se adivina
    assert notch_change("A+(arg)", "AA-(arg)") == ("upgrade", 1)
    assert notch_change("AAA.ar", "AA.ar") == ("downgrade", 2)
    assert notch_change("AA-(arg)", "AA-.ar") is None  # escalas distintas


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
