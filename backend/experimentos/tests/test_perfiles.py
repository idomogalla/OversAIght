"""Perfiles por calificadora: detección, escala por objeto e integración con B2."""

from pathlib import Path

import pytest

from oversaight_experimentos import perfiles
from oversaight_experimentos.baselines.deterministic import extract_deterministic
from oversaight_experimentos.parsing import ParsedDocument
from oversaight_experimentos.ratings import load_escalas


@pytest.mark.parametrize("texto, esperada", [
    ("Informe de Moody's Local Argentina", "MOODYS_LOCAL_AR"),
    ("MOODY’S LOCAL AR", "MOODYS_LOCAL_AR"),
    ("Más información en www.fixscr.com", "FIX_SCR"),
    ("UNTREF ACR UP califica el bono verde", "UNTREF_ACR_UP"),
    ("FIX SCR FIX SCR Moody's Local", "FIX_SCR"),
])
def test_detectar_calificadora(texto, esperada):
    calificadora, perfil = perfiles.detectar(texto)
    assert calificadora == esperada
    assert perfil["nombre"] == esperada


def test_calificadora_no_reconocida_usa_generico():
    calificadora, perfil = perfiles.detectar("Informe de una agencia desconocida")
    assert calificadora is None
    assert perfil == {"nombre": "GENERICO", "deteccion": [], "texto_para_llm": "", "escalas": {}}


@pytest.mark.parametrize("calificadora, objeto, escala", [
    ("MOODYS_LOCAL_AR", "EMISOR_LP_ML", "MOODYS_LOCAL_AR"),
    ("UNTREF_ACR_UP", "BONO_SOCIAL", "UNTREF_ACR_UP_BS"),
    ("FIX_SCR", "EMISOR_LP_ML", None),
    (None, "EMISOR_LP", None),
])
def test_escala_por_objeto(calificadora, objeto, escala):
    assert perfiles.escala_de(calificadora, objeto) == escala


def test_escalas_referenciadas_existen():
    escalas = load_escalas()
    for calificadora in perfiles.CALIFICADORAS:
        assert set(perfiles.cargar(calificadora)["escalas"].values()) <= escalas.keys()


@pytest.mark.parametrize("texto, agencia", [
    ("FIX SCR", "FIX SCR"),
    ("Moody's Local", "Moody's Local AR"),
    ("Agencia desconocida", "Otra"),
])
def test_b2_detecta_la_misma_agencia(texto, agencia):
    doc = ParsedDocument(Path("sintetico.pdf"), "0", [
        f"{texto}\nEmpresa Sintética S.A.\nInforme Integral\n17 de noviembre de 2026",
    ], "sintetico")
    assert extract_deterministic(doc).report.agency == agencia
