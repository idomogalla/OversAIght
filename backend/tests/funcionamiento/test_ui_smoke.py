"""La web (`frontend/app.py`) con AppTest: la barra lateral, los formularios, la bandeja como lista de tareas
y Emisores (criterios 1, 2, 5 y 6 de D06b)."""
import json
import re
import shutil
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from base_falsa import doc_id, evidencia, fila_catalogo, sembrar
from cnv_falsa import SitioFalso, url
from documentos_falsos import pdf_vacio

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = streamlit_testing.AppTest
st = pytest.importorskip("streamlit")


from oversaight import base, descarga, ratios, registro, rutas  # noqa: E402
from oversaight.base import ejecuciones, escribir  # noqa: E402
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
CONFIG_ESCALAS = rutas.config_escalas()
CUIT = "30500000003"


def _crear_base_demo(carpeta: Path, confianza: dict | None = None, duplicado: bool = False,
                     fecha_catalogo: str | None = "2024-03-15") -> Path:
    """Con `duplicado`, el EBITDA 2023 leído dos veces con otro valor, separado por otras métricas; sin
    `fecha_catalogo`, el informe queda pendiente (su catálogo no tiene fecha)."""
    db = carpeta / "demo.sqlite"
    doc = doc_id("2024-03-15")
    sembrar(fila_catalogo(doc, cuit=CUIT, fecha=fecha_catalogo), ruta=db)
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
    documento = Documento(
        "0" * 64, "c0nf1g", (),
        (Item("Fundamentos", "section_header", 1, "#/texts/0", None, "body", 0),
         Item("Ventas 100 millones en 2023. Sólida liquidez del emisor.",
              "text", 1, "#/texts/1", None, "body", 1),
         Item("Ventas 120 proyectadas.", "text", 2, "#/texts/2", None, "body", 2)),
        (),
    )
    escribir.guardar(con, "run-demo", doc, escribir.Paquete(ext, documento, confianza))
    con.close()
    pdf = rutas.carpeta_pdf() / f"{doc}.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(pdf_vacio(doc))
    return db


def test_app_muestra_aviso_limpio_si_falta_sqlite(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(repo / "no_existe.sqlite"))
    at = _app()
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


@pytest.mark.parametrize("estado", ["desplegado", "anterior", "fallido"])
def test_estado_muestra_el_commit_y_la_version_de_la_base(repo, monkeypatch, estado):
    """Criterio 5 de D0o (ahora en la página Estado): commit y versión de la base, también con un registro del
    formato anterior; un deploy fallido dice por qué y se puede reintentar."""
    db = _crear_base_demo(repo)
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
    at = _pagina(db, "sistema")
    at.run()
    assert not at.exception
    pagina = _html(at)
    cuando = "Fallido</span> hace" if estado == "fallido" else "Desplegado hace"
    assert re.search(r"main · <code>abc1234</code> · fix\(perfiles\): escala de FIX · .*" + cuando
                     + r" .+\(29/11/2026 12:14\)", pagina)
    if estado == "fallido":
        assert any("quedó migrada" in e.value for e in at.error)
        next(b for b in at.button if b.label == "Reintentar el despliegue").click().run()
        assert rutas.despliegue().with_name("despliegue.reintentar").is_file()
        assert any("Reintento pedido" in e.value for e in at.info)
    with closing(base.lectura(db)) as conexion:
        assert f"versión {base.version(conexion)}" in pagina
    assert "reextra" not in pagina


@pytest.mark.parametrize(("problema", "mensaje"), [("migracion", "no se aplica"), ("bloqueo", "bloqueada")])
def test_d07g_al_abrir_la_base_la_web_explica_el_error(repo, monkeypatch, problema, mensaje):
    db = repo / "prueba.sqlite"
    with closing(base.escritura(db)) as conexion:
        if problema == "migracion":
            base.migrar(conexion, hasta=15)
            doc = doc_id("2024-03-15")
            escribir.alta_catalogo(conexion, fila_catalogo(doc, cuit=CUIT))
            base.migrar(conexion, hasta=16)
            conexion.execute("INSERT INTO decision (doc_id, clave, decision, revisor, revisado_en) "
                             "VALUES (?, 'ventas', 'confirmar', 'ana', '2024-04-01')", (doc,))
        else:
            conexion.execute("PRAGMA journal_mode = DELETE")
            conexion.execute("BEGIN EXCLUSIVE")
        at = _app(db)
        at.run()
        assert not at.exception
        assert any(mensaje in e.value for e in at.error)


