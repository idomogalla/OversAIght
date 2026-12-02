"""La web (`frontend/app.py`) con AppTest: la barra lateral, los formularios, la bandeja como lista de tareas
y Emisores (criterios 1, 2, 5 y 6 de D06b)."""
import json
import re
import shutil
from contextlib import closing
from pathlib import Path

import pytest
from base_falsa import fila_catalogo, sembrar
from documentos_falsos import pdf_vacio

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = streamlit_testing.AppTest
st = pytest.importorskip("streamlit")


from oversaight import base, rutas  # noqa: E402
from oversaight.base import escribir  # noqa: E402
from oversaight.documento import Documento, Item  # noqa: E402
from oversaight.revision import SolicitudRevision, registrar_revision  # noqa: E402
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


def _crear_base_demo(carpeta: Path, confianza: dict | None = None, duplicado: bool = False) -> Path:
    """Con `duplicado`, el EBITDA 2023 leído dos veces con otro valor, separado por otras métricas."""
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
    lecturas = [MetricObservation(
        metric="ebitda", label_original="EBITDA", value_raw=valor, kind="currency", currency="ARS",
        scale="millones", period_raw="2023", period_end="2023-12", period_months=12,
        period_type="fiscal_year", metodo_extraccion="regla",
        evidence=[Evidence(page=pagina, quote=f"EBITDA {valor}", bloque_ref="#/texts/0")])
        for valor, pagina in (("300", 1), ("3.000", 2))] if duplicado else []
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
        ratings=[n_ok, n_sin_inst], metrics=[*lecturas[:1], m_pend, m_ratio, *lecturas[1:]],
    )
    doc = Documento(
        "0" * 64, "c0nf1g", (),
        (Item("Fundamentos", "section_header", 1, "#/texts/0", None, "body", 0),
         Item("Sólida liquidez del emisor.", "text", 1, "#/texts/1", None, "body", 1)),
        (),
    )
    escribir.guardar(con, "run-demo", doc_id, escribir.Paquete(ext, doc, confianza))
    con.close()
    pdf = rutas.carpeta_pdf() / f"{doc_id}.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(pdf_vacio(doc_id))
    return db


def test_app_muestra_aviso_limpio_si_falta_sqlite(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(repo / "no_existe.sqlite"))
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception
    assert "cargar --catalogo" in " ".join(aviso.value for aviso in at.warning)
    assert not (repo / "no_existe.sqlite").exists()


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


def _html(lugar) -> str:
    """Lo que dibujan las tarjetas propias (`st.html`) de la página o de la barra lateral."""
    return "\n".join(e.proto.body for e in lugar.get("html"))


def test_estado_sin_registro_dice_local_sin_despliegue(repo, monkeypatch):
    at = _pagina(_crear_base_demo(repo), "sistema")
    at.run()
    assert not at.exception
    assert "Local, sin despliegue" in _html(at)


@pytest.mark.parametrize("anterior", [False, True], ids=["formato_nuevo", "formato_anterior"])
def test_estado_muestra_el_commit_y_la_version_de_la_base(repo, monkeypatch, anterior):
    """Criterio 5 de D0o (ahora en la página Estado): commit y versión de la base, también con un registro del
    formato anterior."""
    db = _crear_base_demo(repo)
    dia = "2026-11-29T{}-03:00"
    registro = {"rama": "main", "commit": "abc1234" + "f" * 33, "titulo": "fix(perfiles): escala de FIX",
                "fecha_commit": dia.format("12:10:00"), "desplegado_en": dia.format("12:14:03")}
    if anterior:
        registro |= {"commit_base": "abc1234" + "f" * 33,
                     "reextraccion": {"estado": "en_curso", "inicio": dia.format("12:14:30"), "fin": None}}
    rutas.despliegue().parent.mkdir(parents=True)
    rutas.despliegue().write_text(json.dumps(registro), encoding="utf-8")
    at = _pagina(db, "sistema")
    at.run()
    assert not at.exception
    pagina = _html(at)
    assert re.search(r"main · <code>abc1234</code> · fix\(perfiles\): escala de FIX · Desplegado hace .+ "
                     r"\(29/11/2026 12:14\)", pagina)
    with closing(base.lectura(db)) as conexion:
        assert f"versión {base.version(conexion)}" in pagina
    assert "reextra" not in pagina


