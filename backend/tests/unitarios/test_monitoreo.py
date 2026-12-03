"""Criterios 1 a 9 de D0h (monitoreo y alertas), sobre una base de `tmp_path` con informes inventados."""
import json
from contextlib import closing, nullcontext

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from monitoreo_falso import cargar, doc_id, llamada, paginas, preparar

from oversaight import base, escalas, llm, perfiles
from oversaight.base import escribir
from oversaight.llm import LLMFalso
from oversaight.monitoreo import control, grafo, herramientas, recorrido, salida, skills, trazas
from oversaight.monitoreo.deteccion import Deteccion, detectar
from oversaight.registro import Corrida

ANTERIOR, NUEVO = doc_id("2023-03-15"), doc_id("2024-03-15")
CITA = "La baja refleja el aumento del endeudamiento a 3,2x y la menor liquidez."
TEXTO_NUEVO = paginas("Emisor A+(arg)", CITA)
TEXTO_ANTERIOR = paginas("Emisor AA(arg)", "Una suba sostenida del apalancamiento podría llevar a una baja.")
EJECUCION = {"ejecutado_en": "2026-11-29T10:00:00", "mlflow_run_id": None, "duracion_s": 0.1}


def _detectar(doc: str):
    with closing(base.lectura()) as conexion:
        return detectar(conexion, doc, 2, perfiles.cargar(), escalas.cargar())


def _dos_informes(repo, nota_anterior="AA(arg)", nota_nueva="A+(arg)", **nuevo):
    preparar(repo, [ANTERIOR, NUEVO])
    cargar(repo, ANTERIOR, nota_anterior, TEXTO_ANTERIOR)
    cargar(repo, NUEVO, nota_nueva, TEXTO_NUEVO, **nuevo)


def test_el_anterior_del_holdout_cuenta_para_la_alerta_en_produccion(repo, monkeypatch):
    preparar(repo, [ANTERIOR], split="holdout")
    preparar(repo, [NUEVO], split="produccion")
    cargar(repo, ANTERIOR, "AA(arg)", TEXTO_ANTERIOR)
    cargar(repo, NUEVO, "A+(arg)", TEXTO_NUEVO)
    assert _detectar(NUEVO).motivo == "sin_anterior"
    monkeypatch.setenv("OVERSAIGHT_ENTORNO", "produccion")
    deteccion = _detectar(NUEVO)
    assert deteccion.alerta and [p["doc_id"] for p in deteccion.previos] == [ANTERIOR]


@pytest.mark.parametrize(("anterior", "nueva", "motivo", "notches"), [
    ("AA(arg)", "A+(arg)", "downgrade", 2),
    ("A+(arg)", "AA(arg)", "upgrade", -2),
    ("AA(arg)", "AA(arg)", "sin_cambio", 0),
])
def test_los_notches_contra_el_anterior_deciden_el_downgrade(repo, anterior, nueva, motivo, notches):
    """Criterio 1."""
    _dos_informes(repo, anterior, nueva)
    deteccion = _detectar(NUEVO)
    assert (deteccion.alerta, deteccion.motivo) == (motivo == "downgrade", motivo)
    assert [c["notches"] for c in deteccion.comparaciones] == [notches]


