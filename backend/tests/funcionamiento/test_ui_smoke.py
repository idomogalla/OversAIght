"""Smoke tests de la aplicación Streamlit (`frontend/app.py`) y sus 4 vistas con AppTest."""
import json
import shutil
from contextlib import closing
from pathlib import Path

import pytest
from base_falsa import OTRO_CUIT, doc_id, evidencia, fila_catalogo, sembrar

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = streamlit_testing.AppTest
st = pytest.importorskip("streamlit")


from oversaight import base, ratios, rutas  # noqa: E402
from oversaight.base import escribir  # noqa: E402
from oversaight.documento import Documento, Item  # noqa: E402
from oversaight.revision import SolicitudRevision, ficha_emisor, registrar_revision  # noqa: E402
from oversaight.schema import (  # noqa: E402
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)

APP = Path(__file__).resolve().parents[3] / "frontend/app.py"
FRONTEND = Path(__file__).resolve().parents[3] / "frontend"
CONFIG_SECCIONES = rutas.config_secciones()
CUIT = "30500000003"


def _crear_base_demo(carpeta: Path, confianza: dict | None = None, *, ventas_en_conflicto=False,
                     fecha_catalogo: str | None = "2024-03-15") -> Path:
    db = carpeta / "demo.sqlite"
    doc_id = f"{CUIT}-EMISOR-FIX-20240315"
    otro = f"{OTRO_CUIT}-EMISOR-FIX-20240320"
    filas = [fila_catalogo(doc_id, cuit=CUIT, fecha=fecha_catalogo)]
    if ventas_en_conflicto:
        filas.append(fila_catalogo(otro, cuit=OTRO_CUIT))
    sembrar(*filas, ruta=db)
    (carpeta / "config/sistema").mkdir(parents=True)
    shutil.copy(CONFIG_SECCIONES, carpeta / "config/sistema/secciones.yaml")
    con = base.escritura(db)
    base.migrar(con)
    ev = [Evidence(page=1, quote="Ventas 100", bloque_ref="#/texts/1")]
    m_pend = MetricObservation(
        metric="ventas", label_original="Ventas", value_raw="100", kind="currency",
        currency="ARS", scale=None, period_raw="2023", currency_basis="moneda homogénea",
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
    metricas = [m_pend, m_ratio]
    if ventas_en_conflicto:
        metricas.append(MetricObservation.model_validate(m_pend.model_dump() | {
            "value_raw": "120", "value": None, "evidence": [
                Evidence(page=2, quote="Ventas 120", bloque_ref="#/texts/2")]}))
    ext = ReportExtraction(
        report=ReportInfo(
            issuer_name="Emisor Demo SA", agency="FIX SCR", report_date="2024-03-15", evidence=ev,
        ),
        ratings=[n_ok, n_sin_inst], metrics=metricas,
    )
    doc = Documento(
        "0" * 64, "c0nf1g", (),
        (Item("Fundamentos", "section_header", 1, "#/texts/0", None, "body", 0),
         Item("Ventas 100 millones en 2023. Sólida liquidez del emisor.",
              "text", 1, "#/texts/1", None, "body", 1),
         Item("Ventas 120 proyectadas.", "text", 2, "#/texts/2", None, "body", 2)),
        (),
    )
    escribir.guardar(con, "run-demo", doc_id, escribir.Paquete(ext, doc, confianza))
    if ventas_en_conflicto:
        escribir.guardar(con, "run-otro", otro, escribir.Paquete(ext.model_copy(update={"metrics": []}), doc))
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


@pytest.mark.parametrize("servidor", [False, True])
def test_selector_y_ruta_libre_segun_entorno(repo, monkeypatch, servidor):
    db = _crear_base_demo(repo, ventas_en_conflicto=True)
    pruebas = repo / "testing.sqlite"
    oculto = doc_id("2024-03-20", OTRO_CUIT)
    with closing(base.escritura(db)) as con:
        con.execute("UPDATE catalogo SET split = 'holdout' WHERE doc_id = ?", (oculto,))
    base.copiar(pruebas, db)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    monkeypatch.setenv("OVERSAIGHT_BASE_PRUEBAS", str(pruebas))
    if servidor:
        monkeypatch.setenv("OVERSAIGHT_ENTORNO", "produccion")
    produccion = AppTest.from_file(str(APP), default_timeout=20).run()
    sesion = AppTest.from_file(str(APP), default_timeout=20).run()
    assert any(str(db) in aviso.value for aviso in produccion.main.success)
    # Solo el servidor muestra el holdout en Producción: en la PC esa pestaña es una base local.
    assert (oculto in produccion.selectbox(key="res_doc_jump").options) == servidor
    sesion.text_input(key="revisor").set_value("ana").run()
    sesion.selectbox(key="res_doc_jump").select(sesion.selectbox(key="res_doc_jump").options[-1]).run()
    next(b for b in sesion.button if b.label == "Abrir en Bandeja HITL").click().run()
    entornos = [p.label for p in sesion.main.tabs if p.label in ("Producción", "Testing", "Local")]
    assert entornos == (["Producción", "Testing"] if servidor else ["Producción", "Testing", "Local"])
    sesion.session_state["selector_base"] = "Testing"
    sesion.run()
    assert not sesion.exception and "hitl_informe_abierto" not in sesion.session_state
    assert sesion.text_input(key="revisor").value == "ana"
    assert any(str(pruebas) in aviso.value for aviso in sesion.main.warning)
    assert not any(oculto in e.value for e in sesion.markdown)
    sesion.segmented_control(key="panel_revision").select("Datos en revisión").run()
    next(b for b in sesion.button if b.label == "Confirmar").click().run()
    assert not sesion.exception
    revisiones = "SELECT count(*) FROM metrica WHERE autor = 'ana'"
    for archivo, cantidad in ((pruebas, 1), (db, 0)):
        with closing(base.lectura(archivo)) as con:
            assert con.execute(revisiones).fetchone()[0] == cantidad
    sesion.button(key="regenerar_testing").click().run()
    assert not sesion.exception
    assert any("Testing regenerada" in aviso.value for aviso in sesion.sidebar.success)
    with closing(base.lectura(pruebas)) as con:
        assert con.execute(revisiones).fetchone()[0] == 0
    assert (oculto in produccion.run().selectbox(key="res_doc_jump").options) == servidor
    if not servidor:
        assert "Local" in [p.label for p in produccion.main.tabs]
        produccion.session_state["selector_base"] = "Local"
        produccion.run()
        assert produccion.text_input(key="base_ruta_input").value == ""
        produccion.text_input(key="base_ruta_input").set_value(str(db)).run()
        assert any(str(db) in aviso.value for aviso in produccion.main.info)
        assert oculto not in produccion.selectbox(key="res_doc_jump").options
        inicial = rutas.respaldos() / "oversaight-inicial.sqlite"
        inicial.parent.mkdir(parents=True)
        base.copiar(inicial, db)
        produccion.text_input(key="base_ruta_input").set_value(str(inicial)).run()
        assert any("abrí una copia" in aviso.value for aviso in produccion.error)
        assert not produccion.get("download_button")
    assert any(w.key == "base_ruta_input" for w in produccion.sidebar.text_input) == (not servidor)


@pytest.mark.parametrize(("problema", "mensaje"), [
    ("migracion", "no se aplica"), ("bloqueo", "bloqueada"),
    ("json", "despliegue.json"), ("campos", "despliegue.json"),
])
def test_d07g_barra_lateral_explica_el_error(repo, monkeypatch, problema, mensaje):
    db = _crear_base_demo(repo) if problema in ("json", "campos") else repo / "prueba.sqlite"
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    st.cache_data.clear()
    with closing(base.escritura(db)) as conexion:
        if problema == "migracion":
            base.migrar(conexion, hasta=15)
            doc = doc_id("2024-03-15")
            escribir.alta_catalogo(conexion, fila_catalogo(doc, cuit=CUIT))
            base.migrar(conexion, hasta=16)
            conexion.execute("INSERT INTO decision (doc_id, clave, decision, revisor, revisado_en) "
                             "VALUES (?, 'ventas', 'confirmar', 'ana', '2024-04-01')", (doc,))
        elif problema == "bloqueo":
            conexion.execute("PRAGMA journal_mode = DELETE")
            conexion.execute("BEGIN EXCLUSIVE")
        else:
            rutas.despliegue().parent.mkdir(parents=True)
            rutas.despliegue().write_text("{" if problema == "json" else "{}", encoding="utf-8")
        at = AppTest.from_file(str(APP), default_timeout=20).run()
        assert not at.exception
        assert any(mensaje in e.value for e in at.sidebar.error)
        if problema in ("json", "campos"):
            assert at.selectbox(key="res_doc_jump").options


def _abrir_ficha():
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    next(b for b in at.button if b.label == "Ver Ficha de Emisor").click().run()
    assert not at.exception
    return at


@pytest.mark.parametrize("bloqueada", ["elegida", "descarga"])
def test_d07g_bloqueo_despues_de_abrir_la_pagina(repo, monkeypatch, bloqueada):
    descarga = _crear_base_demo(repo)
    elegida = repo / "elegida.sqlite"
    base.copiar(elegida, descarga)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(descarga))
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    at.text_input(key="base_ruta_input").set_value(str(elegida)).run()
    assert at.selectbox(key="res_doc_jump").options
    with closing(base.escritura(elegida if bloqueada == "elegida" else descarga)) as conexion:
        conexion.execute("PRAGMA journal_mode = DELETE")
        conexion.execute("BEGIN EXCLUSIVE")
        next(s for s in at.selectbox if s.label == "Estado").select("aprobado").run()
        assert not at.exception
        assert any("bloqueada" in aviso.value for aviso in at.sidebar.error) == (bloqueada == "elegida")
        if bloqueada == "descarga":
            assert at.selectbox(key="res_doc_jump").options
    at.run()
    assert not at.exception and not at.sidebar.error
    assert at.selectbox(key="res_doc_jump").options


