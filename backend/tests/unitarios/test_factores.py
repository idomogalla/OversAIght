"""Criterios 1 a 6 de D04: entrada narrativa de factores, esquema estricto sin números ni ubicación,
verificación y reintento, contrato, informes sin factores y emparejamiento de lecturas (con abstención ante
empate sin mayoría). Con `LLMFalso`, sin red.
"""
import shutil

import pytest
from completado_falso import contexto, factores, fragmento
from docling_core.types.doc import DocItemLabel
from documentos_falsos import (
    CONFIG,
    FURNITURE,
    ConvertidorFalso,
    _documento,
    _encabezados_y_pies,
    _portada,
    _prov,
    _tabla,
    _texto,
    moodys_con_tabla,
    moodys_portada,
    untref_sin_tabla,
)

from oversaight import documento, escalas, perfiles, rutas
from oversaight.catalog import FACTOR_CATEGORIES
from oversaight.completado import esquema
from oversaight.completado import factores as modulo_factores
from oversaight.completado.aplicar import aplicar
from oversaight.completado.lecturas import leer, mensajes
from oversaight.completado.marcas import combinar
from oversaight.completado.pedidos import AGOTADO, NULL_CONFIRMADO, VERIFICADA, armar
from oversaight.extraccion.reglas import extraer
from oversaight.ingesta import Ingesta
from oversaight.registro import Corrida

CONFIG_REAL = rutas.RAIZ / "config/sistema"
CITA_FUND = "La calificación refleja la posición competitiva"
CITA_FUND_SOLAPE = "refleja la posición competitiva de la compañía"
CITA_SUBA = "Una mejora sostenida de los márgenes"
CITA_BAJA = "Un deterioro sostenido de la liquidez"

DRIVER_OK = {"tipo": "rating_driver", "categoria": "posicion_competitiva", "polaridad": "positive",
             "enunciado": "Sólida posición competitiva y flexibilidad financiera.", "cita": CITA_FUND}
BAJA_OK = {"tipo": "downgrade_trigger", "categoria": "endeudamiento_liquidez", "polaridad": "negative",
           "enunciado": "Deterioro sostenido de la liquidez.", "cita": CITA_BAJA}
SUBA_OK = {"tipo": "upgrade_trigger", "categoria": "rentabilidad_flujos", "polaridad": "positive",
           "enunciado": "Mejora sostenida de márgenes y menor deuda.", "cita": CITA_SUBA}
INVENTADO = {**DRIVER_OK, "cita": "Este texto no aparece en ningún párrafo"}


@pytest.fixture
def sistema(repo):
    """El repo de prueba con perfiles, escalas, secciones y configuración del completado."""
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


def _pedido_factores(pdf, construir=moodys_portada):
    leido, resultado = _extraer(pdf, construir)
    (pedido,) = [p for p in armar(resultado, leido) if p.tipo == "factores"]
    return leido, resultado, pedido


def _proponer(pedido, respuestas):
    ctx, falso = contexto(respuestas)
    lecturas = [leer([pedido], indice, ctx) for indice in range(ctx.config.lecturas)]
    return combinar(pedido, lecturas), falso


def _con_ruido():
    """FIX con tabla, furniture, glosario y las dos secciones de factores."""
    doc = _documento("fix_con_ruido", 3)
    _encabezados_y_pies(doc, "ENCABEZADO DE PRUEBA REPETIDO")
    _texto(doc, DocItemLabel.SECTION_HEADER, "Factores relevantes de la calificación", 1, 740)
    _texto(doc, DocItemLabel.TEXT, "Sólida posición: lidera el mercado local.", 1, 700)
    _texto(doc, DocItemLabel.TEXT, "Buena liquidez: caja superior a deuda de corto plazo.", 1, 660)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Sensibilidad de la calificación", 2, 740)
    _texto(doc, DocItemLabel.TEXT, "Una baja de márgenes podría presionar la calificación.", 2, 700)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Resumen Financiero", 2, 620)
    doc.add_table(data=_tabla([["Resumen Financiero (miles de ARS)", "dic-23"], ["EBITDA", "84.512"]]),
                  prov=_prov(2, 580, 60))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Anexo II. Glosario", 3, 740)
    _texto(doc, DocItemLabel.TEXT, "EBITDA: resultado operativo antes de depreciaciones.", 3, 700)
    _texto(doc, DocItemLabel.PAGE_FOOTER, "Pie de prueba", 3, 30, FURNITURE)
    _portada(doc, "FIX SCR", "Emisora Ruido S.A.", "15 de marzo de 2024")
    return doc


