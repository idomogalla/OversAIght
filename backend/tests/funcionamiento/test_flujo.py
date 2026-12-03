"""Criterios 1 a 3 de D08a: `oversaight flujo` encadena descarga, ingesta, extracción, completado y
monitoreo para un informe, con la CNV, el convertidor y el LLM falsos; un paso que falla frena los siguientes
y un segundo flujo se rechaza mientras corre otro."""
import json
import shutil
from contextlib import closing
from datetime import date, timedelta

import pytest
from base_falsa import fila_catalogo, sembrar
from cnv_falsa import CUIT_B, PDF, SitioFalso, guid, url
from completado_falso import LLMSegunPedido, config
from documentos_falsos import fix_notas, pdf_vacio
from typer.testing import CliRunner

from oversaight import base, cli, descarga, registro, rutas
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt
from oversaight.ingesta.conversion import Conversion

CONFIG_REAL = rutas.RAIZ / "config/sistema"
DOC = "30500000003-EMISOR-FIX-20261201"
NOTA = "Emisor de Largo Plazo: AA(arg), Perspectiva Estable"
PASOS = ["descarga", "ingesta", "extraccion", "llm", "monitoreo"]
RESPUESTAS = {
    "metricas": lambda pedido: {"valores": []},
    "atributos": lambda pedido: {"atributos": []},
    "notas": lambda pedido: {"notas": []},
    "informe": lambda pedido: {"emisor": None, "cita_emisor": None, "fecha": None, "cita_fecha": None},
    "factores": lambda pedido: {"factores": []},
}


@pytest.fixture
def sistema(repo, monkeypatch):
    """La config del sistema, un informe de FIX descargado, el convertidor y el LLM falsos y la clave."""
    (repo / "data/corpus/pdf").mkdir(parents=True)
    (repo / f"data/corpus/pdf/{DOC}.pdf").write_bytes(pdf_vacio(DOC))
    sembrar(fila_catalogo(DOC))
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copytree(CONFIG_REAL / "agentes", repo / "config/sistema/agentes")
    for archivo in ("confianza.yaml", "escalas.yaml", "secciones.yaml", "precios.yaml"):
        shutil.copy(CONFIG_REAL / archivo, repo / f"config/sistema/{archivo}")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    conversion = Conversion(fix_notas([NOTA]), (), "cpu", "falso", ())
    monkeypatch.setattr(cli, "convertir", lambda pdf, _: conversion)
    falso = LLMSegunPedido(respuestas=RESPUESTAS, costo=0.001)
    contexto = Contexto(config(), cargar_prompt(), lambda lectura: falso, cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: contexto)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-clave-de-prueba")
    monkeypatch.setattr(descarga, "PAUSA_S", 0)
    return repo


def _flujo(*argumentos):
    return CliRunner().invoke(cli.app, ["flujo", *argumentos])


def _eventos(repo) -> list[dict]:
    carpeta = next((repo / "runs").glob("*-flujo-*"))
    lineas = (carpeta / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    return [e for e in map(json.loads, lineas) if e["etapa"] in PASOS]


def test_flujo_doc_corre_los_cinco_pasos_en_orden(sistema):
    resultado = _flujo("--doc", DOC)
    assert resultado.exit_code == 0, resultado.output
    fines = [e for e in _eventos(sistema) if e["evento"] == "fin"]
    assert [e["etapa"] for e in fines] == PASOS
    assert all(isinstance(e["duracion_ms"], int) for e in fines)


def test_un_paso_que_falla_frena_los_siguientes(sistema, monkeypatch):
    def convertir_roto(pdf, _):
        raise RuntimeError("Docling no pudo leer el PDF")

    monkeypatch.setattr(cli, "convertir", convertir_roto)
    resultado = _flujo("--doc", DOC)
    assert resultado.exit_code == 1
    eventos = _eventos(sistema)
    assert [(e["etapa"], e["evento"]) for e in eventos if e["evento"] != "inicio"] == [
        ("descarga", "fin"), ("ingesta", "error")]
    assert {e["etapa"] for e in eventos} == {"descarga", "ingesta"}


def test_flujo_url_baja_la_presentacion_y_sigue_con_la_ingesta(sistema, monkeypatch):
    ayer = date.today() - timedelta(days=1)
    sitio = SitioFalso([(f"{ayer.day}/{ayer.month}/{ayer.year}", "FIX SCR S.A.", url(1), CUIT_B, "Dos S.A.")],
                       {guid(1): PDF})
    monkeypatch.setattr(descarga, "sesion", lambda: sitio)
    resultado = _flujo("--url", url(1))
    assert resultado.exit_code == 0, resultado.output
    with closing(base.lectura()) as con:
        sql = "SELECT doc_id, archivo FROM catalogo WHERE cuit = ?"
        doc_id, archivo = con.execute(sql, (CUIT_B,)).fetchone()
    assert (sistema / "data/corpus/pdf" / archivo).read_bytes() == PDF
    fin_descarga, inicio_ingesta = _eventos(sistema)[1:3]
    assert fin_descarga["informe"] == doc_id
    assert (inicio_ingesta["etapa"], inicio_ingesta["evento"]) == ("ingesta", "inicio")


def test_un_segundo_flujo_se_rechaza_sin_tocar_la_base(sistema):
    with registro.candado_flujo() as libre:
        assert libre
        resultado = _flujo("--doc", DOC)
    assert resultado.exit_code == 1
    assert "otro flujo" in resultado.output
    with closing(base.lectura()) as con:
        assert con.execute("SELECT count(*) FROM ejecucion").fetchone()[0] == 0
    assert not list((sistema / "runs").glob("*-flujo-*"))
