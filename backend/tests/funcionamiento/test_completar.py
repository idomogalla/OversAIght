"""Criterios 8, 9 y 14 a 17 de D01b, y la concurrencia: `oversaight extraer` seguido de
`oversaight completar` sobre las fixtures, con un LLM falso: lecturas y origen en la salida, el registro sin
texto ni clave, la caché por huella y versión, la reextracción que reaplica sin llamar al LLM (con la
corrección humana), el tope y los informes en paralelo."""
import json
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from decimal import Decimal

import pytest
from base_falsa import CUIT, fila_catalogo, sembrar
from completado_falso import MODELO_RESPONDIO, LLMSegunPedido, config
from documentos_falsos import fix_notas, moodys_portada, pdf_vacio
from typer.testing import CliRunner

from oversaight import base, cli, llm, revision, rutas
from oversaight.base import cierres
from oversaight.completado import corrida as completado_corrida
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt
from oversaight.completado.pedidos import AGOTADO, MARCAS, VERIFICADA
from oversaight.ingesta.conversion import Conversion

CONFIG_REAL = rutas.RAIZ / "config/sistema"
CLAVE = "sk-or-clave-de-prueba"
NOTA = "Emisor de Largo Plazo: AA(arg), Perspectiva Estable"
DOCS = {"MOODYS": moodys_portada, "FIX": lambda: fix_notas([NOTA])}
PERIODO = {"periodo": "31/12/23 12 Meses", "cierre": "2023-12", "meses": 12, "tipo_periodo": "fiscal_year"}
EBITDA = {"metrica": "ebitda", "rotulo": "EBITDA", **PERIODO, "valor": "16.023", "escala": "millones",
          "moneda": "ARS", "cita": "EBITDA | 16.023"}
APALANCAMIENTO = {"metrica": "deuda_neta_ebitda", "rotulo": "Deuda Total/EBITDA", **PERIODO, "valor": "0,8x",
                  "escala": None, "moneda": None, "cita": "Deuda Total/EBITDA | 0,8x"}
RESPUESTAS = {
    "metricas": lambda pedido: {"valores": [EBITDA, APALANCAMIENTO]},
    "atributos": lambda pedido: {"atributos": [{"pedido": 1, "accion": "affirmed", "perspectiva": None,
                                                "nota_anterior": None, "citas": [NOTA]}]},
    "notas": lambda pedido: {"notas": []},
    "informe": lambda pedido: {"emisor": None, "cita_emisor": None, "fecha": None, "cita_fecha": None},
    "factores": lambda pedido: {"factores": []},
}


@pytest.fixture
def extraido(repo, monkeypatch):
    """Moody's de portada y FIX con una nota, ingeridos y extraídos con las reglas; la clave en el entorno."""
    (repo / "data/corpus/pdf").mkdir(parents=True)
    for doc_id in DOCS:
        (repo / f"data/corpus/pdf/{doc_id}.pdf").write_bytes(pdf_vacio(doc_id))
    sembrar(*(fila_catalogo(d) for d in DOCS))
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copytree(CONFIG_REAL / "agentes", repo / "config/sistema/agentes")
    for archivo in ("escalas.yaml", "secciones.yaml", "precios.yaml"):
        shutil.copy(CONFIG_REAL / archivo, repo / f"config/sistema/{archivo}")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    monkeypatch.setattr(cli, "convertir",
                        lambda pdf, _: Conversion(DOCS[pdf.stem](), (), "cpu", "falso", ()))
    monkeypatch.setenv("OPENROUTER_API_KEY", CLAVE)
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0
    return repo


def _caido(pedido: str) -> dict:
    raise llm.error_falso("conexion")