def test_cada_motivo_sin_alerta_sale_en_su_caso(repo):
    """Criterios 2 y 4 (una nota pendiente no dispara la alerta). Lo que lleva al motivo se lee de las notas
    de cada informe, sin `detalle`."""
    solo, sin_fecha = doc_id("2022-01-10", emisor="SOLO"), f"{doc_id('2022-01-10')[:-9]}-SINFECHA"
    preparar(repo, [ANTERIOR, NUEVO, solo, sin_fecha])
    cargar(repo, solo, "AA(arg)", TEXTO_ANTERIOR)
    cargar(repo, sin_fecha, "AA(arg)", TEXTO_ANTERIOR, impresa=None)
    deteccion = _detectar(solo)
    assert (deteccion.motivo, deteccion.previos) == ("sin_anterior", ())
    deteccion = _detectar(sin_fecha)
    assert (deteccion.motivo, deteccion.nuevo["estado"]) == ("sin_fecha", "pendiente")

    cargar(repo, ANTERIOR, "AA(arg)", TEXTO_ANTERIOR, estado_nota="pendiente")
    cargar(repo, NUEVO, "A+(arg)", TEXTO_NUEVO)
    deteccion = _detectar(NUEVO)
    assert (deteccion.motivo, deteccion.notas[ANTERIOR]) == ("anterior_sin_nota_aprobada", [])
    assert [n["alcance_moneda"] for n in deteccion.notas[NUEVO]] == ["local"]

    cargar(repo, ANTERIOR, "AA(arg)", TEXTO_ANTERIOR)
    cargar(repo, NUEVO, "CCC(arg)", TEXTO_NUEVO, estado_nota="pendiente")
    deteccion = _detectar(NUEVO)
    assert (deteccion.motivo, deteccion.notas[NUEVO]) == ("nota_nueva_sin_aprobar", [])

    cargar(repo, NUEVO, None, TEXTO_NUEVO)
    assert _detectar(NUEVO).motivo == "sin_nota_de_emisor"

    cargar(repo, NUEVO, "ZZ(arg)", TEXTO_NUEVO)
    deteccion = _detectar(NUEVO)
    assert (deteccion.alerta, deteccion.motivo) == (False, "nota_fuera_de_escala")
    assert deteccion.previos[0]["doc_id"] == ANTERIOR and deteccion.comparaciones[0]["notches"] is None


@pytest.mark.parametrize("campo", ["cuit", "calificadora"])
def test_un_informe_sin_cuit_o_sin_calificadora_tiene_su_motivo(repo, campo):
    """Sin CUIT o sin calificadora no hay a quién buscarle el anterior: no es `sin_anterior`."""
    _dos_informes(repo)
    with closing(base.escritura()) as conexion, conexion:
        conexion.execute(f"UPDATE catalogo SET {campo} = NULL WHERE doc_id = ?", (NUEVO,))
    deteccion = _detectar(NUEVO)
    assert (deteccion.alerta, deteccion.motivo) == (False, f"sin_{campo}")


def test_ni_otra_calificadora_ni_lo_publicado_desde_la_fecha_cuentan_como_anterior(repo):
    """Criterio 3."""
    moodys, mismo_dia = doc_id("2024-01-10", "ML"), doc_id("2024-03-15", emisor="OTRO")
    posterior = doc_id("2025-03-15")
    preparar(repo, [ANTERIOR, NUEVO, moodys, mismo_dia, posterior])
    otros = [(ANTERIOR, "AA(arg)"), (moodys, "BBB.ar"), (mismo_dia, "BBB(arg)"), (posterior, "B(arg)")]
    for doc, nota in otros:
        cargar(repo, doc, nota, TEXTO_ANTERIOR)
    cargar(repo, NUEVO, "A+(arg)", TEXTO_NUEVO)
    deteccion = _detectar(NUEVO)
    assert [p["doc_id"] for p in deteccion.previos] == [ANTERIOR]
    assert deteccion.comparaciones[0]["anterior"]["nota"] == "AA(arg)"


def test_cada_informe_lleva_sus_notas_vigentes_y_solo_las_del_nuevo_sus_notches(repo):
    """Criterio 2 de la salida: nota, perspectiva e instrumento junto al `doc_id` de su informe, sin clave,
    página ni cita, y sin `comparaciones`; un previo con la nota pendiente trae `notas: []`."""
    viejo = doc_id("2022-03-15")
    preparar(repo, [viejo, ANTERIOR, NUEVO])
    cargar(repo, viejo, "AA+(arg)", TEXTO_ANTERIOR, estado_nota="pendiente")
    cargar(repo, ANTERIOR, "AA(arg)", TEXTO_ANTERIOR)
    cargar(repo, NUEVO, "A+(arg)", TEXTO_NUEVO)
    datos = salida.armar(_detectar(NUEVO), None, llm.cargar_config("monitoreo"), {}, EJECUCION)
    nota = {"tipo_instrumento": "issuer_long_term", "alcance_moneda": "local",
            "instrumento": "Emisor de largo plazo", "perspectiva": "estable"}
    assert datos["nuevo"]["notas"] == [nota | {"nota": "A+(arg)", "notches": 2}]
    assert [(p["doc_id"], p["notas"]) for p in datos["previos"]] == [(ANTERIOR, [nota | {"nota": "AA(arg)"}]),
                                                                     (viejo, [])]
    assert not {"comparaciones", "detalle", "motivo_sin_causas"} & set(datos)


