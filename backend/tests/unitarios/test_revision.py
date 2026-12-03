"""Criterios 1 a 4 de D07e (la revisión humana sobre los datos versionados) y las lecturas de la capa HITL
(`oversaight.revision`), sobre una base SQLite temporal."""
import json
import shutil
import sqlite3
import uuid
from contextlib import closing
from dataclasses import replace
from decimal import Decimal

import pytest
from base_falsa import CONFIG_SECCIONES, CUIT, HOLDOUT_CUIT, OTRO_CUIT, fila_catalogo, sembrar
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item
from pydantic import ValidationError

from oversaight import base, ratios, rutas
from oversaight.base import catalogo, ejecuciones, escribir, leer
from oversaight.documento import Documento
from oversaight.revision import (
    ConsultaTextoInforme,
    CorreccionFactor,
    CorreccionMetrica,
    CorreccionNota,
    FiltroAlertas,
    FiltroInformes,
    FiltroPendientes,
    ResolucionInforme,
    SolicitudRevision,
    avisos_periodo,
    buscar_en_emisor,
    buscar_en_informe,
    consultas,
    contar_pendientes,
    ficha_emisor,
    historial,
    leer_despliegue,
    listar_alertas,
    listar_informes,
    listar_pendientes,
    opciones_filtros,
    registrar_revision,
    resumen_corpus,
    tablas_ingesta_locales,
)
from oversaight.schema import (
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)

DOC = _doc_id("2023-03-15")


def _metrica(valor="101.978,5", *, metric="ventas", kind="currency", moneda="ARS", escala="millones",
             cierre="2023-12", senales=(), columna=None) -> MetricObservation:
    rev = Revision(estado="pendiente", senales=list(senales)) if senales else None
    evidencia = [Evidence(page=3, quote=f"{metric} {valor}", bloque_ref="#/tables/0", column=columna)]
    return MetricObservation(
        metric=metric, label_original=metric.capitalize(), value_raw=valor, kind=kind,
        currency=moneda, scale=escala if kind == "currency" else None, period_raw=cierre or "2023",
        period_end=cierre, period_months=12 if cierre else None,
        period_type="fiscal_year" if cierre else None,
        revision=rev, metodo_extraccion="regla", evidence=evidencia)


def _nota(nota="AA-(arg)", instrumento="ON Clase 1", accion="affirmed", senales=()):
    rev = Revision(estado="pendiente", senales=list(senales)) if senales else None
    return RatingObservation(
        instrument=instrumento, instrument_type="debt_instrument", currency_scope="local", rating=nota,
        outlook="estable", action=accion, revision=rev, metodo_extraccion="regla",
        evidence=_evidencia(1, f"Nota {nota}"))


def _factor(enunciado="Alta liquidez operativa del emisor.", categoria="endeudamiento_liquidez"):
    return QualitativeFactor(
        kind="rating_driver", category=categoria, polarity="positive", statement=enunciado,
        metodo_extraccion="regla", evidence=_evidencia(2, enunciado, "#/texts/2"))


def _cargar(conexion, doc_id, fecha_impresa, *datos, items=(), confianza=None, derivados=False):
    """Extrae el informe con esos datos (una ejecución nueva); con `derivados`, también sus derivados."""
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date=fecha_impresa,
                      evidence=_evidencia(1, "Portada", "#/texts/0"))
    ext = ReportExtraction(report=info, metrics=[d for d in datos if isinstance(d, MetricObservation)],
                           ratings=[d for d in datos if isinstance(d, RatingObservation)],
                           factors=[d for d in datos if isinstance(d, QualitativeFactor)])
    ext = ratios.agregar_derivados(ext) if derivados else ext
    doc = Documento(doc_id.ljust(64, "0"), "c0nf1g", (), tuple(items), ())
    return escribir.guardar(conexion, str(uuid.uuid4()), doc_id, escribir.Paquete(ext, doc, confianza))


def _id(conexion, concepto: str, tabla="v_metrica_vigente", columna="concepto", id_col="metrica_id") -> str:
    return conexion.execute(f"SELECT {id_col} FROM {tabla} WHERE {columna} = ?", (concepto,)).fetchone()[0]


def _revisar(conexion, dato_id, accion, correccion=None, tipo="metrica", doc_id=DOC, revisor="ana", **extra):
    return registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, tipo_dato=tipo, dato_id=dato_id, accion=accion, revisor=revisor,
        correccion=correccion, **extra))


def _vigente(conexion, dato_id) -> tuple:
    """Valor (`Decimal`), estado y etapa de la versión vigente de una métrica."""
    valor, estado, etapa = conexion.execute(
        "SELECT valor, estado, etapa FROM v_metrica_vigente WHERE metrica_id = ?", (dato_id,)).fetchone()
    return None if valor is None else Decimal(valor), estado, etapa


def test_d07f_migra_desde_v17_con_todas_las_versiones_y_respeta_el_nombre_corregido(repo):
    ruta = repo / "testing.sqlite"
    siguiente = _doc_id("2024-03-15")
    rutas.config_secciones().parent.mkdir(parents=True)
    shutil.copy(CONFIG_SECCIONES, rutas.config_secciones())
    with closing(base.escritura(ruta)) as conexion:
        base.migrar(conexion, hasta=15)
        for doc in (DOC, siguiente):
            escribir.alta_catalogo(conexion, fila_catalogo(doc, cuit=CUIT))
        base.migrar(conexion, hasta=17)
        conexion.execute("INSERT INTO emisor VALUES (?, 'Nombre previo')", (CUIT,))
        escribir.ejecucion(conexion, "e", "extraer")
        escribir.ejecucion(conexion, "c", "completar")
        conexion.execute("UPDATE catalogo SET extraccion_id = 'e' WHERE doc_id = ?", (DOC,))
        tablas = ("metrica", "calificacion", "factor")
        anteriores = {}
        for tabla in tablas:
            extra = ", concepto, tipo" if tabla == "metrica" else ""
            valores = ", 'ventas', 'currency'" if extra else ""
            columnas = f"{tabla}_id, version, doc_id, extraccion_id, ruta, creado_en, etapa, ejecucion_id"
            conexion.execute(f"""INSERT INTO {tabla} ({columnas}, decision, autor{extra})
                VALUES ('uuid', 1, ?, 'e', 'ruta', 'ayer', 'reglas', 'e', NULL, NULL{valores}),
                       ('uuid', 2, ?, 'e', 'ruta', 'hoy', 'llm', 'c', NULL, NULL{valores}),
                       ('uuid', 3, ?, 'e', 'ruta', 'hoy', 'revision', NULL, 'confirmar', 'ana'{valores})""",
                             (DOC, DOC, DOC))  # noqa: S608
            anteriores[tabla] = list(conexion.execute(f"SELECT * FROM {tabla} ORDER BY version"))  # noqa: S608

        assert base.migrar(conexion, hasta=18) == 18
        assert tuple(conexion.execute("SELECT nombre, nombre_corregido FROM emisor").fetchone()) == (
            "Nombre previo", 0)
        assert not conexion.execute("PRAGMA foreign_key_check").fetchall()
        with closing(base.lectura(ruta.with_suffix(".sqlite.antes-v17"))) as respaldo:
            assert base.version(respaldo) == 17
            for tabla in tablas:
                consulta = f"SELECT * FROM {tabla} ORDER BY version"  # noqa: S608
                assert list(respaldo.execute(consulta)) == anteriores[tabla]
                assert list(conexion.execute(consulta)) == anteriores[tabla]
                for sql in (f"UPDATE {tabla} SET autor = 'otro'", f"DELETE FROM {tabla}"):  # noqa: S608
                    with pytest.raises(sqlite3.IntegrityError, match="solo de alta"):
                        conexion.execute(sql)
        nombre_humano = ResolucionInforme(nombre_impreso="Nombre humano")
        _revisar(conexion, None, "corregir", nombre_humano, tipo="informe")
        _cargar(conexion, siguiente, "2024-03-15", _metrica())
        assert tuple(conexion.execute("SELECT nombre, nombre_corregido FROM emisor").fetchone()) == (
            "Nombre humano", 1)


