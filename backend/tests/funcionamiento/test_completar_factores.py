"""Criterios 7, 8 y 10 de D04: versionado independiente de prompts, reaplicación desde `propuesta_llm` sin
llamar al LLM (desde D07, en `completar`: `extraer --force` deja solo las reglas) y recorrido `completar` →
`evaluar` sobre fixtures con `LLMSegunPedido`.
"""
import csv
import hashlib
import json
import shutil
from contextlib import closing
from dataclasses import replace

import pytest
from base_falsa import fila_catalogo, sembrar
from completado_falso import LLMSegunPedido, config
from documentos_falsos import fix_integral, moodys_portada, pdf_vacio
from typer.testing import CliRunner

from oversaight import base, cli, rutas
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt
from oversaight.completado.pedidos import VERIFICADA
from oversaight.ingesta.conversion import Conversion

CONFIG_REAL = rutas.RAIZ / "config/sistema"
FIX, MOODYS = "30500000003-INTEGRAL-FIX-20240315", "30600000000-EJEMPLO-ML-20240410"
DOCS = {FIX: fix_integral, MOODYS: moodys_portada}

CITA_FIX = "Sólida posición de negocio"
REGION_FIX = "Sólida posición de negocio: la compañía lidera su mercado local."
CITA_ML_FUND = "La calificación refleja la posición competitiva"
REGION_ML_FUND = ("La calificación refleja la posición competitiva de la compañía y su adecuada "
                  "flexibilidad financiera.")
CITA_ML_BAJA = "Un deterioro sostenido de la liquidez"
REGION_ML_BAJA = "Un deterioro sostenido de la liquidez podría presionar la nota."


def _responder_factores(pedido: str) -> dict:
    if CITA_FIX in pedido:
        return {"factores": [{
            "tipo": "rating_driver", "categoria": "posicion_competitiva", "polaridad": "positive",
            "enunciado": "Liderazgo en el mercado local.", "cita": CITA_FIX,
        }]}
    return {"factores": [
        {"tipo": "rating_driver", "categoria": "posicion_competitiva", "polaridad": "positive",
         "enunciado": "Buena posición competitiva y flexibilidad financiera.", "cita": CITA_ML_FUND},
        {"tipo": "downgrade_trigger", "categoria": "endeudamiento_liquidez", "polaridad": "negative",
         "enunciado": "Deterioro sostenido de la liquidez.", "cita": CITA_ML_BAJA},
    ]}


RESPUESTAS = {
    "metricas": lambda pedido: {"valores": []},
    "atributos": lambda pedido: {"atributos": []},
    "notas": lambda pedido: {"notas": []},
    "informe": lambda pedido: {"emisor": None, "cita_emisor": None, "fecha": None, "cita_fecha": None},
    "factores": _responder_factores,
}


def _csv(ruta, filas: list[dict], columnas: list[str]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=columnas)
        escritor.writeheader()
        escritor.writerows(filas)


