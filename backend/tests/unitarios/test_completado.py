"""Criterios 1 a 7 y 10 a 12 de D01b: qué se pide, el esquema, a ciegas, el estado de lo que sale, la
escalera, los fallos, las marcas, el pedido a OpenRouter, los reintentos y los informes sin tabla. Con
`LLMFalso`, sin red.
"""
import json
import shutil
from dataclasses import replace

import pytest
from completado_falso import contexto, metricas, respuesta
from documentos_falsos import (
    CONFIG,
    ConvertidorFalso,
    fix_con_tabla,
    fix_notas,
    moodys_notas,
    moodys_portada,
)
from langchain_core.messages import HumanMessage

from oversaight import documento, escalas, llm, perfiles, rutas
from oversaight.completado import esquema
from oversaight.completado.aplicar import (
    COINCIDE,
    COMPLETO,
    DIFIERE,
    _coincide,
    _incidencia,
    aplicar,
    reaplicar_corrida,
)
from oversaight.completado.lecturas import leer, mensajes
from oversaight.completado.marcas import combinar
from oversaight.completado.pedidos import AGOTADO, MARCAS, NULL_CONFIRMADO, VERIFICADA, Pedido, armar, grupos
from oversaight.completado.verificar import items, sueltas
from oversaight.extraccion.reglas import extraer
from oversaight.ingesta import Ingesta
from oversaight.registro import Corrida

CONFIG_REAL = rutas.RAIZ / "config/sistema"
FILAS = [["Resumen Financiero (miles de ARS)", "dic-23"], ["Ingresos", "1.500"],
         ["Pasivo financiero", "3.000"]]
CON_INCIDENCIA = [["Resumen Financiero", "dic-23"], ["EBITDA", "100"]]  # monto sin escala
DEUDA = {"metrica": "deuda_total", "rotulo": "Pasivo financiero", "periodo": "dic-23", "cierre": "2023-12",
         "meses": 12, "tipo_periodo": "fiscal_year", "valor": "3.000", "escala": "miles", "moneda": "ARS",
         "cita": "Pasivo financiero | 3.000"}
INVENTADA = {**DEUDA, "valor": "9.999", "cita": "Pasivo financiero | 9.999"}


@pytest.fixture
def sistema(repo):
    """El repo de prueba con los perfiles, las escalas, las secciones y el completado del sistema."""
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copytree(CONFIG_REAL / "agentes", repo / "config/sistema/agentes")
    for archivo in ("escalas.yaml", "secciones.yaml", "precios.yaml"):
        shutil.copy(CONFIG_REAL / archivo, repo / f"config/sistema/{archivo}")
    return repo


def _extraer(pdf, construir):
    with Corrida("test") as corrida:
        ingesta = Ingesta(CONFIG, corrida, ConvertidorFalso(construir))
        leido = documento.leer(ingesta.documento("DOC", pdf, forzar=True))
    return leido, extraer(leido, perfiles.cargar(), escalas.cargar())


def _proponer(pedidos, respuestas, **cambios):
    """Las propuestas de `pedidos` como las arma `completar`: tres lecturas por `null`, una por incidencia."""
    ctx, falso = contexto(respuestas, **cambios)
    propuestas = []
    for grupo in grupos(pedidos):
        veces = ctx.config.lecturas if grupo[0].origen == "null" else 1
        lecturas = [leer(grupo, indice, ctx) for indice in range(veces)]
        propuestas += [combinar(pedido, lecturas) for pedido in grupo]
    return propuestas, falso


def _deuda(pdf):
    leido, resultado = _extraer(pdf, lambda: fix_con_tabla(FILAS))
    (pedido,) = [p for p in armar(resultado, leido) if p.campo == "metrics.deuda_total"]
    return resultado, pedido


def _sin_fragmento(texto: str) -> str:
    return texto.split("<<<")[0]


def test_1_solo_se_piden_los_null_y_las_incidencias(sistema, pdf):
    leido, resultado = _extraer(pdf, moodys_portada)
    pedidos = armar(resultado, leido)
    metricas_ = resultado.extraccion.metrics

    nulos = {n.campo for n in resultado.nulos if n.fragmento and n.campo.startswith("metrics.")}
    assert {p.campo for p in pedidos if p.origen == "null" and p.tipo == "metricas"} == nulos
    pendientes = {f"metrics[{i}]" for i, m in enumerate(metricas_) if m.revision}
    assert {p.ruta for p in pedidos if p.origen == "incidencia"} == pendientes
    resueltas = {f"metrics.{m.metric}" for m in metricas_ if m.revision is None}
    assert resueltas and not resueltas & {p.campo for p in pedidos}
    assert all(p.fragmento for p in pedidos)