# --- Criterio 1: la bandeja ---

def test_criterio_1_la_bandeja_lista_lo_que_el_router_mando_a_revision_por_puntaje(conexion):
    confianza = {"metrics[1]": {"puntaje": 0.8}, "metrics[2]": {"puntaje": 0.2}}
    _cargar(conexion, DOC, "2023-03-15", _metrica("100"),
            _metrica("5", metric="ebitda", senales=("monto_sin_escala",)),
            _metrica("7", metric="deuda_total", senales=("monto_sin_escala",)),
            _metrica("9", metric="patrimonio", senales=("monto_sin_escala",)), confianza=confianza)

    bandeja = listar_pendientes(conexion)
    assert [(p["dato"]["metric"], p["motivo"], p["puntaje"]) for p in bandeja] == [
        ("patrimonio", "duda_router", None), ("deuda_total", "duda_router", 0.2),
        ("ebitda", "duda_router", 0.8)]
    assert contar_pendientes(conexion) == 3
    assert contar_pendientes(conexion, FiltroPendientes(motivo="llm")) == 0
    segunda = listar_pendientes(conexion, FiltroPendientes(limite=1, offset=1))
    assert [p["dato"]["metric"] for p in segunda] == ["deuda_total"]
    assert resumen_corpus(conexion)["por_motivo"] == [("duda_router", 3)]
    assert opciones_filtros(conexion)["motivos"] == ["duda_router"]


# --- Criterio 2: revisar es una versión nueva ---

def test_criterio_2_cada_revision_es_una_version_y_lo_vigente_la_refleja(conexion):
    _cargar(conexion, DOC, "2023-03-15", _metrica("5", metric="ebitda", senales=("monto_sin_escala",)))
    dato_id = _id(conexion, "ebitda")

    resultado = _revisar(conexion, dato_id, "corregir", CorreccionMetrica(valor_literal="6"),
                         duracion_seg=12, notas="faltaba la escala")
    assert (resultado.version, _vigente(conexion, dato_id)) == (3, (Decimal(6), "revisado", "revision"))
    assert listar_pendientes(conexion) == []
    _revisar(conexion, dato_id, "no_esta")  # cambiar de opinión es otra versión
    assert _vigente(conexion, dato_id) == (Decimal(6), "descartado", "revision")
    assert leer.hechos_de(conexion, DOC) == []

    versiones = historial(conexion, "metrica", dato_id)
    assert [(v["etapa"], v["decision"], v["autor"]) for v in versiones] == [
        ("reglas", None, None), ("ruteo", None, None), ("revision", "corregir", "ana"),
        ("revision", "no_esta", "ana")]
    revisada = conexion.execute("SELECT duracion_seg, notas, senales, metodo_extraccion FROM metrica "
                                "WHERE metrica_id = ? AND version = 3", (dato_id,)).fetchone()
    assert tuple(revisada) == (12, "faltaba la escala", '["monto_sin_escala"]', "humano")
    with pytest.raises(ValueError, match="versión"):
        _revisar(conexion, dato_id, "confirmar", version_vista=2)
    assert len(historial(conexion, "metrica", dato_id)) == 4
    assert dato_id in [d["dato_id"] for d in ficha_emisor(conexion, CUIT)["datos_historia"]]
    _revisar(conexion, dato_id, "corregir", CorreccionMetrica(valor=Decimal("1.25"), moneda=None, meses=6))
    ultima = historial(conexion, "metrica", dato_id)[-1]
    assert (ultima["valor_literal"], ultima["moneda"], ultima["escala"]) == ("1,25", None, "millones")
    with pytest.raises(ValueError, match="12 meses"):
        _revisar(conexion, dato_id, "corregir", CorreccionMetrica(tipo_periodo="ltm"))
    with pytest.raises(sqlite3.IntegrityError, match="solo de alta"):
        conexion.execute("UPDATE metrica SET autor = 'otra'")


@pytest.mark.parametrize("correccion", [None, {"valor_literal": "120"}, {"fecha_cierre": "2022-12"},
                                        {"valor_literal": "140"}])
def test_d07f_conflicto_entre_revisiones_exige_una_tercera_persona(conexion, correccion):
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2023-03-15",
                      evidence=_evidencia())
    reglas = ReportExtraction(report=info, metrics=[_metrica("100"), _metrica("120")])
    paquete = escribir.Paquete(reglas, Documento(DOC.ljust(64, "0"), "c0nf1g", (), (), ()))
    escribir.guardar(conexion, "extraer-1", DOC, paquete)
    primera, segunda = [p["dato_id"] for p in listar_pendientes(conexion)]
    _revisar(conexion, primera, "confirmar", revisor="Ana")
    _revisar(conexion, segunda, "confirmar", revisor="Beto")
    assert leer.hechos_de(conexion, DOC) == []
    pendientes = listar_pendientes(conexion)
    assert len(pendientes) == 2 and all(p["motivo"] == "conflicto_humano" for p in pendientes)
    grupo = pendientes[0]["conflicto"]
    assert {d["revisor"] for d in grupo} == {"Ana", "Beto"}
    assert {d["dato_id"] for d in grupo} == {primera, segunda}
    vistas = {d["dato_id"]: d["version"] for d in grupo}
    for autor in ("ana", "BETO"):
        with pytest.raises(ValueError, match="tercera persona"):
            _revisar(conexion, primera, "confirmar", revisor=autor, conflicto_visto=vistas)
    with pytest.raises(ValueError, match="cambió"):
        _revisar(conexion, primera, "confirmar", revisor="Carla", conflicto_visto={**vistas, segunda: 1})
    if correccion == {"valor_literal": "140"}:
        with pytest.raises(ValueError, match="siguen discrepando"):
            _revisar(conexion, primera, "corregir", CorreccionMetrica(**correccion),
                     revisor="Carla", conflicto_visto=vistas)
        assert listar_pendientes(conexion) == pendientes and leer.hechos_de(conexion, DOC) == []
        _revisar(conexion, primera, "confirmar", revisor="Carla", conflicto_visto=vistas)
    elif correccion:
        _revisar(conexion, primera, "corregir", CorreccionMetrica(**correccion),
                 revisor="Carla", conflicto_visto=vistas)
    else:
        _revisar(conexion, primera, "confirmar", revisor="Carla", conflicto_visto=vistas)
    recarga = escribir.guardar(conexion, "completar-2", DOC, replace(paquete, comando="completar"))
    assert recarga["versiones"] == 0 and listar_pendientes(conexion) == []
    hechos = {f["metrica_id"]: f["valor_literal"] for f in leer.hechos_de(conexion, DOC)}
    if correccion == {"fecha_cierre": "2022-12"}:
        assert hechos == {primera: "100", segunda: "120"}
    elif correccion == {"valor_literal": "120"}:
        assert hechos == {primera: "120"}
    else:
        assert hechos == {primera: "100"}
        retiro = historial(conexion, "metrica", segunda)[-1]
        assert (retiro["motivo"], retiro["reemplazado_por"], retiro["autor"]) == (
            "conflicto_resuelto", primera, "Carla")


