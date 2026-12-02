"""Tests unitarios del staging de lo pendiente: criterios 1 a 3, 5 y 6 de D05 y su segunda revisión."""
from contextlib import closing
from decimal import Decimal

import pytest
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item

from oversaight import base, ratios, router, vigilancia
from oversaight.base import escribir
from oversaight.documento import Documento
from oversaight.revision import (
    CorreccionMetrica,
    SolicitudRevision,
    listar_pendientes,
    registrar_revision,
)
from oversaight.schema import Evidence, MetricObservation, ReportExtraction, ReportInfo, Revision

DOC = _doc_id("2023-03-15")
VERSION = "openrouter:x|perfil abc|respondio x"
VIGENTES = ("v_hecho_vigente", "v_nota_vigente", "v_factor_vigente")


def _clave_null(tipo: str, sorteada: bool) -> str:
    """Una clave de pedido `null` que el sorteo de la configuración por defecto toma (o no) para revisar."""
    semilla, tasa = router.ConfigAutonomia().semilla, router.ConfigAutonomia().tasa_muestra_null
    idx = 0
    while router.sorteado(semilla, DOC, f"null|{tipo}|metrics.ebitda||#{idx}", tasa) is not sorteada:
        idx += 1
    return f"null|{tipo}|metrics.ebitda||#{idx}"


def _nulo(clave: str, marca: str = "null_confirmado", tipo: str = "metricas") -> router.EntradaNull:
    tipo_dato = {"metricas": "metrica", "atributos": "nota"}[tipo]
    campo = "metrics.ebitda" if tipo == "metricas" else "ratings"
    return router.EntradaNull(clave, tipo, tipo_dato, campo, marca, "FIX SCR", VERSION)


def _paquete(metricas=(), nulos=(), confianza=None):
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2023-03-15",
                      evidence=_evidencia(1, "Portada", "#/texts/0"))
    ext = ratios.agregar_derivados(ReportExtraction(report=info, metrics=list(metricas)))
    doc = Documento(DOC.ljust(64, "0"), "c0nf1g", (), (_item(0, "Portada"),), ())
    return escribir.Paquete(ext, doc, confianza, nulos_llm=tuple(nulos))


def _guardar(conexion, metricas=(), nulos=(), confianza=None):
    escribir.guardar(conexion, "run-1", DOC, _paquete(metricas, nulos, confianza))


def _revisar(conexion, clave: str, accion: str, correccion=None, revisor: str = "ana"):
    return registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave, tipo_dato="metrica", accion=accion, revisor=revisor, correccion=correccion,
    ))


def test_criterio_1_cada_null_en_revision_deja_una_fila_en_pendiente(conexion):
    agotado = "null|metricas|metrics.ebitda||#agotado"
    _guardar(conexion, nulos=[
        _nulo(_clave_null("metricas", True)), _nulo(_clave_null("metricas", False)),
        _nulo(agotado, "llm_agotado"), _nulo("null|atributos|ratings||x", "llm_agotado", "atributos"),
    ])
    filas = conexion.execute(
        "SELECT clave, tipo_dato, ruta, motivo, grupo, version, dato ->> '$.metric' AS metric "
        "FROM pendiente WHERE ruta LIKE 'null:%' ORDER BY motivo").fetchall()
    assert [(f["clave"], f["motivo"]) for f in filas] == [
        (agotado, "llm_agotado"), (_clave_null("metricas", True), "muestra_null")]
    assert {(f["tipo_dato"], f["ruta"], f["grupo"], f["version"], f["metric"]) for f in filas} == {
        ("metrica", "null:metrics.ebitda", "FIX SCR · metrica · null", VERSION, "ebitda")}


