"""Tests unitarios de `oversaight.confianza` (criterios 1, 3, 4, 5 y 7 de D02)."""
import shutil

import pytest
import yaml

from oversaight import escalas, perfiles, rutas
from oversaight.confianza import ContextoConfianza, ContextoLLM, evaluar_informe, motivos_legibles
from oversaight.documento import Celda, Documento, Item, Tabla
from oversaight.extraccion.crudos import CeldaLeida, Periodo, Procedencia, Registro, Resultado
from oversaight.schema import (
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)

CONFIG_REAL = rutas.RAIZ / "config/sistema"


def _tabla_base(*, partida: bool = False, sospechosa: bool = False) -> Tabla:
    celda_val = "16.023 (10.716)" if sospechosa else "16.023"
    return Tabla(
        bloque_ref="#/tables/0",
        filas=(
            (
                Celda("Resumen Financiero (millones de ARS)", 0, 0, True, False, None),
                Celda("dic-23 12 meses", 0, 1, True, False, None),
            ),
            (
                Celda("EBITDA", 1, 0, False, True, None),
                Celda(celda_val, 1, 1, False, False, None),
            ),
        ),
        paginas_por_fila=(2, 3) if partida else (2, 2),
        procedencia=((2, (0.0, 0.0, 10.0, 10.0)), (3, (0.0, 0.0, 10.0, 10.0)))
        if partida
        else ((2, (0.0, 0.0, 10.0, 10.0)),),
        capa="body",
        orden=1,
    )


def _doc(*tablas: Tabla, ocr: tuple[int, ...] = ()) -> Documento:
    items = (
        Item("Emisor Prueba S.A.", "text", 1, "#/texts/0", None, "body", 0),
        Item(
            "Emisor de Largo Plazo: AA(arg). Confirmó AA(arg) Estable.",
            "text", 1, "#/texts/1", None, "body", 2,
        ),
        Item("La compañía posee sólida liquidez operativa.", "text", 2, "#/texts/2", None, "body", 3),
    )
    return Documento("0" * 64, "cfg", ocr, items, tablas or (_tabla_base(),))


def _metrica(
    metric="ebitda",
    valor="16.023",
    *,
    kind="currency",
    escala="millones",
    moneda="ARS",
    cierre="2023-12",
    meses=12,
    tipo="fiscal_year",
    metodo="llm",
    origin="extracted",
    bloque_ref="#/tables/0",
    pagina=2,
    cita="EBITDA | 16.023",
    senales=(),
) -> MetricObservation:
    rev = Revision(estado="pendiente" if metodo == "llm" or senales else "automatico", senales=list(senales))
    return MetricObservation(
        metric=metric,
        label_original="EBITDA",
        value_raw=valor,
        kind=kind,
        currency=moneda,
        scale=escala if kind == "currency" else None,
        period_raw="dic-23 12 meses",
        period_end=cierre,
        period_months=meses,
        period_type=tipo,
        origin=origin,
        metodo_extraccion=metodo,
        revision=rev,
        evidence=[
            Evidence(page=pagina, quote=cita, bloque_ref=bloque_ref, row="EBITDA", column="dic-23 12 meses"),
        ],
    )


def _extraccion(*metricas: MetricObservation, notas=(), factores=()) -> ReportExtraction:
    return ReportExtraction(
        report=ReportInfo(
            issuer_name="Emisor Prueba S.A.",
            agency="FIX SCR",
            report_date="2024-03-15",
            evidence=[Evidence(page=1, quote="Emisor Prueba S.A.")],
        ),
        metrics=list(metricas),
        ratings=list(notas),
        factors=list(factores),
    )


def _ctx_llm_metrica(*, unanime: bool = True, origen: str = "null", valor_b: str = "16.023") -> ContextoLLM:
    frag = "Resumen Financiero (millones de ARS) | dic-23 12 meses\nEBITDA | 16.023"
    resp_a = {
        "metrica": "ebitda", "rotulo": "EBITDA", "periodo": "dic-23 12 meses", "cierre": "2023-12",
        "meses": 12, "tipo_periodo": "fiscal_year", "valor": "16.023", "escala": "millones",
        "moneda": "ARS", "cita": "EBITDA | 16.023",
    }
    resp_b = {**resp_a, "valor": valor_b} if unanime else {**resp_a, "cierre": "2022-12"}
    lecturas = (
        {"lectura": 0, "fallo": None, "respuestas": [{"respuesta": resp_a, "verificada": True}]},
        {"lectura": 1, "fallo": None, "respuestas": [{"respuesta": resp_b, "verificada": True}]},
        {"lectura": 2, "fallo": None, "respuestas": [{"respuesta": resp_a, "verificada": True}]},
    )
    return ContextoLLM(origen=origen, tipo="metricas", fragmento=frag, lecturas=lecturas)


def _registro_celda(ruta="metrics[0]", coincidencia="exacto", numeros=1, reconocido=True) -> Registro:
    celda = CeldaLeida(
        metric="ebitda",
        alias="EBITDA",
        coincidencia=coincidencia,
        tabla="Resumen Financiero",
        rotulo="EBITDA",
        encabezado="dic-23 12 meses",
        literal="16.023",
        numeros_en_celda=numeros,
        periodo=Periodo(fin="2023-12" if reconocido else None, meses=12, tipo="fiscal_year"),
        periodo_reconocido=reconocido,
        escala="millones",
        moneda="ARS",
        base=None,
        procedencia=Procedencia(pagina=2, bloque_ref="#/tables/0", bbox=None),
    )
    return Registro(crudo=celda, estado="construido", ruta=ruta)