@pytest.mark.parametrize("tipo", esquema.ESQUEMAS)
def test_2_el_esquema_no_tiene_estado_ubicacion_ni_confianza(tipo):
    texto = json.dumps(esquema.json_schema(tipo)).lower()

    prohibidos = ("revision", "metodo_extraccion", "bloque_ref", "bbox", "confianza", "confidence", "score")
    assert not [prohibido for prohibido in prohibidos if prohibido in texto]


@pytest.mark.parametrize(("filas", "textos", "literal"), [
    ([["Resumen Financiero", "31/12/23 12 meses"], ["EBITDA", "1.234"]], (), "1.234"),
    ([["Resumen Financiero", "31/12/23 12 meses"], ["Margen de EBITDA", "14,2"]],
     ("Emisor de Largo Plazo", "AAA+(arg)"), "AAA+(arg)"),
], ids=["metrica", "nota"])
def test_3_el_pedido_de_una_incidencia_no_trae_lo_leido(sistema, pdf, filas, textos, literal):
    leido, resultado = _extraer(pdf, lambda: fix_con_tabla(filas, textos=textos))
    incidencias = [p for p in armar(resultado, leido) if p.origen == "incidencia"]

    assert incidencias
    for grupo in grupos(incidencias):
        pedido = mensajes(grupo, contexto([])[0].prompt)[-1].content
        assert literal not in _sin_fragmento(pedido)
        assert literal in pedido  # solo dentro del fragmento, como figura en el informe


def test_4_lo_del_llm_sale_pendiente_con_una_marca_aunque_el_json_diga_otro_estado(sistema, pdf):
    resultado, pedido = _deuda(pdf)
    con_estado = {**DEUDA, "revision": {"estado": "confirmado"}, "metodo_extraccion": "regla"}

    (propuesta,), _ = _proponer([pedido], [metricas(con_estado), metricas(DEUDA)] * 3)
    extraccion, origenes, _ = aplicar(resultado.extraccion, [(pedido, {"marca": propuesta.marca,
                                                                   "datos": propuesta.datos})])

    (ruta,) = origenes
    dato = extraccion.metrics[int(ruta.rstrip("]").split("[")[1])]
    assert (dato.metric, dato.metodo_extraccion, dato.revision.estado) == ("deuda_total", "llm", "pendiente")
    assert [s for s in dato.revision.senales if s in MARCAS] == [VERIFICADA]
    assert all(m.metodo_extraccion == "regla" for m in extraccion.metrics if m is not dato)


def test_5_una_cita_que_no_esta_se_reintenta_una_vez_con_el_error(sistema, pdf):
    _, pedido = _deuda(pdf)

    (propuesta,), falso = _proponer([pedido], [metricas(INVENTADA)] * 6)

    assert len(falso.recibidos) == 6  # tres lecturas, cada una con un solo reintento
    segundo = falso.recibidos[1][-1].content
    assert "Pasivo financiero | 9.999" in segundo and "no está en el fragmento" in segundo
    assert (propuesta.marca, propuesta.datos) == (AGOTADO, [])
    assert "no está en el fragmento" in propuesta.motivo
    assert all(lectura["reintento"] for lectura in propuesta.lecturas)


@pytest.mark.parametrize("falla", [
    respuesta({"otra": "cosa"}),
    llm.error_falso("conexion"),
    llm.error_falso("rechazo"),
    llm.error_falso("filtro"),
], ids=["json_invalido", "conexion_hasta_el_tope", "rechazo_400", "filtro_de_contenido"])
def test_6_una_respuesta_invalida_o_una_llamada_fallida_deja_agotado(sistema, pdf, falla):
    resultado, pedido = _deuda(pdf)

    (propuesta,), _ = _proponer([pedido], [falla] * 30, reintentos_conexion=1)
    extraccion, origenes, _ = aplicar(resultado.extraccion, [(pedido, {"marca": propuesta.marca,
                                                                   "datos": propuesta.datos})])

    assert (propuesta.marca, propuesta.datos) == (AGOTADO, [])
    assert "sk-or" not in propuesta.motivo and "parámetro no soportado" not in propuesta.motivo
    assert not origenes and extraccion == resultado.extraccion  # sin valor de relleno


