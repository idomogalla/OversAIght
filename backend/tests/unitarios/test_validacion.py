"""Tests unitarios de `oversaight.validacion` (criterio 2 de D02)."""
import pytest

from oversaight import escalas, perfiles
from oversaight.documento import Celda, Documento, Item, Tabla
from oversaight.schema import (
    Evidence,
    MetricObservation,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)
from oversaight.validacion import validar, validar_evidencia


def _doc_simple() -> Documento:
    tabla = Tabla(
        bloque_ref="#/tables/0",
        filas=(
            (
                Celda("Resumen Financiero (millones de ARS)", 0, 0, True, False, None),
                Celda("dic-23 12 meses", 0, 1, True, False, None),
                Celda("dic-22 12 meses", 0, 2, True, False, None),
            ),
            (
                Celda("EBITDA", 1, 0, False, True, None),
                Celda("16.023", 1, 1, False, False, None),
                Celda("10.716", 1, 2, False, False, None),
            ),
        ),
        paginas_por_fila=(1, 1),
        procedencia=((1, (0.0, 0.0, 10.0, 10.0)),),
        capa="body",
        orden=0,
    )
    items = (
        Item("Emisor Prueba S.A.", "text", 1, "#/texts/0", None, "body", 1),
        Item("Emisor de Largo Plazo: AA(arg)", "text", 2, "#/texts/1", None, "body", 2),
    )
    return Documento("0" * 64, "cfg", (), items, (tabla,))


def _metrica(
    pagina=1, cita="EBITDA | 16.023", valor="16.023", cierre="2023-12", meses=12, tipo="fiscal_year",
):
    return MetricObservation(
        metric="ebitda",
        label_original="EBITDA",
        value_raw=valor,
        kind="currency",
        currency="ARS",
        scale="millones",
        period_raw="dic-23 12 meses",
        period_end=cierre,
        period_months=meses,
        period_type=tipo,
        metodo_extraccion="regla",
        evidence=[Evidence(page=pagina, quote=cita, bloque_ref="#/tables/0")],
    )


def test_cita_inexistente_bloquea_y_otra_pagina_manda_a_revision():
    doc = _doc_simple()
    inexistente = validar_evidencia(doc, Evidence(page=1, quote="Texto inexistente en informe"), "metrics[0]")
    otra_pagina = validar_evidencia(
        doc, Evidence(page=1, quote="Emisor de Largo Plazo: AA(arg)"), "ratings[0]",
    )

    assert [(i.codigo, i.severidad) for i in inexistente] == [("quote_not_found", "bloquea")]
    assert [(i.codigo, i.severidad) for i in otra_pagina] == [("quote_wrong_page", "revision")]


def test_tabla_partida_entre_paginas_acepta_cita_en_cualquiera_de_sus_paginas():
    tabla_partida = Tabla(
        bloque_ref="#/tables/0",
        filas=(
            (Celda("Resumen", 0, 0, True, False, None), Celda("dic-23 12 meses", 0, 1, True, False, None)),
            (Celda("EBITDA", 1, 0, False, True, None), Celda("16.023", 1, 1, False, False, None)),
            (Celda("Deuda total", 2, 0, False, True, None), Celda("25.000", 2, 1, False, False, None)),
        ),
        paginas_por_fila=(2, 2, 3),
        procedencia=((2, (0.0, 0.0, 10.0, 10.0)), (3, (0.0, 0.0, 10.0, 10.0))),
        capa="body",
        orden=0,
    )
    items = (Item("Portada", "text", 1, "#/texts/0", None, "body", 0),)
    doc = Documento("0" * 64, "cfg", (), items, (tabla_partida,))
    ev = Evidence(page=2, quote="Deuda total | 25.000", bloque_ref="#/tables/0")

    assert validar_evidencia(doc, ev, "metrics[0]") == []


@pytest.mark.parametrize(
    ("metrica", "codigo", "severidad"),
    [
        (_metrica(pagina=9), "page_out_of_range", "bloquea"),
        (_metrica(valor="99.999"), "value_not_on_page", "bloquea"),
        (_metrica(cierre="2022-12"), "value_wrong_column", "revision"),
        (_metrica(meses=12, tipo="interim"), "interim_12m", "revision"),
        (_metrica(meses=6, tipo="fiscal_year"), "short_fiscal_year", "revision"),
        (_metrica(valor="NA"), "value_missing", "revision"),
    ],
)
def test_validacion_metricas_por_codigo_y_severidad(metrica, codigo, severidad):
    doc = _doc_simple()
    variante = perfiles.cargar()[0].variantes[0]
    ext = ReportExtraction(
        report=ReportInfo(
            issuer_name="Emisor Prueba S.A.",
            agency="FIX SCR",
            report_date="2024-03-15",
            evidence=[Evidence(page=1, quote="Emisor Prueba S.A.")],
        ),
        metrics=[metrica],
    )
    incidencias = validar(ext, doc, variante, escalas.cargar()).get("metrics[0]", [])
    assert (codigo, severidad) in [(i.codigo, i.severidad) for i in incidencias]