def test_con_dos_alcances_cada_nota_lleva_sus_notches_y_sin_par_o_fuera_de_escala_null(repo):
    """Los notches van por alcance: una nota extranjera sin par en el anterior queda `null`, y una fuera de
    escala también; con `openai`, el endpoint es `null` (el de OpenAI por defecto)."""
    _dos_informes(repo, "AA(arg)", "ZZ(arg)")
    nota = {"tipo_instrumento": "issuer_long_term", "instrumento": "Emisor", "perspectiva": None}
    informe = {"cuit": None, "calificadora": "FIX SCR", "fecha_publicacion": "2024-03-15",
               "estado": "aprobado"}
    deteccion = Deteccion(True, "downgrade", informe | {"doc_id": NUEVO}, (informe | {"doc_id": ANTERIOR},),
                          ({"alcance_moneda": "local", "notches": 2},),
                          {NUEVO: [nota | {"alcance_moneda": "local", "nota": "A+(arg)"},
                                   nota | {"alcance_moneda": "foreign", "nota": "BBB(arg)"}],
                           ANTERIOR: [nota | {"alcance_moneda": "local", "nota": "AA(arg)"}]})
    config = llm.cargar_config("monitoreo").model_copy(update={"proveedor": "openai"})
    datos = salida.armar(deteccion, None, config, {}, EJECUCION)
    notches = [(n["alcance_moneda"], n["notches"]) for n in datos["nuevo"]["notas"]]
    assert notches == [("local", 2), ("foreign", None)]
    assert datos["modelo"]["endpoint"] is None

    datos = salida.armar(_detectar(NUEVO), None, config, {}, EJECUCION)
    assert (datos["motivo"], datos["nuevo"]["notas"][0]["notches"]) == ("nota_fuera_de_escala", None)


def test_el_analista_ve_las_dos_notas_con_su_pagina_y_su_cita_como_antes(repo):
    """El JSON cambió de forma, el prompt no: `$deteccion` trae cada comparación con las dos notas."""
    _dos_informes(repo)
    bloque = recorrido._valores_prompt(_detectar(NUEVO))["deteccion"]
    deteccion = json.loads(bloque.removeprefix("```json\n").removesuffix("\n```"))
    lado = {"perspectiva": "estable", "pagina": 1}
    assert deteccion == {"calificadora": "FIX SCR", "comparaciones": [{
        "alcance_moneda": "local", "notches": 2,
        "nueva": lado | {"nota": "A+(arg)", "cita": "Emisor A+(arg)"},
        "anterior": lado | {"nota": "AA(arg)", "cita": "Emisor AA(arg)"}}]}


def _correr(repo, respuestas, **config):
    """El análisis de NUEVO con un LLM falso; `config` cambia parámetros del agente."""
    deteccion = _detectar(NUEVO)
    with closing(base.lectura()) as conexion:
        historial = herramientas.historial(conexion, deteccion)
    contexto = herramientas.Contexto([deteccion.nuevo, *deteccion.previos], historial, skills.cargar())
    modelo = LLMFalso(respuestas=respuestas)
    config = llm.cargar_config("monitoreo").model_copy(update=config)
    fuentes = recorrido.fuentes_de_cifras(deteccion, historial)
    analisis = grafo.analizar(contexto, modelo, "sistema", config, fuentes)
    return analisis, modelo, contexto


def _entregar(numero, cita=CITA, pagina=2, resumen="La nota bajó 2 notches por un apalancamiento de 3,2x."):
    causa = {"enunciado": "Más endeudamiento", "doc_id": NUEVO, "pagina": pagina, "cita": cita}
    return llamada("entregar_analisis", numero, causas=[causa], resumen=resumen)


