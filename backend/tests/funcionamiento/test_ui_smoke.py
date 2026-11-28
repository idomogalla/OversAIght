"""Smoke tests de la aplicación Streamlit (`frontend/app.py`) y sus 4 vistas con AppTest."""
import shutil
from pathlib import Path

import pytest

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = streamlit_testing.AppTest

from oversaight import base, rutas  # noqa: E402
from oversaight.base import escribir  # noqa: E402
from oversaight.documento import Documento, Item  # noqa: E402
from oversaight.schema import (  # noqa: E402
    Evidence,
    MetricObservation,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)

APP = Path(__file__).resolve().parents[3] / "frontend/app.py"
FRONTEND = Path(__file__).resolve().parents[3] / "frontend"
CONFIG_SECCIONES = rutas.config_secciones()
CUIT = "30500000003"


def _crear_base_demo(carpeta: Path) -> Path:
    db = carpeta / "demo.sqlite"
    doc_id = f"{CUIT}-EMISOR-FIX-20240315"
    (carpeta / "data/corpus").mkdir(parents=True)
    (carpeta / "data/corpus/manifest.csv").write_text(
        f"doc_id,file_name,cuit\n{doc_id},doc.pdf,{CUIT}\n", encoding="utf-8",
    )
    (carpeta / "config/sistema").mkdir(parents=True)
    shutil.copy(CONFIG_SECCIONES, carpeta / "config/sistema/secciones.yaml")
    con = base.escritura(db)
    base.migrar(con)
    ev = [Evidence(page=1, quote="Ventas 100", bloque_ref="#/texts/0")]
    m_pend = MetricObservation(
        metric="ventas", label_original="Ventas", value_raw="100", kind="currency",
        currency="ARS", scale=None, period_raw="2023",
        revision=Revision(estado="pendiente", senales=["monto_sin_escala"]),
        metodo_extraccion="regla", evidence=ev,
    )
    m_ratio = MetricObservation(
        metric="deuda_total_ebitda", label_original="Deuda/EBITDA", value_raw="1,5x", kind="times",
        currency=None, scale=None, period_end="2023-12", period_months=12, period_type="fiscal_year",
        metodo_extraccion="regla", evidence=ev,
    )
    n_ok = RatingObservation(
        instrument="ON Clase 1", instrument_type="debt_instrument", currency_scope="local",
        rating="AA-(arg)", outlook="estable", action="upgraded", metodo_extraccion="regla", evidence=ev,
    )
    n_sin_inst = RatingObservation(
        instrument=None, instrument_type=None, currency_scope="local",
        rating="X(arg)", outlook=None, action="not_stated",
        revision=Revision(estado="pendiente", senales=["nota_sin_instrumento"]),
        metodo_extraccion="regla", evidence=ev,
    )
    ext = ReportExtraction(
        report=ReportInfo(
            issuer_name="Emisor Demo SA", agency="FIX SCR", report_date="2024-03-15", evidence=ev,
        ),
        ratings=[n_ok, n_sin_inst], metrics=[m_pend, m_ratio],
    )
    doc = Documento(
        "0" * 64, "c0nf1g", (),
        (Item("Fundamentos", "section_header", 1, "#/texts/0", None, "body", 0),
         Item("Sólida liquidez del emisor.", "text", 1, "#/texts/1", None, "body", 1)),
        (),
    )
    escribir.informe(con, "run-demo", doc_id, ext, doc)
    con.close()
    return db


def test_app_muestra_aviso_limpio_si_falta_sqlite(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(repo / "no_existe.sqlite"))
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    assert at.warning
    assert not (repo / "no_existe.sqlite").exists()


def test_app_inicializa_base_nueva_y_renderiza_paginas(repo, monkeypatch):
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    assert at.metric

    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from componentes.estado import inicializar_base\n"
        "from paginas import alertas, bandeja_hitl, ficha_emisor, resumen\n"
        f"ruta = {str(db)!r}\n"
        "assert inicializar_base(ruta)\n"
        "for mod in (resumen, bandeja_hitl, ficha_emisor, alertas):\n"
        "    mod.render(ruta)\n"
    )
    paginas_at = AppTest.from_string(codigo, default_timeout=20)
    paginas_at.run()
    assert not paginas_at.exception