def _completar(monkeypatch, costo: float = 0.001, respuestas: dict = RESPUESTAS,
               opciones=("--all",), **cambios):
    """Corre `completar --all` con el falso; devuelve la carpeta de la corrida y el falso."""
    falso = LLMSegunPedido(respuestas=respuestas, costo=costo)
    contexto = Contexto(config(**cambios), cargar_prompt(), lambda lectura: falso,
                        cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: contexto)
    resultado = CliRunner().invoke(cli.app, ["completar", *opciones])
    assert resultado.exit_code == 0, resultado.output
    return _ultima("completado"), falso


def _ultima(nombre: str):
    return max(rutas.carpeta_corridas().glob(f"*-{nombre}-*"), key=lambda c: c.stat().st_mtime_ns)


def test_tarea_retoma_pendientes_y_deja_quieto_el_historico(extraido, monkeypatch):
    corrida, parcial = _completar(monkeypatch, opciones=["--pendientes", "--tope-usd", "0.0005"],
                                  concurrencia=1)
    assert len(parcial.llamadas) == 3 and _leer(corrida / "meta.json")["tope_usd"] == "0.0005"
    corrida, resto = _completar(monkeypatch, opciones=["--pendientes", "--sin-tope"],
                                tope_usd=Decimal("0.0005"), concurrencia=1)
    meta = _leer(corrida / "meta.json")
    assert resto.llamadas and meta["tope_usd"] is None and not meta["sin_preguntar_por_tope"]
    for etapa in ("ingestar", "extraer", "completar"):
        resultado = CliRunner().invoke(cli.app, [etapa, "--pendientes"])
        assert resultado.exit_code == 0 and "0 documento(s)" in resultado.output
    assert CliRunner().invoke(cli.app, ["extraer", "--doc", "FIX", "--force"]).exit_code == 0
    corrida, _ = _completar(monkeypatch, opciones=["--pendientes"])
    assert [p.stem for p in (corrida / "predictions").glob("*.json")] == ["FIX"]


def test_presupuesto_con_respuestas_sin_precio(extraido, monkeypatch):
    monkeypatch.setattr(llm, "costo", lambda modelo, respuesta: None)
    corrida, parcial = _completar(monkeypatch, concurrencia=1)
    assert _leer(corrida / "meta.json")["costo_usd"] is None and len(parcial.llamadas) == 3
    corrida, resto = _completar(monkeypatch, opciones=["--pendientes", "--sin-tope"])
    assert resto.llamadas and not _leer(corrida / "meta.json")["sin_preguntar_por_tope"]


def test_d07f_4_cambio_en_reglas_falla_antes_de_pagar(extraido, monkeypatch):
    from oversaight.completado import informe

    extraer = informe.extraer_reglas

    def reglas_nuevas(*args):
        resultado = extraer(*args)
        resultado.extraccion.metrics.pop(0)
        return resultado

    monkeypatch.setattr(informe, "extraer_reglas", reglas_nuevas)
    falso = LLMSegunPedido(respuestas=RESPUESTAS)
    contexto = Contexto(config(), cargar_prompt(), lambda _: falso, cargar_prompt(PROMPT_FACTORES))
    corrida, fallidos, _ = completado_corrida.ejecutar(["MOODYS"], contexto)
    assert fallidos == ["MOODYS"]
    assert "reextraé" in (corrida.carpeta / "eventos.jsonl").read_text(encoding="utf-8")
    assert not falso.llamadas
    with closing(base.lectura()) as conexion:
        assert conexion.execute("SELECT COUNT(*) FROM propuesta_llm").fetchone()[0] == 0