def test_el_texto_de_un_previo_pendiente_llega_al_analista(repo):
    """Criterio 4: el documento.md entra aunque los datos del informe estén pendientes."""
    viejo = doc_id("2022-03-15")
    preparar(repo, [viejo, ANTERIOR, NUEVO])
    cargar(repo, viejo, "AA+(arg)", paginas("Texto del informe viejo pendiente"), impresa="2022-01-01")
    cargar(repo, ANTERIOR, "AA(arg)", TEXTO_ANTERIOR)
    cargar(repo, NUEVO, "A+(arg)", TEXTO_NUEVO)
    analisis, _, contexto = _correr(repo, [llamada("leer_informe", 1, doc_id=viejo), _entregar(2)])
    assert [i["estado"] for i in contexto.informes] == ["aprobado", "aprobado", "pendiente"]
    leido = next(m for m in analisis.mensajes if getattr(m, "name", None) == "leer_informe")
    assert "Texto del informe viejo pendiente" in leido.content


def test_leer_informe_con_un_doc_id_ajeno_devuelve_error_sin_leer_el_archivo(repo):
    """Criterio 6: el posterior existe en disco, pero no es uno de los permitidos."""
    posterior = doc_id("2025-03-15")
    _dos_informes(repo)
    preparar(repo, [posterior])
    cargar(repo, posterior, "B(arg)", paginas("Texto del futuro"))
    deteccion = _detectar(NUEVO)
    contexto = herramientas.Contexto([deteccion.nuevo, *deteccion.previos], [], skills.cargar())
    leer_informe = herramientas.armar(contexto)[0]
    respuesta = leer_informe.invoke({"doc_id": posterior})
    assert respuesta.startswith("Error") and "futuro" not in respuesta
    assert "Emisor A+(arg)" in leer_informe.invoke({"doc_id": NUEVO})


def test_el_control_rechaza_citas_fuera_de_su_pagina_inventadas_o_ajenas_y_cifras_sin_fuente():
    """Criterio 7: control determinístico."""
    documentos = {NUEVO: control.paginas(TEXTO_NUEVO)}
    def error(**cambios):
        causa = {"enunciado": "Más deuda", "doc_id": NUEVO, "pagina": 2, "cita": CITA} | cambios
        return control.error_de_causa(control.Causa(**causa), documentos)

    assert error() is None
    assert error(cita="**La baja refleja**   el aumento del endeudamiento") is None  # Markdown y espacios
    assert error(cita="la baja refleja el AUMENTO del endeudamiento") is None  # mayúsculas
    assert "no está en el informe" in error(cita="La baja refleja el aumento del endeudamíento")  # acento
    assert "está en la página 2" in error(pagina=1)
    assert "no está en el informe" in error(cita="La baja refleja la caída de las ventas.")
    assert "no es uno de los informes permitidos" in error(doc_id=ANTERIOR)
    assert "menos de 4 palabras" in error(cita="_" * 25)  # sin palabras: normalizada queda vacía
    assert "menos de 4 palabras" in error(cita="endeudamiento a 3,2x y")
    resumen = "Apalancamiento de 3,2x en 2024, 7,5x, 305 millones y 15%"
    assert control.cifras_sin_fuente(resumen, [CITA, "2024"]) == ["7,5", "305", "15"]
    assert control.cifras_sin_fuente("Una cifra de 3", ["13,25"]) == ["3"]  # entera, no subcadena


def test_los_errores_del_control_vuelven_una_vez_y_despues_la_causa_se_descarta(repo):
    """Criterio 7: un reintento con los errores concretos; lo que sigue fallando queda descartado."""
    _dos_informes(repo)
    mala = "Una cita que no figura en ninguna página del informe."
    analisis, modelo, _ = _correr(repo, [_entregar(1, cita=mala, resumen="Bajó por un ratio de 9,9x."),
                                         _entregar(2, cita=mala)])
    assert analisis.rondas == 2 and analisis.aceptadas == []
    rechazos = [(d["id"], d["cita"], d["ronda"]) for d in analisis.descartadas]
    assert rechazos == [("1-1", mala, 1), ("2-1", mala, 2)]
    assert analisis.propuestas == 1
    reintento = modelo.recibidos[1][-1].content
    assert "rechazó" in reintento and "no aparece literal" in reintento and "9,9" in reintento
    assert len(modelo.recibidos) == 2