def test_confirmar_deja_lo_vigente_como_estaba_y_lo_aprueba(conexion):
    _cargar(conexion, DOC, "2023-03-15", _metrica("5", metric="ebitda", senales=("monto_sin_escala",)))
    dato_id = _id(conexion, "ebitda")

    _revisar(conexion, dato_id, "confirmar")

    assert _vigente(conexion, dato_id) == (Decimal(5), "revisado", "revision")
    assert [str(h["valor"]) for h in leer.hechos_de(conexion, DOC)] == ["5"]


def test_validaciones_de_la_solicitud_y_convencion_argentina():
    with pytest.raises(ValidationError):
        ResolucionInforme(cuit="30500000001")
    with pytest.raises(ValidationError):
        ResolucionInforme(fecha_publicacion="2024-02-31")
    with pytest.raises(ValidationError):
        CorreccionMetrica(tipo_periodo="ltm", meses=6)
    with pytest.raises(ValidationError):
        CorreccionMetrica(valor_literal="1.2345")
    with pytest.raises(ValidationError, match="ausente"):
        CorreccionMetrica(valor=Decimal("999"), valor_literal="S/D")
    with pytest.raises(ValidationError):
        SolicitudRevision(doc_id="d", tipo_dato="metrica", dato_id="x", accion="corregir", revisor="  ")
    with pytest.raises(ValidationError, match="solo corregir"):
        SolicitudRevision(doc_id="d", tipo_dato="metrica", dato_id="x", accion="confirmar", revisor="ana",
                          correccion=CorreccionMetrica(escala="millones"))
    with pytest.raises(ValidationError, match="dato_id"):
        SolicitudRevision(doc_id="d", tipo_dato="metrica", accion="confirmar", revisor="ana")
    with pytest.raises(ValidationError, match="confirma o se corrige"):
        SolicitudRevision(doc_id="d", tipo_dato="informe", accion="no_esta", revisor="ana")
    with pytest.raises(ValidationError, match="reservado"):
        SolicitudRevision(doc_id="d", tipo_dato="metrica", dato_id="x", accion="confirmar",
                          revisor="Calculadora")
    with pytest.raises(ValueError):
        CorreccionMetrica(escala="millones").validar_tipo("times")
    assert CorreccionMetrica(valor_literal="1.234").valor == Decimal("1234")
    assert CorreccionMetrica(valor_literal="1.234,5").valor == Decimal("1234.5")
    assert CorreccionMetrica(valor_literal="-68,127006584896226716168632923").valor == Decimal(
        "-68.127006584896226716168632923")


def test_un_null_se_corrige_con_pagina_y_cita_y_no_se_confirma(conexion):
    from oversaight import router
    nulo = router.EntradaNull("null|metricas|metrics.ebitda||", "metricas", "metrica", "metrics.ebitda",
                              "llm_agotado")
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2023-03-15",
                      evidence=_evidencia())
    paquete = escribir.Paquete(ReportExtraction(report=info), Documento(DOC.ljust(64, "0"), "c", (), (), ()),
                               nulos_llm=(nulo,))
    escribir.guardar(conexion, "run-1", DOC, paquete)
    [item] = listar_pendientes(conexion)
    assert (item["es_null"], item["motivo"], item["dato"]["campo"]) == (True, "llm_agotado", "metrics.ebitda")

    with pytest.raises(ValueError, match="no tiene valor que confirmar"):
        _revisar(conexion, item["dato_id"], "confirmar")
    with pytest.raises(ValueError, match="página y cita"):
        _revisar(conexion, item["dato_id"], "corregir", CorreccionMetrica(valor_literal="16.023"))
    _revisar(conexion, item["dato_id"], "corregir",
             CorreccionMetrica(valor_literal="16.023", escala="millones", pagina=3, cita="EBITDA 16.023"))

    assert [(h["concepto"], str(h["valor"]), h["pagina"]) for h in leer.hechos_de(conexion, DOC)] == [
        ("ebitda", "16023", 3)]
    assert not consultas.item(conexion, "metrica", item["dato_id"])["es_null"]


def test_un_factor_sin_categoria_no_se_confirma_y_la_cita_tiene_que_estar_en_el_texto(conexion):
    items = [_item(0, "Factores relevantes", "section_header", pagina=2),
             _item(1, "Alta liquidez operativa del emisor.", pagina=2)]
    _cargar(conexion, DOC, "2023-03-15", _factor(categoria=None), items=items)
    dato_id = _id(conexion, "Alta liquidez operativa del emisor.", "v_factor_vigente", "enunciado",
                  "factor_id")

    with pytest.raises(ValueError, match="categoria"):
        _revisar(conexion, dato_id, "confirmar", tipo="factor")
    with pytest.raises(ValueError, match="no figura literal"):
        _revisar(conexion, dato_id, "corregir", CorreccionFactor(
            categoria="endeudamiento_liquidez", pagina=2, cita="Texto que no está"), tipo="factor")
    _revisar(conexion, dato_id, "corregir", CorreccionFactor(
        categoria="endeudamiento_liquidez", pagina=2, cita="Alta liquidez operativa"), tipo="factor")

    assert conexion.execute("SELECT categoria, estado FROM v_factor_vigente").fetchone()[:] == (
        "endeudamiento_liquidez", "revisado")
    with pytest.raises(ValueError, match="no figura literal"):
        _revisar(conexion, dato_id, "corregir", {"pagina": 9}, tipo="factor")
    with pytest.raises(ValueError, match="polarity"):
        _revisar(conexion, dato_id, "corregir", {"tipo": "downgrade_trigger"}, tipo="factor")
    assert historial(conexion, "factor", dato_id)[-1]["cita"] == "Alta liquidez operativa"


def test_corregir_una_nota_y_leerla_en_la_ficha(conexion):
    _cargar(conexion, DOC, "2023-03-15", _nota("X(arg)", instrumento=None, senales=("nota_sin_instrumento",)))
    dato_id = _id(conexion, "X(arg)", "v_calificacion_vigente", "nota", "calificacion_id")

    _revisar(conexion, dato_id, "corregir", CorreccionNota(nota="A(arg)", instrumento="Emisor Largo Plazo"),
             tipo="nota")

    assert [(n["nota"], n["instrumento"]) for n in ficha_emisor(conexion, CUIT)["calificaciones"]] == [
        ("A(arg)", "Emisor Largo Plazo")]


# --- Criterio 3: la calculadora ---

def _con_derivado(conexion) -> tuple[str, str, str]:
    ventas = _metrica("1.000", columna="2023")
    ebitda = _metrica("300", metric="ebitda", columna="2023")
    deuda = _metrica("600", metric="deuda_total", columna="2023")
    _cargar(conexion, DOC, "2023-03-15", ventas, ebitda, deuda, derivados=True)
    margen = _id(conexion, "margen_ebitda")
    assert _vigente(conexion, margen)[0] == Decimal(30)
    return _id(conexion, "ebitda"), _id(conexion, "ventas"), margen


