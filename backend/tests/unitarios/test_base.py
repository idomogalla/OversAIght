"""Criterios 1 a 10 de D07a: la base SQLite (registro final, staging y texto), en un archivo de `tmp_path`."""
import sqlite3
from decimal import Decimal

import pytest

from oversaight import base
from oversaight.base import escribir, fragmentos, leer
from oversaight.documento import Documento, Item
from oversaight.schema import Evidence, MetricObservation, ReportExtraction, ReportInfo, Revision

CUIT = "30500000003"
OTRO_CUIT = "30600000000"


def _doc_id(fecha: str, cuit: str = CUIT) -> str:
    return f"{cuit}-EMISOR-FIX-{fecha.replace('-', '')}"


@pytest.fixture
def conexion(repo):
    """Base vacía y migrada, y un catálogo con el CUIT de cada informe que usan los tests."""
    filas = ["doc_id,file_name,cuit"] + [
        f"{_doc_id(fecha, cuit)},{fecha}.pdf,{cuit}"
        for fecha in ("2023-03-15", "2024-03-15") for cuit in (CUIT, OTRO_CUIT)]
    (repo / "data/corpus").mkdir(parents=True)
    (repo / "data/corpus/manifest.csv").write_text("\n".join(filas) + "\n", encoding="utf-8")
    abierta = base.escritura()
    base.migrar(abierta)
    yield abierta
    abierta.close()


def _evidencia() -> list[Evidence]:
    return [Evidence(page=3, quote="Ventas 101.978,5", bloque_ref="#/tables/0")]


def _metrica(valor="101.978,5", estado="automatico", metrica="ventas") -> MetricObservation:
    revision = Revision(estado=estado, senales=["monto_sin_escala"] if estado == "pendiente" else [])
    return MetricObservation(metric=metrica, label_original="Ventas", value_raw=valor, kind="currency",
                             currency="ARS", scale="millones", period_end="2023-12", period_months=12,
                             period_type="fiscal_year", revision=revision, metodo_extraccion="regla",
                             evidence=_evidencia())


def _extraccion(fecha: str, *metricas: MetricObservation, emisor: str = "Emisor SA") -> ReportExtraction:
    informe = ReportInfo(issuer_name=emisor, agency="FIX SCR", report_date=fecha, evidence=_evidencia())
    return ReportExtraction(report=informe, metrics=list(metricas))


def _item(orden: int, texto: str, etiqueta: str = "text", capa: str = "body", pagina: int = 1) -> Item:
    return Item(texto, etiqueta, pagina, f"#/texts/{orden}", None, capa, orden)


def _documento(doc_id: str, *items: Item) -> Documento:
    return Documento(doc_id.ljust(64, "0"), "c0nf1g", (), items, ())


def _cargar(conexion, fecha, *metricas, cuit=CUIT, items=(), impresa=None, emisor="Emisor SA"):
    doc_id = _doc_id(fecha, cuit)
    extraccion = _extraccion(impresa or fecha, *metricas, emisor=emisor)
    return escribir.informe(conexion, "run-1", doc_id, extraccion, _documento(doc_id, *items))


def _filas(conexion, sql, *parametros):
    return [tuple(fila) for fila in conexion.execute(sql, parametros)]


def test_valor_se_guarda_como_texto_y_vuelve_como_el_mismo_decimal(conexion):
    _cargar(conexion, "2023-03-15", _metrica("101.978,5"))

    columnas = {fila["name"]: fila["type"] for fila in conexion.execute("PRAGMA table_info(hecho)")}
    assert columnas["valor"] == "TEXT"
    assert _filas(conexion, "SELECT typeof(valor), valor FROM hecho") == [("text", "101978.5")]
    [hecho] = leer.hechos(conexion, CUIT, "2024-01-01")
    assert hecho["valor"] == Decimal("101978.5") and str(hecho["valor"]) == "101978.5"


def test_migrar_lleva_una_base_vacia_a_la_version_vigente_y_repetirlo_no_cambia_nada(repo):
    conexion = base.escritura(repo / "vacia.sqlite")
    assert base.version(conexion) == 0
    esquema = "SELECT type, name, sql FROM sqlite_master ORDER BY name"

    assert base.migrar(conexion) == 3
    antes = _filas(conexion, esquema)
    assert base.migrar(conexion) == 3
    assert _filas(conexion, esquema) == antes
    assert {"informe", "hecho", "nota", "pendiente", "decision", "fragmento_fts"} <= {n for _, n, _ in antes}


def test_lo_automatico_va_al_registro_y_lo_pendiente_a_staging(conexion):
    _cargar(conexion, "2023-03-15", _metrica(), _metrica("1.000", "pendiente", "ebitda"))

    assert _filas(conexion, "SELECT concepto FROM hecho") == [("ventas",)]
    assert _filas(conexion, "SELECT tipo_dato, ruta, senales FROM pendiente") == [
        ("metrica", "metrics[1]", '["monto_sin_escala"]')]

    _cargar(conexion, "2024-03-15", _metrica(), impresa="2024-03-10")  # la fecha impresa no coincide
    doc_id = _doc_id("2024-03-15")
    informe = "SELECT estado, fecha_publicacion, senales FROM informe WHERE doc_id = ?"
    assert _filas(conexion, informe, doc_id) == [("pendiente", "2024-03-15", '["fecha_no_coincide"]')]
    assert _filas(conexion, "SELECT count(*) FROM hecho WHERE doc_id = ?", doc_id) == [(0,)]
    assert _filas(conexion, "SELECT tipo_dato FROM pendiente WHERE doc_id = ? ORDER BY id", doc_id) == [
        ("informe",), ("metrica",)]