def test_criterio_2_corregir_un_null_lo_vuelve_vigente_y_sobrevive_al_reproceso(conexion):
    clave = _clave_null("metricas", True)
    _guardar(conexion, nulos=[_nulo(clave)])
    for tabla in VIGENTES:
        assert conexion.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0] == 0  # noqa: S608
    with pytest.raises(ValueError, match="confirmar"):
        _revisar(conexion, clave, "confirmar")
    with pytest.raises(ValueError, match="página y cita"):
        _revisar(conexion, clave, "corregir", CorreccionMetrica(valor=Decimal("12.5")))
    with pytest.raises(ValueError, match="valor"):
        _revisar(conexion, clave, "corregir", CorreccionMetrica(pagina=4, cita="EBITDA 12,5"))

    _revisar(conexion, clave, "corregir", CorreccionMetrica(
        valor=Decimal("12.5"), fecha_cierre="2023-12", meses=12, pagina=4, cita="EBITDA 12,5"))
    consulta = "SELECT concepto, valor, pagina, cita FROM v_hecho_vigente WHERE clave = ?"
    esperado = ("ebitda", "12.5", 4, "EBITDA 12,5")
    assert tuple(conexion.execute(consulta, (clave,)).fetchone()) == esperado
    motivo = conexion.execute("SELECT motivo FROM decision WHERE clave = ?", (clave,)).fetchone()[0]
    assert motivo == "muestra_null"

    _guardar(conexion, nulos=[_nulo(clave)])
    assert tuple(conexion.execute(consulta, (clave,)).fetchone()) == esperado

    _revisar(conexion, clave, "no_esta")
    assert conexion.execute(consulta, (clave,)).fetchone() is None


def test_criterio_3_la_cola_va_por_puntaje_con_lo_que_no_tiene_primero(conexion):
    metricas = [MetricObservation(
        metric=nombre, label_original=nombre, value_raw="10", kind="currency", currency="ARS",
        scale="millones", period_end="2023-12", period_months=12, period_type="fiscal_year",
        metodo_extraccion="regla",
        revision=Revision(estado="pendiente", senales=["monto_sin_escala"]), evidence=_evidencia(),
    ) for nombre in ("ventas", "ebitda", "deuda_total")]
    confianza = {f"metrics[{i}]": {"senales": [], "faltantes": [], "puntaje": p}
                 for i, p in enumerate((0.9, 0.2, 0.5))}
    _guardar(conexion, metricas, [_nulo(_clave_null("metricas", True))], confianza)
    assert [i["puntaje"] for i in listar_pendientes(conexion)] == [None, 0.2, 0.5, 0.9]


def _operando(metric: str, literal: str, cita: str) -> MetricObservation:
    """Un operando de la tabla «Resumen Financiero» de la pág. 13, sin moneda ni escala (caso PLUSPETROL)."""
    return MetricObservation(
        metric=metric, label_original=metric, value_raw=literal, kind="currency", period_raw="dic-24",
        period_end="2024-12", period_months=12, period_type="fiscal_year", metodo_extraccion="regla",
        evidence=[Evidence(page=13, quote=cita, bloque_ref="#/tables/5", column="dic-24")],
    )


def _con_derivado(conexion) -> tuple[str, str, str]:
    _guardar(conexion, [_operando("deuda_total", "2.289", "Deuda 2.289"),
                        _operando("flujo_caja_operativo", "207", "FCO 207")])
    claves = dict(conexion.execute("SELECT concepto, clave FROM hecho").fetchall())
    return claves["deuda_total"], claves["flujo_caja_operativo"], claves["cfo_deuda"]


def _valor_vigente(conexion, clave: str) -> Decimal | None:
    fila = conexion.execute("SELECT valor FROM v_hecho_vigente WHERE clave = ?", (clave,)).fetchone()
    return None if fila is None else Decimal(fila[0]).quantize(Decimal("0.01"))