@pytest.fixture
def corpus(repo, monkeypatch):
    """FIX (`dev`) y Moody's (`test`) ingeridos y extraídos, con ground truth de factores armado a mano."""
    pdfs = {doc_id: pdf_vacio(doc_id) for doc_id in DOCS}
    hashes = {doc_id: hashlib.sha256(contenido).hexdigest() for doc_id, contenido in pdfs.items()}
    (repo / "data/corpus/pdf").mkdir(parents=True)
    for doc_id, contenido in pdfs.items():
        (repo / f"data/corpus/pdf/{doc_id}.pdf").write_bytes(contenido)
    sembrar(*(fila_catalogo(d, cuit=d.split("-")[0], sha256=hashes[d], split=split)
              for d, split in ((FIX, "dev"), (MOODYS, "test"))))
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copytree(CONFIG_REAL / "agentes", repo / "config/sistema/agentes")
    for archivo in ("escalas.yaml", "secciones.yaml", "precios.yaml"):
        shutil.copy(CONFIG_REAL / archivo, repo / f"config/sistema/{archivo}")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    monkeypatch.setattr(cli, "convertir",
                        lambda pdf, _: Conversion(DOCS[pdf.stem](), (), "cpu", "falso", ()))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-prueba")
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    gt = repo / "data/sistema/ground_truth"
    _csv(gt / "gt_informes.csv", [
        {"doc_id": "INTEGRAL-FIX-20240315", "sha256": hashes[FIX], "emisor": "Emisora Integral S.A.",
         "calificadora": "FIX SCR", "fecha_informe": "2024-03-15", "tipo_informe": "",
         "alcance_metricas": "", "alcance_ratings": "", "alcance_factores": "*"},
        {"doc_id": "EJEMPLO-ML-20240410", "sha256": hashes[MOODYS], "emisor": "Emisora Ejemplo S.A.",
         "calificadora": "Moody's Local AR", "fecha_informe": "2024-04-10", "tipo_informe": "",
         "alcance_metricas": "", "alcance_ratings": "", "alcance_factores": "*"},
    ], ["doc_id", "sha256", "emisor", "calificadora", "fecha_informe", "tipo_informe",
        "alcance_metricas", "alcance_ratings", "alcance_factores"])
    _csv(gt / "gt_observaciones.csv", [], ["doc_id", "indicador", "valor_literal", "valor", "moneda",
                                           "escala", "fecha_cierre", "meses", "tipo_periodo", "anualizado"])
    _csv(gt / "gt_ratings.csv", [], ["doc_id", "instrumento", "objeto", "ambito_moneda", "rating",
                                     "perspectiva", "rating_watch", "accion", "rating_anterior",
                                     "perspectiva_anterior"])
    _csv(gt / "gt_factores.csv", [
        {"doc_id": "INTEGRAL-FIX-20240315", "clase": "factor_calificacion",
         "categoria": "posicion_competitiva", "polaridad": "positiva", "pagina": "1",
         "cita": CITA_FIX, "region": REGION_FIX},
        {"doc_id": "EJEMPLO-ML-20240410", "clase": "factor_calificacion",
         "categoria": "posicion_competitiva", "polaridad": "positiva", "pagina": "2",
         "cita": CITA_ML_FUND, "region": REGION_ML_FUND},
        {"doc_id": "EJEMPLO-ML-20240410", "clase": "condicion_baja",
         "categoria": "endeudamiento_liquidez", "polaridad": "negativa", "pagina": "3",
         "cita": CITA_ML_BAJA, "region": REGION_ML_BAJA},
    ], ["doc_id", "clase", "categoria", "polaridad", "pagina", "cita", "region"])
    return repo


def _ultima(nombre: str):
    return max(rutas.carpeta_corridas().glob(f"*-{nombre}-*"), key=lambda c: c.stat().st_mtime_ns)


def _completar(monkeypatch, doc_args=("--all",), prompt_v=None, factores_v=None):
    falso = LLMSegunPedido(respuestas=RESPUESTAS)
    p_base = cargar_prompt()
    p_fact = cargar_prompt(PROMPT_FACTORES)
    if prompt_v is not None:
        p_base = replace(p_base, version=prompt_v)
    if factores_v is not None:
        p_fact = replace(p_fact, version=factores_v)
    ctx = Contexto(config(), p_base, lambda lectura: falso, p_fact)
    monkeypatch.setattr(cli.completado, "contexto", lambda: ctx)
    resultado = CliRunner().invoke(cli.app, ["completar", *doc_args])
    assert resultado.exit_code == 0, resultado.output
    return _ultima("completado"), falso


def test_7_cambiar_version_de_prompt_repregunta_solo_su_tipo(corpus, monkeypatch):
    _, inicial = _completar(monkeypatch, doc_args=("--doc", MOODYS))
    assert "factores" in {ll["tipo"] for ll in inicial.llamadas}
    assert len({ll["tipo"] for ll in inicial.llamadas}) > 1

    # Cambiar solo `prompt_factores.md` vuelve a preguntar solo factores.
    _, solo_factores = _completar(monkeypatch, doc_args=("--doc", MOODYS), factores_v="otra")
    assert {ll["tipo"] for ll in solo_factores.llamadas} == {"factores"}
    assert len(solo_factores.llamadas) == 3

    # Cambiar solo `prompt.md` vuelve a preguntar solo lo de D01b, nunca factores.
    _, solo_d01b = _completar(monkeypatch, doc_args=("--doc", MOODYS), prompt_v="5", factores_v="otra")
    assert solo_d01b.llamadas and "factores" not in {ll["tipo"] for ll in solo_d01b.llamadas}