def test_1_entrada_solo_fundamentos_y_sensibilidad_sin_tablas_furniture_ni_glosario(sistema, pdf):
    leido, resultado = _extraer(pdf, _con_ruido)
    pedidos = [p for p in armar(resultado, leido) if p.tipo == "factores"]

    assert len(pedidos) == 1
    pedido = pedidos[0]
    assert (pedido.origen, pedido.campo, pedido.clave) == ("null", "factores", "null|factores|factores||")
    mensaje = mensajes([pedido], contexto([])[0].prompt_factores)[-1].content
    texto = fragmento(mensaje)

    assert texto.count("### Factores relevantes de la calificación") == 1
    assert texto.count("### Sensibilidad de la calificación") == 1
    assert "Sólida posición: lidera el mercado local." in texto
    assert "Buena liquidez: caja superior a deuda de corto plazo." in texto
    assert "Una baja de márgenes podría presionar la calificación." in texto
    assert "84.512" not in texto
    assert "ENCABEZADO DE PRUEBA REPETIDO" not in texto and "Pie de prueba" not in texto
    assert "resultado operativo antes de depreciaciones" not in texto

    # Dos fragmentos consecutivos de la misma sección (por rótulos de FIX) no repiten el encabezado `###`,
    # y texto previo al primer título (`sin_titulo: fundamentos`) abre con `### fundamentos`.
    sin_titulo = documento.Documento("0" * 64, "c0nf", (), (
        documento.Item("Intro sin título.", "text", 1, "#/texts/0", None, "body", 0),
        documento.Item("Factores relevantes", "section_header", 1, "#/texts/1", None, "body", 1),
        documento.Item("Rótulo A: primer factor.", "text", 1, "#/texts/2", None, "body", 2,
                       rotulo="Rótulo A:"),
        documento.Item("Rótulo B: segundo factor.", "text", 1, "#/texts/3", None, "body", 3,
                       rotulo="Rótulo B:"),
        documento.Item("Rótulo C: sin página.", "text", None, "#/texts/4", None, "body", 4,
                       rotulo="Rótulo C:"),
    ), ())
    texto_rotulos, items_rotulos = modulo_factores.entrada(sin_titulo, "FIX SCR")
    assert texto_rotulos.startswith("### fundamentos\n\nIntro sin título.")
    assert texto_rotulos.count("### Factores relevantes") == 1
    # Un ítem sin página no se podría ubicar: no entra al mensaje ni a los ítems de la entrada.
    assert "sin página" not in texto_rotulos
    assert all(item.pagina is not None for item in items_rotulos) and len(items_rotulos) == 3


def _tipos_y_claves(nodo: object, tipos: set[str], claves: set[str]) -> None:
    if isinstance(nodo, dict):
        if isinstance(nodo.get("type"), str):
            tipos.add(nodo["type"])
        for clave, valor in nodo.items():
            if clave == "properties" and isinstance(valor, dict):
                claves.update(valor)
            _tipos_y_claves(valor, tipos, claves)
    elif isinstance(nodo, list):
        for elem in nodo:
            _tipos_y_claves(elem, tipos, claves)


def test_2_esquema_sin_numeros_confianza_ni_ubicacion():
    esquema_json = esquema.json_schema("factores")
    tipos, claves = set(), set()
    _tipos_y_claves(esquema_json, tipos, claves)

    assert not (tipos & {"number", "integer"})
    prohibidos = ("confianza", "confidence", "score", "pagina", "page", "bloque", "bloque_ref",
                  "bbox", "revision", "metodo_extraccion")
    assert not [p for p in prohibidos if any(p in c.lower() for c in claves)]
    assert esquema_json["additionalProperties"] is False
    item_def = esquema_json["$defs"]["FactorPropuesto"]
    assert item_def["additionalProperties"] is False
    assert set(item_def["properties"]["categoria"]["enum"]) == set(FACTOR_CATEGORIES)