@pytest.mark.parametrize("tablas", ["una", "ventas_unificadas", "ventas_ambiguas"])
def test_criterio_3_recalcula_solo_los_derivados_que_cambian(conexion, tablas):
    venta = _metrica("1.000", columna="2023", senales=("monto_sin_escala",))
    venta = venta.model_copy(update={"evidence": [venta.evidence[0].model_copy(update={"quote": "Ventas"})]})
    evidencia_otra = venta.evidence[0].model_copy(update={"bloque_ref": "#/tables/1"})
    otras = [venta.model_copy(update={"evidence": [evidencia_otra]})] if tablas != "una" else []
    if tablas == "ventas_ambiguas":
        distinta = _metrica("2.000", columna="2023")
        evidencia = evidencia_otra.model_copy(update={"bloque_ref": "#/tables/2"})
        otras.append(distinta.model_copy(update={"evidence": [evidencia]}))
    _cargar(conexion, DOC, "2023-03-15", *otras, venta,
            _metrica("300", metric="ebitda", columna="2023"),
            _metrica("600", metric="deuda_total", columna="2023"), derivados=True)
    ventas, margen = _id(conexion, "ventas"), _id(conexion, "margen_ebitda")
    deuda_ebitda = _id(conexion, "deuda_total_ebitda")
    antes = len(historial(conexion, "metrica", deuda_ebitda))
    if tablas == "ventas_ambiguas":
        _revisar(conexion, _id(conexion, "ebitda"), "corregir", CorreccionMetrica(valor_literal="150"))
        assert _vigente(conexion, margen) == (None, "pendiente", "calculo")
        with pytest.raises(ValueError, match="derivado sin valor"):
            _revisar(conexion, margen, "confirmar")
        return

    correccion = CorreccionMetrica(valor_literal="1.500", pagina=8, cita="Ventas revisadas")
    _revisar(conexion, ventas, "corregir", correccion)

    assert _vigente(conexion, margen) == (Decimal(20), "pendiente", "calculo")
    [pendiente] = listar_pendientes(conexion)
    assert pendiente["dato_id"] == margen
    assert [(e["page"], e["quote"]) for e in pendiente["dato"]["evidence"]] == [
        (3, "ebitda 300"), (8, "Ventas revisadas")]
    assert [(v["etapa"], v["autor"]) for v in historial(conexion, "metrica", margen)][-1] == (
        "calculo", "calculadora")
    assert len(historial(conexion, "metrica", deuda_ebitda)) == antes  # no sale de las ventas
    _revisar(conexion, ventas, "corregir", correccion)  # ni el valor ni su evidencia cambiaron
    assert len(historial(conexion, "metrica", margen)) == 3
    _revisar(conexion, _id(conexion, "ebitda"), "corregir", CorreccionMetrica(valor_literal="150"))
    assert _vigente(conexion, margen)[0] == Decimal(10)


@pytest.mark.parametrize("mismo_rotulo", [True, False], ids=["procedencia_comprobable", "rotulo_distinto"])
def test_revisar_ventas_de_otro_cierre_deja_intacto_el_margen_con_ventas_unificadas(conexion, mismo_rotulo):
    ventas = _metrica("1.000", columna="2023")
    otra_tabla = ventas.evidence[0].model_copy(update={"bloque_ref": "#/tables/1"})
    if not mismo_rotulo:
        otra_tabla = otra_tabla.model_copy(update={"row": "Ingresos", "quote": "Ingresos"})
    _cargar(conexion, DOC, "2023-03-15", ventas.model_copy(update={"evidence": [otra_tabla]}),
            ventas, _metrica("800", cierre="2022-12", columna="2022"),
            _metrica("300", metric="ebitda", columna="2023"), derivados=True)
    por_cierre = dict(conexion.execute(
        "SELECT fecha_cierre, metrica_id FROM v_metrica_vigente WHERE concepto = 'ventas'"))
    margen = _id(conexion, "margen_ebitda")
    historia_anterior = historial(conexion, "metrica", margen)
    _revisar(conexion, por_cierre["2022-12"], "corregir", CorreccionMetrica(valor_literal="750"))
    assert _vigente(conexion, margen)[0] == Decimal(30)
    assert historial(conexion, "metrica", margen) == historia_anterior
    _revisar(conexion, por_cierre["2023-12"], "corregir", CorreccionMetrica(valor_literal="1.500"))
    assert _vigente(conexion, margen) == (Decimal(20) if mismo_rotulo else None, "aprobado", "calculo")


def test_d07g_completar_sin_cambiar_las_fuentes_conserva_el_ratio_de_celdas_unificadas(conexion):
    ventas = _metrica("1.000", columna="2023")
    otra = ventas.evidence[0].model_copy(update={"bloque_ref": "#/tables/1", "row": "Ingresos"})
    eb = _metrica("300", metric="ebitda", columna="2023")
    datos = [ventas.model_copy(update={"evidence": [otra]}), ventas, eb]
    _cargar(conexion, DOC, "2023-03-15", *datos, derivados=True)
    margen = _id(conexion, "margen_ebitda")
    antes = historial(conexion, "metrica", margen)
    reporte = ReportInfo(agency="FIX SCR", report_date="2023-03-15", evidence=_evidencia())
    reglas = ReportExtraction(report=reporte, metrics=datos)
    informe = escribir.Paquete(ratios.agregar_derivados(reglas), Documento(DOC.ljust(64, "0"), "c0nf1g",
                              (), (), ()), reglas=reglas, comando="completar")
    escribir.guardar(conexion, "completar", DOC, informe)
    assert historial(conexion, "metrica", margen) == antes


@pytest.mark.parametrize("ausencia", ["no_esta", "cero"])
def test_descartar_un_operando_deja_el_derivado_sin_valor_y_no_toca_uno_descartado(conexion, ausencia):
    ebitda, ventas, margen = _con_derivado(conexion)
    deuda_ebitda = _id(conexion, "deuda_total_ebitda")
    _revisar(conexion, deuda_ebitda, "no_esta")

    if ausencia == "no_esta":
        _revisar(conexion, ventas, "no_esta")
    else:
        _revisar(conexion, ventas, "corregir", CorreccionMetrica(valor_literal="0"))

    assert _vigente(conexion, margen) == (None, "aprobado", "calculo")
    assert resumen_corpus(conexion)["metricas_vigentes"] == len(leer.hechos_de(conexion, DOC))
    assert "margen_ebitda" not in {h["concepto"] for h in leer.hechos_de(conexion, DOC)}
    if ausencia == "no_esta":
        _revisar(conexion, ventas, "confirmar")
    else:
        _revisar(conexion, ventas, "corregir", CorreccionMetrica(valor_literal="1.000"))
    assert _vigente(conexion, margen) == (Decimal(30), "aprobado", "calculo")
    _revisar(conexion, ebitda, "corregir", CorreccionMetrica(valor_literal="150"))
    assert historial(conexion, "metrica", deuda_ebitda)[-1]["etapa"] == "revision"


def test_completar_no_pisa_lo_que_recalculo_la_calculadora(conexion):
    ebitda, ventas, margen = _con_derivado(conexion)
    _revisar(conexion, ventas, "corregir", CorreccionMetrica(valor_literal="1.500"))
    reglas = ReportExtraction(report=ReportInfo(issuer_name="Emisor SA", agency="FIX SCR",
                                                report_date="2023-03-15", evidence=_evidencia(1, "Portada")),
                              metrics=[_metrica("1.000", columna="2023"),
                                       _metrica("300", metric="ebitda", columna="2023"),
                                       _metrica("600", metric="deuda_total", columna="2023")])
    completada = ratios.agregar_derivados(reglas)

    escribir.guardar(conexion, "completar-1", DOC, escribir.Paquete(
        completada, Documento(DOC.ljust(64, "0"), "c0nf1g", (), (), ()), reglas=reglas, comando="completar"))

    assert _vigente(conexion, margen)[0] == Decimal(20)