@pytest.mark.parametrize(("tipo", "primera", "boton", "segunda"), [
    ("factor", "no_esta", "Confirmar", "confirmar"),
    ("metrica", "confirmar", "Guardar corrección", "corregir"),
    ("nota", "confirmar", "No está", "no_esta"),
])
def test_d07g_revisar_de_nuevo_desde_la_historia(conexion, tipo, primera, boton, segunda):
    fecha = "2024-03-15"
    doc = doc_id(fecha)
    ev = evidencia(1, "Buena liquidez.", "#/texts/1")
    factor = QualitativeFactor(kind="rating_driver", category="endeudamiento_liquidez", polarity="positive",
                               statement="Buena liquidez.", evidence=ev)
    reporte = ReportInfo(issuer_name="Emisor", agency="FIX SCR", report_date=fecha, evidence=ev)
    nota = RatingObservation(instrument="Emisor", rating="A(arg)", action="affirmed", evidence=ev)
    metrica = MetricObservation(metric="ventas", label_original="Ventas", value_raw="100", kind="currency",
                                currency="ARS", scale="millones", evidence=ev)
    ext = ReportExtraction(report=reporte, factors=[factor], ratings=[nota], metrics=[metrica])
    escribir.guardar(conexion, "r1", doc, escribir.Paquete(ext, Documento("0" * 64, "config", (), (), ())))
    elegido = next(d for d in ficha_emisor(conexion, CUIT)["datos_historia"] if d["tipo_dato"] == tipo)
    uuid = elegido["dato_id"]
    registrar_revision(conexion, SolicitudRevision(doc_id=doc, tipo_dato=tipo, dato_id=uuid,
                                                  accion=primera, revisor="ana"))
    at = _abrir_ficha()
    at.text_input(key="revisor").set_value("ana").run()
    selector = at.selectbox(key="fe_hist")
    selector.select_index(next(i for i, op in enumerate(selector.options) if uuid in op)).run()
    next(b for b in at.button if b.label == "Revisar de nuevo").click().run()
    if tipo == "metrica":
        next(w for w in at.text_input if w.label == "Valor (convención AR)").set_value("110")
    next(b for b in at.button if b.label == boton).click().run()
    assert not at.exception
    historia = next(df.value for df in at.dataframe if "etapa" in df.value)
    revisiones = historia[historia["etapa"] == "revision"]
    assert list(revisiones["decision"]) == [primera, segunda]
    columna = {"factor": "factor_id", "metrica": "metrica_id", "nota": "calificacion_id"}[tipo]
    assert set(revisiones[columna]) == {uuid}
    if tipo == "factor":
        assert set(revisiones["enunciado"]) == {"Buena liquidez."}
    if tipo == "metrica":
        assert list(revisiones["valor_literal"]) == ["100", "110"]


