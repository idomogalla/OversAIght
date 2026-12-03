"""Criterios 1 a 8 de las reglas sobre Docling: ubicar, leer y construir, con los perfiles del sistema."""
import logging
import shutil

import pytest
from docling_core.types.doc import DocItemLabel
from documentos_falsos import (
    CONFIG,
    ConvertidorFalso,
    fix_con_tabla,
    fix_integral,
    fix_tabla_que_sigue,
    moodys_anexo,
    moodys_con_tabla,
    moodys_portada,
)

from oversaight import confianza, documento, escalas, perfiles, ratios, rutas
from oversaight.completado import esquema
from oversaight.completado.aplicar import aplicar
from oversaight.completado.pedidos import VERIFICADA, armar
from oversaight.completado.verificar import items
from oversaight.extraccion.reglas import extraer
from oversaight.ingesta import Ingesta
from oversaight.registro import Corrida

CONFIG_REAL = rutas.RAIZ / "config/sistema"


@pytest.fixture
def sistema(repo):
    """El repo de prueba con los perfiles, las escalas y las secciones del sistema."""
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copy(CONFIG_REAL / "escalas.yaml", repo / "config/sistema/escalas.yaml")
    shutil.copy(CONFIG_REAL / "secciones.yaml", repo / "config/sistema/secciones.yaml")
    return repo


def _leer(pdf, construir):
    with Corrida("test") as corrida:
        ingesta = Ingesta(CONFIG, corrida, ConvertidorFalso(construir))
        return documento.leer(ingesta.documento("DOC", pdf, forzar=True))


def _extraer(pdf, construir):
    leido = _leer(pdf, construir)
    return leido, extraer(leido, perfiles.cargar(), escalas.cargar())


def _celdas(resultado, **filtro):
    return [r for r in resultado.registros if r.crudo.tipo == "celda"
            and all(getattr(r.crudo, k) == v for k, v in filtro.items())]


def _objeto(resultado, ruta):
    """El dato de la extracción en una ruta como `metrics[3]` o `report.issuer_name`."""
    if ruta.startswith("report."):
        return resultado.extraccion.report
    lista, indice = ruta.rstrip("]").split("[")
    return getattr(resultado.extraccion, lista)[int(indice)]


@pytest.mark.parametrize(("construir", "variante"), [
    (moodys_portada, "portada"), (moodys_anexo, "anexo"), (fix_integral, "integral")])
def test_ubica_la_variante_de_cada_diseno(sistema, pdf, construir, variante):
    _, resultado = _extraer(pdf, construir)

    assert resultado.variante == variante


def test_sin_variante_sale_sin_tabla_ubicada_y_lo_dice_el_log(sistema, pdf, caplog):
    filas = [["Indicadores (miles de ARS)", "31/12/23 12 meses"], ["EBITDA", "100"]]

    with caplog.at_level(logging.WARNING):
        _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas, titulo="Indicadores"))

    assert (resultado.perfil, resultado.variante, resultado.extraccion) == ("FIX_SCR", None, None)
    assert not resultado.registros
    assert "Sin tabla ubicada" in caplog.text