def test_criterio_5_corregir_un_operando_recalcula_el_derivado(conexion):
    deuda, cfo, derivado = _con_derivado(conexion)
    assert _valor_vigente(conexion, derivado) == Decimal("9.04")

    _revisar(conexion, deuda, "corregir", CorreccionMetrica(valor=Decimal("1747")))
    assert _valor_vigente(conexion, derivado) == Decimal("11.85")
    calc = conexion.execute("SELECT decision, motivo, grupo, version, senales_vistas FROM decision "
                            "WHERE clave = ? AND revisor = 'calculadora'", (derivado,)).fetchall()
    assert [tuple(c) for c in calc] == [("corregir", None, None, None, "[]")]

    _revisar(conexion, cfo, "no_esta")
    assert _valor_vigente(conexion, derivado) is None
    assert conexion.execute("SELECT COUNT(*) FROM v_hecho_vigente").fetchone()[0] == 1


def test_criterio_6_la_calculadora_no_es_una_etiqueta(conexion, repo):
    deuda, _, derivado = _con_derivado(conexion)
    grupo = "FIX SCR · metrica · regla"
    conexion.execute(
        "INSERT INTO decision (doc_id, clave, decision, revisor, revisado_en, motivo, grupo, version) "
        "VALUES (?, ?, 'confirmar', 'ana', '2026-12-01T10:00:00', 'auditoria_azar', ?, ?)",
        (DOC, derivado, grupo, VERSION))
    conexion.commit()
    antes = (router.gate_desde_base(conexion), vigilancia.ventana_auditoria(conexion, grupo, VERSION))

    _revisar(conexion, deuda, "corregir", CorreccionMetrica(valor=Decimal("1747")))
    assert conexion.execute("SELECT COUNT(*) FROM decision WHERE revisor = 'calculadora'").fetchone()[0] == 1
    despues = (router.gate_desde_base(conexion), vigilancia.ventana_auditoria(conexion, grupo, VERSION))
    assert despues == antes
    assert (antes[1].n, antes[1].errores) == (1, 0)


def test_criterio_5_la_calculadora_no_aprueba_lo_pendiente_ni_pisa_un_no_esta(conexion):
    deuda, _, derivado = _con_derivado(conexion)
    _revisar(conexion, deuda, "corregir", CorreccionMetrica(valor=Decimal("1747")))
    assert _valor_vigente(conexion, derivado) == Decimal("11.85")

    # Al reprocesar, el derivado cae en `pendiente` (operando pendiente): sin decisión humana no está vigente.
    pendiente = _operando("deuda_total", "2.289", "Deuda 2.289").model_copy(
        update={"revision": Revision(estado="pendiente", senales=["monto_sin_escala"])})
    _guardar(conexion, [pendiente, _operando("flujo_caja_operativo", "207", "FCO 207")])
    assert _valor_vigente(conexion, derivado) is None
    assert derivado in {i["clave"] for i in listar_pendientes(conexion)}

    # Un `no_esta` humano sobre el derivado se respeta al volver a corregir un operando.
    _revisar(conexion, derivado, "no_esta")
    _revisar(conexion, deuda, "corregir", CorreccionMetrica(valor=Decimal("1500")))
    assert _valor_vigente(conexion, derivado) is None


def test_corregir_un_null_a_cero_y_la_correccion_sobrevive_aunque_no_salga_sorteado(conexion):
    clave = _clave_null("metricas", False)
    _guardar(conexion, nulos=[_nulo(clave, "llm_agotado")])
    with closing(base.lectura()) as lectura:
        filas = escribir.preparar(lectura, "run-2", DOC, _paquete(nulos=[_nulo(clave)]))
    with closing(base.escritura()) as web:
        _revisar(web, clave, "corregir", CorreccionMetrica(
            valor=Decimal("0"), fecha_cierre="2023-12", meses=12, pagina=4, cita="EBITDA 0"))
    assert _valor_vigente(conexion, clave) == Decimal("0")

    # La web corrigió el dato después de preparar las filas. Debe recuperarse bajo el bloqueo de escritura.
    escribir.guardar_filas(conexion, filas)
    assert _valor_vigente(conexion, clave) == Decimal("0")
    motivo = conexion.execute("SELECT motivo FROM pendiente WHERE clave = ?", (clave,)).fetchone()[0]
    assert motivo == "llm_agotado"