@pytest.mark.parametrize(("valor", "cierre", "meses", "tipo", "mal_columna"), [
    ("100", "2023-12", 12, "fiscal_year", False),  # bloque anual, con el encabezado de su bloque
    ("50", "2024-06", 6, "interim", False),  # bloque interino
    ("50", "2023-12", 12, "fiscal_year", True),  # valor del interino con el período del anual
])
def test_la_columna_se_valida_con_el_encabezado_de_su_bloque(valor, cierre, meses, tipo, mal_columna):
    def fila(n, rotulo, *celdas):
        return (Celda(rotulo, n, 0, False, False, None),
                *(Celda(t, n, i, False, False, None) for i, t in enumerate(celdas, 1)))
    tabla = Tabla(
        bloque_ref="#/tables/0",
        filas=(fila(0, "Resumen (millones de ARS)", "dic-23 12 meses", "dic-22 12 meses"),
               fila(1, "EBITDA", "100", "90"),
               fila(2, "Período", "jun-24 6 meses", "jun-23 6 meses"),
               fila(3, "EBITDA", "50", "40")),
        paginas_por_fila=(1, 1, 1, 1), procedencia=((1, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=0,
    )
    doc = Documento("0" * 64, "cfg", (), (), (tabla,))
    m = _metrica(cita=f"EBITDA | {valor}", valor=valor, cierre=cierre, meses=meses, tipo=tipo)
    ext = ReportExtraction(report=ReportInfo(issuer_name="E", agency="FIX SCR", report_date="2024-08-15",
                                             evidence=[Evidence(page=1, quote="EBITDA")]), metrics=[m])
    incidencias = validar(ext, doc, perfiles.cargar()[0].variantes[0]).get("metrics[0]", [])
    assert ("value_wrong_column" in [i.codigo for i in incidencias]) is mal_columna


def test_validacion_ambiguo_kind_evidence_unverifiable_y_derivado():
    doc = _doc_simple()
    tabla_amb = Tabla(
        bloque_ref="#/tables/0",
        filas=(
            (Celda("Resumen Financiero (millones de ARS)", 0, 0, True, False, None),
             Celda("dic-23 12 meses", 0, 1, True, False, None)),
            (Celda("EBITDA", 1, 0, False, True, None), Celda("2.4885", 1, 1, False, False, None)),
        ),
        paginas_por_fila=(1, 1), procedencia=((1, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=0,
    )
    items_amb = (Item("Sin texto pág 2", "text", 2, "#/texts/0", None, "body", 0),)
    doc_amb = Documento("0" * 64, "cfg", (), items_amb, (tabla_amb,))
    items_p1_p3 = (
        Item("Portada", "text", 1, "#/texts/0", None, "body", 0),
        Item("Anexo", "text", 3, "#/texts/1", None, "body", 1),
    )
    doc_vacia_p2 = Documento("0" * 64, "cfg", (), items_p1_p3, (tabla_amb,))
    inc_unv = validar_evidencia(doc_vacia_p2, Evidence(page=2, quote="Algo"), "metrics[0]")
    assert [(i.codigo, i.severidad) for i in inc_unv] == [("evidence_unverifiable", "revision")]
    m_amb = _metrica(valor="2.4885", cita="EBITDA | 2.4885")
    m_kind = MetricObservation(
        metric="margen_ebitda", label_original="Margen", value_raw="16.023", kind="currency",
        currency="ARS", scale="millones", period_raw="dic-23 12 meses", period_end="2023-12",
        period_months=12, period_type="fiscal_year", metodo_extraccion="regla",
        evidence=[Evidence(page=1, quote="EBITDA | 16.023", bloque_ref="#/tables/0")],
    )
    m_der = MetricObservation(
        metric="ebitda", label_original="EBITDA", value_raw="99.999", kind="currency",
        currency="ARS", scale="millones", period_raw="dic-23 12 meses", period_end="2023-12",
        period_months=12, period_type="fiscal_year", origin="derived", metodo_extraccion="regla",
        evidence=[Evidence(page=1, quote="EBITDA | 16.023", bloque_ref="#/tables/0")],
    )
    rep = ReportInfo(issuer_name="Emisor Prueba S.A.", agency="FIX SCR", report_date="2024-03-15",
                     evidence=[Evidence(page=1, quote="Resumen Financiero (millones de ARS)")])
    inc_amb = validar(ReportExtraction(report=rep, metrics=[m_amb]), doc_amb).get("metrics[0]", [])
    assert ("value_ambiguous", "revision") in [(i.codigo, i.severidad) for i in inc_amb]
    inc_kd = validar(ReportExtraction(report=rep, metrics=[m_kind, m_der]), doc).get("metrics[0]", [])
    assert ("kind_mismatch", "revision") in [(i.codigo, i.severidad) for i in inc_kd]
    inc_der = validar(ReportExtraction(report=rep, metrics=[m_der]), doc).get("metrics[1]", [])
    assert all(i.codigo != "value_not_on_page" for i in inc_der)


def test_validacion_nota_fuera_de_escala_y_nota_no_en_evidencia():
    doc = _doc_simple()
    variante = perfiles.cargar()[0].variantes[0]
    ext = ReportExtraction(
        report=ReportInfo(
            issuer_name="Emisor Prueba S.A.",
            agency="FIX SCR",
            report_date="2024-03-15",
            evidence=[Evidence(page=1, quote="Emisor Prueba S.A.")],
        ),
        ratings=[
            RatingObservation(
                instrument="Emisor de Largo Plazo",
                instrument_type="issuer_long_term",
                currency_scope="local",
                rating="ZZZ(arg)",
                metodo_extraccion="llm",
                revision=Revision(estado="pendiente"),
                evidence=[Evidence(page=2, quote="Emisor de Largo Plazo: AA(arg)")],
            )
        ],
    )
    incidencias = validar(ext, doc, variante, escalas.cargar()).get("ratings[0]", [])
    pares = {(i.codigo, i.severidad) for i in incidencias}
    assert ("rating_not_in_evidence", "bloquea") in pares
    assert ("nota_fuera_de_escala", "revision") in pares