@pytest.mark.parametrize("contenido", ["{", "{}"])
def test_d07g_estado_explica_un_despliegue_json_ilegible(repo, monkeypatch, contenido):
    db = _crear_base_demo(repo)
    rutas.despliegue().parent.mkdir(parents=True)
    rutas.despliegue().write_text(contenido, encoding="utf-8")
    at = _pagina(db, "sistema")
    at.run()
    assert not at.exception
    pagina = _html(at)
    assert "No se pudo leer despliegue.json" in pagina and "versión" in pagina


def test_d07g_bloqueo_despues_de_entrar(repo, monkeypatch):
    """Una escritura que bloquea la base con la web abierta se avisa, y al terminar la web sigue."""
    db = _crear_base_demo(repo)
    _ejecucion_terminada(repo)  # En vivo, la página de inicio, muestra sus datos con la fila de la bandeja
    at = _app(db)
    at.run()
    assert not at.exception and at.expander
    with closing(base.escritura(db)) as conexion:
        conexion.execute("PRAGMA journal_mode = DELETE")
        conexion.execute("BEGIN EXCLUSIVE")
        at.run()
        assert not at.exception
        assert any("bloqueada" in e.value for e in at.error)
    at.run()
    assert not at.exception and not at.error and at.expander


def test_regenerar_testing_sin_produccion_explica_el_error(repo, monkeypatch):
    pruebas = repo / "testing.sqlite"
    base.copiar(pruebas, _crear_base_demo(repo))
    monkeypatch.setenv("OVERSAIGHT_BASE", str(repo / "no_existe.sqlite"))
    monkeypatch.setenv("OVERSAIGHT_BASE_PRUEBAS", str(pruebas))
    at = _pagina(pruebas, "sistema", entorno="Testing")
    at.run()
    at.button(key="regenerar_testing").click().run()
    assert not at.exception
    assert any("Falta la base de producción" in e.value for e in at.error)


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
    at = _app()
    at.run()
    assert not at.exception
    novedades = _html(at.sidebar)
    assert re.search(f'ov-aviso {tono}".+{re.escape(texto)}.+extraccion 02/12 10:14 · 2/2 informe\\(s\\)',
                     novedades), novedades