def test_la_columna_sale_del_encabezado_de_periodo(sistema, pdf):
    filas = [["Resumen Financiero (miles de ARS, año fiscal finalizado en Diciembre)", "2022", "2023"],
             ["Período", "6 meses", "12 meses"],
             ["EBITDA Operativo", "100", "200"]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    periodos = {r.crudo.literal: r.crudo.periodo for r in _celdas(resultado, metric="ebitda")}
    leidos = {literal: (p.fin, p.meses, p.tipo) for literal, p in periodos.items()}
    # El cierre del ejercicio completa solo el de 12 meses: el interino sin mes no termina en diciembre.
    assert leidos == {"100": (None, 6, "interim"), "200": ("2023-12", 12, "fiscal_year")}


@pytest.mark.parametrize("periodos", [["31/12/23 12 meses"], ["31/12/23 12 meses", "31/12/22 12 meses"]])
def test_lee_tablas_de_uno_y_dos_periodos(sistema, pdf, periodos):
    filas = [["Resumen Financiero (miles de ARS)", *periodos],
             ["EBITDA Operativo", *["10.716"] * len(periodos)]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    metricas = resultado.extraccion.metrics
    assert [(m.metric, m.period_end) for m in metricas] == [("ebitda", f"20{p[6:8]}-12") for p in periodos]


def test_una_fila_con_titulo_y_periodos_no_pierde_los_periodos(sistema, pdf):
    filas = [["Indicadores en millones de ARS", "Dic-2024 (Últ. 12 meses)", "Jun-2024"],
             ["Período", "", "12 meses"],
             ["EBITDA", "500", "400"]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    leidas = {(m.period_end, m.period_type, m.scale) for m in resultado.extraccion.metrics}
    assert leidas == {("2024-12", "ltm", "millones"), ("2024-06", "fiscal_year", "millones")}


def test_un_rotulo_partido_en_la_celda_coincide_con_su_alias(sistema, pdf):
    filas = [["Resumen Financiero", "31/12/23 12 meses"], ["Deuda Total /\nEBITDA (x)", "1,2x"]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    (celda,) = _celdas(resultado)
    assert (celda.crudo.metric, celda.crudo.coincidencia) == ("deuda_total_ebitda", "exacto")


@pytest.mark.parametrize(("filas", "textos", "lista", "senal"), [
    ([["Resumen Financiero", "31/12/23 12 meses"], ["EBITDA", "100"]], (), "metrics", "monto_sin_escala"),
    ([["Resumen Financiero", "Año Móvil dic-23 6 meses"], ["Margen de EBITDA", "14,2"]], (), "metrics",
     "ltm_no_dura_12"),
    ([["Resumen Financiero", "31/12/23 12 meses"], ["Margen de EBITDA", "14,2"]],
     ("Emisor de Largo Plazo", "AAA+(arg)"), "ratings", "nota_fuera_de_escala"),
], ids=["monto_sin_escala", "ano_movil_de_6_meses", "nota_fuera_de_escala"])
def test_lo_incoherente_entra_pendiente_con_su_senal(sistema, pdf, filas, textos, lista, senal):
    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas, textos=textos))

    assert not [r for r in resultado.registros if r.estado == "pendiente"]
    (dato,) = getattr(resultado.extraccion, lista)
    assert (dato.revision.estado, dato.revision.senales) == ("pendiente", [senal])


@pytest.mark.parametrize("construir", [moodys_portada, fix_integral])
def test_cada_valor_construido_trae_metodo_bloque_bbox_y_cita_literal(sistema, pdf, construir):
    leido, resultado = _extraer(pdf, construir)
    textos = {item.bloque_ref: [item.texto] for item in leido.items}
    textos |= {t.bloque_ref: [c.texto for fila in t.filas for c in fila] for t in leido.tablas}

    construidos = [r for r in resultado.registros if r.estado == "construido" and r.crudo.tipo != "campo"]
    assert construidos
    for registro in construidos:
        dato = _objeto(resultado, registro.ruta)
        assert dato.metodo_extraccion == "regla"
        for evidencia in dato.evidence:
            assert evidencia.bbox is not None
            assert any(evidencia.quote in texto for texto in textos[evidencia.bloque_ref])


def test_lo_que_la_regla_no_encuentra_queda_null_con_su_fragmento(sistema, pdf):
    _, resultado = _extraer(pdf, moodys_portada)

    assert "resultado_neto" not in {m.metric for m in resultado.extraccion.metrics}
    nulo = next(n for n in resultado.nulos if n.campo == "metrics.resultado_neto")
    assert (nulo.bloque_ref, nulo.pagina) == ("#/tables/1", 1)
    assert "Deuda Total/EBITDA | 0,8x" in nulo.fragmento


def test_nota_e_instrumento_en_items_separados_del_mismo_bloque(sistema, pdf):
    _, resultado = _extraer(pdf, fix_integral)

    (nota,) = resultado.extraccion.ratings
    assert (nota.instrument, nota.instrument_type, nota.rating, nota.outlook) == (
        "Emisor de Largo Plazo", "issuer_long_term", "AAA(arg)", "estable")
    assert [e.quote for e in nota.evidence] == ["AAA(arg)", "Emisor de Largo Plazo"]


def test_una_variante_nueva_en_el_yaml_cambia_la_ubicacion(sistema, pdf):
    filas = [["Indicadores (miles de ARS)", "31/12/23 12 meses"], ["EBITDA", "100"]]
    perfil = sistema / "config/sistema/perfiles/FIX_SCR.yaml"
    sin_variante = _extraer(pdf, lambda: fix_con_tabla(filas, titulo="Indicadores"))[1]

    texto = perfil.read_text(encoding="utf-8")
    texto = texto.replace("  - nombre: integral", "  - &fix\n    nombre: integral")
    perfil.write_text(texto + "  - <<: *fix\n    nombre: indicadores\n    detectar: 'indicadores'\n"
                      "    tablas: [{contexto: 'indicadores'}]\n", encoding="utf-8")
    con_variante = extraer(_leer(pdf, lambda: fix_con_tabla(filas, titulo="Indicadores")),
                           perfiles.cargar(), escalas.cargar())

    assert (sin_variante.variante, con_variante.variante) == (None, "indicadores")
    assert [m.value_raw for m in con_variante.extraccion.metrics] == ["100"]


def test_cada_registro_crudo_trae_los_hechos_de_su_lectura(sistema, pdf):
    filas = [["Resumen Financiero (miles de ARS)", "31/12/23 12 meses", "dic-22"],
             ["Ventas (en el país)", "4.591.024 (11.252.700)", "300"]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    hechos = {(c.crudo.literal, c.crudo.coincidencia, c.crudo.numeros_en_celda, c.crudo.periodo_reconocido)
              for c in _celdas(resultado, metric="ventas")}
    assert hechos == {("4.591.024 (11.252.700)", "parcial", 2, True), ("300", "parcial", 1, False)}
    (exacta,) = _celdas(_extraer(pdf, moodys_portada)[1], metric="ebitda", literal="16.023")
    assert (exacta.crudo.alias, exacta.crudo.coincidencia) == ("EBITDA", "exacto")


def _periodos(resultado, metric):
    return {c.crudo.literal: (c.crudo.periodo.fin, c.crudo.periodo.meses, c.crudo.periodo.tipo)
            for c in _celdas(resultado, metric=metric)}


def test_el_cierre_de_una_fila_de_titulo_completa_el_ano_suelto(sistema, pdf):
    filas = [["Cifras Consolidadas", "Moneda", "Moneda"],
             ["(miles de ARS, año fiscal finalizado en octubre)", "Constante", "Constante"],
             ["Año", "2022", "2021"],
             ["Período", "12 meses", "12 meses"],
             ["EBITDA Operativo", "100", "200"]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    assert _periodos(resultado, "ebitda") == {"100": ("2022-10", 12, "fiscal_year"),
                                              "200": ("2021-10", 12, "fiscal_year")}


def test_el_ano_movil_sin_fin_toma_el_de_la_columna_interina(sistema, pdf):
    filas = [["Resumen Financiero (miles de ARS, año fiscal finalizado en diciembre)", "NIIF Año Móvil",
              "mar-25", "2024"],
             ["Período", "12 meses", "3 meses", "12 meses"],
             ["EBITDA Operativo", "100", "30", "90"]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    assert _periodos(resultado, "ebitda") == {"100": ("2025-03", 12, "ltm"), "30": ("2025-03", 3, "interim"),
                                              "90": ("2024-12", 12, "fiscal_year")}


def test_la_fecha_de_fix_sin_de_entre_dia_y_mes(sistema, pdf):
    def con_pie():
        doc = fix_con_tabla([["Resumen Financiero", "31/12/23 12 meses"], ["Margen de EBITDA", "14,2"]])
        fecha = next(t for t in doc.texts if t.text == "15 de marzo de 2024")
        fecha.text = fecha.orig = "Informe de Calificación | 7 diciembre 2022"
        return doc

    _, resultado = _extraer(pdf, con_pie)

    assert resultado.extraccion.report.report_date == "2022-12-07"


def test_la_fecha_de_fix_es_la_del_pie_aunque_otra_fecha_venga_antes(sistema, pdf):
    """FIX imprime la fecha de publicación en el pie de la portada; una fecha de los fundamentos, antes en el
    orden de lectura, no es la del informe."""
    def con_fecha_en_los_fundamentos():
        doc = fix_con_tabla([["Resumen Financiero", "31/12/23 12 meses"], ["Margen de EBITDA", "14,2"]],
                            textos=("Informe de Calificación | 7 diciembre 2022",))
        fecha = next(t for t in doc.texts if t.text == "15 de marzo de 2024")
        fecha.text = fecha.orig = "Completó con fecha 22 de abril de 2022 la cancelación de deuda."
        return doc

    _, resultado = _extraer(pdf, con_fecha_en_los_fundamentos)

    assert resultado.extraccion.report.report_date == "2022-12-07"


def test_moodys_mes_y_ano_solos_son_un_ejercicio_por_convencion(sistema, pdf):
    filas = [["En millones de ARS", "Jun-2024", "Jun-2023 (7)", "Dic-2022 Irregular", "Proy. 2025"],
             ["EBITDA", "500", "400", "300", "600"]]

    _, resultado = _extraer(pdf, lambda: moodys_con_tabla(filas))

    assert _periodos(resultado, "ebitda") == {"500": ("2024-06", 12, "fiscal_year"),
                                              "400": ("2023-06", 12, "fiscal_year"),
                                              "300": ("2022-12", None, None),
                                              "600": (None, None, None)}
    celdas = _celdas(resultado, metric="ebitda")
    hechos = {c.crudo.literal: (c.crudo.periodo_por_convencion, c.crudo.periodo_reconocido) for c in celdas}
    assert hechos == {"500": (True, False), "400": (True, False), "300": (False, False),
                      "600": (False, False)}


def test_el_periodo_entra_como_figura_y_lo_que_no_dice_queda_null(sistema, pdf):
    filas = [["En millones de ARS", "2022", "2T 2022", "2T 2023 (Dic-22)"],
             ["EBITDA", "500", "250", "300"]]

    _, resultado = _extraer(pdf, lambda: moodys_con_tabla(filas))

    leidas = {m.value_raw: (m.period_raw, m.period_end, m.period_months, m.period_type,
                            m.revision.senales if m.revision else [])
              for m in resultado.extraccion.metrics}
    assert leidas == {
        "500": ("2022", None, None, None, ["periodo_sin_cierre", "periodo_sin_meses", "periodo_sin_tipo"]),
        "250": ("2T 2022", None, 6, "interim", ["periodo_sin_cierre"]),
        "300": ("2T 2023 (Dic-22)", "2022-12", 6, "interim", [])}


@pytest.mark.parametrize("nota", [
    "(*) Calificaciones de Riesgo asignadas por Moody's Local AR Agente de Calificación de Riesgo S.A., "
    "Registro No.3 de la Comisión Nacional de Valores.",
    "Moody´s Local AR Agente de Calificación de Riesgo S.A. (\"Moody´s Local Argentina\") asigna "
    "calificaciones."])
def test_moodys_la_nota_de_la_calificadora_no_es_el_emisor(sistema, pdf, nota):
    """La nota que nombra a la calificadora va en la portada antes que el emisor, en el orden de lectura."""
    def con_nota():
        doc = moodys_con_tabla([["", "Dic-2024"], ["EBITDA", "500"]])
        calificadora = next(t for t in doc.texts if t.text == "Moody's Local Argentina")
        calificadora.text = calificadora.orig = f"Moody's Local Argentina {nota}"
        return doc

    _, resultado = _extraer(pdf, con_nota)

    assert resultado.extraccion.report.issuer_name == "Emisora Tabla S.A."


def test_un_informe_sin_emisor_sale_marcado(sistema, pdf):
    def sin_emisor():
        doc = fix_con_tabla([["Resumen Financiero", "31/12/23 12 meses"], ["Margen de EBITDA", "14,2"]])
        emisor = next(t for t in doc.texts if t.text == "Emisora Tabla S.A.")
        emisor.text = emisor.orig = "Calificación de deuda corporativa"
        return doc

    _, resultado = _extraer(pdf, sin_emisor)

    report = resultado.extraccion.report
    assert (report.issuer_name, report.revision.senales) == (None, ["informe_sin_emisor"])
    assert [m.value_raw for m in resultado.extraccion.metrics] == ["14,2"]


def test_mas_de_12_meses_no_es_una_duracion(sistema, pdf):
    filas = [["Resumen Financiero (miles de ARS)", "may-22 meses", "Sep- 23 meses 9"],
             ["Margen de EBITDA", "14,2", "12,1"]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    assert _periodos(resultado, "margen_ebitda") == {"14,2": ("2022-05", None, None),
                                                     "12,1": ("2023-09", 9, "interim")}


def test_el_ano_movil_entre_dos_interinas_toma_la_mas_reciente(sistema, pdf):
    filas = [["Resumen Financiero (miles de ARS)", "mar-24", "Año Móvil", "mar-25"],
             ["Período", "3 meses", "12 meses", "3 meses"],
             ["Margen de EBITDA", "10,1", "11,2", "12,3"]]

    _, resultado = _extraer(pdf, lambda: fix_con_tabla(filas))

    assert _periodos(resultado, "margen_ebitda")["11,2"] == ("2025-03", 12, "ltm")


# --- D01d: tablas que no se ubicaban y rótulos sin alias ----------------------------------------------------

_RESUMEN = [["Resumen Financiero (miles de ARS)", "dic-23", "dic-22"], ["Período", "12 meses", "12 meses"],
            ["EBITDA", "41.208", "30.115"]]


_SIGUE = [["Resultado Neto", "9.100", "7.300"], ["(*) Moneda constante a diciembre 2023", "", ""]]


_LEIDAS = {("2023-12", 12, "miles", "9.100"), ("2022-12", 12, "miles", "7.300")}


@pytest.mark.parametrize(("segunda", "extra", "esperado"), [
    (_SIGUE, {}, _LEIDAS),
    ([["Resultado Neto", "9.100"], ["Total", "1"]], {}, set()),
    (_SIGUE, {"titulo": "Obligaciones Negociables"}, set()),
    (_SIGUE, {"titulo": "Anexo II - Comparación con pares", "etiqueta": DocItemLabel.TEXT}, set()),
    (_SIGUE, {"pie": "Fuente: FIX en base a los estados contables de la compañía"}, _LEIDAS),
    (_SIGUE, {"titulo": "Obligaciones Negociables", "en_otra_pagina": "Obligaciones Negociables"}, set()),
    (_SIGUE, {"encabezado": "Finanzas Corporativas"}, _LEIDAS),
    (_SIGUE, {"titulo": "Flujo de Caja", "etiqueta": DocItemLabel.TEXT}, _LEIDAS),
], ids=["mismas_columnas", "otras_columnas", "con_titulo_propio", "con_anexo_como_texto", "con_fuente_al_pie",
        "con_titulo_repetido_en_otra_pagina", "con_encabezado_de_pagina_en_el_cuerpo", "con_subtitulo_suyo"])
def test_d01d_1_la_tabla_que_sigue_en_la_otra_pagina_toma_los_periodos_de_la_anterior(sistema, pdf, segunda,
                                                                                    extra, esperado):
    _, resultado = _extraer(pdf, lambda: fix_tabla_que_sigue(_RESUMEN, segunda, **extra))

    leidas = {(m.period_end, m.period_months, m.scale, m.value_raw) for m in resultado.extraccion.metrics
              if m.metric == "resultado_neto"}
    assert leidas == esperado


def test_d01d_1_la_parte_unida_toma_la_moneda_que_declara(sistema, pdf):
    segunda = [["(millones de USD) Normas Contables", "NIIF", "NIIF"], ["Resultado Neto", "91", "73"],
               _SIGUE[1]]  # la nota con fecha: así no la une la ingesta

    _, resultado = _extraer(pdf, lambda: fix_tabla_que_sigue(_RESUMEN, segunda))

    leidas = {(m.period_end, m.scale, m.currency, m.value_raw) for m in resultado.extraccion.metrics
              if m.metric in ("resultado_neto", "ebitda")}
    assert leidas == {("2023-12", "millones", "USD", "91"), ("2022-12", "millones", "USD", "73"),
                      ("2023-12", "miles", "ARS", "41.208"), ("2022-12", "miles", "ARS", "30.115")}


def test_d01d_1_la_continuacion_es_una_sola_tabla_para_el_completado_y_los_ratios(sistema, pdf):
    segunda = [["Deuda total", "82.416", "60.230"], ["EBITDA", "41.208", "1"]]  # EBITDA repetido: incidencia

    leido, resultado = _extraer(pdf, lambda: fix_tabla_que_sigue(_RESUMEN, segunda))

    metricas = resultado.extraccion.metrics
    assert len({m.evidence[0].bloque_ref for m in metricas}) == 1
    pedidos = [p for p in armar(resultado, leido) if p.tipo == "metricas"]
    nulos = [p.campo for p in pedidos if p.origen == "null"]
    assert len(nulos) == len(set(nulos))
    incidencias = [p for p in pedidos if p.origen == "incidencia"]
    assert incidencias
    assert all("12 meses" in p.fragmento and "Deuda total" in p.fragmento for p in incidencias)
    derivados = {(m.metric, m.period_end) for m in ratios.agregar_derivados(resultado.extraccion).metrics
                 if m.origin == "derived"}
    assert ("deuda_total_ebitda", "2023-12") in derivados  # EBITDA en la página 2, deuda en la 3


def test_d01d_1_la_confianza_ve_la_continuacion_como_la_leyeron_las_reglas(sistema, pdf):
    segunda = [["(millones de USD) Normas Contables", "NIIF", "NIIF"], ["Resultado Neto", "91", "73"],
               _SIGUE[1]]

    leido, resultado = _extraer(pdf, lambda: fix_tabla_que_sigue(_RESUMEN, segunda))

    variante = perfiles.variante_de(perfiles.cargar(), resultado.perfil, resultado.variante)
    contexto = confianza.ContextoConfianza(resultado, variante, escalas.cargar())
    evaluados = confianza.evaluar_informe(resultado.extraccion, leido, contexto)
    senales = {(m.metric, m.period_end): set(evaluados[f"metrics[{i}]"].senales)
               for i, m in enumerate(resultado.extraccion.metrics)}
    completas = {"cita_literal_encontrada", "fila_con_alias", "periodo_en_encabezado", "escala_en_encabezado"}
    assert completas <= senales[("ebitda", "2023-12")]
    assert completas | {"tabla_partida_entre_paginas"} <= senales[("resultado_neto", "2023-12")]
    assert "tabla_partida_entre_paginas" not in senales[("ebitda", "2023-12")]  # su encabezado, en su página


def test_d01d_1_lo_que_el_llm_cita_de_la_continuacion_lleva_la_pagina_de_su_fila(sistema, pdf):
    segunda = [["Deuda Fin. Total Ajustada", "500", "400"], _SIGUE[1]]  # sin alias: queda `null` para el LLM
    leido, resultado = _extraer(pdf, lambda: fix_tabla_que_sigue(_RESUMEN, segunda))
    pedido = next(p for p in armar(resultado, leido)
                  if p.campo == "metrics.deuda_total" and p.origen == "null")
    valor = esquema.ValorLeido(metrica="deuda_total", rotulo="Deuda Fin. Total Ajustada", periodo="dic-23",
                               cierre="2023-12", meses=12, tipo_periodo="fiscal_year", valor="500",
                               escala="miles", moneda="ARS", cita="Deuda Fin. Total Ajustada | 500 | 400")

    verificado = items([pedido], esquema.Metricas(valores=[valor]))[0].dato
    guardado = verificado.model_dump(mode="json")  # como lo guardó un `completar` anterior: con la página 2
    guardado["evidence"][0]["page"] = pedido.pagina
    propuesta = {"marca": VERIFICADA, "datos": [guardado]}
    extraccion, _, contextos = aplicar(resultado.extraccion, [(pedido, propuesta)])

    assert pedido.pagina == 2 and verificado.evidence[0].page == 3
    ruta, metrica = next((f"metrics[{i}]", m) for i, m in enumerate(extraccion.metrics)
                         if m.metric == "deuda_total")
    assert metrica.evidence[0].page == 3
    variante = perfiles.variante_de(perfiles.cargar(), resultado.perfil, resultado.variante)
    contexto = confianza.ContextoConfianza(resultado, variante, escalas.cargar(), contextos)
    evaluado = confianza.evaluar_informe(extraccion, leido, contexto)[ruta]
    assert not evaluado.incidencias
    esperadas = {"cita_literal_encontrada", "numero_en_cita", "tabla_partida_entre_paginas"}
    assert esperadas <= set(evaluado.senales)


@pytest.mark.parametrize(("cita", "valor", "pagina"), [
    ("Deuda Fin. Total Ajustada | 500 | 400", None, 2),
    ("EBITDA | 41.208 | 30.115\nDeuda Fin. Total Ajustada | 500 | 400", None, 2),  # varias filas: el final
    ("Deuda Fin. Total Ajustada | 500 | 400\nResultado Neto | 9.100", None, 3),  # termina en la continuación
    ("Deuda Fin. Total Ajustada | 500 | 400\nResultado Neto | 9.100", "500", 2),  # la fila del valor
    ("Deuda Fin. Total Ajustada | 500 | 400\nResultado Neto | 9.100", "9.100", 3),
], ids=["una_fila", "dos_filas", "cruza_la_pagina", "cruza_con_el_valor_antes", "cruza_con_el_valor_despues"])
def test_d01d_1_la_pagina_de_la_cita_es_la_de_la_fila_donde_termina(sistema, pdf, cita, valor, pagina):
    primera = [*_RESUMEN, ["Deuda Fin. Total Ajustada", "500", "400"]]  # sin alias: `null` para el LLM
    segunda = [["Resultado Neto", "9.100", "7.300"], ["", "", ""], ["Total", "", ""], _SIGUE[1]]
    leido, resultado = _extraer(pdf, lambda: fix_tabla_que_sigue(primera, segunda))

    pedido = next(p for p in armar(resultado, leido)
                  if p.campo == "metrics.deuda_total" and p.origen == "null")

    assert pedido.pagina_de(cita, valor) == pagina  # las filas vacías o cortas de la continuación no cuentan


@pytest.mark.parametrize("construir", [
    lambda: moodys_con_tabla([["", "Dic-2024", "Dic-2023"], ["EBITDA", "500", "400"]],
                             titulo="Anexo I: Principales indicadores financieros"),
    lambda: fix_con_tabla([["", "31/12/23 12 meses"], ["EBITDA", "500"]],
                          titulo="Anexo I. Datos Financieros"),
], ids=["moodys", "fix"])
def test_d01d_2_el_anexo_con_otro_titulo_ubica_su_tabla(sistema, pdf, construir):
    _, resultado = _extraer(pdf, construir)

    assert "500" in [m.value_raw for m in resultado.extraccion.metrics]


@pytest.mark.parametrize(("encabezado", "previo", "esperado"), [
    ("Feb-2024 (Últ. 12 meses)", None, ["526", "875"]),
    ("Feb-2024", "La deuda bajó en los últimos 12 meses.", []),
], ids=["en_el_encabezado", "solo_en_el_texto"])
def test_d01d_3_moodys_ubica_la_tabla_por_el_ano_movil_del_encabezado(sistema, pdf, encabezado, previo,
                                                                     esperado):
    filas = [["", encabezado, "May-2023"], ["EBITDA", "875", "526"]]
    titulo = "Anexo I: Información contable e indicadores operativos y financieros"

    _, resultado = _extraer(pdf, lambda: moodys_con_tabla(filas, titulo, titulo_despues=True, previo=previo))

    assert sorted(m.value_raw for m in resultado.extraccion.metrics) == esperado
    assert all(m.evidence[0].table is None for m in resultado.extraccion.metrics)  # sin título que citar


def test_d01d_3_con_el_anexo_ubicado_el_ano_movil_no_suma_otras_tablas(sistema, pdf):
    resumen = [["", "Dic-2024 (Últ. 12 meses)"], ["EBITDA", "999"]]
    filas = [["", "Dic-2024", "Dic-2023"], ["EBITDA", "500", "400"]]
    titulo = "Anexo I: Información contable e indicadores operativos y financieros"

    _, resultado = _extraer(pdf, lambda: moodys_con_tabla(filas, titulo, resumen=resumen))

    assert sorted(m.value_raw for m in resultado.extraccion.metrics) == ["400", "500"]


@pytest.mark.parametrize(("agencia", "rotulo", "metrica"), [
    ("FIX", "Flujo de fondos libres", "flujo_fondos_libre"),
    ("FIX", "Deuda financiera total", "deuda_total"),
    ("Moody", "CFO / Deuda ajustada", "cfo_deuda"),
])
def test_d01d_4_rotulos_que_ahora_tienen_alias(sistema, agencia, rotulo, metrica):
    perfil = next(p for p in perfiles.cargar() if p.agencia.startswith(agencia))

    assert {v.reconocer(rotulo).metric for v in perfil.variantes} == {metrica}