@pytest.mark.parametrize(
    "senal",
    [
        "alias_exacto",
        "alias_parcial",
        "celda_con_un_solo_numero",
        "periodo_reconocido",
        "literal_ambiguo",
        "tabla_sospechosa",
        "celdas_descartadas",
        "tabla_partida_entre_paginas",
        "ocr_aplicado",
        "coincide_en_otra_tabla",
        "difiere_en_otra_tabla",
        "margen_consistente",
        "margen_inconsistente",
        "deuda_neta_menor_que_bruta",
        "deuda_neta_mayor_que_bruta",
        "cita_literal_encontrada",
        "bloque_existe",
        "numero_en_cita",
        "periodo_en_encabezado",
        "escala_en_encabezado",
        "fila_con_alias",
        "clave_completa",
        "coincide_reglas_llm",
        "difiere_reglas_llm",
        "lecturas_unanimes",
        "metodo_regla",
        "metodo_llm",
    ],
)
def test_criterio_1_cada_senal_aparece_cuando_aplica_y_falta_cuando_no(senal):
    variante = perfiles.cargar()[0].variantes[0]
    esc = escalas.cargar()
    if senal in {"alias_exacto", "alias_parcial", "celda_con_un_solo_numero", "periodo_reconocido"}:
        coinc = "parcial" if senal == "alias_parcial" else "exacto"
        reg = _registro_celda(coincidencia=coinc, numeros=1, reconocido=True)
        res = Resultado(
            perfil="FIX_SCR",
            variante="integral",
            extraccion=_extraccion(_metrica(metodo="regla")),
            registros=[reg],
            nulos=[],
            celdas_descartadas=0,
        )
        ctx = ContextoConfianza(res, variante, esc)
        s_si = evaluar_informe(res.extraccion, _doc(), ctx)["metrics[0]"].senales
        assert senal in s_si
        coinc_no = "exacto" if coinc == "parcial" else "parcial"
        reg_no = _registro_celda(coincidencia=coinc_no, numeros=2, reconocido=False)
        res_no = Resultado(
            perfil="FIX_SCR",
            variante="integral",
            extraccion=res.extraccion,
            registros=[reg_no],
            nulos=[],
            celdas_descartadas=0,
        )
        ctx_no = ContextoConfianza(res_no, variante, esc)
        s_no = evaluar_informe(res_no.extraccion, _doc(), ctx_no)["metrics[0]"].senales
        assert senal not in s_no
        return

    if senal == "literal_ambiguo":
        ext_si = _extraccion(_metrica(valor="2.4885", cita="EBITDA | 2.4885"))
        ext_no = _extraccion(_metrica(valor="16.023", cita="EBITDA | 16.023"))
        assert senal in evaluar_informe(ext_si, _doc())["metrics[0]"].senales
        assert senal not in evaluar_informe(ext_no, _doc())["metrics[0]"].senales
        return

    if senal == "tabla_sospechosa":
        ext = _extraccion(_metrica(metodo="regla"))
        assert senal in evaluar_informe(ext, _doc(_tabla_base(sospechosa=True)))["metrics[0]"].senales
        assert senal not in evaluar_informe(ext, _doc(_tabla_base(sospechosa=False)))["metrics[0]"].senales
        return

    if senal == "celdas_descartadas":
        ext = _extraccion(_metrica(metodo="regla"))
        r1 = Resultado(
            perfil="FIX_SCR", variante="integral", extraccion=ext,
            registros=[], nulos=[], celdas_descartadas=2,
        )
        r0 = Resultado(
            perfil="FIX_SCR", variante="integral", extraccion=ext,
            registros=[], nulos=[], celdas_descartadas=0,
        )
        ctx1, ctx0 = ContextoConfianza(r1, variante, esc), ContextoConfianza(r0, variante, esc)
        assert senal in evaluar_informe(ext, _doc(), ctx1)["metrics[0]"].senales
        assert senal not in evaluar_informe(ext, _doc(), ctx0)["metrics[0]"].senales
        return

    if senal == "tabla_partida_entre_paginas":  # el período del valor sale de un encabezado de otra página
        ext, ctx = _extraccion(_metrica(metodo="regla")), ContextoConfianza(None, variante, esc)
        partida = _tabla_base(partida=True)
        misma_pagina = Tabla(partida.bloque_ref, partida.filas, (3, 3), partida.procedencia, "body", 1)
        assert senal in evaluar_informe(ext, _doc(partida), ctx)["metrics[0]"].senales
        assert senal not in evaluar_informe(ext, _doc(misma_pagina), ctx)["metrics[0]"].senales
        assert senal not in evaluar_informe(ext, _doc(_tabla_base(partida=False)), ctx)["metrics[0]"].senales
        return

    if senal == "ocr_aplicado":
        ext = _extraccion(_metrica(metodo="regla", pagina=2))
        assert senal in evaluar_informe(ext, _doc(ocr=(2,)))["metrics[0]"].senales
        assert senal not in evaluar_informe(ext, _doc(ocr=()))["metrics[0]"].senales
        return

    if senal in {"coincide_en_otra_tabla", "difiere_en_otra_tabla"}:
        t0, t1 = _tabla_base(), Tabla(
            bloque_ref="#/tables/1",
            filas=(
                (Celda("Portada (miles de ARS)", 0, 0, True, False, None),
                 Celda("dic-23 12 meses", 0, 1, True, False, None)),
                (Celda("EBITDA", 1, 0, False, True, None),
                 Celda("16.023.100", 1, 1, False, False, None)),
            ),
            paginas_por_fila=(1, 1), procedencia=((1, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=5,
        )
        m1 = _metrica(valor="16.023.100" if senal == "coincide_en_otra_tabla" else "99.000",
                      escala="miles", bloque_ref="#/tables/1", pagina=1)
        ext = _extraccion(_metrica(), m1)
        assert senal in evaluar_informe(ext, _doc(t0, t1))["metrics[0]"].senales
        assert senal not in evaluar_informe(_extraccion(_metrica()), _doc(t0))["metrics[0]"].senales
        return

    if senal in {"margen_consistente", "margen_inconsistente"}:
        m_eb = _metrica("ebitda", "20.000")
        m_ve = _metrica("ventas", "100.000")
        m_mg = _metrica(
            "margen_ebitda",
            "20,0" if senal == "margen_consistente" else "45,0",
            kind="percent", escala=None, moneda=None,
        )
        ext = _extraccion(m_eb, m_ve, m_mg)
        assert senal in evaluar_informe(ext, _doc())["metrics[2]"].senales
        ext_nc = _extraccion(m_eb, _metrica("ventas", "0"), m_mg)
        assert senal not in evaluar_informe(ext_nc, _doc())["metrics[2]"].senales
        return

    if senal in {"deuda_neta_menor_que_bruta", "deuda_neta_mayor_que_bruta"}:
        m_dt = _metrica("deuda_total_ebitda", "2,0", kind="times", escala=None, moneda=None)
        m_dn = _metrica("deuda_neta_ebitda", "1,5" if senal == "deuda_neta_menor_que_bruta" else "2,5",
                        kind="times", escala=None, moneda=None)
        assert senal in evaluar_informe(_extraccion(m_dt, m_dn), _doc())["metrics[1]"].senales
        m_neg = _metrica("deuda_total_ebitda", "-1,0", kind="times", escala=None, moneda=None)
        assert senal not in evaluar_informe(_extraccion(m_neg, m_dn), _doc())["metrics[1]"].senales
        return

    if senal in {"cita_literal_encontrada", "bloque_existe", "numero_en_cita", "periodo_en_encabezado",
                 "escala_en_encabezado", "fila_con_alias", "clave_completa"}:
        ext_ok = _extraccion(_metrica())
        ctx_ok = ContextoConfianza(None, variante, esc, {"metrics[0]": _ctx_llm_metrica()})
        assert senal in evaluar_informe(ext_ok, _doc(), ctx_ok)["metrics[0]"].senales
        cita_bad = (
            "Cita inexistente"
            if senal in {"cita_literal_encontrada", "fila_con_alias"}
            else "EBITDA | 16.023"
        )
        m_bad = _metrica(
            valor="99.999" if senal == "numero_en_cita" else "16.023",
            cierre=None if senal in {"clave_completa", "periodo_en_encabezado"} else "2023-12",
            escala="miles" if senal == "escala_en_encabezado" else "millones",
            bloque_ref="#/tables/99" if senal == "bloque_existe" else "#/tables/0",
            cita=cita_bad,
        )
        frag_bad = (
            "texto plano sin tabla"
            if senal in {"periodo_en_encabezado", "escala_en_encabezado", "fila_con_alias"}
            else _ctx_llm_metrica().fragmento
        )
        ctx_bad = ContextoConfianza(
            None, variante, esc,
            {"metrics[0]": ContextoLLM("null", "metricas", frag_bad, _ctx_llm_metrica().lecturas)},
        )
        if senal == "numero_en_cita":
            m_bad = _metrica(valor="99.999", cita="EBITDA | 16.023")
        assert senal not in evaluar_informe(_extraccion(m_bad), _doc(), ctx_bad)["metrics[0]"].senales
        return

    if senal in {"coincide_reglas_llm", "difiere_reglas_llm"}:
        ext_si = _extraccion(_metrica(metodo="regla", senales=(senal,)))
        ext_no = _extraccion(_metrica(metodo="regla"))
        assert senal in evaluar_informe(ext_si, _doc())["metrics[0]"].senales
        assert senal not in evaluar_informe(ext_no, _doc())["metrics[0]"].senales
        return

    if senal == "lecturas_unanimes":
        ext = _extraccion(_metrica())
        ctx_si = ContextoConfianza(None, variante, esc, {"metrics[0]": _ctx_llm_metrica(unanime=True)})
        ctx_no = ContextoConfianza(None, variante, esc, {"metrics[0]": _ctx_llm_metrica(unanime=False)})
        assert senal in evaluar_informe(ext, _doc(), ctx_si)["metrics[0]"].senales
        assert senal not in evaluar_informe(ext, _doc(), ctx_no)["metrics[0]"].senales
        return

    if senal in {"metodo_regla", "metodo_llm"}:
        metodo = "regla" if senal == "metodo_regla" else "llm"
        ext = _extraccion(_metrica(metodo=metodo))
        assert senal in evaluar_informe(ext, _doc())["metrics[0]"].senales
        otro = "llm" if metodo == "regla" else "regla"
        assert senal not in evaluar_informe(_extraccion(_metrica(metodo=otro)), _doc())["metrics[0]"].senales


def test_criterio_3_puntaje_reproducible_y_sensible_a_pesos(repo):
    (repo / "config/sistema").mkdir(parents=True, exist_ok=True)
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "escalas.yaml", repo / "config/sistema/escalas.yaml")

    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    m_regla = _metrica(metodo="regla")
    m_llm_parcial = _metrica(metodo="llm", cita="Cita que no está", cierre=None, meses=None, tipo=None)
    ext = _extraccion(m_regla, m_llm_parcial)
    res_regla = Resultado(perfil="FIX_SCR", variante="integral", extraccion=ext,
                          registros=[_registro_celda()], nulos=[], celdas_descartadas=0)

    r1 = evaluar_informe(ext, _doc(), ContextoConfianza(res_regla, variante, esc))
    r2 = evaluar_informe(ext, _doc(), ContextoConfianza(res_regla, variante, esc))
    assert r1["metrics[0]"].puntaje == r2["metrics[0]"].puntaje
    assert 0.0 <= r1["metrics[0]"].puntaje <= 1.0
    assert r1["metrics[0]"].puntaje > r1["metrics[1]"].puntaje

    cfg = yaml.safe_load((repo / "config/sistema/confianza.yaml").read_text(encoding="utf-8"))
    cfg["pesos"]["alias_exacto"] = -0.5
    (repo / "config/sistema/confianza.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    r3 = evaluar_informe(ext, _doc(), ContextoConfianza(res_regla, variante, esc))
    assert r3["metrics[0]"].puntaje < r1["metrics[0]"].puntaje


@pytest.mark.parametrize(("valor_b", "unanimes"), [("16.023,0", True), ("16.023,4", False)])
def test_criterio_4_la_tolerancia_entre_lecturas_es_la_del_literal_mas_preciso(valor_b, unanimes):
    # media unidad del último decimal del más preciso (0,05): «16.023,4» es otra lectura, no un redondeo
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    ctx = ContextoConfianza(None, variante, esc, {"metrics[0]": _ctx_llm_metrica(valor_b=valor_b)})
    senales = evaluar_informe(_extraccion(_metrica()), _doc(), ctx)["metrics[0]"].senales
    assert ("lecturas_unanimes" in senales) is unanimes


def test_criterio_4_notas_unanimes_con_varias_notas_por_lectura_y_citas_distintas():
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    nota = RatingObservation(
        instrument="Emisor de Largo Plazo", instrument_type="issuer_long_term", currency_scope="local",
        rating="AA(arg)", outlook="estable", action="affirmed", metodo_extraccion="llm",
        revision=Revision(estado="pendiente"),
        evidence=[Evidence(page=1, quote="Emisor de Largo Plazo: AA(arg)", bloque_ref="#/texts/1")],
    )

    def _lectura(i, cita, tipo="issuer_long_term", perspectiva="estable"):
        propia = {"nota": "AA(arg)", "instrumento": "Emisor de Largo Plazo", "tipo_instrumento": tipo,
                  "alcance": "local", "perspectiva": perspectiva, "cita": cita}
        otra = {"nota": "A1(arg)", "instrumento": "Emisor de Corto Plazo",
                "tipo_instrumento": "issuer_short_term", "alcance": "local", "cita": "Corto Plazo: A1(arg)"}
        return {"lectura": i, "fallo": None,
                "respuestas": [{"respuesta": otra, "verificada": True},
                               {"respuesta": propia, "verificada": True}]}

    def _senales(*lecturas):
        llm = {"ratings[0]": ContextoLLM("null", "notas", "x", lecturas)}
        ctx = ContextoConfianza(None, variante, esc, llm)
        return evaluar_informe(_extraccion(notas=[nota]), _doc(), ctx)["ratings[0]"].senales

    assert "lecturas_unanimes" in _senales(_lectura(0, "Largo Plazo: AA(arg)"), _lectura(1, "AA(arg)"))
    otro_tipo = _lectura(1, "AA(arg)", "debt_instrument")
    assert "lecturas_unanimes" not in _senales(_lectura(0, "AA(arg)"), otro_tipo)
    # Misma nota con otra perspectiva en una lectura: no es unánime.
    otra_perspectiva = _lectura(1, "AA(arg)", perspectiva="negativa")
    tres = (_lectura(0, "AA(arg)"), otra_perspectiva, _lectura(2, "AA(arg)"))
    assert "lecturas_unanimes" not in _senales(*tres)


def test_criterio_4_lecturas_unanimes_en_factores():
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    m_ok = _metrica()
    f_ok = QualitativeFactor(
        kind="rating_driver", category="endeudamiento_liquidez", polarity="positive",
        statement="Sólida liquidez operativa", origin="inferred", metodo_extraccion="llm",
        revision=Revision(estado="pendiente"),
        evidence=[Evidence(page=2, quote="sólida liquidez operativa", bloque_ref="#/texts/2")],
    )
    ext = _extraccion(m_ok, factores=[f_ok])
    ctx = ContextoConfianza(
        None, variante, esc,
        {
            "metrics[0]": _ctx_llm_metrica(unanime=True),
            "factors[0]": ContextoLLM(
                "null", "factores", None,
                ({"lectura": 0, "fallo": None, "respuestas": []},
                 {"lectura": 1, "fallo": None, "respuestas": []},
                 {"lectura": 2, "fallo": None, "respuestas": []}),
                ({"lectura": 0, "category": "endeudamiento_liquidez",
                  "polarity": "positive", "quote": "sólida"},
                 {"lectura": 1, "category": "endeudamiento_liquidez",
                  "polarity": "positive", "quote": "sólida"},
                 {"lectura": 2, "category": "endeudamiento_liquidez",
                  "polarity": "positive", "quote": "sólida"}),
            ),
        },
    )
    res = evaluar_informe(ext, _doc(), ctx)
    assert "lecturas_unanimes" in res["metrics[0]"].senales
    assert "lecturas_unanimes" in res["factors[0]"].senales


@pytest.mark.parametrize(
    ("caso", "esperado", "faltante_esperado"),
    [
        ("metrica_llm_ok", True, None),
        ("nota_llm_ok", True, None),
        ("factor_llm_ok", True, None),
        ("incidencia_ok", True, None),
        ("solo_regla", False, "metodo_no_llm"),
        ("derivado", False, "metodo_no_llm"),
        ("falta_periodo_encabezado", False, "periodo_en_encabezado"),
        ("falta_escala_encabezado", False, "escala_en_encabezado"),
        ("falta_fila_alias", False, "fila_con_alias"),
        ("falta_numero_cita", False, "numero_en_cita"),
        ("falta_clave_completa", False, "clave_completa"),
        ("falta_unanimidad", False, "lecturas_unanimes"),
        ("falta_cita_literal", False, "cita_literal_encontrada"),
        ("incidencia_difiere", False, "coincide_reglas_llm"),
        ("factor_empate", False, "clave_completa"),
        ("d10_inconsistente", False, "margen_inconsistente"),
        ("d10_no_calculable", True, None),
        ("d10_dos_tablas_difiere", False, "difiere_en_otra_tabla"),
        ("d10_deuda_mayor", False, "deuda_neta_mayor_que_bruta"),
        ("d10_deuda_no_calculable", True, None),
    ],
)
def test_criterio_5_y_7_cerrado_candidato_y_coherencia_tres_estados(caso, esperado, faltante_esperado):
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    doc = _doc()
    # Agregamos margen consistente o inconsistente cuando corresponda
    if caso in {"d10_inconsistente", "d10_no_calculable"}:
        m_eb = _metrica("ebitda", "20.000", cita="EBITDA | 20.000")
        m_ve = _metrica(
            "ventas", "0" if caso == "d10_no_calculable" else "100.000",
            cita="Ventas | 0" if caso == "d10_no_calculable" else "Ventas | 100.000",
        )
        m_mg = _metrica(
            "margen_ebitda", "45,0", kind="percent", escala=None, moneda=None,
            metodo="regla", cita="Margen EBITDA | 45,0",
        )
        celda_ventas = "0" if caso == "d10_no_calculable" else "100.000"
        doc_m = _doc(Tabla(
            bloque_ref="#/tables/0",
            filas=(
                (Celda("Resumen Financiero (millones de ARS)", 0, 0, True, False, None),
                 Celda("dic-23 12 meses", 0, 1, True, False, None)),
                (Celda("EBITDA", 1, 0, False, True, None), Celda("20.000", 1, 1, False, False, None)),
                (Celda("Ventas", 2, 0, False, True, None), Celda(celda_ventas, 2, 1, False, False, None)),
                (Celda("Margen EBITDA", 3, 0, False, True, None), Celda("45,0", 3, 1, False, False, None)),
            ),
            paginas_por_fila=(2, 2, 2, 2),
            procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=1,
        ))
        resp_eb = {
            "metrica": "ebitda", "rotulo": "EBITDA", "periodo": "dic-23 12 meses",
            "cierre": "2023-12", "meses": 12, "tipo_periodo": "fiscal_year",
            "valor": "20.000", "escala": "millones", "moneda": "ARS", "cita": "EBITDA | 20.000",
        }
        ctx_m = ContextoLLM(
            "null",
            "metricas",
            "Resumen Financiero (millones de ARS) | dic-23 12 meses\nEBITDA | 20.000",
            (
                {"lectura": 0, "fallo": None, "respuestas": [{"respuesta": resp_eb, "verificada": True}]},
                {"lectura": 1, "fallo": None, "respuestas": [{"respuesta": resp_eb, "verificada": True}]},
            ),
        )
        ctx = ContextoConfianza(None, variante, esc, {"metrics[0]": ctx_m})
        r = evaluar_informe(_extraccion(m_eb, m_ve, m_mg), doc_m, ctx)["metrics[0]"]
        assert r.cerrado_candidato is esperado
        if faltante_esperado:
            assert faltante_esperado in r.faltantes
            assert "margen_inconsistente" in r.senales
        else:
            assert not any(s.startswith("margen_") for s in r.senales)
        return

    if caso in {"d10_deuda_mayor", "d10_deuda_no_calculable"}:
        dt_val = "2,0x" if caso == "d10_deuda_mayor" else "-1,0x"
        dn_val = "2,5x"
        doc_d = _doc(Tabla(
            bloque_ref="#/tables/0",
            filas=(
                (Celda("Ratios", 0, 0, True, False, None),
                 Celda("dic-23 12 meses", 0, 1, True, False, None)),
                (Celda("Deuda total / EBITDA", 1, 0, False, True, None),
                 Celda(dt_val, 1, 1, False, False, None)),
                (Celda("Deuda neta / EBITDA", 2, 0, False, True, None),
                 Celda(dn_val, 2, 1, False, False, None)),
            ),
            paginas_por_fila=(2, 2, 2), procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=1,
        ))
        m_dt = _metrica("deuda_total_ebitda", dt_val, kind="times", escala=None, moneda=None,
                        metodo="regla", cita=f"Deuda total / EBITDA | {dt_val}")
        m_dn = _metrica("deuda_neta_ebitda", dn_val, kind="times", escala=None, moneda=None,
                        cita=f"Deuda neta / EBITDA | {dn_val}")
        resp_dn = {
            "metrica": "deuda_neta_ebitda", "rotulo": "Deuda neta / EBITDA",
            "periodo": "dic-23 12 meses", "cierre": "2023-12", "meses": 12,
            "tipo_periodo": "fiscal_year", "valor": dn_val, "escala": None,
            "moneda": None, "cita": f"Deuda neta / EBITDA | {dn_val}",
        }
        ctx_dn = ContextoLLM("null", "metricas", f"Ratios | dic-23 12 meses\nDeuda neta / EBITDA | {dn_val}",
                             ({"lectura": 0, "fallo": None,
                               "respuestas": [{"respuesta": resp_dn, "verificada": True}]},
                              {"lectura": 1, "fallo": None,
                               "respuestas": [{"respuesta": resp_dn, "verificada": True}]}))
        r = evaluar_informe(
            _extraccion(m_dt, m_dn), doc_d, ContextoConfianza(None, variante, esc, {"metrics[1]": ctx_dn}),
        )["metrics[1]"]
        assert r.cerrado_candidato is esperado
        if faltante_esperado:
            assert faltante_esperado in r.faltantes
            assert "deuda_neta_mayor_que_bruta" in r.senales
        else:
            assert not any(s.startswith("deuda_neta_") for s in r.senales)
        return

    if caso == "d10_dos_tablas_difiere":
        t1 = Tabla(
            bloque_ref="#/tables/1",
            filas=(
                (Celda("Anexo (miles de ARS)", 0, 0, True, False, None),
                 Celda("dic-23 12 meses", 0, 1, True, False, None)),
                (Celda("EBITDA", 1, 0, False, True, None),
                 Celda("99.000", 1, 1, False, False, None)),
            ),
            paginas_por_fila=(1, 1), procedencia=((1, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=5,
        )
        m1 = _metrica(valor="99.000", escala="miles", bloque_ref="#/tables/1", pagina=1,
                      cita="EBITDA | 99.000")
        ctx = {"metrics[0]": _ctx_llm_metrica()}
        r = evaluar_informe(
            _extraccion(_metrica(), m1), _doc(_tabla_base(), t1), ContextoConfianza(None, variante, esc, ctx),
        )["metrics[0]"]
        assert r.cerrado_candidato is False and "difiere_en_otra_tabla" in r.faltantes
        return

    if caso == "nota_llm_ok" or caso == "falta_clave_completa":
        n = RatingObservation(
            instrument="Emisor de Largo Plazo",
            instrument_type=None if caso == "falta_clave_completa" else "issuer_long_term",
            currency_scope="local", rating="AA(arg)", outlook="estable", action="affirmed",
            metodo_extraccion="llm", revision=Revision(estado="pendiente"),
            evidence=[Evidence(page=1, quote="Emisor de Largo Plazo: AA(arg)", bloque_ref="#/texts/1")],
        )
        resp_n = {
            "nota": "AA(arg)", "instrumento": "Emisor de Largo Plazo",
            "tipo_instrumento": n.instrument_type, "alcance": "local",
            "perspectiva": "estable", "accion": "affirmed",
        }
        ctx = {"ratings[0]": ContextoLLM(
            "null",
            "notas",
            "Emisor de Largo Plazo: AA(arg)",
            (
                {"lectura": 0, "fallo": None, "respuestas": [{"respuesta": resp_n, "verificada": True}]},
                {"lectura": 1, "fallo": None, "respuestas": [{"respuesta": resp_n, "verificada": True}]},
            ),
        )}
        ctx_c = ContextoConfianza(None, variante, esc, ctx)
        r = evaluar_informe(_extraccion(notas=[n]), doc, ctx_c)["ratings[0]"]
        if caso == "nota_llm_ok":
            assert r.cerrado_candidato is True and r.faltantes == ()
        else:
            assert r.cerrado_candidato is False and r.faltantes == ("clave_completa",)
        return

    if caso in {"factor_llm_ok", "factor_empate"}:
        f = QualitativeFactor(
            kind="rating_driver",
            category=None if caso == "factor_empate" else "endeudamiento_liquidez",
            polarity="positive", statement="Sólida liquidez operativa", origin="inferred",
            metodo_extraccion="llm",
            revision=Revision(
                estado="pendiente",
                senales=["empate_categoria"] if caso == "factor_empate" else [],
            ),
            evidence=[Evidence(page=2, quote="sólida liquidez operativa", bloque_ref="#/texts/2")],
        )
        cat_a = "entorno_macro" if caso == "factor_empate" else "endeudamiento_liquidez"
        ctx = {"factors[0]": ContextoLLM(
            "null", "factores", None,
            (
                {"lectura": 0, "fallo": None, "respuestas": []},
                {"lectura": 1, "fallo": None, "respuestas": []},
            ),
            (
                {"lectura": 0, "category": cat_a, "polarity": "positive", "quote": "sólida"},
                {"lectura": 1, "category": "endeudamiento_liquidez",
                 "polarity": "positive", "quote": "sólida"},
            ),
        )}
        ctx_c = ContextoConfianza(None, variante, esc, ctx)
        r = evaluar_informe(_extraccion(factores=[f]), doc, ctx_c)["factors[0]"]
        if caso == "factor_llm_ok":
            assert r.cerrado_candidato is True
        else:
            assert r.cerrado_candidato is False and "clave_completa" in r.faltantes
        return

    if caso in {"incidencia_ok", "incidencia_difiere"}:
        sig_seg = "coincide_reglas_llm" if caso == "incidencia_ok" else "difiere_reglas_llm"
        sen_inc = ["monto_sin_escala", "llm_propuesta_verificada", sig_seg, "llm_completo_scale"]
        m = MetricObservation(
            metric="ebitda", label_original="EBITDA", value_raw="16.023", kind="currency",
            currency="ARS", scale="millones", period_raw="dic-23 12 meses", period_end="2023-12",
            period_months=12, period_type="fiscal_year", metodo_extraccion="regla",
            revision=Revision(estado="pendiente", senales=sen_inc),
            evidence=[
                Evidence(page=2, quote="EBITDA", bloque_ref="#/tables/0",
                         row="EBITDA", column="dic-23 12 meses"),
                Evidence(page=2, quote="EBITDA | 16.023", bloque_ref="#/tables/0",
                         row="EBITDA", column="dic-23 12 meses"),
            ],
        )
        ctx = {"metrics[0]": _ctx_llm_metrica(origen="incidencia")}
        r = evaluar_informe(_extraccion(m), doc, ContextoConfianza(None, variante, esc, ctx))["metrics[0]"]
        assert r.cerrado_candidato is esperado
        if faltante_esperado:
            assert faltante_esperado in r.faltantes
            assert "monto_sin_escala" in r.faltantes
        return

    m = _metrica(
        metodo="regla" if caso in {"solo_regla", "derivado"} else "llm",
        origin="derived" if caso == "derivado" else "extracted",
        cita="EBITDA" if caso == "falta_numero_cita" else "EBITDA | 16.023",
        pagina=1 if caso == "falta_cita_literal" else 2,
    )
    ctx_llm = _ctx_llm_metrica(unanime=(caso != "falta_unanimidad"))
    if caso == "falta_periodo_encabezado":
        doc = _doc(Tabla(
            bloque_ref="#/tables/0",
            filas=(
                (Celda("Resumen Financiero (millones de ARS)", 0, 0, True, False, None),
                 Celda("2023", 0, 1, True, False, None)),
                (Celda("EBITDA", 1, 0, False, True, None), Celda("16.023", 1, 1, False, False, None)),
            ),
            paginas_por_fila=(2, 2), procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=1,
        ))
        frag_per = "Resumen Financiero (millones de ARS) | 2023\nEBITDA | 16.023"
        ctx_llm = ContextoLLM("null", "metricas", frag_per, ctx_llm.lecturas)
    elif caso == "falta_escala_encabezado":
        doc = _doc(Tabla(
            bloque_ref="#/tables/0",
            filas=(
                (Celda("Resumen Financiero", 0, 0, True, False, None),
                 Celda("dic-23 12 meses", 0, 1, True, False, None)),
                (Celda("EBITDA", 1, 0, False, True, None), Celda("16.023", 1, 1, False, False, None)),
            ),
            paginas_por_fila=(2, 2), procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=1,
        ))
        ctx_llm = ContextoLLM("null", "metricas", "Resumen Financiero | dic-23 12 meses\nEBITDA | 16.023",
                              ctx_llm.lecturas)
    elif caso == "falta_fila_alias":
        doc = _doc(Tabla(
            bloque_ref="#/tables/0",
            filas=(
                (Celda("Resumen Financiero (millones de ARS)", 0, 0, True, False, None),
                 Celda("dic-23 12 meses", 0, 1, True, False, None)),
                (Celda("Otro concepto raro", 1, 0, False, True, None),
                 Celda("16.023", 1, 1, False, False, None)),
            ),
            paginas_por_fila=(2, 2), procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=1,
        ))
        m = m.model_copy(update={"evidence": [
            Evidence(page=2, quote="Otro concepto raro | 16.023", bloque_ref="#/tables/0",
                     row="Otro concepto raro", column="dic-23 12 meses"),
        ]})
        ctx_llm = ContextoLLM(
            "null", "metricas",
            "Resumen Financiero (millones de ARS) | dic-23 12 meses\nOtro concepto raro | 16.023",
            ctx_llm.lecturas,
        )
    ctx_map = {} if caso in {"solo_regla", "derivado"} else {"metrics[0]": ctx_llm}
    r = evaluar_informe(_extraccion(m), doc, ContextoConfianza(None, variante, esc, ctx_map))["metrics[0]"]
    assert r.cerrado_candidato is esperado
    if faltante_esperado:
        assert faltante_esperado in r.faltantes
        if caso != "falta_cita_literal":
            assert r.faltantes == (faltante_esperado,)


def test_encabezado_anio_suelto_en_dos_filas_detecta_escala_en_encabezado():
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    doc = _doc(Tabla(
        bloque_ref="#/tables/0",
        filas=(
            (Celda("Resumen (millones de ARS)", 0, 0, True, False, None),
             Celda("2023", 0, 1, True, False, None)),
            (Celda("Período", 1, 0, True, False, None),
             Celda("dic-23 12 meses", 1, 1, True, False, None)),
            (Celda("EBITDA", 2, 0, False, True, None),
             Celda("16.023", 2, 1, False, False, None)),
        ),
        paginas_por_fila=(2, 2, 2), procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=1,
    ))
    r = evaluar_informe(_extraccion(_metrica()), doc, ContextoConfianza(None, variante, esc))["metrics[0]"]
    assert "escala_en_encabezado" in r.senales
    assert "periodo_en_encabezado" in r.senales


def _fila(n, rotulo, *celdas):
    return (Celda(rotulo, n, 0, False, False, None),
            *(Celda(t, n, i, False, False, None) for i, t in enumerate(celdas, 1)))


@pytest.mark.parametrize(("cierre", "meses", "tipo", "esperado"), [
    ("2024-06", 6, "interim", True),
    ("2023-12", 12, "fiscal_year", False),  # el período de la columna del primer bloque
])
def test_periodo_en_encabezado_usa_el_bloque_de_encabezados_de_la_fila(cierre, meses, tipo, esperado):
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    tabla = Tabla(
        bloque_ref="#/tables/0",
        filas=(_fila(0, "Resumen (millones de ARS)", "dic-23 12 meses", "dic-22 12 meses"),
               _fila(1, "EBITDA", "100", "90"),
               _fila(2, "Período", "jun-24 6 meses", "jun-23 6 meses"),
               _fila(3, "EBITDA", "50", "40")),
        paginas_por_fila=(2, 2, 2, 2), procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=1,
    )
    m = _metrica(valor="50", cita="EBITDA | 50 | 40", cierre=cierre, meses=meses, tipo=tipo)
    r = evaluar_informe(_extraccion(m), _doc(tabla), ContextoConfianza(None, variante, esc))["metrics[0]"]
    assert ("periodo_en_encabezado" in r.senales) is esperado


@pytest.mark.parametrize(("titulo", "escala", "esperado"), [
    ("Resumen (millones de ARS)", "millones", True),
    ("Resumen", "miles", False),  # «miles» es el epígrafe de la tabla anterior, no de esta
])
def test_escala_en_encabezado_no_toma_la_de_la_tabla_anterior(titulo, escala, esperado):
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    anterior = Tabla(
        bloque_ref="#/tables/0",
        filas=(_fila(0, "Deuda", "dic-23 12 meses"), _fila(1, "Deuda total", "7.000")),
        paginas_por_fila=(2, 2), procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=2,
    )
    citada = Tabla(
        bloque_ref="#/tables/1", filas=(_fila(0, titulo, "dic-23 12 meses"), _fila(1, "EBITDA", "16.023")),
        paginas_por_fila=(2, 2), procedencia=((2, (0.0, 0.0, 10.0, 10.0)),), capa="body", orden=3,
    )
    epigrafe = Item("Endeudamiento (miles de ARS)", "text", 2, "#/texts/0", None, "body", 1)
    doc = Documento("0" * 64, "cfg", (), (epigrafe,), (anterior, citada))
    m = _metrica(escala=escala, bloque_ref="#/tables/1")
    r = evaluar_informe(_extraccion(m), doc, ContextoConfianza(None, variante, esc))
    assert ("escala_en_encabezado" in r["metrics[0]"].senales) is esperado


def test_cita_en_la_pagina_pero_fuera_del_bloque_citado_no_es_candidato():
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    m = _metrica(bloque_ref="#/tables/99")  # bloque que ya no existe; la cita sigue en la página 2
    ctx = ContextoConfianza(None, variante, esc, {"metrics[0]": _ctx_llm_metrica()})
    r = evaluar_informe(_extraccion(m), _doc(), ctx)["metrics[0]"]
    assert r.cerrado_candidato is False and "cita_literal_encontrada" in r.faltantes

def test_lecturas_unanimes_con_el_periodo_del_pedido_abreviado_por_el_llm():
    # el pedido traía «dic-23 12 meses»; las lecturas devuelven solo «dic-23»
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    resp = {"metrica": "ebitda", "rotulo": "EBITDA", "periodo": "dic-23", "cierre": "2023-12", "meses": 12,
            "tipo_periodo": "fiscal_year", "valor": "16.023", "escala": "millones", "moneda": "ARS",
            "cita": "EBITDA | 16.023"}
    lecturas = tuple({"lectura": i, "fallo": None, "respuestas": [{"respuesta": resp, "verificada": True}]}
                     for i in range(3))
    ctx = {"metrics[0]": ContextoLLM("null", "metricas", _ctx_llm_metrica().fragmento, lecturas)}
    r = evaluar_informe(_extraccion(_metrica()), _doc(), ContextoConfianza(None, variante, esc, ctx))
    assert "lecturas_unanimes" in r["metrics[0]"].senales


def test_nota_del_llm_con_la_cita_en_otro_item_del_fragmento_de_la_seccion():
    # la evidencia guarda el primer ítem del fragmento («Emisor Prueba S.A.»); la cita está en el siguiente
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    nota = RatingObservation(
        instrument="Emisor de Largo Plazo", instrument_type="issuer_long_term", currency_scope="local",
        rating="AA(arg)", outlook="estable", action="affirmed", metodo_extraccion="llm",
        revision=Revision(estado="pendiente"),
        evidence=[Evidence(page=1, quote="Emisor de Largo Plazo: AA(arg)", bloque_ref="#/texts/0")],
    )
    fragmento = "Emisor Prueba S.A.\nEmisor de Largo Plazo: AA(arg). Confirmó AA(arg) Estable."
    ctx = {"ratings[0]": ContextoLLM("null", "notas", fragmento, ())}
    r = evaluar_informe(_extraccion(notas=[nota]), _doc(), ContextoConfianza(None, variante, esc, ctx))
    assert "cita_literal_encontrada" in r["ratings[0]"].senales


def test_cita_de_encabezado_y_fila_ubica_la_fila_del_valor():
    variante, esc = perfiles.cargar()[0].variantes[0], escalas.cargar()
    m = _metrica(cita="Resumen Financiero (millones de ARS) | dic-23 12 meses\nEBITDA | 16.023")
    r = evaluar_informe(_extraccion(m), _doc(), ContextoConfianza(None, variante, esc))["metrics[0]"]
    assert {"fila_con_alias", "periodo_en_encabezado", "escala_en_encabezado"} <= set(r.senales)

@pytest.mark.parametrize(("metodo", "senales", "vacio", "etiqueta"), [
    ("llm", ["llm_propuesta_verificada"], False, "Encontrado con IA"),
    ("llm", [], True, "No encontrado"),
    ("regla", ["coincide_reglas_llm"], False, "Validado con IA"),
    ("regla", ["monto_sin_escala", "llm_completo_scale", "coincide_reglas_llm"], False, "Corregido con IA"),
    ("regla", ["difiere_reglas_llm"], False, "La IA leyó otro valor"),
])
def test_la_etiqueta_de_la_ia_dice_que_hizo_con_el_dato(metodo, senales, vacio, etiqueta):
    motivos = motivos_legibles("llm", metodo, senales, vacio=vacio)
    assert [m for m, clase in motivos if clase == "llm"] == [etiqueta]


def test_un_dato_sin_paso_por_la_ia_no_lleva_etiqueta_de_ia():
    assert all(clase != "llm" for _, clase in motivos_legibles("revisar", "regla", ["monto_sin_escala"]))