@pytest.mark.parametrize(("cierre", "tono", "texto"), [
    ({"estado": "completa"}, "aviso", "Completa, 1 con error"),
    ({"estado": "cortada", "motivo": "Ctrl+C"}, "error", "Cortada (Ctrl+C)"),
    (None, "aviso", "Sin cerrar, último evento 10:15"),
    ("anterior", "gris", "Terminada, sin registro de cierre"),  # sin el evento, pero con `resumen.json`
])
def test_d0n_las_novedades_muestran_como_termino_la_corrida(repo, monkeypatch, cierre, tono, texto):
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
    at.session_state["revisor"] = "ana"
    at.run()
    assert not at.exception
    novedades = _html(at.sidebar)
    assert re.search(f'ov-aviso {tono}".+{re.escape(texto)}.+extraccion 02/12 10:14 · 2/2 informe\\(s\\)',
                     novedades), novedades


def test_criterio_7_al_entrar_se_pide_quien_revisa_y_la_barra_muestra_su_perfil(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(_crear_base_demo(repo)))
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=15)
    at.run()
    assert not at.exception and not at.expander  # sin revisor, ninguna página
    at.text_input[0].set_value("sofia")
    at.button[0].click().run()
    assert not at.exception
    assert ">sofia<" in _html(at.sidebar)
    assert any(e.label.startswith("Emisor Demo SA") for e in at.expander)  # la bandeja
    ventas = _id(Path(rutas.base()), _VENTAS)
    _abrir(at, ventas).button(key=f"ok_{ventas}").click().run()
    assert "1 revisada(s) en esta sesión" in _html(at.sidebar)  # su actividad


def _pagina(db: Path, modulo: str, revisor: str | None = "ana"):
    """Una página de la web sola, sobre la base `db`."""
    st.cache_data.clear()
    codigo = (
        "import sys\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        f"from paginas import {modulo}\n"
        f"{modulo}.render({str(db)!r})\n"
    )
    at = AppTest.from_string(codigo, default_timeout=20)
    if revisor:
        at.session_state["revisor"] = revisor
    return at


def _id(db: Path, consulta: str) -> str:
    with closing(base.lectura(db)) as lectora:
        return lectora.execute(consulta).fetchone()[0]


_VENTAS = "SELECT metrica_id FROM v_metrica_vigente WHERE concepto = 'ventas'"


def _abrir(at, dato_id: str):
    """Despliega la fila del dato (la flechita) y vuelve a dibujar."""
    at.session_state[f"fila_{dato_id}"] = True
    return at.run()


def test_criterio_1_cada_dato_es_una_fila_y_desplegada_muestra_sus_campos_y_el_recorte(repo, monkeypatch):
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    at = _pagina(db, "bandeja_hitl")
    at.run()
    assert not at.exception
    filas = [e.label for e in at.expander]
    assert any(f.startswith("Emisor Demo SA · Ventas · 100 · 2023 · ") and "Falta la escala" in f
               for f in filas)
    assert not at.get("image")  # plegadas: ni campos ni recorte

    ventas = _id(db, _VENTAS)
    _abrir(at, ventas)
    assert not at.exception
    assert at.text_input(key=f"frm_{ventas}_v").value == "100"
    assert at.selectbox(key=f"frm_{ventas}_esc").value == "—"
    assert len(at.get("image")) == 1
    assert at.button(key=f"ok_{ventas}").label == "✓ Confirmar"

    # cuántos esperan por motivo, en barras; tocar uno filtra la lista
    assert re.search(r'ov-barra" style="width: 100\.0%".+ov-cuenta">1<', _html(at), re.S)
    assert any("X(arg)" in e.label for e in at.expander)  # sin filtro, también la nota
    [escala] = [b for b in at.button if b.label == "Falta la escala"]
    escala.click().run()
    filas = [e.label for e in at.expander]
    assert any(" · Ventas · " in f for f in filas) and not any("X(arg)" in f for f in filas)  # sin la nota
    [ventas_fila] = [f for f in filas if " · Ventas · " in f]  # su primer badge es el de la barra elegida
    assert ventas_fila.split(" · ")[-1].startswith(":orange-badge[Falta la escala]")