# --- Criterio 4: resolver el informe ---

def test_criterio_4_corregir_el_catalogo_saca_de_la_bandeja_lo_que_esperaba_por_el_informe(conexion):
    _cargar(conexion, DOC, "2023-03-10", _metrica("100"),
            _metrica("5", metric="ebitda", senales=("monto_sin_escala",)), _nota())
    [informe] = listar_informes(conexion, FiltroInformes(estado="pendiente"))
    assert (informe["doc_id"], informe["senales"], informe["datos_pendientes"]) == (
        DOC, ["fecha_no_coincide"], 3)
    assert opciones_filtros(conexion)["senales_informe"] == ["fecha_no_coincide"]
    for accion, correccion in (("confirmar", None), ("no_esta", None),
                              ("corregir", CorreccionMetrica(valor_literal="101"))):
        with pytest.raises(ValueError, match="primero.*informe"):
            _revisar(conexion, _id(conexion, "ventas"), accion, correccion)
    assert len(historial(conexion, "metrica", _id(conexion, "ventas"))) == 2

    captura = (informe["extraccion_id"], informe["cuit"], informe["fecha_publicacion"], informe["nombre"])
    _cargar(conexion, DOC, "2023-03-10", _metrica("100"),
            _metrica("5", metric="ebitda", senales=("monto_sin_escala",)), _nota())
    with pytest.raises(ValueError, match="cabecera cambió"):
        _revisar(conexion, None, "confirmar", tipo="informe", cabecera_vista=captura)
    _revisar(conexion, None, "corregir", ResolucionInforme(fecha_publicacion="2023-03-10"), tipo="informe")

    assert catalogo.fila(conexion, DOC)["fecha"] == "2023-03-10"
    assert listar_informes(conexion, FiltroInformes(estado="pendiente")) == []
    assert [(p["dato"]["metric"], p["motivo"], p["senales"]) for p in listar_pendientes(conexion)] == [
        ("ebitda", "duda_router", ["monto_sin_escala"])]
    assert [h["concepto"] for h in leer.hechos_de(conexion, DOC)] == ["ventas"]
    assert [n["nota"] for n in leer.notas(conexion, DOC)] == ["AA-(arg)"]
    assert leer.informe(conexion, DOC)["estado"] == "aprobado"


def test_confirmar_el_informe_lo_resuelve_y_completar_no_lo_vuelve_a_dejar_pendiente(conexion):
    _cargar(conexion, DOC, "2023-03-10", _metrica("100"))
    with pytest.raises(ValueError, match="CUIT"):
        conexion.execute("UPDATE catalogo SET cuit = '30500000001' WHERE doc_id = ?", (DOC,))
        _revisar(conexion, None, "confirmar", tipo="informe")
    conexion.execute("UPDATE catalogo SET cuit = ? WHERE doc_id = ?", (CUIT, DOC))
    conexion.execute("UPDATE catalogo SET fecha = '2023-02-31' WHERE doc_id = ?", (DOC,))
    with pytest.raises(ValueError, match="fecha"):
        _revisar(conexion, None, "confirmar", tipo="informe")
    conexion.execute("UPDATE catalogo SET fecha = '2023-03-15' WHERE doc_id = ?", (DOC,))

    _revisar(conexion, None, "confirmar", tipo="informe", notas="la fecha del PDF está mal")
    _revisar(conexion, None, "corregir", ResolucionInforme(nombre_impreso="Nombre corregido SA"),
             tipo="informe")

    assert [h["concepto"] for h in leer.hechos_de(conexion, DOC)] == ["ventas"]
    reglas = ReportExtraction(report=ReportInfo(issuer_name="Emisor SA", agency="FIX SCR",
                                                report_date="2023-03-10", evidence=_evidencia(1, "Portada")),
                              metrics=[_metrica("100")])
    escribir.guardar(conexion, "completar-1", DOC, escribir.Paquete(
        reglas, Documento(DOC.ljust(64, "0"), "c0nf1g", (), (), ()),
        confianza={"metrics[0]": {"puntaje": 0.7}}, reglas=reglas, comando="completar"))
    assert [h["concepto"] for h in leer.hechos_de(conexion, DOC)] == ["ventas"]
    assert ficha_emisor(conexion, CUIT)["nombre"] == "Nombre corregido SA"
    versiones = historial(conexion, "metrica", _id(conexion, "ventas"))
    assert (versiones[-2]["autor"], versiones[-2]["notas"]) == ("ana", "la fecha del PDF está mal")
    assert (versiones[-1]["ejecucion_id"], versiones[-1]["autor"], versiones[-1]["notas"]) == (
        "completar-1", None, None)
    with pytest.raises(LookupError, match="ningún dato"):
        _revisar(conexion, None, "confirmar", tipo="informe")


def test_corregir_el_cuit_lo_cambia_en_el_catalogo_y_suma_el_emisor(conexion):
    conexion.execute("UPDATE catalogo SET cuit = NULL WHERE doc_id = ?", (DOC,))
    _cargar(conexion, DOC, "2023-03-15", _metrica("100"))
    assert listar_informes(conexion)[0]["senales"] == ["sin_cuit"]

    _revisar(conexion, None, "corregir", ResolucionInforme(cuit=CUIT, nombre_impreso="Emisor Corregido SA"),
             tipo="informe")

    assert catalogo.fila(conexion, DOC)["cuit"] == CUIT
    assert ficha_emisor(conexion, CUIT)["nombre"] == "Emisor Corregido SA"
    assert [h["concepto"] for h in leer.hechos(conexion, CUIT, "2024-01-01")] == ["ventas"]


def test_informe_sin_datos_figura_pendiente_en_todas_las_lecturas(conexion):
    _cargar(conexion, DOC, "2023-03-15")

    [informe] = listar_informes(conexion, FiltroInformes(estado="pendiente"))
    assert informe["estado"] == ficha_emisor(conexion, CUIT)["informes"][0]["estado"] == "pendiente"
    assert resumen_corpus(conexion)["informes_pendientes"] == 1
    with pytest.raises(LookupError, match="ningún dato"):
        _revisar(conexion, None, "confirmar", tipo="informe")


@pytest.mark.parametrize("resolucion", [None, ResolucionInforme(cuit=OTRO_CUIT)])
def test_completar_preparado_antes_de_resolver_o_corregir_la_cabecera_no_retrocede_el_informe(
    conexion, resolucion,
):
    fecha = "2023-03-10"  # no coincide con el catálogo: el informe queda pendiente
    _cargar(conexion, DOC, fecha, _metrica("100"))
    reglas = ReportExtraction(report=ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date=fecha,
                                                evidence=_evidencia(1, "Portada")), metrics=[_metrica("100")])
    paquete = escribir.Paquete(reglas, Documento(DOC.ljust(64, "0"), "c0nf1g", (), (), ()),
                               reglas=reglas, comando="completar")
    preparado = escribir.preparar(conexion, "completar-anterior", DOC, paquete)
    _revisar(conexion, None, "confirmar" if resolucion is None else "corregir", resolucion, tipo="informe")
    with pytest.raises(ValueError, match="volvé a completar"):
        escribir.guardar_filas(conexion, preparado)
    assert contar_pendientes(conexion) == 0
    assert not conexion.execute("SELECT 1 FROM ejecucion WHERE ejecucion_id='completar-anterior'").fetchone()


