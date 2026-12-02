"""Smoke tests de la aplicación Streamlit (`frontend/app.py`) y sus 4 vistas con AppTest."""
import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from base_falsa import fila_catalogo, sembrar

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = streamlit_testing.AppTest
st = pytest.importorskip("streamlit")


from oversaight import base, rutas  # noqa: E402
from oversaight.base import escribir  # noqa: E402
from oversaight.documento import Documento, Item  # noqa: E402
from oversaight.revision import CorreccionMetrica, SolicitudRevision, registrar_revision  # noqa: E402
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
    escribir.guardar(con, "run-demo", doc_id, escribir.Paquete(ext, doc))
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
        "assert campos_metrica(item_m, None, 'm_noop') is None\n"
        "item_n = {'dato': {'rating': 'A(arg)', 'instrument': 'ON 1', 'action': 'affirmed', "
        "'currency_scope': 'local'}}\n"
        "assert campos_nota(item_n, None, 'n_noop') is None\n"
        "item_f = {'dato': {'kind': 'rating_driver', 'category': 'entorno_macro', "
        "'polarity': 'positive', 'statement': 'Entorno estable.'}}\n"
        "assert campos_factor(item_f, None, 'f_noop') is None\n"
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
        "cm = campos_metrica(item_m, None, 'm1')\n"
        "item_n = {'dato': {'rating': 'A(arg)', 'instrument': 'ON 1', 'action': 'affirmed', "
        "'currency_scope': 'local'}}\n"
        "cn = campos_nota(item_n, None, 'n1')\n"
        "item_f = {'dato': {'kind': 'rating_driver', 'category': 'entorno_macro', "
        "'polarity': 'positive', 'statement': 'Entorno estable.'}}\n"
        "cf = campos_factor(item_f, None, 'f1')\n"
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
            for tipo in ("markdown", "caption", "success", "warning", "error")}


def test_barra_lateral_sin_registro_dice_local_sin_despliegue(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(_crear_base_demo(repo)))
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    assert "Local, sin despliegue" in _barra(at)["caption"]


@pytest.mark.parametrize(("estado", "inicio", "fin", "tipo", "texto"), [
    ("no_hace_falta", None, None, "success", "Base: al día"),
    ("ok", "12:14:30", "12:24:10", "success", "Base: al día (reextraída 12:24)"),
    ("en_curso", "12:14:30", None, "warning", "Base: reextrayendo desde 12:14"),
    ("fallida", "12:14:30", "12:20:00", "error", "Base: reextracción fallida (12:20)"),
    ("falta_ingestar", None, None, "warning", "Base: falta ingestar"),
])
def test_barra_lateral_muestra_el_deploy_y_el_estado_de_la_base(repo, monkeypatch, estado, inicio, fin, tipo,
                                                                 texto):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(_crear_base_demo(repo)))
    dia = "2026-11-29T{}-03:00"
    registro = {"rama": "main", "commit": "abc1234" + "f" * 33, "titulo": "fix(perfiles): escala de FIX",
                "fecha_commit": dia.format("12:10:00"), "desplegado_en": dia.format("12:14:03"),
                "commit_base": "abc1234" + "f" * 33,
                "reextraccion": {"estado": estado, "inicio": inicio and dia.format(inicio),
                                 "fin": fin and dia.format(fin)}}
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
    assert any(valor.startswith(texto) for valor in barra[tipo]), barra[tipo]


@pytest.mark.parametrize(("cierre", "tipo", "texto"), [
    ({"estado": "completa"}, "warning", "· completa, 1 con error"),
    ({"estado": "cortada", "motivo": "Ctrl+C"}, "error", "· cortada (Ctrl+C)"),
    (None, "warning", "· sin cerrar, último evento 10:15"),
])
def test_d0n_barra_lateral_muestra_como_termino_la_corrida(repo, monkeypatch, cierre, tipo, texto):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(_crear_base_demo(repo)))
    carpeta = rutas.carpeta_corridas() / "20261202-101400-extraccion-abc123"
    carpeta.mkdir(parents=True)
    eventos = [{"doc_id": doc, "etapa": "documento", "evento": "inicio", "total": 2} for doc in "AB"]
    eventos += [{"doc_id": "A", "etapa": "base", "evento": "fin"},
                {"doc_id": "B", "etapa": "base", "evento": "error"}]
    if cierre:
        eventos.append({"doc_id": "_corrida", "etapa": "corrida", "evento": "cierre", **cierre})
    lineas = [json.dumps({"ts": "2026-12-02T10:15:00", **e}) + "\n" for e in eventos]
    (carpeta / "eventos.jsonl").write_text("".join(lineas) + '{"ts": "2026-12-02T10', encoding="utf-8")
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    esperado = "extraccion 02/12 10:14 · 2/2 informe(s) " + texto
    assert any(valor.startswith(esperado) for valor in _barra(at)[tipo]), _barra(at)[tipo]