def test_d07g_avisos_del_periodo_en_ficha_y_cada_operando(conexion):
    fecha = "2024-03-15"
    doc = doc_id(fecha)
    reporte = ReportInfo(issuer_name="Emisor", agency="FIX SCR", report_date=fecha, evidence=evidencia())
    metricas = [
        MetricObservation(metric=concepto, label_original=concepto, value_raw=valor, kind="currency",
                          currency="ARS", scale="millones", period_raw="2023", period_end=cierre,
                          period_months=12, period_type="fiscal_year", metodo_extraccion="regla",
                          revision=Revision(estado="pendiente", senales=["periodo_ambiguo"]),
                          evidence=[Evidence(page=1, quote=f"{concepto} {valor}", row=concepto,
                                             column="2023", bloque_ref="#/tables/0")])
        for concepto, valor, cierre in (("ventas", "100", "2023-06"), ("ebitda", "30", "2023-12"))
    ]
    ext = ratios.agregar_derivados(ReportExtraction(report=reporte, metrics=metricas))
    escribir.guardar(conexion, "r1", doc, escribir.Paquete(ext, Documento("0" * 64, "config", (), (), ())))
    ficha = _abrir_ficha()
    aviso = next(e.value for e in ficha.warning if "margen_ebitda" in e.value)
    assert "ventas (12 meses a jun-2023" in aviso and "ebitda (12 meses a dic-2023" in aviso
    at = _bandeja(rutas.base()).run()
    at.session_state["revisor"] = "ana"
    at.segmented_control(key="panel_revision").select("Datos en revisión").run()
    for concepto in ("ebitda", "ventas"):
        sel = next(s for s in at.selectbox if s.label == "Seleccionar dato")
        sel.select_index(next(i for i, op in enumerate(sel.options) if f" · {concepto} " in op)).run()
        [en_bandeja] = [e.value for e in at.warning if "margen_ebitda" in e.value]
        assert aviso == f"{doc} · {en_bandeja}"
    next(w for w in at.text_input if w.label == "Cierre (YYYY-MM)").set_value("2023-12")
    next(b for b in at.button if b.label == "Guardar corrección").click().run()
    assert any("Revisión guardada" in e.value for e in at.success)
    ficha.run()
    assert not ficha.exception and not any("margen_ebitda" in e.value for e in ficha.warning)
    at.button(key="hd_continuar").click().run()
    assert not at.exception and not any("margen_ebitda" in e.value for e in at.warning)