def test_criterio_7_al_entrar_se_pide_quien_revisa_y_la_barra_muestra_su_perfil(repo, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_BASE", str(_crear_base_demo(repo)))
    _ejecucion_terminada(repo)
    at = _app(revisor=None)
    at.run()
    assert not at.exception and not at.expander  # sin revisor, ninguna página
    assert at.radio[0].options == ["Local"]  # sin Testing configurado, en la PC: el archivo local
    assert at.text_input(key="ingreso_archivo").value == str(rutas.base())
    at.text_input(key="ingreso_nombre").set_value("sofia").run()
    at.button(key="entrar").click().run()
    assert not at.exception
    assert ">sofia<" in _html(at.sidebar) and 'gris">Local<' in _html(at.sidebar)
    assert at.title[0].value == "En vivo"  # la página de inicio
    assert any(e.label.startswith(":gray[Emisor Demo SA]") for e in at.expander)  # su resumen: la bandeja
    ventas = _id(Path(rutas.base()), _VENTAS)
    _abrir(at, ventas).button(key=f"ok_{ventas}").click().run()
    assert "1 revisada(s) en esta sesión" in _html(at.sidebar)  # su actividad


def _ejecucion_terminada(repo) -> None:
    """Una ejecución del flujo terminada sobre el informe de la base de demo: «En vivo» (la página de inicio)
    muestra sus datos para revisar con la fila de la bandeja."""
    doc = doc_id("2024-03-15")
    _flujo(repo, [("descarga", "fin", {"informe": doc})] + [
        (etapa, "fin", {}) for etapa in ("ingesta", "extraccion", "llm", "monitoreo")], cierre=True)


def _pagina(db: Path, modulo: str, revisor: str | None = "ana", entorno: str = "Local"):
    """Una página de la web sola, sobre la base `db` (Estado, además, con su entorno)."""
    st.cache_data.clear()
    extra = f", {entorno!r}" if modulo in ("sistema", "en_vivo") else ""
    codigo = (
        "import sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(FRONTEND)!r})\n"
        "from componentes.estado import BaseWeb\n"
        f"from paginas import {modulo}\n"
        f"{modulo}.render(BaseWeb(Path({str(db)!r}), False){extra})\n"
    )
    at = AppTest.from_string(codigo, default_timeout=20)
    if revisor:
        at.session_state["revisor"] = revisor
    return at


def _app(db: Path | None = None, revisor: str | None = "ana", entorno: str = "Local"):
    """La web entera, ya con quien revisa y su base (sin pasar por el ingreso)."""
    st.cache_data.clear()
    at = AppTest.from_file(str(APP), default_timeout=20)
    if revisor:
        at.session_state["revisor"] = revisor
        at.session_state["entorno"] = entorno
        at.session_state["archivo"] = str(db or rutas.base())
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
    assert any(f.startswith(":gray[Emisor Demo SA]  \n:violet[**Ventas**] · 100 :gray[(2023)] ")
               and "Falta la escala" in f for f in filas)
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
    # sin la nota
    assert any("violet[**Ventas**]" in f for f in filas) and not any("X(arg)" in f for f in filas)
    # su primer badge es el de la barra elegida
    [ventas_fila] = [f for f in filas if "violet[**Ventas**]" in f]
    assert ventas_fila.split(":gray[(2023)] ")[-1].startswith(":orange-badge[Falta la escala]")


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
    assert not any("violet[**Ventas**]" in e.label for e in at.expander)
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
    [fila] = [e.label for e in at.expander if "violet[**EBITDA**]" in e.label]
    assert ":violet[**EBITDA**] · 300 / 3.000 " in fila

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
    assert not any("violet[**EBITDA**]" in e.label for e in at.expander)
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
    _ejecucion_terminada(repo)  # En vivo, la página de inicio, muestra sus datos con la fila de la bandeja
    at = _app(db)
    at.run()
    assert not at.exception
    ventas = _id(db, _VENTAS)
    _abrir(at, ventas)
    at.button(key=f"ok_{ventas}").click().run()
    assert not at.exception
    with closing(base.lectura(db)) as lectora:
        assert lectora.execute("SELECT etapa FROM v_metrica_vigente WHERE metrica_id = ?",
                               (ventas,)).fetchone()[0] == "revision"
    monkeypatch.setattr(descarga, "sesion", lambda: SitioFalso([], {}))  # En vivo consulta la CNV
    for modulo in ("en_vivo", "ficha_emisor", "alertas", "sistema"):
        pagina = _pagina(db, modulo)
        pagina.run()
        assert not pagina.exception, modulo


@pytest.mark.parametrize("servidor", [False, True])
def test_el_entorno_se_elige_al_entrar_y_testing_no_toca_produccion(repo, monkeypatch, servidor):
    """Al entrar se elige la base (Testing por defecto); en el servidor no hay archivo local. Lo que se revisa
    en Testing no llega a Producción, y regenerar Testing la vuelve a copiar de Producción."""
    db = _crear_base_demo(repo)
    pruebas = repo / "testing.sqlite"
    base.copiar(pruebas, db)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    monkeypatch.setenv("OVERSAIGHT_BASE_PRUEBAS", str(pruebas))
    if servidor:
        monkeypatch.setenv("OVERSAIGHT_ENTORNO", "produccion")
    _ejecucion_terminada(repo)
    at = _app(revisor=None)
    at.run()
    entornos = at.radio[0]
    assert entornos.options == ["Producción", "Testing"] + ([] if servidor else ["Local"])
    assert entornos.value == "Testing"
    at.text_input(key="ingreso_nombre").set_value("ana").run()
    at.button(key="entrar").click().run()
    assert not at.exception and 'aviso">Testing<' in _html(at.sidebar)
    ventas = _id(db, _VENTAS)
    _abrir(at, ventas).button(key=f"ok_{ventas}").click().run()
    assert not at.exception
    revisiones = "SELECT count(*) FROM metrica WHERE autor = 'ana'"
    for archivo, cantidad in ((pruebas, 1), (db, 0)):
        with closing(base.lectura(archivo)) as con:
            assert con.execute(revisiones).fetchone()[0] == cantidad

    estado = _pagina(pruebas, "sistema", entorno="Testing")
    estado.run()
    estado.button(key="regenerar_testing").click().run()
    assert not estado.exception
    assert [t.value for t in estado.toast] == ["Testing regenerado: es una copia de Producción de recién."]
    with closing(base.lectura(pruebas)) as con:
        assert con.execute(revisiones).fetchone()[0] == 0
    at.button(key="salir").click().run()
    assert not at.expander and at.radio[0].value == "Testing"  # salir vuelve al ingreso


def test_con_el_catalogo_pendiente_la_fila_tiene_candado_y_lleva_al_informe(repo, monkeypatch):
    """Mientras el catálogo del informe esté pendiente, sus datos se ven con candado y no se revisan;
    «Resolver catálogo» abre el informe en «Informes por revisar»."""
    db = _crear_base_demo(repo, fecha_catalogo=None)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    ventas = _id(db, _VENTAS)
    at = _pagina(db, "bandeja_hitl")
    at.run()
    [fila] = [e.label for e in at.expander if "violet[**Ventas**]" in e.label]
    assert fila.endswith(":gray-badge[:material/lock: catálogo pendiente]")
    _abrir(at, ventas)
    assert at.button(key=f"ok_{ventas}").disabled and at.button(key=f"no_{ventas}").disabled
    at.button(key=f"cat_{ventas}").click().run()
    assert not at.exception
    assert at.session_state["ba_tab"].startswith("Informes por revisar")
    assert at.text_input(key=f"inf_cuit_{doc_id('2024-03-15')}").value == CUIT  # el informe, abierto


def test_d07g_el_operando_de_una_formula_sin_calcular_avisa_por_que(conexion):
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
    db = rutas.base()
    at = _abrir(_pagina(db, "bandeja_hitl"), _id(db, "SELECT metrica_id FROM v_metrica_vigente "
                                                    "WHERE concepto = 'ebitda'"))
    assert not at.exception
    [aviso] = [e.value for e in at.warning if "margen_ebitda" in e.value]
    assert "ventas (12 meses a jun-2023" in aviso and "ebitda (12 meses a dic-2023" in aviso


def test_d07g_un_dato_revisado_se_revisa_de_nuevo_desde_su_historia(repo, monkeypatch):
    db = _crear_base_demo(repo)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(db))
    ratio = _id(db, "SELECT metrica_id FROM v_metrica_vigente WHERE concepto = 'deuda_total_ebitda'")
    with closing(base.escritura(db)) as escritora:
        registrar_revision(escritora, SolicitudRevision(
            doc_id=doc_id("2024-03-15"), tipo_dato="metrica", dato_id=ratio, accion="confirmar",
            revisor="ana"))
    at = _pagina(db, "ficha_emisor")
    at.run()
    at.button(key="em_ver_0").click().run()
    historia = at.selectbox(key="fe_hist")
    historia.set_value(next(o for o in historia.options if "deuda_total_ebitda" in o)).run()
    at.button(key=f"fe_revisar_{ratio}_boton").click().run()
    at.text_input(key=f"frm_{ratio}_v").set_value("2,5").run()
    at.button(key=f"ok_{ratio}").click().run()
    assert not at.exception
    with closing(base.lectura(db)) as lectora:
        vigente = lectora.execute(
            "SELECT decision, valor_literal FROM v_metrica_vigente WHERE metrica_id = ?", (ratio,)).fetchone()
    assert tuple(vigente) == ("corregir", "2,5")


