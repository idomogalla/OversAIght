"""Criterios 1 a 10 de D07a (la base SQLite, en un archivo de `tmp_path`), 4 a 7 de D07b (secciones) y 5 y 6
de D07d (portada), y 5 de D0k (copia de la base)."""
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from decimal import Decimal

import pytest
import yaml
from base_falsa import CONFIG_SECCIONES, CUIT, OTRO_CUIT, fila_catalogo
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item

from oversaight import base, revision, secciones
from oversaight.base import escribir, fragmentos, leer
from oversaight.documento import Documento, Item
from oversaight.revision import CorreccionMetrica, ResolucionInforme, SolicitudRevision, registrar_revision
from oversaight.schema import (
    Evidence,
    MetricObservation,
    QualitativeFactor,
    ReportExtraction,
    ReportInfo,
    Revision,
)


def _metrica(valor="101.978,5", estado="automatico", metrica="ventas") -> MetricObservation:
    revision = Revision(estado=estado, senales=["monto_sin_escala"] if estado == "pendiente" else [])
    return MetricObservation(metric=metrica, label_original="Ventas", value_raw=valor, kind="currency",
                             currency="ARS", scale="millones", period_end="2023-12", period_months=12,
                             period_type="fiscal_year", revision=revision, metodo_extraccion="regla",
                             evidence=_evidencia())


def _extraccion(fecha: str, *metricas: MetricObservation, emisor: str = "Emisor SA") -> ReportExtraction:
    informe = ReportInfo(issuer_name=emisor, agency="FIX SCR", report_date=fecha, evidence=_evidencia())
    return ReportExtraction(report=informe, metrics=list(metricas))


def _documento(doc_id: str, *items: Item) -> Documento:
    return Documento(doc_id.ljust(64, "0"), "c0nf1g", (), items, ())


def _cargar(conexion, fecha, *metricas, cuit=CUIT, items=(), impresa=None, emisor="Emisor SA"):
    doc_id = _doc_id(fecha, cuit)
    extraccion = _extraccion(impresa or fecha, *metricas, emisor=emisor)
    paquete = escribir.Paquete(extraccion, _documento(doc_id, *items))
    return escribir.guardar(conexion, "run-1", doc_id, paquete)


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

    base.migrar(conexion, hasta=15)
    escribir.alta_catalogo(conexion, fila_catalogo("DOC"))
    assert base.migrar(conexion) == 16
    antes = _filas(conexion, esquema)
    assert base.migrar(conexion) == 16
    assert _filas(conexion, esquema) == antes
    assert {"informe", "hecho", "nota", "pendiente", "decision", "fragmento_fts",
            "v_factor_vigente", "autonomia_baja"} <= {n for _, n, _ in antes}


def test_migrar_de_v8_a_v9_conserva_propuesta_llm_triggers_e_indice_y_acepta_factores(repo):
    con = base.escritura(repo / "v8.sqlite")
    try:
        for archivo in sorted(base.MIGRACIONES.glob("000[1-8]_*.sql")):
            con.executescript(f"BEGIN IMMEDIATE;\n{archivo.read_text(encoding='utf-8')}\nCOMMIT;")
        assert base.version(con) == 8
        con.execute(
            "INSERT INTO propuesta_llm (id, doc_id, clave, huella, version, origen, tipo, campo, marca, "
            "datos, lecturas, run_id, creado_en) VALUES "
            "(7, 'DOC', 'k1', 'h1', 'v1', 'null', 'metricas', 'metrics.ebitda', 'null_confirmado', "
            "'[]', '[]', 'r1', '2026-11-30T10:00:00')"
        )
        base.migrar(con, hasta=15)
        escribir.alta_catalogo(con, fila_catalogo("DOC"))
        assert base.migrar(con) == 16
        assert _filas(con, "SELECT id, doc_id, clave, tipo FROM propuesta_llm") == [
            (7, "DOC", "k1", "metricas")]
        assert _filas(con, "SELECT name FROM sqlite_master WHERE type = 'index' "
                           "AND name = 'propuesta_llm_pedido'")
        con.execute(
            "INSERT INTO propuesta_llm (doc_id, clave, huella, version, origen, tipo, campo, marca, "
            "datos, lecturas, run_id, creado_en) VALUES "
            "('DOC', 'null|factores|factores||', 'h2', 'v2', 'null', 'factores', 'factores', "
            "'null_confirmado', '[]', '[]', 'r2', '2026-11-30T11:00:00')"
        )
        with pytest.raises(sqlite3.IntegrityError, match="solo de alta"):
            con.execute("UPDATE propuesta_llm SET marca = 'llm_agotado' WHERE id = 7")
        with pytest.raises(sqlite3.IntegrityError, match="solo de alta"):
            con.execute("DELETE FROM propuesta_llm WHERE id = 7")
    finally:
        con.close()