def test_barra_lateral_sin_registro_dice_local_sin_despliegue(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(_crear_base_demo(repo)))
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    assert "Local, sin despliegue" in _barra(at)["caption"]


@pytest.mark.parametrize("estado", ["desplegado", "anterior", "fallido"])
def test_barra_lateral_muestra_el_commit_y_la_version_de_la_base(repo, monkeypatch, estado):
    """Criterio 5 de D0o: commit y versión de la base, también con un registro del formato anterior."""
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    dia = "2026-11-29T{}-03:00"
    registro = {"rama": "main", "commit": "abc1234" + "f" * 33, "titulo": "fix(perfiles): escala de FIX",
                "fecha_commit": dia.format("12:10:00"), "desplegado_en": dia.format("12:14:03")}
    if estado == "anterior":
        registro |= {"commit_base": "abc1234" + "f" * 33,
                     "reextraccion": {"estado": "en_curso", "inicio": dia.format("12:14:30"), "fin": None}}
    else:
        registro |= {"estado": estado, "paso": "web" if estado == "fallido" else None}
    rutas.despliegue().parent.mkdir(parents=True)
    rutas.despliegue().write_text(json.dumps(registro), encoding="utf-8")
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    barra = _barra(at)
    assert "main · `abc1234` · fix(perfiles): escala de FIX" in barra["markdown"]
    fecha = "(29/11/2026 12:14)"
    if estado == "fallido":
        assert any("Despliegue fallido" in c and fecha in c and "quedó migrada" in c for c in barra["error"])
        next(b for b in at.sidebar.button if b.label == "Reintentar despliegue").click().run()
        assert rutas.despliegue().with_name("despliegue.reintentar").is_file()
        assert any("Reintento pedido" in c for c in _barra(at)["info"])
    else:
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
    secciones = at.segmented_control(key="panel_revision")
    assert secciones.options == ["Informes pendientes", "Datos en revisión"]
    secciones.select("Datos en revisión").run()
    at.selectbox(key="hd_tipo").set_value("metrica").run()  # la nota, sin puntaje, va primero en la cola
    assert not at.exception
    textos = "\n".join(m.value for m in at.markdown)
    assert "Señales de confianza:" in textos and "**Motivo:** `duda_router`" in textos
    assert "✔" in textos and "✘" in textos
    assert "No se cierra solo:" in textos
    assert "0.8765" not in textos and "0,88" not in textos


