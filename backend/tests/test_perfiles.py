"""Perfiles configurables e integración con el contrato actual de B2."""

import logging
from pathlib import Path

import pytest

from oversaight_agent import perfiles
from oversaight_agent.baselines.deterministic import extract_deterministic
from oversaight_agent.parsing import ParsedDocument
from oversaight_agent.ratings import load_escalas


@pytest.mark.parametrize("texto, esperada", [
    ("Informe de Moody's Local Argentina", "MOODYS_LOCAL_AR"),
    ("MOODY’S LOCAL AR", "MOODYS_LOCAL_AR"),
    ("MOODY´S LOCAL", "MOODYS_LOCAL_AR"),
    ("Moodys Local", "MOODYS_LOCAL_AR"),
    ("fix scr calificadora", "FIX_SCR"),
    ("Más información en www.fixscr.com", "FIX_SCR"),
    ("UNTREF ACR UP califica el bono verde", "UNTREF_ACR_UP"),
])
def test_detectar_calificadora(texto, esperada):
    calificadora, perfil = perfiles.detectar(texto)
    assert calificadora == esperada
    assert perfil["nombre"] == esperada
    assert perfil["texto_para_llm"]


@pytest.mark.parametrize("texto", ["", "Informe de una agencia desconocida"])
def test_generico_sin_coincidencias(texto, caplog):
    with caplog.at_level(logging.WARNING, logger="oversaight_agent.perfiles"):
        calificadora, perfil = perfiles.detectar(texto)
    assert calificadora is None
    assert perfil == {"nombre": "GENERICO", "deteccion": [], "texto_para_llm": "", "escalas": {}}
    assert "Calificadora no reconocida" in caplog.text
    if texto:
        assert texto not in caplog.text


@pytest.mark.parametrize("texto, esperada", [
    ("FIX SCR FIX SCR Moody's Local", "FIX_SCR"),
    ("UNTREF UNTREF FIX SCR", "UNTREF_ACR_UP"),
    ("FIX SCR Moody's Local UNTREF", "MOODYS_LOCAL_AR"),
    ("FIX SCR UNTREF", "FIX_SCR"),
])
def test_cantidad_de_coincidencias_y_desempates(texto, esperada):
    assert perfiles.detectar(texto)[0] == esperada


@pytest.mark.parametrize("calificadora, objeto, escala", [
    ("MOODYS_LOCAL_AR", "EMISOR_LP_ML", "MOODYS_LOCAL_AR"),
    ("FIX_SCR", "EMISOR_LP", "FIX_SCR"),
    ("UNTREF_ACR_UP", "BONO_SOCIAL", "UNTREF_ACR_UP_BS"),
    ("UNTREF_ACR_UP", "BONO_VERDE", "UNTREF_ACR_UP_BV"),
    ("FIX_SCR", "EMISOR_LP_ML", None),
    (None, "EMISOR_LP", None),
    ("SIN_PERFIL", "EMISOR_LP", None),
    ("GENERICO", "EMISOR_LP", None),
])
def test_escala_por_objeto(calificadora, objeto, escala):
    assert perfiles.escala_de(calificadora, objeto) == escala


def test_escalas_referenciadas_existen():
    escalas = load_escalas()
    for calificadora in perfiles.CALIFICADORAS:
        assert set(perfiles.cargar(calificadora)["escalas"].values()) <= escalas.keys()


def test_carpeta_alternativa_y_perfiles_ausentes(tmp_path):
    (tmp_path / "GENERICO.yaml").write_text("", encoding="utf-8")
    assert perfiles.detectar("FIX SCR", tmp_path) == (
        None, {"nombre": "GENERICO", "deteccion": [], "texto_para_llm": "", "escalas": {}},
    )
    (tmp_path / "FIX_SCR.yaml").write_text(
        "deteccion: ['Agencia alternativa']\nescalas: {EMISOR_LP: ESCALA_ALTERNATIVA}\n",
        encoding="utf-8",
    )
    assert perfiles.detectar("Agencia alternativa", tmp_path)[0] == "FIX_SCR"
    assert perfiles.escala_de("FIX_SCR", "EMISOR_LP", tmp_path) == "ESCALA_ALTERNATIVA"


def test_rutas_independientes_del_directorio_actual(monkeypatch, tmp_path):
    perfiles.cargar.cache_clear()
    monkeypatch.chdir(tmp_path)
    assert perfiles.detectar("FIX SCR")[0] == "FIX_SCR"
    assert perfiles.escala_de("FIX_SCR", "EMISOR_LP") == "FIX_SCR"


@pytest.mark.parametrize("texto, agencia", [
    ("FIX SCR", "FIX SCR"),
    ("Moody's Local", "Moody's Local AR"),
    ("UNTREF ACR UP", "Otra"),
    ("Agencia desconocida", "Otra"),
])
def test_b2_conserva_contrato_y_metadatos(texto, agencia):
    doc = ParsedDocument(Path("sintetico.pdf"), "0", [
        f"{texto}\nEmpresa Sintética S.A.\nInforme Integral\n17 de noviembre de 2026",
    ], "sintetico")
    resultado = extract_deterministic(doc)
    assert resultado.report.agency == agencia
    assert resultado.report.issuer_name == "Empresa Sintética S.A."
    assert resultado.report.report_date == "2026-11-17"
    assert resultado.report.evidence
    assert resultado.ratings == resultado.metrics == resultado.factors == []


@pytest.mark.parametrize("pagina", [0, 1, 3])
def test_b2_detecta_en_la_ventana_actual(pagina):
    paginas = ["Empresa Sintética S.A.", "Sin agencia", "Sin agencia", "Sin agencia"]
    paginas[pagina] += "\nFIX SCR"
    doc = ParsedDocument(Path("sintetico.pdf"), "0", paginas, "sintetico")
    assert extract_deterministic(doc).report.agency == "FIX SCR"


def test_b2_no_amplia_la_ventana_de_deteccion():
    doc = ParsedDocument(Path("sintetico.pdf"), "0", [
        "Empresa Sintética S.A.", "Sin agencia", "FIX SCR", "Sin agencia",
    ], "sintetico")
    assert extract_deterministic(doc).report.agency == "Otra"