def test_criterio_9_bandeja_muestra_senales_confianza_y_oculta_puntaje(repo, monkeypatch):
    db = _crear_base_demo(repo)
    con = base.escritura(db)
    try:
        con.execute(
            "UPDATE pendiente SET confianza = ?, cerrado_candidato = 0, puntaje = 0.8765 "
            "WHERE tipo_dato = 'metrica'",
            (json.dumps({
                "senales": ["periodo_en_encabezado", "numero_en_cita", "literal_ambiguo"],
                "faltantes": ["escala_en_encabezado"],
            }),),
        )
        con.commit()
    finally:
        con.close()
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    st.cache_data.clear()
    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from paginas import bandeja_hitl\n"
        f"bandeja_hitl.render({str(db)!r})\n"
    )
    at = AppTest.from_string(codigo, default_timeout=20)
    at.run()
    at.selectbox(key="hd_tipo").set_value("metrica").run()  # la nota, sin puntaje, va primero en la cola
    assert not at.exception
    textos = "\n".join(m.value for m in at.markdown)
    assert "Señales de confianza:" in textos
    assert "✔" in textos and "✘" in textos
    assert "No se cierra solo:" in textos
    assert "0.8765" not in textos and "0,88" not in textos


def _bandeja_del_dato(db: Path, motivo: str) -> tuple[list[str], list[list[str]]]:
    """Lo que la bandeja muestra de la métrica pendiente con ese motivo: textos y columnas del historial."""
    con = base.escritura(db)
    try:
        con.execute("UPDATE pendiente SET motivo = ?, grupo = 'g', version = 'v' WHERE tipo_dato = 'metrica'",
                    (motivo,))
        con.commit()
    finally:
        con.close()
    st.cache_data.clear()
    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from paginas import bandeja_hitl\n"
        f"bandeja_hitl.render({str(db)!r})\n"
    )
    at = AppTest.from_string(codigo, default_timeout=20)
    at.run()
    at.selectbox(key="hd_tipo").set_value("metrica").run()
    at.checkbox(key="hd_sr").uncheck().run()  # el dato ya tiene una decisión: se ve con su historial
    assert not at.exception
    return [e.value for e in (*at.markdown, *at.caption)], [list(df.value.columns) for df in at.dataframe]


def test_criterio_4_auditado_y_en_calibracion_se_ven_igual(repo, monkeypatch):
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    con = base.escritura(db)
    try:
        con.execute(
            "INSERT INTO decision (doc_id, clave, decision, revisor, revisado_en, motivo, grupo, version) "
            "SELECT doc_id, clave, 'confirmar', 'ana', '2026-12-01T10:00:00', 'auditoria_azar', 'g', 'v' "
            "FROM pendiente WHERE tipo_dato = 'metrica'")
        con.commit()
    finally:
        con.close()

    auditado = _bandeja_del_dato(db, "auditoria_azar")
    assert auditado == _bandeja_del_dato(db, "candidato_en_calibracion")
    [columnas] = auditado[1]
    assert "accion" in columnas and not {"motivo", "grupo", "version"} & set(columnas)


def test_criterio_4_bandeja_reauditoria_es_a_ciegas(repo, monkeypatch):
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    (repo / "config/sistema/autonomia.yaml").write_text("tasa_reauditoria: 1.0\n", encoding="utf-8")
    con = base.escritura(db)
    try:
        con.execute("UPDATE pendiente SET motivo = 'candidato_en_calibracion' WHERE tipo_dato = 'metrica'")
        con.commit()
        fila = con.execute("SELECT doc_id, clave FROM pendiente WHERE tipo_dato = 'metrica'").fetchone()
        registrar_revision(con, SolicitudRevision(
            doc_id=fila["doc_id"], clave=fila["clave"], tipo_dato="metrica",
            accion="corregir", revisor="ana_r1", correccion=CorreccionMetrica(valor=Decimal("999")),
        ))
    finally:
        con.close()

    st.cache_data.clear()
    codigo = (
        "import sys\n"
        "import streamlit as st\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from paginas import bandeja_hitl\n"
        f"bandeja_hitl.render({str(db)!r})\n"
    )
    at = AppTest.from_string(codigo, default_timeout=20)
    at.session_state["revisor"] = "ana_r1"
    at.run()
    assert not at.exception
    tab_ra = next(t for t in at.tabs if t.label == "Re-auditoría a ciegas")
    assert not any(c.label == "Solo sin resolver" for c in tab_ra.checkbox)
    assert not tab_ra.dataframe
    assert not any("Historial" in e.label for e in tab_ra.expander)
    inputs_ra = [
        t for t in tab_ra.text_input
        if t.key and t.key.startswith("frm_ra_") and t.key.endswith("_v")
    ]
    assert inputs_ra and inputs_ra[0].value == "100"
    assert not any("999" in (t.value or "") for t in tab_ra.text_input)
    textos_ra = "\n".join(e.value for e in (*tab_ra.markdown, *tab_ra.caption, *tab_ra.warning))
    assert "ana_r1" not in textos_ra
    assert any("mismo nombre de revisor" in w.value for w in tab_ra.warning)

    # Con otro revisor no aparece el aviso, y confirmar en ronda 2 desde la pestaña no cambia lo vigente.
    at.session_state["revisor"] = "bruno"
    at.run()
    tab_ra = next(t for t in at.tabs if t.label == "Re-auditoría a ciegas")
    assert not tab_ra.warning
    btn_ok = next(b for b in tab_ra.button if b.key and b.key.startswith("frm_ra_") and b.key.endswith("_ok"))
    btn_ok.click().run()
    assert not at.exception

    with base.lectura(db) as lec:
        val_vigente = lec.execute("SELECT valor FROM v_hecho_vigente WHERE concepto = 'ventas'").fetchone()[0]
        rondas = [r[0] for r in lec.execute("SELECT ronda FROM decision ORDER BY id")]
    assert val_vigente == "999"
    assert rondas == [1, 2]