def test_en_alertas_cada_cambio_de_nota_lleva_a_la_ficha_del_emisor(repo):
    at = _pagina(_crear_base_demo(repo), "alertas")
    at.run()
    at.button(key="cam_ver_0").click().run()
    assert not at.exception
    assert at.session_state["em_elegido"] == {"tipo": "emisor", "cuit": CUIT, "nombre": "Emisor Demo SA"}


def _flujo(repo, eventos: list[tuple[str, str, dict]], cierre: bool) -> None:
    """La corrida de un flujo en runs/, escrita a mano: `(etapa, evento, datos)` y, si `cierre`, su fin."""
    carpeta = repo / f"runs/{datetime.now():%Y%m%d-%H%M%S}-flujo-abc123"  # reciente: sus datos son nuevos
    carpeta.mkdir(parents=True)
    filas = [{"ts": "2026-12-03T10:00:01", "run_id": carpeta.name, "doc_id": doc_id("2024-03-15"),
              "etapa": etapa, "evento": evento, "duracion_ms": 1500 if evento != "inicio" else None, **datos}
             for etapa, evento, datos in eventos]
    if cierre:
        filas.append({"ts": "2026-12-03T10:01:00", "run_id": carpeta.name, "doc_id": "_corrida",
                      "etapa": "corrida", "evento": "cierre", "duracion_ms": None, "estado": "completa"})
    (carpeta / "eventos.jsonl").write_text("".join(json.dumps(f) + "\n" for f in filas), encoding="utf-8")