def test_migrar_a_la_vez_que_otro_proceso_no_repite_la_migracion_y_un_error_sale(repo, monkeypatch):
    """La web y `extraer` en el deploy: este proceso leyó la versión 5, pero otro aplicó la 6 en adelante
    antes del lock; con el lock tomado se relee y no se repite nada: ni la 0006, que repetida no falla y
    pierde columnas de `decision`, ni las que fallan. Un error al migrar se deshace y sale."""
    conexion = base.escritura(repo / "base.sqlite")
    base.migrar(conexion, hasta=15)
    escribir.alta_catalogo(conexion, fila_catalogo("DOC"))
    ultima = base.migrar(conexion)
    esquema = "SELECT type, name, sql FROM sqlite_master ORDER BY name"
    antes, real = _filas(conexion, esquema), base.version
    monkeypatch.setattr(base, "version", lambda c: real(c) if c.in_transaction else 5)  # vieja sin el lock

    base.migrar(conexion)
    assert (real(conexion), conexion.in_transaction) == (ultima, False)
    assert _filas(conexion, esquema) == antes
    monkeypatch.setattr(base, "version", lambda c: 0)
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        base.migrar(conexion)
    assert not conexion.in_transaction and _filas(conexion, esquema) == antes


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


def test_un_factor_sin_categoria_va_a_staging_aunque_no_este_pendiente(conexion):
    """La tabla `factor` exige categoría y polaridad: un empate del LLM ya aprobado no rompe la escritura."""
    completo = QualitativeFactor(kind="rating_driver", category="posicion_competitiva", polarity="positive",
                                 statement="Lidera el mercado local.", revision=Revision(estado="automatico"),
                                 metodo_extraccion="regla", evidence=_evidencia())
    sin_categoria = completo.model_copy(update={"category": None, "statement": "Otro factor del informe."})
    doc_id = _doc_id("2023-03-15")
    extraccion = _extraccion("2023-03-15").model_copy(update={"factors": [completo, sin_categoria]})

    escribir.guardar(conexion, "run-1", doc_id, escribir.Paquete(extraccion, _documento(doc_id)))

    assert _filas(conexion, "SELECT categoria FROM factor") == [("posicion_competitiva",)]
    assert _filas(conexion, "SELECT tipo_dato, ruta FROM pendiente") == [("factor", "factors[1]")]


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
    conexion.execute("UPDATE catalogo SET cuit = '30500000001' WHERE cuit = ?", (CUIT,))

    _cargar(conexion, "2023-03-15", _metrica())

    assert _filas(conexion, "SELECT estado, senales FROM informe") == [("pendiente", '["cuit_invalido"]')]
    assert _filas(conexion, "SELECT count(*) FROM hecho") == [(0,)]


def test_un_informe_que_falla_a_mitad_no_deja_filas_y_lo_anterior_queda_igual(conexion, monkeypatch):
    _cargar(conexion, "2023-03-15", _metrica("101.978,5"), items=[_item(0, "Texto del informe.")])
    tablas = ("informe", "hecho", "pendiente", "fragmento")
    antes = {tabla: _filas(conexion, f"SELECT * FROM {tabla}") for tabla in tablas}

    roto = fragmentos.Fragmento("Sección", "otra", [_item(1, None)])  # texto NULL: falla tras los hechos
    monkeypatch.setattr(fragmentos, "armar", lambda *_: [roto])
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

    armados = fragmentos.armar(documento, REGLAS)

    assert [(f.seccion, f.texto, f.paginas) for f in armados] == [
        (None, "Intro.", (1, 1)), ("Factores clave", largo, (2, 2)),
        ("Factores clave", "Sigue la sección.", (3, 3))]