@pytest.mark.parametrize(("doc_id", "impresa", "esperado"), [
    ("X-FIX-20240315", "2024-03-15", ("2024-03-15", [])),
    ("X-camuzzi_fix_2024-03-15", "2024-03-15", ("2024-03-15", [])),
    ("X-FIX-20240315", None, ("2024-03-15", ["fecha_no_coincide"])),
    ("X-FIX-20240231", "2024-02-29", ("2024-02-29", ["fecha_invalida", "fecha_no_coincide"])),
    ("X-FIX", "2024-13-01", (None, ["fecha_invalida", "sin_fecha"])),
])
def test_la_fecha_de_publicacion_se_valida_contra_el_doc_id_y_el_calendario(doc_id, impresa, esperado):
    assert escribir.fecha_publicacion(doc_id, impresa) == esperado


def test_un_cuit_con_el_digito_verificador_mal_deja_el_informe_pendiente(conexion, repo):
    assert escribir.cuit_valido(CUIT) and not escribir.cuit_valido("30500000001")
    catalogo = repo / "data/corpus/manifest.csv"
    texto = catalogo.read_text(encoding="utf-8")
    catalogo.write_text(texto.replace(f".pdf,{CUIT}", ".pdf,30500000001"), encoding="utf-8")  # columna cuit

    _cargar(conexion, "2023-03-15", _metrica())

    assert _filas(conexion, "SELECT estado, senales FROM informe") == [("pendiente", '["cuit_invalido"]')]
    assert _filas(conexion, "SELECT count(*) FROM hecho") == [(0,)]


def test_un_informe_que_falla_a_mitad_no_deja_filas_y_lo_anterior_queda_igual(conexion, monkeypatch):
    _cargar(conexion, "2023-03-15", _metrica("101.978,5"), items=[_item(0, "Texto del informe.")])
    tablas = ("informe", "hecho", "pendiente", "fragmento")
    antes = {tabla: _filas(conexion, f"SELECT * FROM {tabla}") for tabla in tablas}

    roto = fragmentos.Fragmento("Sección", [_item(1, None)])  # texto NULL: falla después de escribir hechos
    monkeypatch.setattr(fragmentos, "armar", lambda documento: [roto])
    with pytest.raises(TypeError):
        _cargar(conexion, "2023-03-15", _metrica("999"))

    assert {tabla: _filas(conexion, f"SELECT * FROM {tabla}") for tabla in tablas} == antes
    assert not conexion.in_transaction


def _decidir(conexion, decision, valor_corregido, valor_extraido, tabla="hecho"):
    clave = conexion.execute(f"SELECT clave FROM {tabla}").fetchone()[0]
    conexion.execute("""INSERT INTO decision (doc_id, clave, decision, valor_corregido, valor_extraido,
                        revisor, revisado_en) VALUES (?, ?, ?, ?, ?, 'revisora', '2024-02-01')""",
                     (_doc_id("2023-03-15"), clave, decision, valor_corregido, valor_extraido))


def test_reprocesar_reemplaza_la_extraccion_y_conserva_la_correccion_humana(conexion):
    _cargar(conexion, "2023-03-15", _metrica("101.978,5"))
    _decidir(conexion, "corregir", "101979", "101978.5")

    _cargar(conexion, "2023-03-15", _metrica("101.978,5"))
    vigente = "SELECT valor, estado_revision, metodo_extraccion, conflicto FROM v_hecho_vigente"
    assert _filas(conexion, vigente) == [("101979", "corregido", "humano", 0)]
    assert _filas(conexion, "SELECT count(*) FROM decision") == [(1,)]

    _cargar(conexion, "2023-03-15", _metrica("102.000"))  # las reglas ahora leen otro valor
    assert _filas(conexion, "SELECT valor FROM hecho") == [("102000",)]
    assert _filas(conexion, vigente) == [("101979", "corregido", "humano", 1)]

    _decidir(conexion, "no_esta", None, "102000")
    assert _filas(conexion, vigente) == []


def test_un_pendiente_confirmado_entra_a_lo_vigente_y_sobrevive_al_reproceso(conexion):
    _cargar(conexion, "2023-03-15", _metrica("1.000", "pendiente"))
    assert _filas(conexion, "SELECT count(*) FROM v_hecho_vigente") == [(0,)]

    _decidir(conexion, "confirmar", None, "1000", tabla="pendiente")
    _cargar(conexion, "2023-03-15", _metrica("1.000", "pendiente"))
    vigente = "SELECT valor, estado_revision, conflicto FROM v_hecho_vigente"
    assert _filas(conexion, vigente) == [("1000", "confirmado", 0)]