def test_un_informe_nuevo_sin_datos_todavia_no_rompe_la_bandeja(repo):
    """Mientras el flujo ingesta, su informe ya es nuevo pero todavía no tiene filas en la bandeja."""
    db = _crear_base_demo(repo)
    _flujo(repo, [("descarga", "fin", {"informe": doc_id("2026-12-03")}), ("ingesta", "inicio", {})], False)
    at = _pagina(db, "bandeja_hitl")
    at.run()
    assert not at.exception


def test_la_bandeja_filtra_por_bloqueada_y_los_nuevos_van_debajo_del_filtro(repo):
    """Un dato bloqueado tiene su badge; el filtro de motivos va arriba y también filtra los nuevos."""
    confianza = {"metrics[0]": {"tipo_dato": "metrica", "senales": [], "cerrado_candidato": False,
                                "incidencias": [{"codigo": "quote_not_found", "severidad": "bloquea"}]}}
    db = _crear_base_demo(repo, confianza)
    _flujo(repo, [("descarga", "fin", {"informe": doc_id("2024-03-15")})], True)  # el informe es nuevo
    at = _pagina(db, "bandeja_hitl")
    at.run()
    pagina = _html(at)
    assert pagina.index("ov-barra") < pagina.index("Nuevos · ")  # primero el filtro, después los nuevos
    [bloqueada] = [b for b in at.button if b.label == "Bloqueada"]
    bloqueada.click().run()
    assert not at.exception
    filas = [e.label for e in at.expander]
    assert any("violet[**Ventas**]" in f and ":red-badge[Bloqueada]" in f for f in filas)
    assert not any("X(arg)" in f for f in filas)  # la nota, también nueva, no es bloqueada


def test_d08a_criterio_4_en_vivo_lista_las_presentaciones_nuevas_de_la_cnv(repo, monkeypatch):
    db = _crear_base_demo(repo)
    hoy = datetime.now()
    fila = (f"{hoy.day}/{hoy.month}/{hoy.year}", "FIX SCR S.A.", url(7), "30" + "7" * 9, "Siete")
    sitio = SitioFalso([fila], {})
    monkeypatch.setattr(descarga, "sesion", lambda: sitio)
    at = _pagina(db, "en_vivo")
    at.run()
    assert not at.exception and not sitio.pedidos  # la CNV se consulta recién al buscar
    at.button(key="ev_buscar").click().run()
    assert not at.exception
    pagina = _html(at)
    assert '"ov-nombre-panel">Emisor<' in pagina and 'indigo">A<' in pagina  # emisor y nota de la CNV
    assert "ov-entra" in pagina  # recién buscados, entran animados
    assert not at.button(key="ev_correr").disabled