# --- D07b: secciones ---------------------------------------------------------------------------------------

REGLAS = secciones.Secciones.model_validate({
    "categorias": {"fundamentos": "Fundamentos.", "administrativo": "Analistas.", "instrumentos": "ON.",
                   "metodologia_glosario": "Glosario.", "otra": "Lo demás."},
    "comun": {"falsos": ["la perspectiva es"], "reglas": [
        {"categoria": "fundamentos", "titulos": ["factores relevantes"]},
        {"categoria": "administrativo", "titulos": ["analistas"]},
        {"categoria": "metodologia_glosario", "titulos": ["glosario"]},
        {"categoria": "instrumentos", "titulos": ["obligaciones negociables"]}]},
    "calificadoras": {"FIX SCR": {"descargo": ["la reproduccion o distribucion total"]}}})
PRINCIPAL, LATERAL = (28, 397), (433, 510)


def _secciones(armados):
    return [(f.seccion, f.categoria, f.texto) for f in armados]


def test_un_titulo_falso_no_abre_seccion_y_su_texto_sigue_en_la_anterior():
    encabezados = [_item(20 + p, "Finanzas Corporativas Energía Argentina", "page_header", capa="furniture",
                         pagina=p) for p in (1, 2, 3)]
    repetido = [_item(6 + p, "Emisora S.A.", "section_header", pagina=p) for p in (2, 3, 4)]
    documento = _documento("doc", *encabezados, _item(0, "Factores relevantes", "section_header"),
                           _item(1, "Sólida posición."),
                           _item(2, "La Perspectiva es Estable.", "section_header"),  # por la regla
                           _item(3, "Rentabilidad estable."),
                           _item(4, "Finanzas Corporativas", "section_header", pagina=2),  # el encabezado
                           _item(5, "Bajo apalancamiento.", pagina=2), *repetido,  # en tres páginas
                           _item(12, "Holgada liquidez.", pagina=4))

    armados = fragmentos.armar(documento, REGLAS, "FIX SCR")

    assert _secciones(armados) == [("Factores relevantes", "fundamentos", "Sólida posición.\nRentabilidad "
                                    "estable.\nBajo apalancamiento.\nHolgada liquidez.")]


def test_el_texto_de_la_columna_principal_despues_de_la_barra_lateral_vuelve_a_su_seccion():
    documento = _documento("doc", _item(0, "Factores relevantes", "section_header", columna=(28, 200)),
                           _item(1, "Fundamentos en la portada.", columna=PRINCIPAL),
                           _item(2, "Analistas", "section_header", columna=(433, 474)),
                           _item(3, "Analista principal.", columna=LATERAL),
                           _item(4, "Siguen los fundamentos.", pagina=2, columna=PRINCIPAL),
                           _item(5, "Glosario", "section_header", pagina=5, columna=(28, 80)),
                           _item(6, "Texto a la derecha.", pagina=5, columna=LATERAL),  # lejos de la portada
                           _item(7, "Obligaciones Negociables Clase 1", "section_header", pagina=6),
                           _item(8, "Monto: USD 10 millones.", pagina=6, columna=LATERAL))

    armados = fragmentos.armar(documento, REGLAS, "FIX SCR")

    assert _secciones(armados) == [("Factores relevantes", "fundamentos", "Fundamentos en la portada."),
                                   ("Analistas", "administrativo", "Analista principal."),
                                   ("Factores relevantes", "fundamentos", "Siguen los fundamentos."),
                                   ("Glosario", "metodologia_glosario", "Texto a la derecha."),
                                   ("Obligaciones Negociables Clase 1", "instrumentos",  # título sin caja
                                    "Monto: USD 10 millones.")]