def _mixtas(pdf, respuestas):
    _, pedido = _deuda(pdf)
    (propuesta,), _ = _proponer([pedido], respuestas)
    return propuesta


def test_6_una_respuesta_cortada_se_paga_y_no_cuenta_como_falla_del_proveedor(sistema, pdf):
    _, pedido = _deuda(pdf)
    ctx, _ = contexto([llm.error_falso("largo")] * 2)

    lectura = leer([pedido], 0, ctx)

    assert len(lectura.llamadas) == 2 and lectura.reintento  # va a la escalera, como un JSON inválido
    assert [llamada["costo_usd"] for llamada in lectura.llamadas] == [0.002, 0.002]  # suma al tope
    assert not lectura.sin_respuesta and "cortada" in lectura.fallo  # queda en la caché: no se vuelve a pedir


def test_8_lo_que_no_es_de_ningun_pedido_queda_en_la_lectura(sistema, pdf):
    _, pedido = _deuda(pdf)
    ctx, _ = contexto([metricas(DEUDA, {**DEUDA, "metrica": "ventas"}, {**DEUDA, "periodo": "dic-22"})])

    lectura = leer([replace(pedido, periodo="dic-23")], 0, ctx)

    sueltas = [(s["intento"], s["respuesta"]["metrica"], s["respuesta"]["periodo"]) for s in lectura.sueltas]
    assert sueltas == [(0, "ventas", "dic-23"), (0, "deuda_total", "dic-22")]  # otra métrica, otro período
    assert [item.dato.value_raw for item in lectura.items] == ["3.000"]  # la suya sí cuenta


def test_6_una_respuesta_que_el_cliente_no_lee_es_un_error_sin_su_texto(sistema):
    ctx, falso = contexto([ValueError("{'message': 'texto del proveedor'}")])

    with pytest.raises(llm.LLMError) as fallo:
        llm.invocar(falso, [], ctx.config)

    assert "texto del proveedor" not in str(fallo.value) and fallo.value.respuesta is None


def test_6_un_reintento_ilegible_no_vuelve_agotado_lo_que_la_primera_contesto(sistema, pdf):
    leido, resultado = _extraer(pdf, lambda: fix_con_tabla(FILAS))
    (grupo,) = [g for g in grupos(armar(resultado, leido))
                if any(p.campo == "metrics.deuda_total" for p in g)]
    assert len(grupo) > 1

    propuestas, _ = _proponer(grupo, [metricas(INVENTADA), respuesta({"otra": "cosa"})] * 3)

    marcas = {p.pedido.campo: p.marca for p in propuestas}
    assert marcas.pop("metrics.deuda_total") == AGOTADO  # su cita no verificó
    assert set(marcas.values()) == {NULL_CONFIRMADO}  # la primera respuesta dijo que no están


_ENCABEZADO = "\n".join(["Año | 2.018 | 2.019", "Período | 12 meses | 12 meses",
                          "EBITDA Operativo | 3.853.726 | 5.992.626"])


def _ebitda(periodo: str, valor: str) -> esquema.ValorLeido:
    return esquema.ValorLeido(metrica="ebitda", rotulo="EBITDA Operativo", periodo=periodo, cierre=None,
                              meses=12, tipo_periodo=None, valor=valor, escala=None, moneda=None,
                              cita="EBITDA Operativo | 3.853.726 | 5.992.626")


def test_6_un_periodo_de_dos_filas_de_encabezado_cruza_con_una_celda_o_con_lo_pedido():
    pedidos = [Pedido(f"k{anio}", "incidencia", "metricas", "metrics.ebitda", f"2.0{anio} 12 meses",
                      _ENCABEZADO, 1, "#/tables/0") for anio in (18, 19)]
    valores = [_ebitda("2.018", "3.853.726"), _ebitda("2.019 12 meses", "5.992.626"),
               _ebitda("12 meses", "3.853.726")]  # el último, ambiguo: no cruza con ninguno

    cruzados = [(item.pedido.clave, item.dato.value_raw, item.dato.period_raw)
                for item in items(pedidos, esquema.Metricas(valores=valores))]

    assert cruzados == [("k18", "3.853.726", "2.018 12 meses"), ("k19", "5.992.626", "2.019 12 meses")]