def test_un_resumen_con_una_cifra_sin_fuente_sale_de_la_plantilla_con_el_descartado(repo):
    """El objeto `resumen` con `origen: plantilla` guarda el texto rechazado y la cifra sin fuente."""
    _dos_informes(repo)
    rechazado = "La nota bajó 2 notches por un ratio de 9,9x."
    analisis, _, _ = _correr(repo, [_entregar(1, resumen=rechazado)], reintentos_control=0)
    config = llm.cargar_config("monitoreo")
    resumen = salida.armar(_detectar(NUEVO), analisis, config, {}, EJECUCION)["resumen"]
    assert (resumen["origen"], resumen["descartado"], resumen["cifras_sin_fuente"]) == (
        "plantilla", rechazado, ["9,9"])
    assert resumen["texto"].startswith("Baja de la calificación de emisor de largo plazo de FIX SCR")


def test_sin_downgrade_no_se_llama_al_llm(repo, monkeypatch):
    """Criterio 8: el modelo no se crea; el JSON trae el motivo."""
    _dos_informes(repo, "AA(arg)", "AA(arg)")
    monkeypatch.setattr(trazas, "run", lambda *a: nullcontext())
    monkeypatch.setattr(trazas, "registrar", lambda *a: None)
    def no_llamar(config):
        raise AssertionError("sin downgrade no se crea el modelo")

    monkeypatch.setattr(llm, "modelo", no_llamar)
    with Corrida("monitoreo") as corrida, closing(base.lectura()) as conexion:
        datos = recorrido.ejecutar(corrida, conexion, NUEVO, llm.cargar_config("monitoreo"))
    assert (datos["alerta"], datos["motivo"], "causas" in datos) == (False, "sin_cambio", False)
    assert isinstance(datos["duracion_s"], float) and "respondio" not in datos["modelo"]
    assert (corrida.carpeta / "alertas" / f"{NUEVO}.json").is_file()


def test_cargar_skill_lee_solo_las_del_agente_y_queda_registrada_su_version(repo):
    """Criterio 9."""
    _dos_informes(repo)
    pedidos = [llamada("cargar_skill", 1, nombre="../../../AGENTS"),
               llamada("cargar_skill", 2, nombre="analizar_causas"), _entregar(3)]
    analisis, _, contexto = _correr(repo, pedidos)
    respuestas = [m.content for m in analisis.mensajes if getattr(m, "name", None) == "cargar_skill"]
    assert respuestas[0].startswith("Error") and "Dónde buscar" in respuestas[1]
    assert contexto.usadas == ["analizar_causas"]
    assert set(skills.cargar()) == {"analizar_causas", "redactar_alerta"}
    assert all(s.version for s in skills.cargar().values())


def test_una_causa_repetida_se_acepta_una_sola_vez(repo):
    """Criterio 7: la misma cita dos veces, o con otros espacios, es una causa."""
    _dos_informes(repo)
    causa = {"enunciado": "Más endeudamiento", "doc_id": NUEVO, "pagina": 2, "cita": CITA}
    repetida = causa | {"cita": "  " + CITA.replace(" ", "  ")}
    entrega = llamada("entregar_analisis", 1, causas=[causa, causa, repetida],
                      resumen="Bajó 2 notches por 3,2x.")
    analisis, _, _ = _correr(repo, [entrega])
    assert len(analisis.aceptadas) == 1 and analisis.propuestas == 1


def test_una_cita_corta_descarta_solo_su_causa(repo):
    """La cita de pocas palabras no invalida la entrega: la otra causa se controla y se acepta."""
    _dos_informes(repo)
    buena = {"enunciado": "Más endeudamiento", "doc_id": NUEVO, "pagina": 2, "cita": CITA}
    corta = {"enunciado": "Mayor deuda", "doc_id": NUEVO, "pagina": 2, "cita": "Mayor deuda."}
    entrega = llamada("entregar_analisis", 1, causas=[buena, corta], resumen="Bajó 2 notches por 3,2x.")
    analisis, _, _ = _correr(repo, [entrega, entrega], reintentos_control=0)
    assert [a["enunciado"] for a in analisis.aceptadas] == ["Más endeudamiento"]
    assert [d["enunciado"] for d in analisis.descartadas] == ["Mayor deuda"]
    assert "menos de 4 palabras" in analisis.descartadas[0]["error"]