def _vista(conexion, clave: str) -> tuple:
    return tuple(conexion.execute("SELECT valor, estado_revision, metodo_extraccion, pagina, cita "
                                  "FROM v_hecho_vigente WHERE clave = ?", (clave,)).fetchone())


def test_la_calculadora_no_se_muestra_como_humana_y_conserva_pagina_y_cita(conexion):
    deuda, _, derivado = _con_derivado(conexion)
    _revisar(conexion, derivado, "corregir", CorreccionMetrica(pagina=11, cita="CFO / deuda 9,04"))
    _revisar(conexion, deuda, "corregir", CorreccionMetrica(valor=Decimal("1747")))
    valor, estado, metodo, pagina, cita = _vista(conexion, derivado)
    assert Decimal(valor).quantize(Decimal("0.01")) == Decimal("11.85")
    assert (estado, metodo) == ("automatico", "regla")
    assert (pagina, cita) == (11, "CFO / deuda 9,04")


def _con_derivado_pendiente(conexion) -> tuple[str, str, str]:
    """Operandos y derivado en `pendiente` (operandos sin escala), sin decisión humana."""
    revision = Revision(estado="pendiente", senales=["monto_sin_escala"])
    pendientes = [o.model_copy(update={"revision": revision})
                  for o in (_operando("deuda_total", "2.289", "Deuda 2.289"),
                            _operando("flujo_caja_operativo", "207", "FCO 207"))]
    _guardar(conexion, pendientes)
    claves = dict(conexion.execute("SELECT dato ->> '$.metric', clave FROM pendiente "
                                   "WHERE tipo_dato = 'metrica'").fetchall())
    return claves["deuda_total"], claves["flujo_caja_operativo"], claves["cfo_deuda"]


def test_un_derivado_aprobado_con_un_operando_sin_revisar_queda_marcado(conexion):
    deuda, cfo, derivado = _con_derivado_pendiente(conexion)
    _revisar(conexion, derivado, "confirmar")
    _revisar(conexion, deuda, "corregir", CorreccionMetrica(valor=Decimal("1747")))
    assert _vista(conexion, derivado)[1:3] == ("operando_sin_revisar", "regla")
    assert _valor_vigente(conexion, derivado) == Decimal("11.85")

    # Cuando una persona revisa el otro operando, el derivado se recalcula y pierde la marca.
    _revisar(conexion, cfo, "confirmar")
    assert _vista(conexion, derivado)[1] == "automatico"
    assert _valor_vigente(conexion, derivado) == Decimal("11.85")


def test_un_derivado_pendiente_muestra_el_recalculado_y_confirmarlo_es_corregir(conexion):
    deuda, _, derivado = _con_derivado_pendiente(conexion)
    _revisar(conexion, deuda, "corregir", CorreccionMetrica(valor=Decimal("1747")))
    assert _valor_vigente(conexion, derivado) is None
    item = next(i for i in listar_pendientes(conexion) if i["clave"] == derivado)
    assert item["revisor"] == "calculadora"
    assert Decimal(item["campos_corregidos"]["valor"]).quantize(Decimal("0.01")) == Decimal("11.85")

    assert _revisar(conexion, derivado, "confirmar").accion == "corregir"
    assert _valor_vigente(conexion, derivado) == Decimal("11.85")
    assert _vista(conexion, derivado)[1:3] == ("corregido", "humano")


def test_nadie_firma_como_calculadora():
    with pytest.raises(ValueError, match="reservado"):
        SolicitudRevision(doc_id=DOC, clave="x", tipo_dato="metrica", accion="no_esta",
                          revisor=" Calculadora ")