def test_3_verificacion_reintenta_cita_ausente_y_ubica_factores_del_documento(sistema, pdf):
    leido, resultado, pedido = _pedido_factores(pdf)

    # Cita ausente en todas las lecturas: reintenta 1 vez por lectura y queda `llm_agotado`.
    agotada, falso = _proponer(pedido, [factores(INVENTADO)] * 6)
    assert len(falso.recibidos) == 6
    assert INVENTADO["cita"] in falso.recibidos[1][-1].content
    assert "no está en ningún párrafo de la entrada" in falso.recibidos[1][-1].content
    assert (agotada.marca, agotada.datos) == (AGOTADO, [])
    assert "no está en ningún párrafo de la entrada" in agotada.motivo
    assert all(lec["reintento"] and not lec["respuestas"][0]["verificada"]
               and "no está en ningún párrafo de la entrada" in lec["respuestas"][0]["motivo"]
               for lec in agotada.lecturas)
    prop_agotada = {"marca": agotada.marca, "datos": agotada.datos}
    sin_cambios, _, _ = aplicar(resultado.extraccion, [(pedido, prop_agotada)])
    assert sin_cambios.factors == []

    # La corrección omite el factor que no verificó (lista vacía): sigue en las lecturas crudas con su motivo
    # y la marca es `llm_agotado`, no `null_confirmado`.
    omitido, _ = _proponer(pedido, [factores(INVENTADO), factores()] * 3)
    assert omitido.marca == AGOTADO and "no está en ningún párrafo de la entrada" in omitido.motivo
    assert all([(r["respuesta"]["cita"], r["verificada"]) for r in lec["respuestas"]]
               == [(INVENTADO["cita"], False)] for lec in omitido.lecturas)

    # Primera respuesta con 1 factor válido + 1 inválido; la corrección corrige el 2.º y omite el 1.º
    # (`_sin_repetir` lo conserva). La lectura 1 inyecta `page`/`bloque_ref` extra → esquema estricto rechaza
    # y reintenta bien.
    con_ubicacion_falsa = {**DRIVER_OK, "page": 99, "bloque_ref": "#/texts/999", "bbox": [0, 0, 0, 0]}
    respuestas = [
        factores(DRIVER_OK, INVENTADO), factores(BAJA_OK),  # lectura 0: reintenta y conserva DRIVER_OK
        factores(con_ubicacion_falsa), factores(DRIVER_OK, BAJA_OK),  # lectura 1: esquema estricto rechaza
        factores(DRIVER_OK, BAJA_OK),  # lectura 2: OK al primer intento
    ]
    propuesta, _ = _proponer(pedido, respuestas)
    extraccion, origenes, _ = aplicar(resultado.extraccion, [(pedido, {"marca": propuesta.marca,
                                                                    "datos": propuesta.datos})])

    assert propuesta.marca == VERIFICADA and len(extraccion.factors) == 2
    assert set(origenes) == {"factors[0]", "factors[1]"}
    item_fund = next(i for i in leido.items if CITA_FUND in i.texto)
    item_baja = next(i for i in leido.items if CITA_BAJA in i.texto)
    por_tipo = {f.kind: f for f in extraccion.factors}
    for tipo, esperado in (("rating_driver", item_fund), ("downgrade_trigger", item_baja)):
        f = por_tipo[tipo]
        assert (f.origin, f.metodo_extraccion, f.revision.estado) == ("inferred", "llm", "pendiente")
        assert f.revision.senales == [VERIFICADA]
        ev = f.evidence[0]
        assert (ev.page, ev.bloque_ref, ev.bbox) == (esperado.pagina, esperado.bloque_ref, esperado.bbox)