def test_en_vivo_lista_como_nuevos_los_informes_descargados_sin_procesar(repo, monkeypatch):
    """La tarea diaria baja de la CNV antes de procesar: lo descargado y sin extraer también es nuevo."""
    db = _crear_base_demo(repo)
    descargado = doc_id(f"{datetime.now():%Y-%m-%d}")
    with closing(base.escritura(db)) as escritora:
        escribir.alta_catalogo(escritora, fila_catalogo(descargado, cuit=CUIT, split="produccion"))
    sitio = SitioFalso([], {})  # la CNV no tiene nada que el catálogo no tenga
    monkeypatch.setattr(descarga, "sesion", lambda: sitio)
    at = _pagina(db, "en_vivo")
    at.run()
    at.button(key="ev_buscar").click().run()
    assert not at.exception
    pagina = _html(at)
    assert "descargado, sin procesar" in pagina and "ya procesado" not in pagina
    assert at.session_state["ev_elegido"] == descargado  # corre con `flujo --doc`


@pytest.mark.parametrize(("eventos", "cierre", "estados"), [
    ([("descarga", "fin", {"informe": doc_id("2024-03-15")}), ("ingesta", "fin", {}),
      ("extraccion", "inicio", {})], False, ["hecho", "hecho", "en_curso", "pendiente", "pendiente"]),
    ([("descarga", "fin", {"informe": doc_id("2024-03-15")}),
      ("ingesta", "error", {"mensaje": "Docling no pudo leer el PDF"})], True,
     ["hecho", "error", "pendiente", "pendiente", "pendiente"]),
])
def test_d08a_criterio_4_cada_paso_se_ve_segun_los_eventos(repo, monkeypatch, eventos, cierre, estados):
    db = _crear_base_demo(repo)
    _flujo(repo, eventos, cierre)
    at = _pagina(db, "en_vivo", entorno="Testing")  # en Testing no se consulta la CNV
    if cierre:
        at.run()
    else:
        with registro.candado_flujo() as libre:  # mientras corre, el candado está tomado
            assert libre
            at.run()
    assert not at.exception
    pagina = _html(at)
    assert re.findall(r'class="ov-etapa (\w+)"', pagina) == estados
    assert ("ov-spinner" in pagina) == ("en_curso" in estados)
    assert ("Docling no pudo leer el PDF" in pagina) == cierre


def _monitoreo_con_baja(db, doc: str) -> None:
    """Una ejecución del monitoreo del informe: la nota baja de AA(arg) a A+(arg), con una causa."""
    nota = {"tipo_instrumento": "issuer_long_term", "instrumento": "Emisor", "perspectiva": None,
            "alcance_moneda": "local"}
    informe = {"calificadora": "FIX SCR", "estado": "aprobado"}
    with closing(base.escritura(db)) as escritora:
        ejecuciones.escribir(escritora, "run-mon", {
            "doc_id": doc, "alerta": True, "motivo": "downgrade", "ejecutado_en": "2026-12-03T10:00:50",
            "nuevo": informe | {"cuit": CUIT, "doc_id": doc, "fecha_publicacion": "2024-03-15",
                                "notas": [nota | {"nota": "A+(arg)", "notches": 2}]},
            "previos": [informe | {"doc_id": doc_id("2023-03-15"), "fecha_publicacion": "2023-03-15",
                                   "notas": [nota | {"nota": "AA(arg)"}]}],
            "causas": [{"enunciado": "Subió la deuda", "doc_id": doc, "pagina": 2, "cita": "Deuda 300"}],
            "causas_descartadas": [{"id": "1-2", "enunciado": "Cayó el <b>EBITDA</b>", "doc_id": doc,
                                    "pagina": 3, "cita": "EBITDA 10", "error": "cita_no_encontrada"}],
            "resumen": {"texto": "Bajó dos escalones.", "origen": "llm"},
            "uso": {"tokens_entrada": 4200, "tokens_salida": 380, "costo_usd": "0.004101"},
            "modelo": {"modelo": "m"}, "versiones": {}})