def _leer(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def _dato(extraccion: dict, ruta: str) -> dict:
    if ruta.startswith("report."):
        return extraccion["report"]
    lista, posicion = ruta.rstrip("]").split("[")
    return extraccion[lista][int(posicion)]


def test_14_completar_deja_las_reglas_como_estaban_y_propone_pendiente(extraido, monkeypatch):
    reglas = _ultima("extraccion")
    corrida, _ = _completar(monkeypatch)

    for doc_id in DOCS:
        antes = _leer(reglas / f"predictions/{doc_id}.json")["extraction"]
        despues = _leer(corrida / f"predictions/{doc_id}.json")["extraction"]
        tocados = _leer(corrida / f"completado/{doc_id}.json")["origenes"]
        for lista in ("metrics", "ratings"):
            for posicion, dato in enumerate(antes[lista]):
                if f"{lista}[{posicion}]" not in tocados:
                    assert despues[lista][posicion] == dato
        for ruta in tocados:
            revision = _dato(despues, ruta)["revision"]
            assert revision["estado"] == "pendiente"
            assert len([s for s in revision["senales"] if s in MARCAS]) == 1
    moodys = _leer(corrida / "predictions/MOODYS.json")["extraction"]
    (nuevo,) = [m for m in moodys["metrics"] if m["metric"] == "deuda_neta_ebitda"]
    assert (nuevo["metodo_extraccion"], nuevo["value_raw"]) == ("llm", "0,8x")
    ebitda = [m for m in moodys["metrics"] if m["metric"] == "ebitda"]
    assert {(m["metodo_extraccion"], m["scale"]) for m in ebitda if m["period_raw"] == PERIODO["periodo"]} \
        == {("regla", "millones")}  # el LLM coincide y completa la escala; el valor es de las reglas
    assert {VERIFICADA, AGOTADO} <= {s for m in ebitda for s in m["revision"]["senales"]}
    senales = {s for m in ebitda for s in m["revision"]["senales"]}
    assert {"coincide_reglas_llm", "llm_completo_scale"} <= senales  # el LLM confirmó y puso la escala
    with closing(base.lectura()) as conexion:
        filas = conexion.execute("SELECT metodo_extraccion FROM v_bandeja WHERE doc_id = 'MOODYS' "
                                 "AND ruta LIKE 'metrics+metrica|deuda_neta_ebitda|%'").fetchall()
    assert [fila["metodo_extraccion"] for fila in filas] == ["llm"]  # sin CUIT: con `informe_pendiente`
    # la nota de FIX que las reglas leyeron sin incidencia sigue aprobable: la acción propuesta no se aplica
    fix = _leer(corrida / "completado/FIX.json")
    assert not fix["origenes"] and VERIFICADA in {m["marca"] for m in fix["marcas"].values()}
    (sin_aplicar,) = fix["sin_aplicar"].values()  # evaluar la mide aparte
    assert sin_aplicar["action"] not in (None, "not_stated")
    # las incidencias a las que el LLM les completó la escala, para que evaluar le cuente ese aporte
    completadas = _leer(corrida / "completado/MOODYS.json")["completadas"]
    assert completadas and all(_dato(moodys, r)["scale"] == "millones" for r in completadas)


def test_8_cada_pedido_tiene_sus_lecturas_y_su_origen(extraido, monkeypatch):
    reglas = _leer(_ultima("extraccion") / "predictions/MOODYS.json")["extraction"]
    corrida, _ = _completar(monkeypatch)

    salida = _leer(corrida / "completado/MOODYS.json")
    assert isinstance(salida["sin_pedido"], list)  # lo que el LLM respondió fuera de los pedidos
    lecturas = {(p["origen"], len(p["lecturas"])) for p in salida["propuestas"]}
    assert lecturas == {("null", 3), ("incidencia", 1)}
    prediccion = _leer(corrida / "predictions/MOODYS.json")["extraction"]
    incidencias = [r for r, origen in salida["origenes"].items() if origen == "incidencia"]
    assert incidencias
    for ruta in incidencias:  # el valor de las reglas, junto a la lectura del LLM
        assert _dato(prediccion, ruta)["value_raw"] == _dato(reglas, ruta)["value_raw"]
    respuestas = [r["respuesta"] for p in salida["propuestas"] if p["origen"] == "incidencia"
                  for lectura in p["lecturas"] for r in lectura["respuestas"]]
    assert {"valor": "16.023"}.items() <= respuestas[0].items()
    assert set(salida["origenes"].values()) == {"null", "incidencia"}


def test_d07g_el_completado_no_reactiva_un_calculo_con_periodos_incompatibles(monkeypatch, request):
    import documentos_falsos

    tabla = [fila for fila in documentos_falsos.MOODYS_INDICADORES if fila[0] != "Margen EBITDA (%)"]
    monkeypatch.setattr(documentos_falsos, "MOODYS_INDICADORES", tabla)
    request.getfixturevalue("extraido")
    _, falso = _completar(monkeypatch)
    assert falso.llamadas
    with closing(base.escritura()) as conexion:
        sql = ("SELECT metrica_id FROM v_metrica_vigente WHERE doc_id='MOODYS' "
               "AND concepto=? AND fecha_cierre='2023-12'")
        ventas, margen = [conexion.execute(sql, (c,)).fetchone()[0] for c in ("ventas", "margen_ebitda")]
        revision.registrar_revision(conexion, revision.SolicitudRevision(
            doc_id="MOODYS", tipo_dato="informe", accion="corregir", revisor="ana",
            correccion={"cuit": CUIT, "fecha_publicacion": "2024-04-10"}))
        revision.registrar_revision(conexion, revision.SolicitudRevision(
            doc_id="MOODYS", tipo_dato="metrica", dato_id=ventas, accion="corregir", revisor="ana",
            correccion={"fecha_cierre": "2023-11"}))
        previa = revision.historial(conexion, "metrica", margen)
        assert previa[-1]["valor"] is None
        assert any(ventas in a["operandos"] for a in revision.avisos_periodo(conexion, "MOODYS"))
    _completar(monkeypatch)
    with closing(base.lectura()) as conexion:
        assert revision.historial(conexion, "metrica", margen) == previa


def test_9_el_registro_tiene_modelo_tokens_costo_y_version_sin_texto_ni_clave(extraido, monkeypatch):
    corrida, falso = _completar(monkeypatch)

    log = (corrida / "eventos.jsonl").read_text(encoding="utf-8")
    eventos = [json.loads(linea) for linea in log.splitlines()]
    llamadas = [e for e in eventos if e["etapa"] == "llm"]
    assert len(llamadas) == len(falso.llamadas)
    for evento in llamadas:
        esperado = "2" if evento["tipo"] == "factores" else "4"
        assert (evento["modelo"], evento["modelo_respondio"], evento["prompt"]) == \
            ("openai/gpt-6-luna", MODELO_RESPONDIO, esperado)
        assert evento["tokens_entrada"] == 1000 and evento["costo_usd"] == 0.001 and "duracion_ms" in evento
    meta = _leer(corrida / "meta.json")
    assert meta["prompt"] == "4" and meta["prompt_factores"] == "2" and "version_factores" in meta
    assert set(meta["perfiles"]) == {"FIX_SCR", "MOODYS_LOCAL_AR"} and all(meta["perfiles"].values())
    assert Decimal(meta["costo_usd"]) == Decimal("0.001") * len(falso.llamadas)
    registro = log + json.dumps(meta)
    assert "Deuda Total/EBITDA" not in registro and "Emisor de Largo Plazo" not in registro
    assert not [r for r in corrida.rglob("*") if r.is_file() and CLAVE in r.read_text(encoding="utf-8")]


def test_15_un_grupo_que_falla_no_pierde_lo_ya_respondido_del_informe(extraido, monkeypatch):
    real, vistos = completado_corrida.leer, []

    def leer(grupo, indice, contexto):  # el primer grupo que llega responde; los demás fallan
        vistos.extend([] if id(grupo) in vistos else [id(grupo)])
        if id(grupo) != vistos[0]:
            raise RuntimeError("falla inesperada")
        return real(grupo, indice, contexto)

    monkeypatch.setattr(completado_corrida, "leer", leer)
    falso = LLMSegunPedido(respuestas=RESPUESTAS)
    contexto = Contexto(config(), cargar_prompt(), lambda lectura: falso,
                        cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: contexto)

    assert CliRunner().invoke(cli.app, ["completar", "--all"]).exit_code == 1

    with closing(base.lectura()) as conexion:
        guardadas = conexion.execute("SELECT count(*) FROM propuesta_llm").fetchone()[0]
    assert falso.llamadas and guardadas > 0  # el primer grupo quedó: no se vuelve a pagar


def test_15_la_misma_huella_y_version_no_vuelve_a_preguntar(extraido, monkeypatch):
    _, caido = _completar(monkeypatch, respuestas=dict.fromkeys(RESPUESTAS, _caido), reintentos_conexion=0)
    _, primero = _completar(monkeypatch, opciones=["--pendientes"])
    _, segundo = _completar(monkeypatch)
    _, otra_version = _completar(monkeypatch, seed=7)

    assert caido.llamadas  # agotado porque el proveedor no respondió: se vuelve a pedir
    assert primero.llamadas and not segundo.llamadas
    assert len(otra_version.llamadas) == len(primero.llamadas)


def _ejecuciones_y_lo_del_llm(conexion) -> tuple[set[str], int]:
    """Las extracciones vigentes de los informes y cuántos datos vigentes escribió el LLM."""
    vigentes = {fila[0] for fila in conexion.execute("SELECT extraccion_id FROM catalogo")}
    del_llm = conexion.execute("SELECT count(*) FROM v_metrica_vigente WHERE metodo_extraccion = 'llm'")
    return vigentes, del_llm.fetchone()[0]


def test_d07f_recarga_rechaza_completado_antes_de_escribir_en_otra_base(extraido, monkeypatch):
    corrida, _ = _completar(monkeypatch)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(extraido / "otra.sqlite"))
    sembrar(*(fila_catalogo(doc) for doc in DOCS))
    with closing(base.lectura()) as con:
        antes = list(con.iterdump())

    resultado = CliRunner().invoke(cli.app, ["cargar", "--run", corrida.name])

    assert resultado.exit_code != 0 and "extraer" in resultado.output
    with closing(base.lectura()) as con:
        assert list(con.iterdump()) == antes
    origen = _ultima("extraccion").name
    assert CliRunner().invoke(cli.app, ["cargar", "--run", origen]).exit_code == 0
    with closing(base.lectura()) as con:
        assert _ejecuciones_y_lo_del_llm(con) == ({origen}, 0)
        assert con.execute("SELECT count(*) FROM metrica WHERE etapa = 'reglas'").fetchone()[0] > 0