def test_el_descargo_legal_no_se_guarda_y_el_anexo_que_le_sigue_si():
    documento = _documento("doc", _item(0, "Anexo II. Glosario", "section_header"),
                           _item(1, "EBITDA: resultado."),
                           _item(2, "La reproducción o distribución total o parcial de este informe…"),
                           _item(3, "Las calificaciones son opiniones."),
                           _item(4, "La Perspectiva es Estable.", "section_header"),  # falso: no lo corta
                           _item(5, "Siguen las limitaciones."),
                           _item(6, "Obligaciones Negociables Clase 1", "section_header"),
                           _item(7, "Monto: USD 10 millones."))

    armados = fragmentos.armar(documento, REGLAS, "FIX SCR")

    assert _secciones(armados) == [
        ("Anexo II. Glosario", "metodologia_glosario", "EBITDA: resultado."),
        ("Obligaciones Negociables Clase 1", "instrumentos", "Monto: USD 10 millones.")]


def test_buscar_filtra_por_categoria_y_saltea_el_texto_fijo_si_no_se_pide(conexion):
    texto = [_item(0, "Factores relevantes de la calificación", "section_header"),
             _item(1, "La liquidez es holgada."), _item(2, "Anexo II. Glosario", "section_header"),
             _item(3, "Liquidez: caja sobre deuda de corto plazo.")]
    _cargar(conexion, "2023-03-15", _metrica(), items=texto)

    def categorias(**filtro):
        return [f["categoria"] for f in leer.buscar(conexion, "liquidez", CUIT, "2024-01-01", **filtro)]

    assert categorias() == ["fundamentos"]
    assert categorias(categoria="metodologia_glosario") == ["metodologia_glosario"]
    assert categorias(categoria="sensibilidad") == []


# --- D07c: jerarquía y rótulos -----------------------------------------------------------------------------

def _subseccion(orden: int, texto: str, columna: tuple[float, float] | None = None) -> Item:
    return replace(_item(orden, texto, "section_header", columna=columna), nivel=2)


def test_la_subseccion_lleva_su_seccion_padre_y_sin_regla_hereda_su_categoria():
    """Criterio 5 de D07c; una subsección de la barra lateral no cuelga de la columna principal."""
    documento = _documento("doc", _item(0, "Factores relevantes", "section_header", columna=PRINCIPAL),
                           _subseccion(1, "Segmento Ganadero"), _item(2, "Exporta el 40%."),
                           _subseccion(3, "Analistas", columna=LATERAL),
                           _item(4, "Analista principal.", columna=LATERAL),
                           _subseccion(5, "Obligaciones Negociables Clase 1"),
                           _item(6, "Monto: USD 10 millones."),
                           _item(7, "Glosario", "section_header"), _item(8, "EBITDA: resultado."))

    armados = fragmentos.armar(documento, REGLAS, "FIX SCR")

    assert [(f.seccion_padre, f.seccion, f.categoria, f.texto) for f in armados] == [
        ("Factores relevantes", "Segmento Ganadero", "fundamentos", "Exporta el 40%."),
        (None, "Analistas", "administrativo", "Analista principal."),
        ("Factores relevantes", "Obligaciones Negociables Clase 1", "instrumentos",
         "Monto: USD 10 millones."),
        (None, "Glosario", "metodologia_glosario", "EBITDA: resultado.")]


def test_un_rotulo_abre_fragmento_y_sigue_en_el_texto():
    """Criterio 6 de D07c."""
    documento = _documento("doc", _item(0, "Factores relevantes", "section_header"),
                           _item(1, "Sólida posición."),
                           replace(_item(2, "Sólido perfil operativo: lidera su mercado."),
                                   rotulo="Sólido perfil operativo:"),
                           _item(3, "Exporta el 40%."),
                           replace(_item(4, "Elevado apalancamiento: deuda alta."),
                                   rotulo="Elevado apalancamiento:"))

    armados = fragmentos.armar(documento, REGLAS, "FIX SCR")

    assert [(f.rotulo, f.texto) for f in armados] == [
        (None, "Sólida posición."),
        ("Sólido perfil operativo:", "Sólido perfil operativo: lidera su mercado.\nExporta el 40%."),
        ("Elevado apalancamiento:", "Elevado apalancamiento: deuda alta.")]


