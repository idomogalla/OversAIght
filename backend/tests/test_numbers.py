"""Lecturas alternativas y detección conservadora de números ambiguos (B09)."""

from decimal import Decimal

import pytest

from oversaight_agent.numbers import parse_value, valores_posibles


@pytest.mark.parametrize("literal,esperados", [
    ("(0,8)", {Decimal("-0.8")}),
    ("1.002.061", {Decimal("1002061")}),
    ("19,0%", {Decimal("19.0")}),
    ("1.002", {Decimal("1002"), Decimal("1.002")}),
    ("2.4885", {Decimal("2.4885")}),
    ("5,628.748", {Decimal("5628.748")}),
    ("$10.087,85", {Decimal("10087.85")}),
    ("US$ 10,087.85", {Decimal("10087.85")}),
    ("−1,7x", {Decimal("-1.7")}),
    ("+0", {Decimal("0")}),
    ("0,000", {Decimal("0")}),
    ("123456789012345678901234567890,12345", {Decimal("123456789012345678901234567890.12345")}),
    ("(123456789012345678901234567890,12345)", {Decimal("-123456789012345678901234567890.12345")}),
    ("", set()),
    ("NA", set()),
    ("texto 123", set()),
    ("1.23.456", set()),
    ("5.628,77.4", set()),
    ("1,2,3", set()),
    ("1,", set()),
    ("NaN", set()),
    ("Infinity", set()),
    ("--1", set()),
    ("(1", set()),
])
def test_valores_posibles(literal, esperados):
    assert valores_posibles(literal) == esperados


@pytest.mark.parametrize("literal,valor", [
    ("(0,8)", Decimal("-0.8")),
    ("1.002.061", Decimal("1002061")),
    ("19,0%", Decimal("19.0")),
    ("0", Decimal("0")),
    ("49.136", Decimal("49136")),
    ("(5.904)", Decimal("-5904")),
])
def test_parse_value_conserva_convencion_argentina(literal, valor):
    resultado = parse_value(literal)
    assert resultado.value == valor
    assert resultado.is_numeric
    assert not resultado.ambiguo
    assert not resultado.missing


@pytest.mark.parametrize("literal", ["2.4885", "5,628.748", "5.628,77.4", "1.23.456", "texto", "1,", "NaN"])
def test_parse_value_ambiguo_no_es_ausencia(literal):
    resultado = parse_value(literal)
    assert resultado.value is None
    assert resultado.ambiguo
    assert not resultado.missing
    assert not resultado.is_numeric


@pytest.mark.parametrize("literal", ["", "NA", "N/A", "-", "—", "n/d"])
def test_ausencia_no_es_ambiguedad(literal):
    resultado = parse_value(literal)
    assert resultado.value is None
    assert resultado.missing
    assert not resultado.ambiguo


@pytest.mark.parametrize("literal,calificador,valor,ambiguo", [
    (">1.000%", ">", Decimal("1000"), False),
    ("<0,8x", "<", Decimal("0.8"), False),
    (">2.4885", ">", None, True),
    ("<texto", "<", None, True),
])
def test_parse_value_conserva_calificador(literal, calificador, valor, ambiguo):
    resultado = parse_value(literal)
    assert resultado.qualifier == calificador
    assert resultado.value == valor
    assert resultado.ambiguo == ambiguo
    assert not resultado.is_numeric