@pytest.mark.parametrize("heredada", [False, True], ids=["v18", "migrada-de-v17"])
def test_d07f_recarga_compara_con_la_original_y_conserva_lo_vigente(extraido, monkeypatch, heredada):
    superada = _ultima("extraccion")
    ejecutar = CliRunner().invoke
    assert ejecutar(cli.app, ["extraer", "--all", "--force"]).exit_code == 0
    vigente = _ultima("extraccion")
    _completar(monkeypatch)
    with closing(base.escritura()) as con:
        if heredada:
            con.execute("UPDATE catalogo SET huella_prediccion = NULL")
        revision.registrar_revision(con, revision.SolicitudRevision(
            doc_id="MOODYS", tipo_dato="informe", accion="corregir", revisor="ana",
            correccion=revision.ResolucionInforme(cuit=CUIT, nombre_impreso="Emisor corregido",
                                                 fecha_publicacion="2024-04-10")))
        activas, datos_llm = _ejecuciones_y_lo_del_llm(con)
        assert activas == {vigente.name} and datos_llm > 0
        antes = list(con.iterdump())

    recarga = ejecutar(cli.app, ["cargar", "--run", vigente.name])
    assert recarga.exit_code == 0 and "2 ya en la base" in recarga.output
    assert ejecutar(cli.app, ["cargar", "--run", superada.name]).exit_code != 0
    archivo = vigente / "predictions/MOODYS.json"
    prediccion = _leer(archivo)
    prediccion["extraction"]["metrics"].clear()
    archivo.write_text(json.dumps(prediccion), encoding="utf-8")
    assert ejecutar(cli.app, ["cargar", "--run", vigente.name]).exit_code != 0
    with closing(base.lectura()) as con:
        assert list(con.iterdump()) == antes