@pytest.mark.parametrize(("accion", "boton", "cambio"), [
    ("confirmar", "ok", None),
    ("corregir", "ok", ("esc", "millones")),
    ("no_esta", "no", None),
])
def test_criterio_2_el_tilde_confirma_o_corrige_y_la_cruz_dice_que_no_esta(repo, monkeypatch, accion, boton,
                                                                           cambio):
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    ventas = _id(db, _VENTAS)
    at = _abrir(_pagina(db, "bandeja_hitl"), ventas)
    if cambio:
        at.selectbox(key=f"frm_{ventas}_{cambio[0]}").set_value(cambio[1]).run()
        assert at.button(key=f"ok_{ventas}").label == "✓ Guardar corrección"
    at.button(key=f"{boton}_{ventas}").click().run()

    assert not at.exception
    assert [t.value for t in at.toast] == [f"Guardado: {accion}"]
    assert not any(e.label.startswith("Emisor Demo SA · Ventas") for e in at.expander)
    with closing(base.lectura(db)) as lectora:
        vigente = dict(lectora.execute("SELECT * FROM v_metrica_vigente WHERE metrica_id = ?",
                                       (ventas,)).fetchone())
        anterior = dict(lectora.execute("SELECT * FROM metrica WHERE metrica_id = ? AND version = ?",
                                        (ventas, vigente["version"] - 1)).fetchone())
    assert (vigente["etapa"], vigente["decision"], vigente["autor"]) == ("revision", accion, "ana")
    distintos = {c for c in anterior if c in vigente and anterior[c] != vigente[c]}
    esperados = {"version", "etapa", "decision", "autor", "creado_en", "duracion_seg", "ejecucion_id",
                 "ruteo", "motivo"}
    if accion == "corregir":
        assert vigente["escala"] == "millones"
        esperados |= {"escala", "metodo_extraccion"}  # solo lo cambiado, y que lo corrigió una persona
    assert distintos <= esperados and "valor" not in distintos


def test_criterio_2_con_un_campo_ilegible_el_tilde_no_guarda(repo, monkeypatch):
    """Un cambio que no se puede leer no es «sin cambios»: ✓ no confirma el valor anterior."""
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    ventas = _id(db, _VENTAS)
    at = _abrir(_pagina(db, "bandeja_hitl"), ventas)
    at.text_input(key=f"frm_{ventas}_v").set_value("1,2,3").run()
    boton = at.button(key=f"ok_{ventas}")
    assert (boton.label, boton.disabled) == ("✓ Guardar corrección", True)


def test_criterio_2_una_cifra_leida_dos_veces_es_una_fila_y_se_elige_la_lectura(repo, monkeypatch):
    """Un duplicado: una sola fila con los dos valores; desplegada, las lecturas son opciones y «✓ Guardar»
    confirma la elegida y marca la otra como «no está»."""
    db = _crear_base_demo(repo, duplicado=True)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    at = _pagina(db, "bandeja_hitl")
    at.run()
    [fila] = [e.label for e in at.expander if " · EBITDA · " in e.label]
    assert " · EBITDA · 300 / 3.000 · " in fila

    with closing(base.lectura(db)) as lectora:
        primera, correcta = (lectora.execute(
            "SELECT metrica_id FROM v_metrica_vigente WHERE valor_literal = ?", (v,)).fetchone()[0]
            for v in ("300", "3.000"))
    _abrir(at, primera)
    lecturas = at.radio(key=f"lect_{primera}")
    assert lecturas.options == ["300 · pág. 1", "3.000 · pág. 2", "Otro valor…"]
    lecturas.set_value(1).run()
    at.button(key=f"ok_{primera}").click().run()

    assert not at.exception
    assert not any(" · EBITDA · " in e.label for e in at.expander)
    with closing(base.lectura(db)) as lectora:
        decisiones = dict(lectora.execute(
            "SELECT metrica_id, decision FROM v_metrica_vigente WHERE concepto = 'ebitda'").fetchall())
    assert decisiones == {correcta: "confirmar", primera: "no_esta"}