def _trazabilidad(at) -> str:
    """El HTML del desplegable «Trazabilidad técnica» del monitoreo."""
    [desplegable] = [e for e in at.expander if e.label == "Trazabilidad técnica"]
    return "".join(h.proto.body for h in desplegable.get("html"))


def test_d08a_criterio_5_al_terminar_muestra_los_datos_a_revisar_y_el_monitoreo(repo, monkeypatch):
    db = _crear_base_demo(repo)
    doc = doc_id("2024-03-15")
    _flujo(repo, [("descarga", "fin", {"informe": doc})] + [
        (etapa, "fin", {}) for etapa in ("ingesta", "extraccion", "llm", "monitoreo")], cierre=True)
    _monitoreo_con_baja(db, doc)
    shutil.copy(CONFIG_ESCALAS, repo / "config/sistema/escalas.yaml")  # la escalera de la tarjeta
    at = _pagina(db, "en_vivo", entorno="Testing")
    at.run()
    assert not at.exception
    pagina = _html(at)
    assert "Bajó la nota · alerta" in pagina and "AA(arg) <span>→</span> A+(arg)" in pagina
    assert re.findall(r'class="ov-peldano (\w*)">([^<]+)<', pagina)[2:5] == [
        ("antes", "AA(arg)"), ("", "AA-(arg)"), ("nueva", "A+(arg)")]  # la marca baja dos escalones
    assert "<p>Bajó dos escalones.</p>" in pagina  # el análisis de la IA
    assert "Subió la deuda" in pagina and "«Deuda 300»" in pagina  # la causa, con su cita
    assert "Cita no encontrada" in _trazabilidad(at)
    assert "No hay datos para revisar." not in [c.value for c in at.caption]
    assert any(e.label.startswith("Ventas") or "ventas" in e.label.lower() for e in at.expander)


def test_en_vivo_muestra_los_ejemplos_de_la_demo_que_estan_en_la_base(repo):
    db = _crear_base_demo(repo)
    doc = doc_id("2024-03-15")
    (repo / "config/sistema/demo.yaml").write_text(
        f"ejemplos:\n  - {{doc_id: {doc}, tipo: baja, descripcion: Una baja con su alerta.}}\n"
        "  - {doc_id: 30500000003-NOESTA-FIX-20240101, tipo: suba, descripcion: No está en la base.}\n",
        encoding="utf-8")
    at = _pagina(db, "en_vivo", entorno="Testing")
    at.run()
    assert not at.exception
    pagina = _html(at)
    assert pagina.count('class="ov-ejemplo ') == 1 and "Baja de nota · alerta" in pagina
    assert "Emisor Demo SA" in pagina and at.button(key=f"ev_ej_{doc}").label == "Ejecutar de nuevo"


def test_alertas_muestra_el_informe_del_monitoreo_con_sus_causas(repo):
    db = _crear_base_demo(repo)
    doc = doc_id("2024-03-15")
    _monitoreo_con_baja(db, doc)
    shutil.copy(CONFIG_ESCALAS, repo / "config/sistema/escalas.yaml")
    at = _pagina(db, "alertas")
    at.session_state["al_informe"] = doc  # el botón «Ver el informe de la alerta» de En vivo
    at.run()
    assert not at.exception
    pagina = _html(at)
    assert "Informe del monitoreo" in pagina and '"ov-nombre-informe">Emisor Demo SA<' in pagina
    assert "Bajó la nota · alerta" in pagina
    assert "<p>Bajó dos escalones.</p>" in pagina  # el análisis de la IA
    assert '"ov-causa-num">1<' in pagina and "Subió la deuda" in pagina and "«Deuda 300»" in pagina
    assert "Últimos cambios de nota" not in " ".join(m.value for m in at.markdown)  # una vista propia
    traza = _trazabilidad(at)  # lo técnico, cerrado: lo que hay, y la causa descartada con su motivo
    assert "<code>4200 de entrada · 380 de salida</code>" in traza
    assert "<code>USD 0,0042</code>" in traza  # 4 decimales, redondeado hacia arriba, con coma
    local = datetime(2026, 12, 3, 10, 0, 50, tzinfo=UTC).astimezone()  # se guarda en UTC
    assert f"<code>3 de diciembre de 2026, {local:%H:%M}</code>" in traza
    assert "Cayó el &lt;b&gt;EBITDA&lt;/b&gt; · pág. 3" in traza and "Cita no encontrada" in traza
    assert "Rondas de control" not in traza  # sin dato, no se muestra