def test_16_reextraer_no_llama_al_llm_y_completar_vuelve_a_aplicar_lo_guardado(extraido, monkeypatch):
    """Criterio 6 de D07: reextraer es una ejecución nueva y las lecturas ven solo lo suyo."""
    _, primero = _completar(monkeypatch)
    with closing(base.lectura()) as conexion:
        antes, del_llm = _ejecuciones_y_lo_del_llm(conexion)
    assert del_llm > 0
    monkeypatch.setattr(cli.completado, "contexto", lambda: pytest.fail("extraer no llama al LLM"))

    assert CliRunner().invoke(cli.app, ["extraer", "--all", "--force", "--procesos", "2"]).exit_code == 0

    with closing(base.lectura()) as conexion:
        despues, sin_llm = _ejecuciones_y_lo_del_llm(conexion)
    assert not antes & despues and sin_llm == 0
    _, segundo = _completar(monkeypatch)
    assert len(segundo.llamadas) < len(primero.llamadas)  # lo ya respondido sale de `propuesta_llm`
    with closing(base.lectura()) as conexion:
        assert _ejecuciones_y_lo_del_llm(conexion) == (despues, del_llm)
    with closing(base.escritura()) as conexion, pytest.raises(sqlite3.IntegrityError, match="solo de alta"):
        conexion.execute("DELETE FROM propuesta_llm")  # lo que se reaplica no se puede borrar