@pytest.mark.parametrize(("malo", "esperado", "en_contrato"), [
    ({**DRIVER_OK, "categoria": "categoria_inventada"}, "esquema", False),
    ({**SUBA_OK, "polaridad": "negative"}, "polarity=positive", True),
    ({**BAJA_OK, "polaridad": "positive"}, "polarity=negative", True),
    ({**DRIVER_OK, "cita": "La"}, "de 3 a 400 caracteres", True),
    ({**DRIVER_OK, "enunciado": "Ok."}, "statement: String should have at least 5 characters", True),
], ids=["categoria_fuera_de_catalogo", "suba_negativa", "baja_positiva", "cita_corta", "enunciado_corto"])
def test_4_categoria_fuera_de_catalogo_o_suba_negativa_no_validan(sistema, pdf, malo, esperado, en_contrato):
    _, _, pedido = _pedido_factores(pdf)

    propuesta, _ = _proponer(pedido, [factores(malo)] * 6)

    assert (propuesta.marca, propuesta.datos) == (AGOTADO, [])
    assert esperado in propuesta.motivo
    for lectura in propuesta.lecturas:
        if en_contrato:
            assert lectura["respuestas"]
            assert all(not r["verificada"] and esperado in r["motivo"] for r in lectura["respuestas"])
        else:
            assert lectura["fallo"] and esperado in lectura["fallo"]


def test_5_sin_factores_no_llama_o_confirma_null(sistema, pdf):
    # Sin `fundamentos` ni `sensibilidad` (Moody's con portada en `administrativo` y Anexo I).
    sin_sec = [["", "31/12/23 12 Meses"], ["EBITDA", "16.023"]]
    leido_sin, res_sin = _extraer(pdf, lambda: moodys_con_tabla(sin_sec))
    assert not [p for p in armar(res_sin, leido_sin) if p.tipo == "factores"]

    # Otra calificadora sin perfil (`UNTREF`): sin extracción → sin pedidos.
    leido_untref, res_untref = _extraer(pdf, untref_sin_tabla)
    assert res_untref.extraccion is None and armar(res_untref, leido_untref) == []

    # Con texto y 3 lecturas en lista vacía → `null_confirmado`.
    _, resultado, pedido = _pedido_factores(pdf)
    propuesta, falso = _proponer(pedido, [factores()] * 3)
    assert len(falso.recibidos) == 3
    assert (propuesta.marca, propuesta.datos, propuesta.motivo) == (NULL_CONFIRMADO, [], None)
    despues, origenes, _ = aplicar(resultado.extraccion, [(pedido, {"marca": propuesta.marca,
                                                                 "datos": propuesta.datos})])
    assert despues.factors == [] and origenes == {}


def test_6_emparejamiento_mayoria_empate_en_pendiente_y_dos_de_tres(sistema, pdf):
    _, resultado, pedido = _pedido_factores(pdf)
    # Factor 1 (3 lecturas con citas solapadas): 0 `mixed`, 1 y 2 `positive` → gana `positive` y salen
    # enunciado y cita de la lectura 1 (primera con ese voto).
    f1_l0 = {**DRIVER_OK, "polaridad": "mixed", "enunciado": "Enunciado de lectura 0."}
    f1_l1 = {**DRIVER_OK, "polaridad": "positive", "enunciado": "Enunciado ganador de lectura 1.",
             "cita": CITA_FUND_SOLAPE}
    f1_l2 = {**DRIVER_OK, "polaridad": "positive", "enunciado": "Enunciado de lectura 2."}
    # Factor 2 (triple empate 1-1-1 en categoría): queda `category=None` + `empate_categoria`.
    f2_l0 = {**SUBA_OK, "categoria": "rentabilidad_flujos"}
    f2_l1 = {**SUBA_OK, "categoria": "endeudamiento_liquidez"}
    f2_l2 = {**SUBA_OK, "categoria": "entorno_macro"}
    # Factor 3 (solo lecturas 1 y 2): sale con índices reales [1, 2]. Abajo también 1-1 de polaridad.
    propuesta, _ = _proponer(pedido, [factores(f1_l0, f2_l0), factores(f1_l1, f2_l1, BAJA_OK),
                                      factores(f1_l2, f2_l2, BAJA_OK)])

    assert propuesta.marca == VERIFICADA and len(propuesta.datos) == 3
    por_tipo = {d["factor"]["kind"]: d for d in propuesta.datos}

    driver = por_tipo["rating_driver"]
    assert [lec["lectura"] for lec in driver["lecturas"]] == [0, 1, 2]
    assert driver["factor"]["polarity"] == "positive"
    assert driver["factor"]["statement"] == "Enunciado ganador de lectura 1."
    assert driver["factor"]["evidence"][0]["quote"] == CITA_FUND_SOLAPE

    empatado = por_tipo["upgrade_trigger"]
    assert [lec["lectura"] for lec in empatado["lecturas"]] == [0, 1, 2]
    assert empatado["factor"]["category"] is None and empatado["factor"]["polarity"] == "positive"
    assert empatado["factor"]["revision"]["senales"] == ["empate_categoria"]

    dos_de_tres = por_tipo["downgrade_trigger"]
    assert [lec["lectura"] for lec in dos_de_tres["lecturas"]] == [1, 2]

    extraccion, _, _ = aplicar(resultado.extraccion, [(pedido, {"marca": propuesta.marca,
                                                             "datos": propuesta.datos})])
    suba = next(f for f in extraccion.factors if f.kind == "upgrade_trigger")
    assert suba.category is None and suba.revision.estado == "pendiente"
    assert set(suba.revision.senales) == {"empate_categoria", VERIFICADA}

    empate_pol, _ = _proponer(pedido, [factores(), factores({**DRIVER_OK, "polaridad": "positive"}),
                                       factores({**DRIVER_OK, "polaridad": "negative"})])
    (unico,) = empate_pol.datos
    assert unico["factor"]["polarity"] is None
    assert unico["factor"]["revision"]["senales"] == ["empate_polaridad"]