# --- D07d: portada -----------------------------------------------------------------------------------------

def test_la_subseccion_de_un_texto_fijo_es_texto_fijo_aunque_una_regla_la_reconozca():
    """Criterio 5 de D07d: como «INFORME DE CALIFICACIÓN › CALIFICACIONES ACTUALES (*)» en Moody's."""
    documento = _documento("doc", _item(0, "Analistas", "section_header"),
                           _subseccion(1, "Obligaciones Negociables Clase 1"), _item(2, "AA.ar / Estable."))

    armados = fragmentos.armar(documento, REGLAS, "FIX SCR")

    assert [(f.seccion_padre, f.seccion, f.categoria) for f in armados] == [
        ("Analistas", "Obligaciones Negociables Clase 1", "administrativo")]


def test_el_texto_antes_del_primer_titulo_toma_la_categoria_que_declara_su_calificadora():
    """Criterio 6 de D07d, con `config/sistema/secciones.yaml`."""
    reales = secciones.Secciones.model_validate(yaml.safe_load(CONFIG_SECCIONES.read_text(encoding="utf-8")))
    fix = _documento("fix", _item(0, "Suba de calificación: mejoró la liquidez."),
                     _item(1, "Sensibilidad de la calificación", "section_header"), _item(2, "Una baja."))
    moodys = _documento("moodys", _item(0, "15 de julio de 2022"),
                        _item(1, "(*) Calificaciones de Riesgo asignadas por Moody's Local AR."))

    def categorias(documento, calificadora):
        return [(f.seccion, f.categoria) for f in fragmentos.armar(documento, reales, calificadora)]

    assert categorias(fix, "FIX SCR") == [(None, "fundamentos"),
                                         ("Sensibilidad de la calificación", "sensibilidad")]
    assert categorias(moodys, "Moody's Local AR") == [(None, "administrativo")]
    assert categorias(moodys, None) == [(None, "otra")]