def test_d03_criterio_9_la_fila_desplegada_muestra_las_senales_en_contra_sin_el_puntaje(repo, monkeypatch):
    confianza = {"metrics[0]": {"senales": ["periodo_en_encabezado", "numero_en_cita", "literal_ambiguo"],
                                "faltantes": ["escala_en_encabezado"], "cerrado_candidato": False,
                                "puntaje": 0.8765}}
    db = _crear_base_demo(repo, confianza)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    at = _abrir(_pagina(db, "bandeja_hitl"), _id(db, _VENTAS))
    assert not at.exception
    textos = "\n".join(m.value for m in at.markdown)
    assert ":orange-badge[literal ambiguo]" in textos and "período en encabezado" not in textos
    assert "0.8765" not in textos and "0,88" not in textos


def test_criterio_5_emisores_muestra_totales_ficha_historia_y_alertas(repo, monkeypatch):
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    ratio = _id(db, "SELECT metrica_id FROM v_metrica_vigente WHERE concepto = 'deuda_total_ebitda'")
    with closing(base.escritura(db)) as escritora:
        registrar_revision(escritora, SolicitudRevision(
            doc_id=f"{CUIT}-EMISOR-FIX-20240315", tipo_dato="metrica", dato_id=ratio, accion="confirmar",
            revisor="ana"))
    at = _pagina(db, "ficha_emisor", revisor=None)
    at.run()
    assert 'indigo">1 informes<' in _html(at) and 'aviso">2 en la bandeja<' in _html(at)
    at.button(key="em_ver_0").click().run()  # sin buscar: los últimos informes, cada uno con su ficha
    assert '"ov-nombre-emisor">Emisor Demo SA<' in _html(at)
    at.text_input(key="em_q").set_value("demo").run()
    at.button(key="em_sug_0").click().run()
    at.text_input(key="em_q").set_value("emisor demo").run()  # otra búsqueda después de elegir: sugerencias
    at.button(key="em_sug_0").click().run()

    assert not at.exception
    ficha = _html(at)  # el encabezado con el emisor y su nota vigente
    assert '"ov-nombre-emisor">Emisor Demo SA<' in ficha and '"ov-nota-valor">AA-(arg)<' in ficha
    historia = at.selectbox(key="fe_hist")
    [deuda] = [o for o in historia.options if "deuda_total_ebitda" in o]
    historia.set_value(deuda).run()
    pasos = re.findall(r'class="ov-paso"><div class="ov-titulo">(\w+)<', _html(at))
    assert pasos == ["reglas", "ruteo", "revision"]
    assert "upgraded · AA-(arg)" in " ".join(str(df.value.to_dict()) for df in at.dataframe)


def test_criterio_5_alertas_muestra_los_ultimos_cambios_de_nota(repo, monkeypatch):
    db = _crear_base_demo(repo)
    at = _pagina(db, "alertas")
    at.run()
    assert not at.exception
    pagina = _html(at)
    assert 'gris">0 alertas del monitoreo<' in pagina and 'ok">1 subas<' in pagina
    assert re.search(r'Emisor Demo SA<.+AA-\(arg\)<.+class="ov-sube"', pagina)  # la suba de la nota


def test_criterio_6_la_web_recorre_las_tres_paginas_y_confirma_desde_la_bandeja(repo, monkeypatch):
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=20)
    at.session_state["revisor"] = "ana"
    at.run()
    assert not at.exception
    ventas = _id(db, _VENTAS)
    _abrir(at, ventas)
    at.button(key=f"ok_{ventas}").click().run()
    assert not at.exception
    with closing(base.lectura(db)) as lectora:
        assert lectora.execute("SELECT etapa FROM v_metrica_vigente WHERE metrica_id = ?",
                               (ventas,)).fetchone()[0] == "revision"
    for modulo in ("en_vivo", "ficha_emisor", "alertas", "sistema"):
        pagina = _pagina(db, modulo)
        pagina.run()
        assert not pagina.exception, modulo