def test_17_con_concurrencia_el_tope_corta_lo_que_falta_lanzar(extraido, monkeypatch):
    _, completo = _completar(monkeypatch, seed=7)
    corrida, falso = _completar(monkeypatch, tope_usd=Decimal("0.0005"), concurrencia=8)

    assert 0 < len(falso.llamadas) < len(completo.llamadas)  # lo ya lanzado termina; lo demás, no
    assert _leer(corrida / "meta.json")["sin_preguntar_por_tope"]


def test_17_al_alcanzar_el_tope_no_llama_mas_y_registra_lo_que_falto(extraido, monkeypatch):
    corrida, falso = _completar(monkeypatch, tope_usd=Decimal("0.0005"), concurrencia=1)

    assert len(falso.llamadas) == 3  # las tres lecturas del primer grupo
    assert _leer(corrida / "meta.json")["sin_preguntar_por_tope"] == ["MOODYS", "FIX"]
    _, siguiente = _completar(monkeypatch)
    assert siguiente.llamadas and len({ll["tipo"] for ll in siguiente.llamadas}) > 1



class LLMLento(LLMSegunPedido):
    """`LLMSegunPedido` que tarda en responder y cuenta cuántas llamadas hubo a la vez."""

    activas: int = 0
    maximo: int = 0

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        with _CANDADO:
            self.activas += 1
            self.maximo = max(self.maximo, self.activas)
        try:
            time.sleep(0.05)
            return super()._generate(messages, stop, run_manager, **kwargs)
        finally:
            with _CANDADO:
                self.activas -= 1


_CANDADO = threading.Lock()


def test_en_paralelo_los_informes_se_solapan_y_quedan_como_en_orden(extraido, monkeypatch):
    en_orden, _ = _completar(monkeypatch, concurrencia=1)
    lento = LLMLento(respuestas=RESPUESTAS)
    contexto = Contexto(config(seed=7, concurrencia=8), cargar_prompt(), lambda lectura: lento,
                        cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: contexto)

    assert CliRunner().invoke(cli.app, ["completar", "--all"]).exit_code == 0

    paralelo = _ultima("completado")
    assert 1 < lento.maximo <= 8
    etapas = [(e["doc_id"], e["evento"]) for e in map(json.loads, (paralelo / "eventos.jsonl").read_text(
        encoding="utf-8").splitlines()) if e["etapa"] == "completado"]
    assert etapas.index(("FIX", "inicio")) < etapas.index(("MOODYS", "fin"))  # el segundo empieza antes
    for doc_id in DOCS:
        ruta = f"predictions/{doc_id}.json"
        assert _leer(paralelo / ruta) == _leer(en_orden / ruta)


