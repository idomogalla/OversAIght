"""Smoke tests de la aplicación Streamlit (`frontend/app.py`) y sus 4 vistas con AppTest."""
import json
import shutil
from contextlib import closing
from pathlib import Path

import pytest
from base_falsa import fila_catalogo, sembrar

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = streamlit_testing.AppTest
st = pytest.importorskip("streamlit")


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


def _crear_base_demo(carpeta: Path, confianza: dict | None = None) -> Path:
    db = carpeta / "demo.sqlite"
    doc_id = f"{CUIT}-EMISOR-FIX-20240315"
    sembrar(fila_catalogo(doc_id, cuit=CUIT), ruta=db)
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
    escribir.guardar(con, "run-demo", doc_id, escribir.Paquete(ext, doc, confianza))
    con.close()
    return db


def test_app_muestra_aviso_limpio_si_falta_sqlite(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(repo / "no_existe.sqlite"))
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    assert "cargar --catalogo" in " ".join(aviso.value for aviso in at.warning)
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


def test_formularios_ui_convencion_argentina_y_diff_only():
    codigo = (
        "import sys\n"
        "from decimal import Decimal\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from componentes.formularios import campos_factor, campos_metrica, campos_nota\n"
        "item_m = {'dato': {'kind': 'currency', 'value_raw': '100', 'scale': 'miles', 'currency': 'ARS'}}\n"
        "assert campos_metrica(item_m, 'm_noop') is None\n"
        "item_n = {'dato': {'rating': 'A(arg)', 'instrument': 'ON 1', 'action': 'affirmed', "
        "'currency_scope': 'local'}}\n"
        "assert campos_nota(item_n, 'n_noop') is None\n"
        "item_f = {'dato': {'kind': 'rating_driver', 'category': 'entorno_macro', "
        "'polarity': 'positive', 'statement': 'Entorno estable.'}}\n"
        "assert campos_factor(item_f, 'f_noop') is None\n"
    )
    at = AppTest.from_string(codigo, default_timeout=15)
    at.run()
    assert not at.exception

    codigo_edit = (
        "import sys\n"
        "from decimal import Decimal\n"
        "import streamlit as st\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from componentes.formularios import campos_factor, campos_metrica, campos_nota\n"
        "item_m = {'dato': {'kind': 'currency', 'value_raw': '100', 'scale': 'miles', 'currency': 'ARS'}}\n"
        "cm = campos_metrica(item_m, 'm1')\n"
        "item_n = {'dato': {'rating': 'A(arg)', 'instrument': 'ON 1', 'action': 'affirmed', "
        "'currency_scope': 'local'}}\n"
        "cn = campos_nota(item_n, 'n1')\n"
        "item_f = {'dato': {'kind': 'rating_driver', 'category': 'entorno_macro', "
        "'polarity': 'positive', 'statement': 'Entorno estable.'}}\n"
        "cf = campos_factor(item_f, 'f1')\n"
        "if cm is not None:\n"
        "    assert cm.valor == Decimal('1234.5') and cm.escala is None\n"
        "if cn is not None:\n"
        "    assert cn.nota == 'AA(arg)' and cn.accion is None and cn.alcance_moneda is None\n"
        "if cf is not None:\n"
        "    assert cf.polaridad == 'negative' and cf.tipo is None and cf.categoria is None\n"
        "st.session_state['ok'] = (cm is not None and cn is not None and cf is not None)\n"
    )
    at2 = AppTest.from_string(codigo_edit, default_timeout=15)
    at2.run()
    at2.text_input(key="m1_v").set_value("1.234,5")
    at2.text_input(key="n1_n").set_value("AA(arg)")
    at2.selectbox(key="f1_fp").set_value("negative")
    at2.run()
    assert not at2.exception and at2.session_state["ok"] is True


def _barra(at) -> dict[str, list[str]]:
    return {tipo: [e.value for e in getattr(at.sidebar, tipo)]
            for tipo in ("markdown", "caption", "success", "info", "warning", "error")}


def test_barra_lateral_sin_registro_dice_local_sin_despliegue(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(_crear_base_demo(repo)))
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    assert "Local, sin despliegue" in _barra(at)["caption"]


@pytest.mark.parametrize("anterior", [False, True], ids=["formato_nuevo", "formato_anterior"])
def test_barra_lateral_muestra_el_commit_y_la_version_de_la_base(repo, monkeypatch, anterior):
    """Criterio 5 de D0o: commit y versión de la base, también con un registro del formato anterior."""
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    dia = "2026-11-29T{}-03:00"
    registro = {"rama": "main", "commit": "abc1234" + "f" * 33, "titulo": "fix(perfiles): escala de FIX",
                "fecha_commit": dia.format("12:10:00"), "desplegado_en": dia.format("12:14:03")}
    if anterior:
        registro |= {"commit_base": "abc1234" + "f" * 33,
                     "reextraccion": {"estado": "en_curso", "inicio": dia.format("12:14:30"), "fin": None}}
    rutas.despliegue().parent.mkdir(parents=True)
    rutas.despliegue().write_text(json.dumps(registro), encoding="utf-8")
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    barra = _barra(at)
    assert "main · `abc1234` · fix(perfiles): escala de FIX" in barra["markdown"]
    fecha = "(29/11/2026 12:14)"
    assert any(c.startswith("Desplegado hace ") and c.endswith(fecha) for c in barra["caption"])
    with closing(base.lectura(db)) as conexion:
        assert f"Base: versión {base.version(conexion)}" in barra["caption"]
    assert not any("reextra" in v for v in barra["warning"] + barra["success"] + barra["error"])