def test_una_decision_sobre_una_clave_repetida_no_aplica(conexion):
    otra_tabla = _metrica("100").model_copy(update={"label_original": "Ventas netas", "period_raw": "dic-23"})
    _cargar(conexion, "2023-03-15", _metrica("100"), otra_tabla)  # mismo valor en otra tabla: queda uno
    assert _filas(conexion, "SELECT count(*), max(valor) FROM hecho") == [(1, "100")]

    _cargar(conexion, "2023-03-15", _metrica("100"), _metrica("200"))  # misma clave, otro valor
    assert _filas(conexion, "SELECT senales FROM pendiente") == [('["clave_repetida"]',)] * 2

    _decidir(conexion, "confirmar", None, "100", tabla="pendiente")
    assert _filas(conexion, "SELECT count(*) FROM v_hecho_vigente") == [(0,)]


def test_la_conexion_de_lectura_no_puede_escribir(conexion):
    _cargar(conexion, "2023-03-15", _metrica())
    lectora = base.lectura()

    with pytest.raises(sqlite3.OperationalError):
        lectora.execute("INSERT INTO emisor (cuit, nombre) VALUES ('1', 'x')")
    assert leer.hechos(lectora, CUIT, "2024-01-01")
    lectora.close()


def test_un_emisor_con_comillas_no_altera_la_consulta(conexion):
    nombre = """O'Higgins "SA"'); DROP TABLE informe; --"""
    _cargar(conexion, "2023-03-15", _metrica(), emisor=nombre, items=[_item(0, "Calificación de O'Higgins.")])

    assert _filas(conexion, "SELECT nombre FROM emisor") == [(nombre,)]
    assert leer.hechos(conexion, f"{CUIT}' OR '1'='1", "2024-01-01") == []
    assert [f["doc_id"] for f in leer.buscar(conexion, nombre, CUIT, "2024-01-01")] == []
    assert len(leer.buscar(conexion, "O'Higgins", CUIT, "2024-01-01")) == 1
    assert _filas(conexion, "SELECT count(*) FROM informe") == [(1,)]


def test_la_lectura_a_una_fecha_de_corte_no_ve_lo_publicado_desde_esa_fecha(conexion):
    _cargar(conexion, "2023-03-15", _metrica("100"))
    _cargar(conexion, "2024-03-15", _metrica("200"))

    assert [h["valor"] for h in leer.hechos(conexion, CUIT, "2024-03-15")] == [Decimal("100")]
    assert [h["valor"] for h in leer.hechos(conexion, CUIT, "2024-03-16")] == [Decimal("100"), Decimal("200")]
    assert leer.hechos(conexion, CUIT, "2023-03-15") == []


def test_buscar_ignora_acentos_y_filtra_por_emisor_y_fecha(conexion):
    texto = [_item(0, "Perspectiva"), _item(1, "La calificación refleja la liquidez.", pagina=4)]
    _cargar(conexion, "2023-03-15", _metrica(), items=texto)
    _cargar(conexion, "2023-03-15", _metrica(), cuit=OTRO_CUIT, items=texto)
    _cargar(conexion, "2024-03-15", _metrica(), items=texto)
    _cargar(conexion, "2023-03-15", _metrica(), cuit=OTRO_CUIT, items=texto)  # reprocesar: sin fantasmas
    pendiente = {"cuit": OTRO_CUIT, "items": texto, "impresa": "2024-03-01"}  # la fecha no coincide
    _cargar(conexion, "2024-03-15", _metrica(), **pendiente)

    assert len(leer.buscar(conexion, "calificacion", OTRO_CUIT, "2025-01-01")) == 1
    indice = "SELECT count(*) FROM fragmento_fts WHERE fragmento_fts MATCH 'liquidez'"
    assert _filas(conexion, indice) == [(4,)]
    assert leer.buscar(conexion, "  ", CUIT, "2024-01-01") == []
    [encontrado] = leer.buscar(conexion, "calificacion", CUIT, "2024-01-01")
    assert encontrado["doc_id"] == _doc_id("2023-03-15")
    assert (encontrado["pagina_desde"], encontrado["bloque_refs"]) == (1, ["#/texts/0", "#/texts/1"])
    assert "[calificación]" in encontrado["extracto"]


def test_los_fragmentos_van_por_seccion_sin_furniture_ni_pies_de_tabla(repo):
    largo = "x" * (fragmentos.MAXIMO - 10)
    documento = _documento("doc", _item(0, "Encabezado de página", capa="furniture"), _item(1, "Intro."),
                           _item(2, "Factores clave", "section_header"),
                           _item(3, "Tabla 1: ventas", "caption"),
                           _item(4, largo, pagina=2), _item(5, "Sigue la sección.", pagina=3))

    armados = fragmentos.armar(documento)

    assert [(f.seccion, f.texto, f.paginas) for f in armados] == [
        (None, "Intro.", (1, 1)), ("Factores clave", largo, (2, 2)),
        ("Factores clave", "Sigue la sección.", (3, 3))]