def test_15_una_lectura_que_falla_no_pierde_lo_que_costaron_las_otras(extraido, monkeypatch):
    real = completado_corrida.leer

    def leer(grupo, indice, contexto):
        if indice == 2:
            raise RuntimeError("falla inesperada")
        return real(grupo, indice, contexto)

    monkeypatch.setattr(completado_corrida, "leer", leer)
    falso = LLMSegunPedido(respuestas=RESPUESTAS)
    contexto = Contexto(config(), cargar_prompt(), lambda lectura: falso,
                        cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: contexto)

    assert CliRunner().invoke(cli.app, ["completar", "--all"]).exit_code == 1

    corrida = _ultima("completado")
    log = (corrida / "eventos.jsonl").read_text(encoding="utf-8")
    eventos = [json.loads(linea) for linea in log.splitlines()]
    assert falso.llamadas and len([e for e in eventos if e["etapa"] == "llm"]) == len(falso.llamadas)
    assert Decimal(_leer(corrida / "meta.json")["costo_usd"]) == Decimal("0.001") * len(falso.llamadas)


def test_15_una_falla_del_proveedor_no_reemplaza_lo_ya_verificado(extraido, monkeypatch):
    _completar(monkeypatch)
    caida, _ = _completar(monkeypatch, respuestas=dict.fromkeys(RESPUESTAS, _caido), reintentos_conexion=0,
                          seed=7)  # otra versión: vuelve a preguntar y el proveedor no responde

    moodys = _leer(caida / "predictions/MOODYS.json")["extraction"]
    assert [m["value_raw"] for m in moodys["metrics"] if m["metric"] == "deuda_neta_ebitda"] == ["0,8x"]
    with closing(base.lectura()) as conexion:
        dato_id, = conexion.execute("SELECT metrica_id FROM v_metrica_vigente WHERE doc_id = 'MOODYS' "
                                    "AND concepto = 'deuda_neta_ebitda' AND ruta LIKE 'metrics+%'").fetchone()
    sin_ratio = RESPUESTAS | {"metricas": lambda _: {"valores": [EBITDA]}}
    nueva, _ = _completar(monkeypatch, respuestas=sin_ratio, seed=8)
    with closing(base.lectura()) as conexion:
        estado = conexion.execute("SELECT estado, motivo, ruta FROM v_metrica_vigente WHERE metrica_id = ?",
                                  (dato_id,)).fetchone()
        assert tuple(estado)[:2] == ("retirado", "sin_propuesta")
    ruteos = _leer(nueva / "router/MOODYS.json")["datos"]
    assert any(r["ruta"] == estado["ruta"] and r["decision"] == "retirar" for r in ruteos)


def test_con_la_base_ocupada_al_cerrar_completar_muestra_el_resumen_y_escribe_meta(extraido, monkeypatch):
    def ocupada(*_):
        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
        raise error

    monkeypatch.setattr(cierres, "fin_ejecucion", ocupada)
    falso = LLMSegunPedido(respuestas=RESPUESTAS, costo=0.001)
    contexto = Contexto(config(), cargar_prompt(), lambda lectura: falso, cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: contexto)
    resultado = CliRunner().invoke(cli.app, ["completar", "--all"])
    assert resultado.exit_code == 1 and isinstance(resultado.exception, SystemExit)  # sin traceback
    assert "USD" in resultado.output and "La base está ocupada" in resultado.output
    assert (_ultima("completado") / "meta.json").is_file()