def test_la_ficha_del_emisor_muestra_sus_alertas_como_en_alertas_y_abre_el_informe(repo):
    db = _crear_base_demo(repo)
    doc = doc_id("2024-03-15")
    _monitoreo_con_baja(db, doc)
    at = _pagina(db, "ficha_emisor", revisor=None)
    at.session_state["em_elegido"] = {"tipo": "emisor", "cuit": CUIT, "nombre": "Emisor Demo SA"}
    at.run()
    assert not at.exception
    assert '<div class="ov-alerta">' in _html(at) and "AA(arg) → A+(arg)" in _html(at)
    at.button(key="mon_informe_0").click().run()
    assert at.session_state["al_informe"] == doc


def test_en_alertas_el_cambio_con_alerta_del_monitoreo_abre_su_informe(repo):
    db = _crear_base_demo(repo)
    doc = doc_id("2024-03-15")
    _monitoreo_con_baja(db, doc)
    at = _pagina(db, "alertas")
    at.run()
    assert not at.exception
    assert "Alerta del monitoreo · ver el informe" in _html(at)
    [boton] = [b for b in at.button if b.key.startswith("cam_inf_")]
    boton.click().run()
    assert at.session_state["al_informe"] == doc


def test_una_cita_larga_se_abrevia_con_el_principio_y_el_final():
    sys.path.insert(0, str(FRONTEND))
    from componentes.tarjetas import abreviar

    cita = "El deterioro se debe a una menor productividad " + "de los pozos " * 30 + "a precio diferencial"
    corta = abreviar(cita)
    assert len(corta) < len(cita) and " […] " in corta
    assert corta.startswith("El deterioro se debe") and corta.endswith("a precio diferencial")
    assert abreviar("Deuda 300") == "Deuda 300"


def test_lo_nuevo_va_arriba_como_sin_leer_hasta_que_se_abre(repo):
    """Las alertas y los datos del informe de una ejecución reciente: arriba, marcados como nuevos; al abrir
    una alerta o desplegar un dato, deja de serlo (en la sesión)."""
    db = _crear_base_demo(repo)
    doc = doc_id("2024-03-15")
    _monitoreo_con_baja(db, doc)
    _ejecucion_terminada(repo)
    al = _pagina(db, "alertas")
    al.run()
    assert not al.exception
    pagina = _html(al)
    assert '"ov-grupo nuevo">Nuevas<span class="ov-contador">1<' in pagina and "● NUEVA" in pagina
    al.session_state["al_informe"] = doc
    al.run()  # abrir su informe la marca como vista
    al.session_state["al_informe"] = None
    al.run()
    assert "● NUEVA" not in _html(al)

    ba = _pagina(db, "bandeja_hitl")
    ba.run()
    assert not ba.exception and '"ov-grupo nuevo">Nuevos · Emisor Demo SA' in _html(ba)
    ventas = _id(db, _VENTAS)
    pintada = f".st-key-nuevo_{ventas} details"  # la regla que la pinta de celeste con «● NUEVO»
    assert pintada in _html(ba)
    etiqueta = next(e.label for e in ba.expander if ventas in (e.key or ""))
    _abrir(ba, ventas)
    assert pintada not in _html(ba)
    assert next(e.label for e in ba.expander if ventas in (e.key or "")) == etiqueta  # no se rearma la fila