_FACTORES_LLM = """SELECT doc_id, metodo_extraccion, senales, motivo FROM v_bandeja
    WHERE tipo_dato = 'factor' AND metodo_extraccion = 'llm' ORDER BY doc_id, ruta"""


def test_8_reextraer_no_llama_al_llm_y_completar_reaplica_los_factores_guardados(corpus, monkeypatch):
    """Con las métricas versionadas (D07), `extraer --force` deja solo lo de las reglas y `completar` vuelve a
    escribir los factores del LLM desde `propuesta_llm`, sin pedirlos de nuevo."""
    _completar(monkeypatch)
    with closing(base.lectura()) as conexion:
        completados = [tuple(f) for f in conexion.execute(_FACTORES_LLM)]
    assert len(completados) == 3
    assert all(metodo == "llm" and VERIFICADA in json.loads(senales) and motivo == "llm"
               for _, metodo, senales, motivo in completados)
    monkeypatch.setattr(cli.completado, "contexto", lambda: pytest.fail("no debe llamar al LLM"))

    assert CliRunner().invoke(cli.app, ["extraer", "--all", "--force"]).exit_code == 0
    with closing(base.lectura()) as conexion:
        assert conexion.execute(_FACTORES_LLM).fetchall() == []

    _, falso = _completar(monkeypatch)
    assert not [ll for ll in falso.llamadas if ll["tipo"] == "factores"]
    with closing(base.lectura()) as conexion:
        assert [tuple(f) for f in conexion.execute(_FACTORES_LLM)] == completados


def test_10_completar_y_evaluar_factores_de_punta_a_punta(corpus, monkeypatch):
    corrida, _ = _completar(monkeypatch)

    # Predicciones, `propuesta_llm`, la bandeja y eventos `llm`.
    for doc_id, esperados in ((FIX, 1), (MOODYS, 2)):
        pred = json.loads((corrida / f"predictions/{doc_id}.json").read_text(encoding="utf-8"))
        lista = pred["extraction"]["factors"]
        assert len(lista) == esperados
        assert all(f["origin"] == "inferred" and f["metodo_extraccion"] == "llm"
                   and f["revision"]["estado"] == "pendiente" for f in lista)
        comp = json.loads((corrida / f"completado/{doc_id}.json").read_text(encoding="utf-8"))
        version = cargar_prompt(PROMPT_FACTORES).version
        assert comp["prompt_factores"] == version and f"prompt_factores {version}" in comp["version_factores"]

    with closing(base.lectura()) as conexion:
        props = conexion.execute(
            "SELECT doc_id, marca, datos FROM propuesta_llm WHERE tipo = 'factores'"
        ).fetchall()
        pend = conexion.execute("SELECT count(*) FROM v_bandeja WHERE tipo_dato = 'factor'").fetchone()[0]
    assert len(props) == 2 and all(p["marca"] == VERIFICADA for p in props)
    assert all("factor" in d and len(d["lecturas"]) == 3 for p in props for d in json.loads(p["datos"]))
    assert pend == 3

    lineas = (corrida / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    eventos = [json.loads(linea) for linea in lineas]
    llm_fact = [e for e in eventos if e["etapa"] == "llm" and e["tipo"] == "factores"]
    assert len(llm_fact) == 6
    assert all(e["prompt"] == version and e["tokens_entrada"] == 1000 and e["costo_usd"] == 0.001
               for e in llm_fact)

    # `evaluar` puntúa los factores y los cuenta en «Por método» (3 encontrados + 6 atributos = 9 aciertos).
    res = CliRunner().invoke(cli.app, ["evaluar", "--run", corrida.name])
    assert res.exit_code == 0, res.output
    eval_json = json.loads((corrida / "evaluacion/resultado.json").read_text(encoding="utf-8"))
    assert eval_json["por_grupo"]["todos"]["factores"]["f1"] == 1.0
    assert eval_json["por_grupo"]["todos"]["atributos_factor"]["f1"] == 1.0
    met = eval_json["metodos"]
    assert met["por_metodo"]["llm"]["aciertos"] == 9
    assert met["llm_por_origen"]["null"]["aciertos"] == 9
    assert {a: c["aciertos"] for a, c in met["llm_por_calificadora"].items()} == {
        "FIX SCR": 3, "Moody's Local AR": 6}