def test_migrar_de_v5_a_v6_conserva_decisiones_y_refleja_correcciones_parciales(repo):
    doc_v5, doc_cuit = _doc_id("2023-03-15"), _doc_id("2024-03-15")
    con = base.escritura()
    try:
        assert base.migrar(con, hasta=5) == 5
        con.execute("INSERT INTO emisor (cuit, nombre) VALUES (?, 'Emisor SA')", (CUIT,))
        con.executemany("""INSERT INTO informe (doc_id, sha256, cuit, calificadora, fecha_publicacion,
            incorporado_en, estado, run_id, config_hash) VALUES (?, ?, ?, 'FIX SCR', ?, '2024-04-01',
            ?, 'r1', 'c0nf1g')""", [
            (doc_v5, "hash-1", CUIT, "2023-03-15", "aprobado"),
            (doc_cuit, "hash-2", None, "2024-03-15", "pendiente")])
        con.execute("""INSERT INTO hecho (doc_id, clave, concepto, etiqueta_original, valor_literal,
            valor, tipo, origen, estado_revision, pagina, cita, evidencia) VALUES (?, 'h1', 'ventas',
            'Ventas', '101.978,5', '101978.5', 'currency', 'extracted', 'automatico', 3, 'Ventas', '[]')""",
                    (doc_v5,))
        _decidir(con, "corregir", "102000", "101978.5")
        previa = _filas(
            con, "SELECT doc_id, clave, decision, valor_corregido, valor_extraido, revisor FROM decision",
        )
        sin_esc = MetricObservation(
            metric="ebitda", label_original="EBITDA", value_raw="1.500", kind="currency",
            currency="ARS", scale=None, period_raw="2024", period_end=None, period_months=None,
            period_type=None, revision=Revision(estado="pendiente", senales=["monto_sin_escala"]),
            metodo_extraccion="regla", evidence=_evidencia(),
        )
        con.executemany("""INSERT INTO pendiente (doc_id, clave, tipo_dato, ruta, dato, senales, run_id)
            VALUES (?, ?, ?, ?, ?, ?, 'r1')""", [
            (doc_cuit, "informe", "informe", "report", "{}", '["sin_cuit"]'),
            (doc_cuit, "ebitda", "metrica", "metrics[0]", sin_esc.model_dump_json(), '["monto_sin_escala"]')])
        base.migrar(con, hasta=15)
        escribir.alta_catalogo(con, fila_catalogo(doc_v5, cuit=CUIT))
        escribir.alta_catalogo(con, fila_catalogo(doc_cuit))
        assert base.migrar(con) == 16
        despues = _filas(
            con, "SELECT doc_id, clave, decision, valor_corregido, valor_extraido, revisor FROM decision",
        )
        assert despues == previa
        assert _filas(con, "SELECT valor, estado_revision FROM v_hecho_vigente") == [("102000", "corregido")]

        registrar_revision(con, SolicitudRevision(
            doc_id=doc_cuit, clave="informe", tipo_dato="informe", accion="corregir", revisor="ana",
            correccion=ResolucionInforme(cuit=CUIT, fecha_publicacion="2024-03-15", tipo_informe="Integral"),
        ))
        clave_eb = con.execute(
            "SELECT clave FROM pendiente WHERE doc_id = ? AND tipo_dato = 'metrica'", (doc_cuit,),
        ).fetchone()[0]
        registrar_revision(con, SolicitudRevision(
            doc_id=doc_cuit, clave=clave_eb, tipo_dato="metrica", accion="corregir", revisor="ana",
            correccion=CorreccionMetrica(escala="millones", fecha_cierre="2024-03"),
        ))

        assert [h["escala"] for h in leer.hechos(con, CUIT, "2025-01-01")
                if h["concepto"] == "ebitda"] == ["millones"]
        assert [h["escala"] for h in leer.hechos_de(con, doc_cuit)] == ["millones"]
        assert _filas(con, "SELECT cuit, tipo FROM v_informe_vigente WHERE doc_id = ?", doc_cuit) == [
            (CUIT, "Integral"),
        ]
        ficha = revision.ficha_emisor(con, CUIT)
        assert {i["doc_id"] for i in ficha["informes"]} == {doc_v5, doc_cuit}
    finally:
        con.close()