@pytest.mark.parametrize(("cierre", "tipo", "texto"), [
    ({"estado": "completa"}, "warning", "· completa, 1 con error"),
    ({"estado": "cortada", "motivo": "Ctrl+C"}, "error", "· cortada (Ctrl+C)"),
    (None, "warning", "· sin cerrar, último evento 10:15"),
    ("anterior", "info", "· terminada, sin registro de cierre"),  # sin el evento, pero con `resumen.json`
])
def test_d0n_barra_lateral_muestra_como_termino_la_corrida(repo, monkeypatch, cierre, tipo, texto):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(_crear_base_demo(repo)))
    carpeta = rutas.carpeta_corridas() / "20261202-101400-extraccion-abc123"
    carpeta.mkdir(parents=True)
    eventos = [{"doc_id": doc, "etapa": "documento", "evento": "inicio", "total": 2} for doc in "AB"]
    eventos += [{"doc_id": "A", "etapa": "base", "evento": "fin"},
                {"doc_id": "B", "etapa": "base", "evento": "error"}]
    if cierre == "anterior":
        (carpeta / "resumen.json").write_text("{}", encoding="utf-8")
    elif cierre:
        eventos.append({"doc_id": "_corrida", "etapa": "corrida", "evento": "cierre", **cierre})
    lineas = [json.dumps({"ts": "2026-12-02T10:15:00", **e}) + "\n" for e in eventos]
    (carpeta / "eventos.jsonl").write_text("".join(lineas) + '{"ts": "2026-12-02T10', encoding="utf-8")
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    esperado = "extraccion 02/12 10:14 · 2/2 informe(s) " + texto
    assert any(valor.startswith(esperado) for valor in _barra(at)[tipo]), _barra(at)[tipo]


def _bandeja(db: Path):
    st.cache_data.clear()
    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from paginas import bandeja_hitl\n"
        f"bandeja_hitl.render({str(db)!r})\n"
    )
    return AppTest.from_string(codigo, default_timeout=20)


def test_criterio_9_bandeja_muestra_senales_confianza_y_oculta_puntaje(repo, monkeypatch):
    confianza = {"metrics[0]": {"senales": ["periodo_en_encabezado", "numero_en_cita", "literal_ambiguo"],
                                "faltantes": ["escala_en_encabezado"], "cerrado_candidato": False,
                                "puntaje": 0.8765}}
    db = _crear_base_demo(repo, confianza)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    at = _bandeja(db)
    at.run()
    at.selectbox(key="hd_tipo").set_value("metrica").run()  # la nota, sin puntaje, va primero en la cola
    assert not at.exception
    textos = "\n".join(m.value for m in at.markdown)
    assert "Señales de confianza:" in textos and "**Motivo:** `duda_router`" in textos
    assert "✔" in textos and "✘" in textos
    assert "No se cierra solo:" in textos
    assert "0.8765" not in textos and "0,88" not in textos
    assert [t.label for t in at.tabs][:2] == ["Informes pendientes", "Datos en revisión"]


def test_criterio_5_revisar_un_dato_en_la_bandeja_y_ver_su_historia_en_la_ficha(repo, monkeypatch):
    """Criterio 5 de D07e: con la interfaz, corregir la escala de la métrica de la fixture y ver todas sus
    versiones en la ficha del emisor."""
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    at = _bandeja(db)
    at.session_state["revisor"] = "ana"
    at.run()
    at.selectbox(key="hd_tipo").set_value("metrica").run()
    [boton] = [b for b in at.button if b.key and b.key.endswith("_fix")]
    at.selectbox(key=boton.key.removesuffix("_fix") + "_esc").set_value("millones").run()
    [boton] = [b for b in at.button if b.key and b.key.endswith("_fix")]
    boton.click().run()
    assert not at.exception

    st.cache_data.clear()
    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from paginas import ficha_emisor\n"
        f"ficha_emisor.render({str(db)!r})\n"
    )
    ficha = AppTest.from_string(codigo, default_timeout=20)
    ficha.run()
    assert not ficha.exception
    historia = ficha.selectbox(key="fe_hist")
    [ventas] = [i for i, opcion in enumerate(historia.options) if "ventas" in opcion]
    historia.set_value(historia.options[ventas]).run()
    etapas = [list(df.value["etapa"]) for df in ficha.dataframe if "etapa" in df.value.columns]
    assert etapas == [["reglas", "ruteo", "revision"]]
    with closing(base.lectura(db)) as lectora:
        fila = lectora.execute(
            "SELECT escala, autor FROM v_metrica_vigente WHERE concepto = 'ventas'").fetchone()
    assert tuple(fila) == ("millones", "ana")