def test_6_un_periodo_igual_gana_al_que_lo_contiene():
    tabla = "Año | 1T 2023 (Últ.12 meses) | 1T 2023\nEBITDA Operativo | 1.073 | 178"
    pedidos = [Pedido(f"k{i}", "incidencia", "metricas", "metrics.ebitda", periodo, tabla, 1, "#/tables/0")
               for i, periodo in enumerate(("1T 2023 (Últ.12 meses)", "1T 2023"))]
    valores = [esquema.ValorLeido(metrica="ebitda", rotulo="EBITDA Operativo", periodo=periodo, cierre=None,
                                  meses=None, tipo_periodo=None, valor=valor, escala=None, moneda=None,
                                  cita="EBITDA Operativo | 1.073 | 178")
               for periodo, valor in (("1T 2023", "178"), ("1T 2023 (Últ.12 meses)", "1.073"))]

    respuesta_ = esquema.Metricas(valores=valores)

    cruzados = [(item.pedido.clave, item.dato.value_raw) for item in items(pedidos, respuesta_)]

    assert cruzados == [("k1", "178"), ("k0", "1.073")] and sueltas(pedidos, respuesta_) == []


_CALIFICACIONES = ("Moody's Local Argentina afirma la calificación de emisor en moneda local de la "
                   "compañía en BBB.ar a las ON previamente emitidas.")


def test_3_una_nota_sin_alcance_se_pide_sin_alcance_y_acepta_el_que_lea_el_llm():
    pedido = Pedido("k", "incidencia", "notas", "ratings", None, _CALIFICACIONES, 2, "#/texts/9",
                    "ratings[0]", "nota|ON|debt_instrument|unspecified", "tipo debt_instrument")
    nota = esquema.NotaPropuesta(instrumento="ON", tipo_instrumento="debt_instrument", alcance="local",
                                 nota="BBB.ar", perspectiva=None, accion="affirmed", nota_anterior=None,
                                 cita=_CALIFICACIONES)

    (item,) = items([pedido], esquema.Notas(notas=[nota]))

    assert item.dato.rating == "BBB.ar" and item.dato.currency_scope == "local"


def test_1_una_nota_con_incidencia_leida_fuera_de_calificaciones_va_con_su_bloque(sistema, pdf):
    tabla = [["Calificación", "Actual"], ["Calificación de emisor en moneda local (ML)", "AA-.ar"],
             ["Calificación de emisor en moneda local", "A+.ar"]]
    leido, resultado = _extraer(pdf, lambda: moodys_notas(tabla, seccion="Calificaciones actuales",
                                                          textos=("Perspectiva estable.",)))

    notas = [p for p in armar(resultado, leido) if p.tipo == "notas"]

    assert len(notas) == 2
    assert all("Perspectiva estable." in p.fragmento and "| AA-.ar" in p.fragmento for p in notas)


_LISTA = ("FIX asignó en A2(arg) a la Obligación Negociable Clase 15 y en A-(arg) a la Obligación Negociable "
          "Clase 18.")


def _nota_de(instrumento: str, nota: str) -> esquema.NotaPropuesta:
    return esquema.NotaPropuesta(instrumento=instrumento, tipo_instrumento="debt_instrument", alcance="local",
                                 nota=nota, perspectiva=None, accion="assigned", nota_anterior=None,
                                 cita=_LISTA)


@pytest.mark.parametrize(("leido", "nota", "esperadas", "sueltas_"), [
    ("ON", "A2(arg)", ["A2(arg)"], ["A-(arg)"]),
    ("ON", "AA(arg)", [], ["A2(arg)", "A-(arg)"]),
    ("Obligación Negociable Clase 18", "A-(arg)", ["A-(arg)"], ["A2(arg)"]),
], ids=["recortado", "recortado_otra_nota", "igual"])
def test_3_si_ninguna_nota_nombra_el_instrumento_leido_responde_la_de_su_tipo_y_nota(leido, nota, esperadas,
                                                                                     sueltas_):
    pedido = Pedido("k", "incidencia", "notas", "ratings", None, _LISTA, 1, "#/texts/9", "ratings[0]",
                    f"nota|{leido}|debt_instrument|unspecified", "tipo debt_instrument", nota)
    respuesta = esquema.Notas(notas=[_nota_de("Obligación Negociable Clase 15", "A2(arg)"),
                                     _nota_de("Obligación Negociable Clase 18", "A-(arg)")])

    assert [item.dato.rating for item in items([pedido], respuesta)] == esperadas
    assert [n["nota"] for n in sueltas([pedido], respuesta)] == sueltas_  # lo que no fue a ningún pedido
    assert nota not in _sin_fragmento(mensajes([pedido], contexto([])[0].prompt)[-1].content)  # a ciegas