def test_un_reintento_no_recuenta_lo_aceptado_ni_deja_descartada_la_causa_corregida(repo):
    """Ronda 1: una aceptada y otra con la página mal. Ronda 2: las dos de nuevo, la segunda corregida."""
    _dos_informes(repo)
    buena = {"enunciado": "Más endeudamiento", "doc_id": NUEVO, "pagina": 2, "cita": CITA}
    otra = {"enunciado": "Menor liquidez", "doc_id": NUEVO, "pagina": 1, "cita": CITA[:-1] + " y algo"}
    corregida = otra | {"pagina": 2, "cita": "el aumento del endeudamiento a 3,2x y la menor liquidez"}
    analisis, _, _ = _correr(repo, [
        llamada("entregar_analisis", 1, causas=[buena, otra], resumen="Bajó 2 notches por 3,2x."),
        llamada("entregar_analisis", 2, causas=[buena, corregida], resumen="Bajó 2 notches por 3,2x.")])
    assert analisis.rondas == 2 and len(analisis.aceptadas) == 2
    assert (analisis.propuestas, analisis.descartadas) == (3, [])


def test_una_tool_call_con_json_invalido_recibe_su_error(repo):
    """Criterio 12: ninguna tool call queda sin respuesta."""
    _dos_informes(repo)
    invalida = AIMessage("", invalid_tool_calls=[{"name": "entregar_analisis", "args": "{malo", "id": "x1",
                                                  "error": "JSON", "type": "invalid_tool_call"}])
    analisis, _, _ = _correr(repo, [invalida, _entregar(2)])
    [error] = [m for m in analisis.mensajes if isinstance(m, ToolMessage) and m.tool_call_id == "x1"]
    assert error.status == "error" and len(analisis.aceptadas) == 1


def test_una_tool_call_invalida_sin_id_recibe_su_error_sin_romper_el_grafo(repo):
    """Sin id no hay ToolMessage posible: el error llega como mensaje de la persona."""
    _dos_informes(repo)
    invalida = AIMessage("", invalid_tool_calls=[{"name": "entregar_analisis", "args": "{malo", "id": None,
                                                  "error": "JSON", "type": "invalid_tool_call"}])
    analisis, modelo, _ = _correr(repo, [invalida, _entregar(2)])
    assert "JSON válido" in modelo.recibidos[1][-1].content and len(analisis.aceptadas) == 1


def test_con_una_entrega_invalida_y_otra_valida_se_controla_la_valida(repo):
    """Criterio 12."""
    _dos_informes(repo)
    valida = _entregar(1)
    invalida = {"name": "entregar_analisis", "args": {"causas": [], "resumen": "x"}, "id": "c0",
                "type": "tool_call"}
    doble = AIMessage("", tool_calls=[invalida, *valida.tool_calls], usage_metadata=valida.usage_metadata)
    analisis, _, _ = _correr(repo, [doble])
    assert (analisis.rondas, len(analisis.aceptadas)) == (1, 1)


def test_los_reintentos_respetan_el_tope_de_llamadas(repo):
    """Criterio 12: con más reintentos que llamadas, manda el tope."""
    _dos_informes(repo)
    mala = "Una cita que no figura en ninguna página del informe."
    _, modelo, _ = _correr(repo, [_entregar(n, cita=mala) for n in range(1, 6)], max_pasos=2,
                           reintentos_control=5)
    assert len(modelo.recibidos) == 2