def test_un_factor_repetido_en_una_lectura_sale_una_sola_vez(sistema, pdf):
    _, _, pedido = _pedido_factores(pdf)
    repetido = {**DRIVER_OK, "cita": CITA_FUND_SOLAPE, "enunciado": "El mismo factor, otra vez."}
    como_baja = {**BAJA_OK, "cita": CITA_FUND}  # la misma cita con otro tipo también es el mismo factor

    propuesta, _ = _proponer(pedido, [factores(DRIVER_OK, repetido, como_baja), factores(DRIVER_OK),
                                      factores(DRIVER_OK)])

    (unico,) = propuesta.datos
    assert unico["factor"]["kind"] == "rating_driver"
    assert [lec["lectura"] for lec in unico["lecturas"]] == [0, 1, 2]
    assert unico["factor"]["revision"]["senales"] == []


def test_la_correccion_reemplaza_lo_que_no_verifico_y_lo_que_reclasifica(sistema, pdf):
    _, _, pedido = _pedido_factores(pdf)
    con_error = {**BAJA_OK, "cita": "Un deteriorro sostenido de la liquidez"}
    como_suba = {**DRIVER_OK, "tipo": "upgrade_trigger"}  # la corrección cambia el tipo del verificado

    propuesta, falso = _proponer(pedido, [factores(DRIVER_OK, con_error), factores(como_suba, BAJA_OK),
                                          factores(DRIVER_OK, BAJA_OK), factores(DRIVER_OK, BAJA_OK)])

    assert len(falso.recibidos) == 4
    assert [(r["respuesta"]["tipo"], r["verificada"]) for r in propuesta.lecturas[0]["respuestas"]] == [
        ("upgrade_trigger", True), ("downgrade_trigger", True)]


def test_una_cita_en_varios_parrafos_va_al_que_empieza_con_ella_o_se_rechaza():
    items = tuple(documento.Item(texto, "list_item", 2, f"#/texts/{orden}", None, "body", orden)
                  for orden, texto in enumerate((
                      "Riesgo de mayor deuda en 2024.",
                      "• Mayor deuda podría presionar la calificación.",
                      "• Una baja podría derivar de menor liquidez.",
                      "• Una baja podría derivar de mayor apalancamiento.")))
    citas = ("Mayor deuda", "Una baja podría derivar", "Una baja podría derivar de mayor")
    respuesta = esquema.Factores.model_validate({"factores": [{**BAJA_OK, "cita": cita} for cita in citas]})

    (_, primero, _), (_, ambiguo, motivo), (_, largo, _) = modulo_factores.verificar(items, respuesta)

    assert primero.evidence[0].bloque_ref == "#/texts/1"
    assert ambiguo is None and "está en más de un párrafo de la entrada" in motivo
    assert largo.evidence[0].bloque_ref == "#/texts/3"