def test_7_dos_instrumentos_con_la_misma_nota_y_otra_perspectiva_no_completan_la_regla():
    regla = {"rating": "A2(arg)", "instrument": "ON", "instrument_type": None, "outlook": None,
             "action": "not_stated", "previous_rating": None, "previous_outlook": None, "evidence": [],
             "revision": {"estado": "pendiente", "senales": ["nota_sin_instrumento"]}}
    clase = {**regla, "instrument_type": "debt_instrument", "action": "assigned", "revision": None}
    datos = [{**clase, "instrument": "ON Clase 15", "outlook": "estable"},
             {**clase, "instrument": "ON Clase 16", "outlook": "negativa"}]

    dudosa = _incidencia(regla, {"datos": datos})
    unica = _incidencia(regla, {"datos": datos[:1]})

    assert (dudosa["outlook"], dudosa["instrument_type"]) == (None, None)
    assert (unica["outlook"], unica["instrument_type"]) == ("estable", "debt_instrument")
    assert VERIFICADA in dudosa["revision"]["senales"]


_DICTAMEN = "\n".join([
    "El Consejo de Calificación de FIX, realizado el 22 de agosto de 2022, confirmó en AA+(arg) la "
    "calificación de Emisor de Largo Plazo de los siguientes instrumentos emitidos por la compañía:",
    "Obligaciones Negociables Clase II por hasta USD 400 millones.",
    "Obligaciones Negociables Clase IV por hasta USD 50 millones.",
    "La Perspectiva es \"Estable\"."])
_ATRIBUTOS = Pedido("k", "null", "atributos", "ratings", None, _DICTAMEN, 23, "#/texts/40", "ratings[1]",
                    "nota|ON Clase IV|debt_instrument|unspecified", "instrumento «ON Clase IV»")


_RENGLON = "Obligaciones Negociables Clase IV por hasta USD 50 millones."


@pytest.mark.parametrize(("citas", "anterior", "motivo"), [
    (["confirmó en AA+(arg) la calificación de Emisor", _RENGLON, 'La Perspectiva es "Estable"'], None, None),
    (["confirmó en AA+(arg) la calificación: Obligaciones Negociables Clase IV"], None, "no está en"),
    ([_RENGLON], "AA+(arg)", "ninguna cita"),
], ids=["citas_separadas", "empalmada", "anterior_sin_cita"])
def test_5_los_atributos_de_un_instrumento_listado_van_con_una_cita_por_parte(citas, anterior, motivo):
    atributos = esquema.AtributosDe(pedido=1, accion="affirmed", perspectiva="estable",
                                    nota_anterior=anterior, citas=citas)

    (item,) = items([_ATRIBUTOS], esquema.Atributos(atributos=[atributos]))

    if motivo is None:
        assert [e["quote"] for e in item.dato["evidence"]] == citas
    else:
        assert item.dato is None and motivo in item.motivo


def test_9_la_llamada_registra_los_reintentos_por_limite(sistema, pdf):
    _, pedido = _deuda(pdf)
    ctx, _ = contexto([llm.error_falso("limite"), metricas(DEUDA)], reintentos_limite=2)

    lectura = leer([pedido], 0, ctx)

    (llamada,) = lectura.llamadas
    assert (llamada["reintentos_limite"], llamada["reintentos_conexion"]) == (1, 0)


@pytest.mark.parametrize(("kind", "coincide"), [("ratio", True), ("currency", False)])
def test_7_en_un_ratio_la_moneda_de_las_reglas_no_impide_completar_el_cierre(kind, coincide):
    regla = {"metric": "margen_ebitda", "kind": kind, "value": "23.9", "period_end": None,
             "period_months": 12, "period_type": None, "scale": None, "currency": "ARS"}
    llm_ = {**regla, "period_end": "2018-10", "currency": None}

    assert _coincide(regla, llm_) is coincide