def test_resolver_informe_sin_ruteo_guardado_revierte_el_catalogo_y_las_versiones(conexion):
    _cargar(conexion, DOC, "2023-03-10", _metrica("100"), _nota())
    anterior = dict(conexion.execute("SELECT * FROM calificacion ORDER BY version DESC LIMIT 1").fetchone())
    incompleta = anterior | {"version": anterior["version"] + 1, "confianza": "{}"}
    conexion.execute(f"INSERT INTO calificacion VALUES ({', '.join('?' for _ in incompleta)})",
                     tuple(incompleta.values()))
    with pytest.raises(ValueError, match="ruteo"):
        _revisar(conexion, None, "corregir", ResolucionInforme(fecha_publicacion="2023-03-10"),
                 tipo="informe")
    assert catalogo.fila(conexion, DOC)["fecha"] == "2023-03-15"
    assert len(historial(conexion, "metrica", _id(conexion, "ventas"))) == 2
    assert contar_pendientes(conexion) == 2


# --- Lecturas, holdout y catálogo ---

def test_holdout_excluido_de_todas_las_lecturas_y_rechazado_en_revision(repo, conexion, monkeypatch):
    doc_hold = _doc_id("2024-03-15", HOLDOUT_CUIT)
    sembrar(fila_catalogo(doc_hold, cuit=HOLDOUT_CUIT, split="holdout"))
    items_h = [_item(0, "Factores clave", "section_header"),
               _item(1, "Texto confidencial de holdout sobre liquidez.")]
    _cargar(conexion, DOC, "2023-03-15", _metrica("100"), _nota("AA(arg)", accion="upgraded"))
    _cargar(conexion, doc_hold, "2024-03-15", _metrica("999", senales=("monto_sin_escala",)),
            _nota("B(arg)", accion="downgraded"), items=items_h)
    oculto = conexion.execute("SELECT metrica_id FROM v_metrica_vigente WHERE doc_id = ?",
                              (doc_hold,)).fetchone()[0]
    csv_dir = repo / "artifacts/ingesta" / doc_hold / "c0nf1g" / "tablas"
    csv_dir.mkdir(parents=True)
    (csv_dir / "t1.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    with pytest.raises(ValueError, match="holdout"):
        _revisar(conexion, oculto, "confirmar", doc_id=doc_hold)
    resumen = resumen_corpus(conexion)
    assert (resumen["informes"], resumen["emisores"], resumen["datos_pendientes"]) == (1, 1, 0)
    assert [i["doc_id"] for i in listar_informes(conexion)] == [DOC]
    assert listar_pendientes(conexion) == [] and contar_pendientes(conexion) == 0
    assert buscar_en_informe(conexion, ConsultaTextoInforme(doc_id=doc_hold, texto="confidencial")) == []
    assert buscar_en_emisor(conexion, "confidencial", HOLDOUT_CUIT, "2025-01-01") == []
    assert ficha_emisor(conexion, HOLDOUT_CUIT)["informes"] == []
    assert [e["cuit"] for e in opciones_filtros(conexion)["emisores"]] == [CUIT]
    assert [e["doc_id"] for e in listar_alertas(conexion)["eventos_observables"]] == [DOC]
    assert historial(conexion, "metrica", oculto) == []
    assert tablas_ingesta_locales(doc_hold, "c0nf1g", conexion) == []

    monkeypatch.setenv("OVERSAIGHT_ENTORNO", "produccion")
    assert {i["doc_id"] for i in listar_informes(conexion)} == {DOC, doc_hold}
    assert contar_pendientes(conexion) == 2  # el CUIT de prueba del holdout no verifica: todo a revisión


def test_sin_catalogo_la_revision_no_lee_ni_escribe(repo, conexion):
    conexion.execute("DELETE FROM catalogo")
    for leer_algo in (lambda: listar_informes(conexion), lambda: listar_pendientes(conexion),
                      lambda: resumen_corpus(conexion),
                      lambda: buscar_en_informe(conexion, ConsultaTextoInforme(doc_id=DOC, pagina=1))):
        with pytest.raises(ValueError, match="cargar --catalogo"):
            leer_algo()
    with pytest.raises(ValueError, match="cargar --catalogo"):
        _revisar(conexion, None, "confirmar", tipo="informe")


def test_buscar_y_ficha_del_emisor_con_reexpresiones(conexion):
    d1, d2 = DOC, _doc_id("2024-03-15")
    items = [_item(0, "Analistas", "section_header"), _item(1, "Analista: María Pérez."),
             _item(2, "Factores relevantes", "section_header", pagina=2),
             _item(3, "La liquidez y calificación reflejan holgura.", pagina=2)]
    _cargar(conexion, d1, "2023-03-15",
            _metrica("2,5x", metric="deuda_total_ebitda", kind="times", moneda=None, cierre="2022-12"),
            _metrica("300", metric="ebitda", cierre="2022-12"), _nota("AA-(arg)"), items=items)
    _cargar(conexion, d2, "2024-03-15",
            _metrica("1,8x", metric="deuda_total_ebitda", kind="times", moneda=None, cierre="2023-12"),
            _metrica("340", metric="ebitda", cierre="2022-12"), _nota("AA(arg)", accion="upgraded"))

    sin_fijo = buscar_en_informe(conexion, ConsultaTextoInforme(doc_id=d1, texto="calificacion",
                                                                incluir_texto_fijo=False))
    assert len(sin_fijo) == 1 and "[calificación]" in sin_fijo[0]["extracto"]
    portada = buscar_en_informe(conexion, ConsultaTextoInforme(doc_id=d1, pagina=1))
    assert portada[0]["categoria"] == "administrativo"
    ficha = ficha_emisor(conexion, CUIT)
    assert [r["valor"] for r in ficha["ratios"]] == [Decimal("2.5"), Decimal("1.8")]
    assert set(ficha["montos_por_informe"]) == {d1, d2} and len(ficha["reexpresiones"]) == 1
    assert [i["estado"] for i in ficha["informes"]] == ["aprobado", "aprobado"]
    assert listar_alertas(conexion)["eventos_observables"][0]["tipo"] == "upgraded"


def _ejecucion(doc_id: str, cuit: str, calificadora: str, notches: dict[str, int], causas=()) -> dict:
    """El JSON de una ejecución del monitoreo (formato de D0j) con una nota por alcance y sus notches."""
    nota = {"tipo_instrumento": "issuer_long_term", "instrumento": "Emisor", "perspectiva": None}
    informe = {"calificadora": calificadora, "estado": "aprobado"}
    alerta = max(notches.values()) > 0
    datos = {"doc_id": doc_id, "alerta": alerta, "motivo": "downgrade" if alerta else "sin_cambio",
             "ejecutado_en": "2026-11-29T10:00:00", "mlflow_run_id": None, "duracion_s": 1.0,
             "nuevo": informe | {"cuit": cuit, "doc_id": doc_id, "fecha_publicacion": "2024-03-15",
                                 "notas": [nota | {"alcance_moneda": a, "nota": f"B{n}", "notches": n}
                                           for a, n in notches.items()]},
             "previos": [informe | {"doc_id": f"{doc_id}-ANT", "fecha_publicacion": "2023-03-15",
                                    "notas": [nota | {"alcance_moneda": a, "nota": "AA"} for a in notches]}],
             "modelo": {"modelo": "m"}, "versiones": {}}
    if not alerta:
        return datos
    return datos | {"causas": [{"enunciado": e, "doc_id": doc_id, "pagina": 2, "cita": f"Cita de {e}"}
                               for e in causas],
                    "causas_descartadas": [], "causas_propuestas": len(causas), "rondas_de_control": 1,
                    "resumen": {"texto": "Bajó.", "origen": "llm"}, "uso": {"llamadas": 1}}


def test_listar_alertas_da_una_por_informe_con_filtros_sin_holdout_y_causas_en_orden(repo, conexion):
    """Criterio 9 de D0j."""
    fix, moodys = _doc_id("2024-03-15"), _doc_id("2024-03-15", OTRO_CUIT).replace("FIX", "ML")
    sin_cambio, holdout = _doc_id("2023-03-15"), _doc_id("2024-03-15", HOLDOUT_CUIT)
    sembrar(fila_catalogo(moodys, cuit=OTRO_CUIT), fila_catalogo(holdout, cuit=HOLDOUT_CUIT, split="holdout"))
    for datos in [_ejecucion(fix, CUIT, "FIX SCR", {"local": 2, "foreign": 3, "unspecified": 0},
                             ["Segunda en ningún orden alfabético", "Además, la liquidez"]),
                  _ejecucion(moodys, OTRO_CUIT, "Moody's Local AR", {"local": 1}, ["Deuda"]),
                  _ejecucion(sin_cambio, CUIT, "FIX SCR", {"local": 0}),
                  _ejecucion(holdout, HOLDOUT_CUIT, "FIX SCR", {"local": 4}, ["Oculta"])]:
        ejecuciones.escribir(conexion, "run-1", datos)

    alertas = listar_alertas(conexion)["alertas"]
    assert sorted(a["doc_id"] for a in alertas) == sorted([fix, moodys])
    [de_fix] = [a for a in alertas if a["doc_id"] == fix]
    assert [(b["alcance_moneda"], b["notches"]) for b in de_fix["bajas"]] == [("local", 2), ("foreign", 3)]
    assert de_fix["notches_max"] == 3
    assert [(c["orden"], c["enunciado"]) for c in de_fix["causas"]] == [
        (1, "Segunda en ningún orden alfabético"), (2, "Además, la liquidez")]
    por_cuit = listar_alertas(conexion, FiltroAlertas(cuit=CUIT))["alertas"]
    por_calificadora = listar_alertas(conexion, FiltroAlertas(calificadora="Moody's Local AR"))["alertas"]
    assert ([a["doc_id"] for a in por_cuit], [a["doc_id"] for a in por_calificadora]) == ([fix], [moodys])


def test_una_alerta_sin_cuit_en_la_ejecucion_toma_el_del_informe(conexion):
    """Una corrida anterior a D0j (sin `nuevo.cuit`) muestra el emisor y entra en el filtro por CUIT."""
    doc = _doc_id("2024-03-15")
    _cargar(conexion, doc, "2024-03-15", _nota())
    datos = _ejecucion(doc, CUIT, "FIX SCR", {"local": 2}, ["Deuda"])
    del datos["nuevo"]["cuit"]
    ejecuciones.escribir(conexion, "run-1", datos)

    [alerta] = listar_alertas(conexion, FiltroAlertas(cuit=CUIT))["alertas"]
    assert (alerta["doc_id"], alerta["cuit"], alerta["nombre"]) == (doc, CUIT, "Emisor SA")


def test_listar_alertas_en_una_base_sin_el_monitoreo_no_falla_y_da_los_eventos(conexion):
    """Una base que la web no migró (copiada encima con la app abierta): sin `v_alerta`, sin alertas."""
    doc = _doc_id("2024-03-15")
    _cargar(conexion, doc, "2024-03-15", _nota(accion="upgraded"))
    conexion.execute("DROP VIEW v_alerta")

    resultado = listar_alertas(conexion)
    assert (resultado["monitoreo"], resultado["alertas"]) == (False, [])
    assert [e["doc_id"] for e in resultado["eventos_observables"]] == [doc]


def test_registro_del_deploy_none_sin_archivo_y_sus_campos_con_archivo(repo):
    assert leer_despliegue() is None

    registro = {"rama": "main", "commit": "4ef58b4" + "0" * 33, "titulo": "docs: sin reextracción",
                "fecha_commit": "2026-11-29T12:10:00-03:00", "desplegado_en": "2026-11-29T12:14:03-03:00"}
    rutas.despliegue().parent.mkdir(parents=True)
    rutas.despliegue().write_text(json.dumps(registro), encoding="utf-8")
    assert leer_despliegue() == registro


# --- Lo que encontró la revisión independiente ---

def _completar(conexion, *metricas):
    """`completar` con esas métricas (lo que dejó el LLM) sobre las reglas de `_con_derivado`."""
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2023-03-15",
                      evidence=_evidencia(1, "Portada"))
    reglas = ReportExtraction(report=info, metrics=[_metrica("1.000", columna="2023"),
                                                    _metrica("300", metric="ebitda", columna="2023"),
                                                    _metrica("600", metric="deuda_total", columna="2023")])
    completada = ratios.agregar_derivados(reglas.model_copy(update={"metrics": list(metricas)}))
    escribir.guardar(conexion, str(uuid.uuid4()), DOC, escribir.Paquete(
        completada, Documento(DOC.ljust(64, "0"), "c0nf1g", (), (), ()), reglas=reglas, comando="completar"))