def test_un_informe_sin_documento_da_error_al_analista_y_queda_en_el_evento(repo, monkeypatch):
    """Criterio 12: falta el artefacto del anterior."""
    _dos_informes(repo)
    (repo / "artifacts/ingesta" / ANTERIOR / "c0nf1g" / "documento.md").unlink()
    monkeypatch.setattr(trazas, "run", lambda *a: nullcontext())
    monkeypatch.setattr(trazas, "registrar", lambda *a: None)
    modelo = LLMFalso(respuestas=[llamada("leer_informe", 1, doc_id=ANTERIOR), _entregar(2)])
    monkeypatch.setattr(llm, "modelo", lambda config: modelo)
    with Corrida("monitoreo") as corrida, closing(base.lectura()) as conexion:
        datos = recorrido.ejecutar(corrida, conexion, NUEVO, llm.cargar_config("monitoreo"))
    leido = next(m for m in modelo.recibidos[1] if isinstance(m, ToolMessage))
    assert leido.content.startswith("Error") and "documento.md" in leido.content
    lineas = (corrida.carpeta / "eventos.jsonl").read_text("utf-8").splitlines()
    eventos = [json.loads(linea) for linea in lineas]
    assert next(e for e in eventos if e["etapa"] == "analisis")["sin_texto"] == [ANTERIOR]
    assert len(datos["causas"]) == 1


def test_una_respuesta_sin_datos_de_uso_da_tokens_y_costo_null_no_cero(repo):
    """Sin `usage_metadata` no se inventan ceros: tokens y costo `None`, y el total del JSON también."""
    preparar(repo, [NUEVO])
    config = llm.cargar_config("monitoreo").model_copy(update={"modelo": "gpt-5-mini"})
    sin_uso = AIMessage("sin datos de uso")
    con_uso = AIMessage("", usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})
    assert set(llm.uso(sin_uso).values()) == {None} and llm.costo(config.modelo, sin_uso) is None
    assert llm.costo(config.modelo, con_uso) is not None
    con_cache = AIMessage("", usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
                                              "input_token_details": {"cache_read": 4, "cache_creation": 1}})
    totales = salida.uso([con_uso, con_cache], [0.5, 0.25], config)
    assert (totales["tokens_entrada"], totales["tokens_cache"], totales["tokens_cache_escrita"]) == (20, 4, 1)
    assert salida.uso([con_uso, sin_uso], [0.5, 0.25], config) == {
        "llamadas": 2, "tokens_entrada": None, "tokens_salida": None, "tokens_cache": None,
        "tokens_cache_escrita": None, "costo_usd": None, "duracion_llm_s": 0.75}


def test_la_cita_pasa_aunque_el_documento_traiga_escapes_de_docling():
    """`documento.md` trae `&amp;`, `&#124;`, `&lt;` y `\\_`: la cita con o sin escapes es la misma."""
    pagina = r"La deuda\_neta de S&amp;P &#124; subió a 3,2x &lt;5 años según el informe."
    documentos = {NUEVO: {1: pagina}}
    for cita in ("La deuda_neta de S&P | subió a 3,2x <5 años",
                 r"deuda\_neta de S&amp;P &#124; subió a 3,2x"):
        causa = control.Causa(enunciado="Más deuda", doc_id=NUEVO, pagina=1, cita=cita)
        assert control.error_de_causa(causa, documentos) is None, cita


def test_el_historial_dice_que_metrica_calculo_el_programa(repo):
    """Un ratio derivado va con la cita de un operando: el analista sabe que el informe no lo publica."""
    _dos_informes(repo)
    with closing(base.escritura()) as conexion:  # la calculadora recalculó la métrica del nuevo
        fila = dict(conexion.execute("SELECT * FROM v_metrica_vigente WHERE doc_id = ?", (NUEVO,)).fetchone())
        fila = {k: v for k, v in fila.items()
                if k not in ("cuit", "calificadora", "fecha_publicacion", "estado")}
        escribir._insertar(conexion, "metrica", fila | {"version": fila["version"] + 1, "etapa": "calculo",
                                                       "origen": "derived"})
    with closing(base.lectura()) as conexion:
        historial = herramientas.historial(conexion, _detectar(NUEVO))
    calculadas = {i["doc_id"]: [m["calculada"] for m in i["metricas"]] for i in historial}
    assert calculadas == {NUEVO: [True], ANTERIOR: [False]}