def test_criterio_5_revisar_un_dato_en_la_bandeja_y_ver_su_historia_en_la_ficha(repo, monkeypatch):
    """La persona resuelve la cabecera, distingue dos lecturas y ve qué pasó con cada UUID en la ficha."""
    db = _crear_base_demo(repo, ventas_en_conflicto=True, fecha_catalogo=None)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    at = AppTest.from_file(str(APP), default_timeout=20).run()
    doc_id = f"{CUIT}-EMISOR-FIX-20240315"
    monkeypatch.setattr("paginas.resumen.TAM_PAGINA", 1)
    next(s for s in at.selectbox if s.label == "Estado").select("pendiente").run()
    assert at.selectbox(key="res_doc_jump").value != doc_id
    at.button(key="res_next").click().run()
    assert at.selectbox(key="res_doc_jump").value == doc_id
    next(b for b in at.button if b.label == "Abrir en Bandeja HITL").click().run()
    at.text_input(key="revisor").set_value("ana").run()
    ficha = AppTest.from_file(str(APP), default_timeout=20).run()
    ficha.button(key="res_next").click().run()
    next(b for b in ficha.button if b.label == "Ver Ficha de Emisor").click().run()
    assert not ficha.exception

    with closing(base.lectura(db)) as lectora:
        ids = dict(lectora.execute("SELECT valor_literal, metrica_id FROM v_metrica_vigente "
                                   "WHERE concepto = 'ventas'"))
    at.segmented_control(key="panel_revision").select("Datos en revisión").run()
    acciones = [b for b in at.button if b.key and b.key.startswith("frm_")]
    assert len(acciones) == 3 and all(b.disabled for b in acciones)
    at.segmented_control(key="panel_revision").select("Informes pendientes").run()
    fecha = next(w for w in at.text_input if w.label.startswith("Fecha de publicación"))
    assert doc_id in fecha.key
    fecha.set_value("2024-03-15")
    next(b for b in at.button if b.label == "Confirmar el catálogo").click().run()
    assert any("cambios en la cabecera" in e.value for e in at.warning)
    next(b for b in at.button if b.label == "Guardar y resolver el informe").click().run()
    ahora = 300
    monkeypatch.setattr("componentes.revision_dato.monotonic", lambda: ahora)
    at.segmented_control(key="panel_revision").select("Datos en revisión").run()
    at.selectbox(key="hd_tipo").set_value("metrica").run()
    selector = next(s for s in at.selectbox if s.label == "Seleccionar dato")
    assert len(selector.options) == len(set(selector.options)) == 2
    selector.select_index(next(i for i, opcion in enumerate(selector.options) if "120" in opcion)).run()
    ahora += 7
    at.button(key=f"frm_{ids['120']}_3_no").click().run()
    assert any(ids["120"] in t.value and doc_id in t.value for t in at.text)
    assert not any(b.label == "Confirmar" for b in at.button)
    at.button(key="hd_continuar").click().run()
    clave = f"frm_{ids['100']}_3"
    literal_nuevo = "68,12700658489622671616863292"
    assert not at.button(key=f"{clave}_ok").disabled
    at.text_input(key=f"{clave}_v").set_value("ilegible")
    at.button(key=f"{clave}_fix").click().run()
    assert any("Valor no legible" in e.value for e in at.error)
    at.text_input(key=f"{clave}_v").set_value(literal_nuevo)
    at.selectbox(key=f"frm_{ids['100']}_3_esc").set_value("millones")
    at.text_input(key=f"frm_{ids['100']}_3_base").set_value("")
    at.text_input(key=f"frm_{ids['100']}_3_ecita").set_value("Ventas 100 millones en 2023.")
    at.button(key=f"{clave}_ok").click().run()  # el clic y la edición pueden llegar en el mismo rerun
    assert any("Guardar corrección" in e.value for e in at.warning)
    at.button(key=f"frm_{ids['100']}_3_fix").click().run()
    assert not at.exception and not at.error
    at.run()
    comprobante = "\n".join(t.value for t in at.text)
    assert ids["100"] in comprobante and literal_nuevo in comprobante
    assert not any(b.label == "Confirmar" for b in at.button)

    ficha.run()
    for literal, decision in (("120", "no_esta"), ("100", "corregir")):
        selector = ficha.selectbox(key="fe_hist")
        posicion = next(i for i, opcion in enumerate(selector.options) if ids[literal] in opcion)
        selector.select_index(posicion).run()
        [historia] = [df.value for df in ficha.dataframe if "etapa" in df.value.columns]
        assert list(historia["etapa"]) == ["reglas", "ruteo", "ruteo", "revision"]
        ultima = historia.iloc[-1]
        assert (ultima["decision"], ultima["autor"]) == (decision, "ana")
        assert ultima["valor_literal"] == (literal_nuevo if decision == "corregir" else literal)
        assert ultima["creado_en"]
        if decision == "no_esta":
            assert ultima["duracion_seg"] == 7
        if decision == "corregir":
            assert ultima["valor"] == literal_nuevo.replace(",", ".")
            assert (ultima["escala"], ultima["cita"]) == ("millones", "Ventas 100 millones en 2023.")
            assert historia.iloc[-2]["base_monetaria"] == "moneda homogénea"
            assert ultima.isna()["base_monetaria"]
    with closing(base.lectura(db)) as lectora:
        estados = dict(lectora.execute(
            "SELECT metrica_id, estado FROM v_metrica_vigente WHERE concepto = 'ventas'"))
    assert estados == {ids["100"]: "revisado", ids["120"]: "descartado"}
    at.segmented_control(key="panel_revision").select("Informes pendientes").run()
    at.button(key="hi_continuar").click().run()
    cuit = next(w for w in at.text_input if w.label == "CUIT (11 dígitos)")
    assert doc_id not in cuit.key  # vuelve a la cola, no al informe ya resuelto
    at.session_state["hitl_informe_abierto"] = doc_id  # como al abrirlo desde el Resumen
    at.run()
    cuit = next(w for w in at.text_input if w.label == "CUIT (11 dígitos)")
    fecha = next(w for w in at.text_input if w.label.startswith("Fecha de publicación"))
    assert doc_id in cuit.key and cuit.value == CUIT and cuit.disabled and fecha.disabled