def test_completar_no_pisa_lo_que_reviso_una_persona_aunque_el_llm_traiga_otra_cosa(conexion):
    ebitda, ventas, margen = _con_derivado(conexion)
    _revisar(conexion, ventas, "corregir", CorreccionMetrica(valor_literal="1.500"))

    llm = _metrica("1.200", columna="2023").model_copy(update={"metodo_extraccion": "llm"})
    _completar(conexion, llm, _metrica("300", metric="ebitda", columna="2023"),
               _metrica("600", metric="deuda_total", columna="2023"))

    assert _vigente(conexion, ventas) == (Decimal(1500), "revisado", "revision")
    assert _vigente(conexion, margen) == (Decimal(20), "aprobado", "calculo")


def test_la_calculadora_no_recalcula_un_derivado_que_corrigio_una_persona(conexion):
    ebitda, ventas, margen = _con_derivado(conexion)
    _revisar(conexion, margen, "corregir", CorreccionMetrica(valor_literal="25"))

    _revisar(conexion, ventas, "corregir", CorreccionMetrica(valor_literal="1.500"))

    assert _vigente(conexion, margen) == (Decimal(25), "revisado", "revision")


@pytest.mark.parametrize(("distinto", "correccion", "operando"), [
    ({"period_end": "2023-06"}, {"fecha_cierre": "2023-06"}, "ebitda"),
    ({"period_months": 6}, {"meses": 12}, "ventas"),
    ({"period_type": "ltm"}, {"tipo_periodo": "fiscal_year"}, "ventas"),
])
def test_d07g_periodos_desde_la_extraccion_hasta_la_revision(conexion, distinto, correccion, operando):
    venta = _metrica("1.000", columna="2023", senales=("monto_sin_escala",)).model_copy(update=distinto)
    eb = _metrica("300", metric="ebitda", columna="2023")
    _cargar(conexion, DOC, "2023-03-15", venta, eb, derivados=True)
    assert not conexion.execute("SELECT 1 FROM metrica WHERE origen='derived'").fetchall()
    [aviso] = avisos_periodo(conexion, DOC)
    assert set(aviso["operandos"]) == {_id(conexion, "ventas"), _id(conexion, "ebitda")}
    assert all(campo in aviso["mensaje"] for campo in ("ventas", "ebitda", "margen_ebitda"))
    _revisar(conexion, _id(conexion, operando), "corregir", correccion)
    assert avisos_periodo(conexion, DOC) == []
    margen = _id(conexion, "margen_ebitda")
    assert _vigente(conexion, margen)[0] == Decimal(30)
    historia = historial(conexion, "metrica", margen)
    assert historia[0]["etapa"] == "calculo" and len(json.loads(historia[0]["evidencia"])) == 2
    assert historia[-1]["ruteo"] == ("revisar" if operando == "ebitda" else "aprobar")
    _revisar(conexion, _id(conexion, "ventas"), "corregir", {"fecha_cierre": "2024-06"})
    assert _vigente(conexion, margen)[0] is None and avisos_periodo(conexion, DOC)
    _revisar(conexion, _id(conexion, "ebitda"), "corregir", {"fecha_cierre": "2024-06"})
    assert _vigente(conexion, margen)[0] == Decimal(30) and avisos_periodo(conexion, DOC) == []
    ids = conexion.execute("SELECT DISTINCT metrica_id FROM metrica WHERE origen='derived'")
    assert [f[0] for f in ids] == [margen]


