"""Un literal fuera de la convención argentina no se convierte en número en silencio."""

from decimal import Decimal

import pytest

from oversaight_experimentos.numbers import parse_value, valores_posibles


@pytest.mark.parametrize("literal,valor", [
    ("(0,8)", Decimal("-0.8")),
    ("1.002.061", Decimal("1002061")),
    ("19,0%", Decimal("19.0")),
    ("−1,7x", Decimal("-1.7")),
    ("$10.087,85", Decimal("10087.85")),
])
def test_convencion_argentina(literal, valor):
    resultado = parse_value(literal)
    assert resultado.value == valor
    assert resultado.is_numeric and not resultado.ambiguo and not resultado.missing


@pytest.mark.parametrize("literal", ["2.4885", "5,628.748", "1.23.456", "texto"])
def test_ambiguo_no_es_ausencia(literal):
    resultado = parse_value(literal)
    assert resultado.value is None
    assert resultado.ambiguo and not resultado.missing


@pytest.mark.parametrize("literal", ["NA", "-", "n/d"])
def test_ausencia_no_es_ambiguedad(literal):
    resultado = parse_value(literal)
    assert resultado.value is None
    assert resultado.missing and not resultado.ambiguo


def test_calificador_se_conserva_aunque_sea_ambiguo():
    assert (parse_value("<0,8x").qualifier, parse_value("<0,8x").value) == ("<", Decimal("0.8"))
    ambiguo = parse_value(">2.4885")
    assert (ambiguo.qualifier, ambiguo.value, ambiguo.ambiguo) == (">", None, True)


def test_valores_posibles():
    """E1 busca lo impreso en el PDF: un literal ambiguo da sus dos lecturas en vez de decidir."""
    assert valores_posibles("(0,8)") == {Decimal("-0.8")}
    assert valores_posibles("1.002.061") == {Decimal("1002061")}
    assert valores_posibles("19,0%") == {Decimal("19.0")}
    assert valores_posibles("$10.087,85") == {Decimal("10087.85")}
    assert valores_posibles("2.4885") == {Decimal("2.4885")}
    assert valores_posibles("1.234") == {Decimal("1234"), Decimal("1.234")}
    assert valores_posibles("texto") == set()