_FECHA_PEDIDA = Pedido("k", "null", "informe", "report.report_date", None,
                       "Buenos Aires, 30 de noviembre de 2026", 1, "#/texts/0")


@pytest.mark.parametrize(("fecha", "cita", "motivo"), [
    ("20261130", "30 de noviembre de 2026", "AAAA-MM-DD"),
    ("2026-W48-1", "30 de noviembre de 2026", "AAAA-MM-DD"),
    ("2026-11-30", "30", "contrato"),
], ids=["sin_guiones", "semana_iso", "cita_corta"])
def test_6_una_fecha_o_una_cita_que_el_contrato_no_acepta_no_verifica(fecha, cita, motivo):
    datos = esquema.DatosInforme(emisor=None, cita_emisor=None, fecha=fecha, cita_fecha=cita)

    (item,) = items([_FECHA_PEDIDA], datos)

    assert item.dato is None and motivo in item.motivo


def test_6_una_fecha_aaaa_mm_dd_con_su_cita_verifica():
    datos = esquema.DatosInforme(emisor=None, cita_emisor=None, fecha="2026-11-30",
                                 cita_fecha="30 de noviembre de 2026")

    (item,) = items([_FECHA_PEDIDA], datos)

    assert item.dato["report_date"] == "2026-11-30"


def test_7_tres_lecturas_que_no_lo_encuentran_confirman_el_null(sistema, pdf):
    propuesta = _mixtas(pdf, [metricas()] * 3)

    assert (propuesta.marca, propuesta.datos) == (NULL_CONFIRMADO, [])


def test_7_dos_valores_verificados_y_un_no_esta_proponen_el_valor(sistema, pdf):
    propuesta = _mixtas(pdf, [metricas(DEUDA), metricas(), metricas(DEUDA)])

    assert propuesta.marca == VERIFICADA
    assert [d["value_raw"] for d in propuesta.datos] == ["3.000"]


@pytest.mark.parametrize("respuestas", [[metricas()], [metricas({**INVENTADA, "metrica": "ebitda"})] * 2],
                         ids=["no_esta", "agotada"])
def test_7_en_una_incidencia_el_llm_no_confirma_nada_y_queda_la_regla(sistema, pdf, respuestas):
    leido, resultado = _extraer(pdf, lambda: fix_con_tabla(CON_INCIDENCIA))
    (pedido,) = [p for p in armar(resultado, leido) if p.origen == "incidencia"]

    (propuesta,), _ = _proponer([pedido], respuestas)
    extraccion, _, _ = aplicar(resultado.extraccion, [(pedido, {"marca": propuesta.marca,
                                                             "datos": propuesta.datos})])

    assert propuesta.marca == AGOTADO
    (regla,), (despues,) = resultado.extraccion.metrics, extraccion.metrics
    estado = (despues.value_raw, despues.metodo_extraccion, despues.revision.estado)
    assert estado == ("100", "regla", "pendiente")
    assert set(despues.revision.senales) == {*regla.revision.senales, AGOTADO}