def test_d07g_completar_invalida_y_recupera_el_mismo_derivado(conexion):
    _, _, margen = _con_derivado(conexion)
    venta = _metrica("1.000", columna="2023")
    eb = _metrica("300", metric="ebitda", columna="2023")
    deuda = _metrica("600", metric="deuda_total", columna="2023")
    cambio = {"period_end": "2023-06", "metodo_extraccion": "llm"}
    _completar(conexion, venta.model_copy(update=cambio), eb, deuda)
    assert _vigente(conexion, margen)[0] is None
    _completar(conexion, venta.model_copy(update=cambio), eb.model_copy(update=cambio), deuda)
    assert _vigente(conexion, margen)[0] == Decimal(30)
    ids = conexion.execute("SELECT DISTINCT metrica_id FROM metrica WHERE concepto='margen_ebitda'")
    assert [f[0] for f in ids] == [margen]


@pytest.mark.parametrize("compatibles", [True, False])
def test_d07g_alta_del_ratio_al_completar_con_una_revision_previa(conexion, compatibles):
    venta = _metrica("1.000", columna="2023", cierre="2023-06")
    eb = _metrica("300", metric="ebitda", columna="2023")
    _cargar(conexion, DOC, "2023-03-15", venta, eb, derivados=True)
    correccion = {"valor_literal": "2.000"} if compatibles else {"fecha_cierre": "2023-09"}
    _revisar(conexion, _id(conexion, "ventas"), "corregir", correccion)
    reporte = ReportInfo(agency="FIX SCR", report_date="2023-03-15", evidence=_evidencia())
    reglas = ReportExtraction(report=reporte, metrics=[venta, eb])
    if compatibles:
        eb = eb.model_copy(update={"period_end": "2023-06", "metodo_extraccion": "llm"})
    else:
        venta = venta.model_copy(update={"period_end": "2023-12", "metodo_extraccion": "llm"})
    leida = ratios.agregar_derivados(reglas.model_copy(update={"metrics": [venta, eb]}))
    paquete = escribir.Paquete(leida, Documento(DOC.ljust(64, "0"), "c0nf1g", (), (), ()), reglas=reglas,
                               comando="completar")
    escribir.guardar(conexion, "completar", DOC, paquete)
    assert bool(avisos_periodo(conexion, DOC)) != compatibles
    if compatibles:
        margen = _id(conexion, "margen_ebitda")
        assert _vigente(conexion, margen)[0] == Decimal(15)
        antes = historial(conexion, "metrica", margen)
        escribir.guardar(conexion, "reintento", DOC, paquete)
        assert historial(conexion, "metrica", margen) == antes
    else:
        assert not conexion.execute("SELECT 1 FROM metrica WHERE origen='derived'").fetchall()


@pytest.mark.parametrize("caso", ["publicado", "ambiguo", "denominador_negativo", "revisado", "descartado"])
def test_d07g_respeta_la_procedencia_del_margen(conexion, caso):
    ventas = _metrica("-1.000" if caso == "denominador_negativo" else "1.000", columna="2023")
    eb = _metrica("300", metric="ebitda", columna="2023")
    datos = [ventas, eb]
    if caso in ("publicado", "ambiguo"):
        datos[0] = ventas.model_copy(update={"period_end": "2023-06"})
        if caso == "publicado":
            publicado = _metrica("30", metric="margen_ebitda", kind="percent", columna="2023")
            datos.append(publicado.model_copy(update={"evidence": [
                publicado.evidence[0].model_copy(update={"bloque_ref": "#/tables/1"})]}))
        else:
            datos.append(ventas)
    _cargar(conexion, DOC, "2023-03-15", *datos, derivados=True)
    if caso in ("revisado", "descartado"):
        margen = _id(conexion, "margen_ebitda")
        _revisar(conexion, margen, "confirmar" if caso == "revisado" else "no_esta")
        previa = historial(conexion, "metrica", margen)
        _revisar(conexion, _id(conexion, "ebitda"), "corregir", {"fecha_cierre": "2023-06"})
        assert historial(conexion, "metrica", margen) == previa
        [aviso] = avisos_periodo(conexion, DOC)
        assert "revisión humana" in aviso["mensaje"]
    else:
        if caso == "publicado":
            _revisar(conexion, _id(conexion, "ventas"), "corregir", {"fecha_cierre": "2023-12"})
        elif caso == "denominador_negativo":
            _revisar(conexion, _id(conexion, "ventas"), "corregir", {"valor_literal": "1.000"})
        assert not conexion.execute("SELECT 1 FROM metrica WHERE origen='derived'").fetchall()


def test_corregir_pagina_y_cita_actualiza_la_evidencia(conexion):
    _cargar(conexion, DOC, "2023-03-15", _metrica("5", metric="ebitda", senales=("monto_sin_escala",)))
    dato_id = _id(conexion, "ebitda")

    _revisar(conexion, dato_id, "corregir", CorreccionMetrica(pagina=7, cita="EBITDA 5 millones"))

    evidencia = json.loads(conexion.execute("SELECT evidencia FROM v_metrica_vigente").fetchone()[0])
    assert (evidencia[0]["page"], evidencia[0]["quote"]) == (7, "EBITDA 5 millones")


def test_en_un_informe_aprobado_se_corrige_el_nombre_pero_no_el_cuit_ni_la_fecha(conexion):
    _cargar(conexion, DOC, "2023-03-15", _metrica("100"))
    cabecera = "SELECT cuit, fecha FROM catalogo WHERE doc_id = ?"
    catalogo_antes = conexion.execute(cabecera, (DOC,)).fetchone()[:]

    _revisar(conexion, None, "corregir", ResolucionInforme(nombre_impreso="Otro Nombre SA"), tipo="informe")
    # Ningún dato espera por el informe: con otra cabecera, su ruteo quedaría desactualizado.
    for correccion in (ResolucionInforme(cuit=OTRO_CUIT), ResolucionInforme(fecha_publicacion="2023-03-10")):
        with pytest.raises(ValueError, match="solo en un informe pendiente"):
            _revisar(conexion, None, "corregir", correccion, tipo="informe")

    assert ficha_emisor(conexion, CUIT)["nombre"] == "Otro Nombre SA"
    assert conexion.execute(cabecera, (DOC,)).fetchone()[:] == (
        catalogo_antes)