def _conteos(conexion) -> dict[str, int]:
    tablas = [fila[0] for fila in conexion.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {tabla: conexion.execute(f'SELECT count(*) FROM "{tabla}"').fetchone()[0] for tabla in tablas}


def test_la_copia_tiene_las_mismas_tablas_y_filas_aunque_otra_conexion_este_escribiendo(conexion, repo):
    _cargar(conexion, "2023-03-15", _metrica(), items=[_item(0, "Fundamentos", "section_header"),
                                                       _item(1, "Sólida liquidez.")])
    _cargar(conexion, "2024-03-15", _metrica("120,0"))
    original = _conteos(conexion)
    assert original["hecho"] == 2 and original["informe"] == 2

    escritora = base.escritura()
    escritora.execute("BEGIN IMMEDIATE")
    escritora.execute("DELETE FROM hecho")
    try:
        base.copiar(repo / "copia.sqlite")
    finally:
        escritora.execute("ROLLBACK")
        escritora.close()

    with closing(sqlite3.connect(repo / "copia.sqlite")) as copia:
        assert _conteos(copia) == original


def test_criterio_9_base_guarda_confianza_y_resuelve_dos_tablas_consistentes(conexion):
    """D10 consistente entre dos tablas guarda solo el dato de mayor precisión sin `clave_repetida`."""
    doc_id = _doc_id("2023-03-15")
    m_portada = MetricObservation(
        metric="ebitda", label_original="EBITDA", value_raw="67.363", kind="currency",
        currency="ARS", scale="millones", period_end="2023-12", period_months=12,
        period_type="fiscal_year", revision=Revision(estado="pendiente", senales=["monto_sin_escala"]),
        metodo_extraccion="regla",
        evidence=[Evidence(page=1, quote="EBITDA 67.363", bloque_ref="#/tables/0")],
    )
    m_anexo = MetricObservation(
        metric="ebitda", label_original="EBITDA", value_raw="67.363.141", kind="currency",
        currency="ARS", scale="miles", period_end="2023-12", period_months=12,
        period_type="fiscal_year", revision=Revision(estado="pendiente", senales=["monto_sin_escala"]),
        metodo_extraccion="regla",
        evidence=[Evidence(page=3, quote="EBITDA 67.363.141", bloque_ref="#/tables/1")],
    )
    ext = _extraccion("2023-03-15", m_portada, m_anexo)
    confianza = {
        "metrics[1]": {
            "tipo_dato": "metrica",
            "senales": ["coincide_en_otra_tabla", "alias_exacto"],
            "cerrado_candidato": False,
            "faltantes": ["metodo_no_llm"],
            "puntaje": 0.72,
        }
    }
    escribir.guardar(conexion, "run-1", doc_id, escribir.Paquete(ext, _documento(doc_id), confianza))

    filas = _filas(
        conexion,
        "SELECT ruta, senales, confianza, cerrado_candidato, puntaje "
        "FROM pendiente WHERE tipo_dato = 'metrica'",
    )
    assert len(filas) == 1
    ruta, senales_raw, conf_raw, candidato, puntaje = filas[0]
    assert ruta == "metrics[1]"
    assert "clave_repetida" not in json.loads(senales_raw)
    assert "coincide_en_otra_tabla" in json.loads(conf_raw)["senales"]
    assert candidato == 0 and abs(puntaje - 0.72) < 1e-9
    vp = conexion.execute("SELECT confianza, cerrado_candidato, puntaje FROM v_pendiente_estado").fetchone()
    assert json.loads(vp["confianza"])["senales"] == ["coincide_en_otra_tabla", "alias_exacto"]
    assert vp["cerrado_candidato"] == 0 and abs(vp["puntaje"] - 0.72) < 1e-9


def test_clave_repetida_bloquea_cerrado_candidato_en_sqlite(conexion):
    """Un duplicado real (`clave_repetida`) nunca conserva `cerrado_candidato = 1` en `pendiente`."""
    doc_id = _doc_id("2023-03-16")
    escribir.alta_catalogo(conexion, fila_catalogo(doc_id, cuit=CUIT))
    m1 = MetricObservation(
        metric="ebitda", label_original="EBITDA", value_raw="100", kind="currency",
        currency="ARS", scale="millones", period_end="2023-12", period_months=12,
        period_type="fiscal_year", revision=Revision(estado="pendiente"),
        metodo_extraccion="llm",
        evidence=[Evidence(page=1, quote="EBITDA 100", bloque_ref="#/tables/0")],
    )
    m2 = MetricObservation(
        metric="ebitda", label_original="EBITDA", value_raw="999", kind="currency",
        currency="ARS", scale="millones", period_end="2023-12", period_months=12,
        period_type="fiscal_year", revision=Revision(estado="pendiente"),
        metodo_extraccion="llm",
        evidence=[Evidence(page=2, quote="EBITDA 999", bloque_ref="#/tables/1")],
    )
    ext = _extraccion("2023-03-16", m1, m2)
    conf = {
        "metrics[0]": {
            "tipo_dato": "metrica", "senales": ["lecturas_unanimes"],
            "cerrado_candidato": True, "faltantes": [], "puntaje": 0.9,
        },
        "metrics[1]": {
            "tipo_dato": "metrica", "senales": ["lecturas_unanimes"],
            "cerrado_candidato": True, "faltantes": [], "puntaje": 0.9,
        },
    }
    escribir.guardar(conexion, "run-1", doc_id, escribir.Paquete(ext, _documento(doc_id), conf))
    filas = _filas(
        conexion,
        "SELECT senales, confianza, cerrado_candidato FROM pendiente WHERE tipo_dato = 'metrica'",
    )
    assert len(filas) == 2
    for senales_raw, conf_raw, candidato in filas:
        assert "clave_repetida" in json.loads(senales_raw)
        assert candidato == 0
        assert "clave_repetida" in json.loads(conf_raw)["faltantes"]