def test_10_el_pedido_fija_el_proveedor_la_semilla_y_no_lleva_temperatura(sistema, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-prueba")
    config = contexto([])[0].config
    formato = llm.formato("metricas", esquema.json_schema("metricas"))

    for lectura in range(config.lecturas):
        enlazado = llm.estructurado(config, lectura).bind(response_format=formato)
        cuerpo = enlazado.bound._get_request_payload([HumanMessage("pedido")], **enlazado.kwargs)
        assert cuerpo["seed"] == config.seed + lectura and "temperature" not in cuerpo
        assert cuerpo["extra_body"]["provider"] == {"only": ["openai"], "allow_fallbacks": False,
                                                    "require_parameters": True}
        assert cuerpo["model"] == "openai/gpt-6-luna" and cuerpo["response_format"]["json_schema"]["strict"]


@pytest.mark.parametrize(("error", "campo"), [
    (llm.error_falso("limite"), "reintentos_limite"),
    (llm.error_falso("conexion"), "reintentos_conexion"),
], ids=["limite", "conexion"])
def test_11_reintenta_hasta_el_tope_y_falla_sin_la_clave(sistema, monkeypatch, error, campo):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secreta")
    ctx, falso = contexto([error] * 10, **{campo: 2})

    with pytest.raises(llm.LLMError) as fallo:
        llm.invocar(falso, [], ctx.config)

    assert len(falso.recibidos) == 3  # la llamada y dos reintentos
    assert "sk-or-secreta" not in str(fallo.value) and fallo.value.__cause__ is None



def test_12_sin_la_tabla_que_espera_el_perfil_no_hay_pedidos_de_metricas(sistema, pdf):
    nota = "Emisor de Largo Plazo: AA(arg), Perspectiva Estable"
    leido, resultado = _extraer(pdf, lambda: fix_notas([nota]))

    pedidos = armar(resultado, leido)

    assert resultado.extraccion is not None and not resultado.extraccion.metrics
    assert pedidos and not [p for p in pedidos if p.tipo == "metricas"]



def test_7_lecturas_que_difieren_en_lo_que_completa_el_llm_votan_por_un_solo_dato(sistema, pdf):
    otra = {**DEUDA, "tipo_periodo": None, "moneda": "USD"}
    propuesta = _mixtas(pdf, [metricas(otra), metricas(DEUDA), metricas(DEUDA)])

    (dato,) = propuesta.datos  # una sola celda, no una por versión del período o la moneda
    assert (dato["period_type"], dato["currency"]) == ("fiscal_year", "ARS")


def test_7_en_un_ratio_con_incidencia_no_se_copia_la_moneda_del_llm():
    regla = {"metric": "margen_ebitda", "kind": "percent", "value": "23.9", "period_end": None,
             "period_months": 12, "period_type": None, "scale": None, "currency": None, "evidence": [],
             "revision": {"estado": "pendiente", "senales": []}}
    llm_ = {**regla, "period_end": "2018-10", "currency": "ARS", "evidence": {"page": 1}, "revision": None}

    completada = _incidencia(regla, {"datos": [llm_]})

    assert (completada["period_end"], completada["currency"]) == ("2018-10", None)


def test_3_una_incidencia_que_el_llm_completa_sigue_de_regla_y_dice_que_campos_puso_el_llm():
    regla = {"metric": "margen_ebitda", "kind": "percent", "value": "23.9", "period_end": None,
             "period_months": 12, "period_type": None, "scale": None, "currency": None, "evidence": [],
             "metodo_extraccion": "regla", "revision": {"estado": "pendiente", "senales": []}}
    llm_ = {**regla, "period_end": "2018-10", "evidence": {"page": 1}, "revision": None}

    completada = _incidencia(regla, {"datos": [llm_]})

    assert completada["metodo_extraccion"] == "regla"
    assert {VERIFICADA, COINCIDE, f"{COMPLETO}period_end"} <= set(completada["revision"]["senales"])
    assert DIFIERE not in completada["revision"]["senales"]


def test_7_una_incidencia_que_el_llm_contradice_queda_de_regla_y_dice_que_difiere():
    regla = {"metric": "margen_ebitda", "kind": "percent", "value": "23.9", "period_end": None,
             "period_months": 12, "period_type": None, "scale": None, "currency": None, "evidence": [],
             "metodo_extraccion": "regla", "revision": {"estado": "pendiente", "senales": []}}
    llm_ = {**regla, "value": "25.1", "period_end": "2018-10", "evidence": {"page": 1}, "revision": None}

    contradicha = _incidencia(regla, {"datos": [llm_]})

    assert (contradicha["metodo_extraccion"], contradicha["period_end"]) == ("regla", None)
    assert DIFIERE in contradicha["revision"]["senales"]
    assert COINCIDE not in contradicha["revision"]["senales"]
    assert not [s for s in contradicha["revision"]["senales"] if s.startswith(COMPLETO)]


def test_cargar_con_reglas_de_un_esquema_anterior_deja_la_prediccion_y_dice_por_que(tmp_path):
    prediccion = tmp_path / "predictions/DOC.json"
    (tmp_path / "reglas").mkdir()
    viejo = json.dumps({"doc_id": "DOC", "campo_viejo": 1})
    (tmp_path / "reglas/DOC.json").write_text(viejo, encoding="utf-8")

    extraccion, aviso, _, _ = reaplicar_corrida(None, prediccion, None, None)

    assert extraccion is None and "campo_viejo" in aviso["sin_reaplicar"]
